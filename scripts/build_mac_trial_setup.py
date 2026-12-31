"""Package a reviewed Python classroom .pyz as a Finder installer for internal evaluation."""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent / "portal_trial"
if __package__:
    from . import build_mac_classroom_runtime as classroom
    from . import mac_trial_compat as compat
    from . import mac_trial_notices as notices
    from . import mac_trial_runtime as runtime
    from .portal_trial import install
else:
    # Also support isolated Python (-I) without resolving modules from the caller's folder.
    sys.path.insert(0, str(HERE.parent))
    try:
        import build_mac_classroom_runtime as classroom
        import mac_trial_compat as compat
        import mac_trial_notices as notices
        import mac_trial_runtime as runtime
        from portal_trial import install
    finally:
        sys.path.pop(0)


VERSION = install.VERSION
BUILD = install.BUILD
MINIMUM = install.MINIMUM
APP = "Autograde Python Setup.app"
EXECUTABLE = "AutogradeSetup"
CLASS = install.APP + "/Contents/"
SOURCES = {"Setup.swift": "AutogradeSetupUISHA256", "SetupEngine.swift": "AutogradeSetupEngineSHA256"}


def digest(path):
    checksum = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            checksum.update(block)
    return checksum.hexdigest()


def reviewed_icon(payload, pin, *, classroom_source=None):
    """Validate the staged bytes, including the entry point, without running any payload code."""
    if digest(payload) != pin or (classroom_source is not None and pin != classroom.CLASSROOM):
        raise ValueError("전달받은 SHA-256과 설치 파일이 일치하지 않습니다.")
    with ZipFile(payload) as archive:
        if (archive.getinfo("index.json").file_size > 6 << 20
                or archive.getinfo("__main__.py").file_size > 256 << 10):
            raise ValueError("설치 파일 목록과 실행 파일의 크기를 확인하세요.")
        index_pin = sha256(archive.read("index.json")).hexdigest()
        expected = (HERE / "install.py").read_bytes().replace(install.INDEX.encode(), index_pin.encode())
        program = archive.read("__main__.py")
        if program != expected:
            raise ValueError(f"검토된 {VERSION} 설치 프로그램이 필요합니다.")
        index = install.inventory(archive, index_pin)
        runtime.verify(index)
        install.transfer(archive, index)
        compat.audit_payload(archive, index, MINIMUM)
        info = plistlib.loads(archive.read(CLASS + "Info.plist"))
        if (not isinstance(info, dict) or info.get("CFBundleShortVersionString") != VERSION
                or info.get("LSMinimumSystemVersion") != MINIMUM
                or info.get("CFBundleVersion") != BUILD or info.get("CFBundleIconFile") != "Class.icns"
                or info.get("CFBundleIdentifier") != "kr.simultech.autograde.python.trial"
                or info.get("CFBundleExecutable") != "AutogradeTrial"
                or not index[CLASS + "MacOS/AutogradeTrial"][1] or ".local/" + install.GRADER not in index):
            raise ValueError("시연 앱 버전과 포함된 실행 파일을 확인하세요.")
        icon = archive.read(CLASS + "Resources/Class.icns")
        if icon[:4] != b"icns" or len(icon) <= 8 or int.from_bytes(icon[4:8], "big") != len(icon):
            raise ValueError("시연 앱 아이콘을 확인하세요.")
        if classroom_source is None:
            notices.verify(archive, index)
        else:
            # Verify the complete notices against the pinned full distribution,
            # then compare every retained file and the separate runtime scope.
            classroom.verify_derived(archive, index, classroom_source)
        return icon


def run(*args, cwd=None):
    subprocess.run(args, cwd=cwd, stdin=subprocess.DEVNULL, check=True, timeout=240)


def verify(app, pin):
    run("/usr/bin/codesign", "--verify", "--strict", app)
    contents = app / "Contents"
    binary = contents / "MacOS" / EXECUTABLE
    resources = contents / "Resources"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    targets = compat.audit_tree(app, MINIMUM)
    if (info.get("CFBundleShortVersionString") != VERSION or info.get("CFBundleVersion") != BUILD
            or info.get("LSMinimumSystemVersion") != MINIMUM
            or targets.get("Contents/MacOS/" + EXECUTABLE) != MINIMUM):
        raise ValueError("설치 앱과 macOS 실행 버전을 확인하세요.")
    if (any(p.is_symlink() for p in app.rglob("*"))
            or not binary.is_file() or not os.access(binary, os.X_OK)
            or any(info.get(key) != digest(HERE / name) for name, key in SOURCES.items())
            or (resources / "Trial.sha256").read_bytes() != pin.encode()
            or digest(resources / "Trial.pyz") != pin):
        raise ValueError("설치 앱의 실행 권한과 원본 파일을 확인하세요.")


def assemble(stage, installer, pin, *, classroom_source=None):
    app = stage / APP
    contents = app / "Contents"
    resources = contents / "Resources"
    resources.mkdir(parents=True)
    (contents / "MacOS").mkdir()
    payload = resources / "Trial.pyz"
    shutil.copyfile(installer, payload)
    (resources / "Class.icns").write_bytes(reviewed_icon(payload, pin, classroom_source=classroom_source))
    (resources / "Trial.sha256").write_bytes(pin.encode())
    info = dict(CFBundleName="Autograde Python Setup", CFBundleDisplayName="Autograde Python 설치",
                CFBundleIdentifier="kr.simultech.autograde.python.trial.setup", CFBundleExecutable=EXECUTABLE,
                CFBundlePackageType="APPL", CFBundleShortVersionString=VERSION, CFBundleVersion=BUILD,
                CFBundleIconFile="Class.icns", CFBundleDevelopmentRegion="ko",
                LSMinimumSystemVersion=MINIMUM, NSHighResolutionCapable=True)
    for name, key in SOURCES.items():
        shutil.copyfile(HERE / name, stage / name)
        info[key] = digest(stage / name)
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    run("/usr/bin/xcrun", "swiftc", "-O", "-framework", "AppKit", "-target", "arm64-apple-macosx" + MINIMUM,
        *SOURCES, "-o", contents / "MacOS" / EXECUTABLE, cwd=stage)
    # Ad hoc integrity check only. This is not a distribution signature or notarization.
    run("/usr/bin/codesign", "--force", "--sign", "-", app)
    verify(app, pin)
    return app


def build(installer, pin, output, *, classroom_source=None):
    major = platform.mac_ver()[0].split(".")[0]
    if (platform.system() != "Darwin" or platform.machine() != "arm64" or not major.isdigit()
            or int(major) < int(MINIMUM.split(".")[0]) or sys.version_info[:2] != (3, 12)):
        raise ValueError("Apple Silicon Mac, macOS 15 이상과 Python 3.12가 필요합니다.")
    if not re.fullmatch(r"[0-9a-f]{64}", pin):
        raise ValueError("별도로 확인한 64자리 SHA-256을 지정하세요.")
    if (installer.suffix != ".pyz" or installer.is_symlink() or not installer.is_file()
            or not 0 < installer.stat().st_size <= install.LIMIT):
        raise ValueError("검토된 원본 .pyz 파일을 지정하세요.")
    if output.suffix != ".zip" or os.path.lexists(output) or not output.parent.is_dir():
        raise ValueError("기존 폴더 안에 새로운 .zip 경로를 지정하세요.")
    # Keep the output on one volume. Publish only after verifying a fresh extraction.
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as scratch:
        stage = Path(scratch)
        app = assemble(stage, installer, pin, classroom_source=classroom_source)
        archive = stage / "setup.zip"
        run("/usr/bin/ditto", "-c", "-k", "--keepParent", "--norsrc", app, archive)
        extracted = stage / "extracted"
        run("/usr/bin/ditto", "-x", "-k", archive, extracted)
        if set(extracted.iterdir()) != {extracted / APP}:
            raise ValueError("설치 ZIP에 예상하지 못한 파일이 있습니다.")
        verify(extracted / APP, pin)
        result = digest(archive)
        os.link(archive, output)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--sha256", type=str.lower, required=True)
    parser.add_argument("--classroom-source", type=Path,
                        help="검증된 경량 수업용 설치본일 때만 같은 버전의 원본 전체 PYZ를 지정합니다.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = build(args.installer, args.sha256, args.output, classroom_source=args.classroom_source)
    except (OSError, ValueError, KeyError, BadZipFile, install.InstallationError,
            plistlib.InvalidFileException, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(result, args.output.name)


if __name__ == "__main__":
    main()
