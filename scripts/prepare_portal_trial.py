"""Prepare a private Mac installation of the R10.49.2 two-role Python trial."""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent / "portal_trial"
APP_NAME = "Autograde Python.app"
KIT = "Autograde-Institution-Python.tar.gz"
KIT_PIN = "c5f02bc35ee7c8d79312b127b12347625e136fd631354ea8d1feb293c82afc81"
TOOLS = "check-python-institution.pyz"
TOOLS_PIN = "4f0d2ffcfcf2e61726b9da04406ab2234552527c5234f1f646b18c9e3933e92c"
LIBRARY_PIN = "99a59cbae994e1a02d77ca8be951e4226fb874a28154be843e03e0b3aba09640"
SERVER = Path("Autograde-Institution-Python/source")
HELPERS = ("scripts/demo_python_class.py", "tests/isolated/classroom_https.py")


def read_at(path, expected):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64 << 20:
        raise ValueError(f"정상 설치 파일이 필요합니다. {path.name}")
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"시연 앱 10.49.2용 원본을 확인하세요. {path.name}")
    return data


def extract(release, target):
    """Read the approved kit and two shared local server helpers without executing the QA suite."""
    raw = read_at(release / KIT, KIT_PIN)
    runner = read_at(release / TOOLS, TOOLS_PIN)
    target.mkdir(mode=0o700)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        archive.extractall(target, filter="data")
    source = target / SERVER
    with ZipFile(io.BytesIO(runner)) as archive:
        for name in HELPERS:
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(archive.read(name))
    # Verify the exact same files as the installed launcher *before* Next
    # compilation or signing. Pinning the outer archives alone cannot detect a
    # trial launcher that still expects the previous release's inner manifest.
    if __package__:
        from .portal_trial import trial
    else:
        sys.path.insert(0, str(HERE.parent))
        try:
            from portal_trial import trial
        finally:
            sys.path.pop(0)
    trial.verify_inputs(source)
    return source


def prepare(release, output):
    if output.exists() or output.is_symlink():
        raise ValueError("저장할 새 폴더를 선택하세요. 기존 설치는 변경하지 않습니다.")
    if " " in str(output) or output.resolve() != output:
        raise ValueError("Nginx 실행을 위해 공백과 심볼릭 링크가 없는 실제 경로를 선택하세요.")
    for tool in ("docker", "node", "npm", "nginx", "swiftc", "git"):
        if not shutil.which(tool):
            raise ValueError(f"{tool} 설치와 PATH를 확인하세요.")
    subprocess.run([sys.executable, "-IB", "-c",
                    "import playwright.sync_api,cryptography,openpyxl,defusedxml,python_multipart,pyjevsim"], check=True)
    output.mkdir(mode=0o700)
    runtime = output / ".runtime"
    source = extract(release, runtime)
    env = dict(os.environ, NEXT_TELEMETRY_DISABLED="1", npm_config_audit="false", npm_config_fund="false")
    for cmd in (["npm", "ci", "--include=dev"], ["npm", "run", "build"]):
        subprocess.run(cmd, check=True, cwd=source / "web", env=env, timeout=600)
    return source


def tools_path():
    paths = []
    for tool in ("nginx", "node", "docker", "git"):
        path = shutil.which(tool)
        if not path or not os.path.isabs(path):
            raise ValueError(f"{tool} 실행 경로를 확인하세요.")
        paths.append(str(Path(path).parent))
    return ":".join(dict.fromkeys([*paths, "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))


def bundle(output, *, notice_digest=None):
    portable = notice_digest is not None
    source = output / ".runtime" / SERVER
    if not (source / "web/.next/BUILD_ID").is_file():
        raise ValueError("학생 포털 빌드가 필요합니다.")
    app = output / APP_NAME
    if os.path.lexists(app):
        raise ValueError("기존 앱을 덮어쓸 수 없습니다.")
    with tempfile.TemporaryDirectory(dir=output) as stage:
        new = Path(stage) / APP_NAME
        mac, resources = (new / "Contents" / name for name in ("MacOS", "Resources"))
        mac.mkdir(parents=True)
        resources.mkdir()
        if portable:
            (resources / "Notices.sha256").write_bytes(notice_digest.encode("ascii"))
        sys.path.insert(0, str(source / "scripts/deploy"))
        try:
            from deploy import web_runtime_digest
            settings = dict(layout="portable-v1") if portable else dict(python=sys.executable, path=tools_path())
            settings["web"] = web_runtime_digest(source.parent)
        finally:
            sys.path.pop(0)
        icon = Path(stage) / "Class.iconset"
        subprocess.run(["xcrun", "swift", HERE.parents[1] / "ide/instructor-mac/Icon.swift", icon],
                       check=True, timeout=90)
        subprocess.run(["/usr/bin/iconutil", "-c", "icns", icon, "-o", resources / "Class.icns"],
                       check=True, timeout=30)
        (resources / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
        library = read_at(HERE.parents[1] / "ide/instructor-mac/Library.py", LIBRARY_PIN)
        (resources / "Library.py").write_bytes(library)
        if __package__:
            from .build_trial_board import board_bytes
            from .portal_trial.install import VERSION, BUILD
        else:
            sys.path.insert(0, str(HERE.parent))
            try:
                from build_trial_board import board_bytes
                from portal_trial.install import VERSION, BUILD
            finally:
                sys.path.pop(0)
        (resources / "teaching_board.html").write_bytes(board_bytes())
        for name in ("trial.py", "trial_cohort.py", "trial_insights.py", "trial_examples.py", "trial_drafts.py",
                     "trial_review.py", "trial_import.py", "trial_receipts.py", "trial_settlement.py",
                     "trial_term.py", "trial_storage.py", "trial_vault.py", "trial_recovery.py", "guide.html"):
            shutil.copyfile(HERE / name, resources / name)
        minimum = "15.0" if portable else "13.0"
        subprocess.run(["swiftc", "-target", "arm64-apple-macosx" + minimum, "-O", "-framework", "AppKit", "-o", mac / "AutogradeTrial",
                        HERE / "Launcher.swift"], check=True, timeout=180)
        info = dict(CFBundleName="Autograde 수업 시연", CFBundleDisplayName="Autograde 수업 시연",
                    CFBundleIdentifier="kr.simultech.autograde.python.trial", CFBundleExecutable="AutogradeTrial",
                    CFBundlePackageType="APPL", CFBundleShortVersionString=VERSION, CFBundleVersion=BUILD,
                    CFBundleIconFile="Class.icns", CFBundleDevelopmentRegion="ko",
                    LSMinimumSystemVersion=minimum, NSHighResolutionCapable=True)
        (new / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        # Internal testing only. Ad hoc signing is never a publisher signature.
        subprocess.run(["codesign", "--force", "--sign", "-", new], check=True)
        subprocess.run(["codesign", "--verify", "--strict", new], check=True)
        new.rename(app)
    return app


def main():
    parser = argparse.ArgumentParser(description="Apple Silicon Mac의 임시 Python 강의실 준비", allow_abbrev=False)
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64" or sys.version_info[:2] != (3, 12):
        parser.error("Apple Silicon Mac과 Python 3.12를 사용하세요.")
    os.umask(0o077)
    output = args.output.absolute()
    protected = tuple(Path.home() / name for name in ("Documents", "Desktop", "Downloads"))
    if any(Path(value).is_relative_to(folder) for folder in protected
           for value in (sys.executable, output, *tools_path().split(":"))):
        print("Finder에서 시작이 지연될 수 있습니다. 시연 앱과 가상환경은 사용자 응용 프로그램 폴더를 권장합니다.",
              file=sys.stderr)
    prepare(args.release.absolute(), output)
    print(bundle(output))


if __name__ == "__main__":
    main()
