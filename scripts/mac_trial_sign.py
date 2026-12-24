"""Sign a reviewed Python classroom installer from the inside out on Apple Silicon.

rehearse discards every staged binary. Only sign can emit a ZIP. This program
never uploads a submission or grants permission to distribute it.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

if __package__:
    from . import build_mac_trial_setup as setup, mac_trial_wheel as wheel
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_mac_trial_setup as setup
        import mac_trial_wheel as wheel
    finally:
        sys.path.pop(0)

install = setup.install
CODESIGN = "/usr/bin/codesign"
APP_ID = "kr.simultech.autograde.python.trial"
LAUNCHER = setup.CLASS + "MacOS/AutogradeTrial"
SETUP = setup.APP + "/Contents/MacOS/" + setup.EXECUTABLE
NODE = "wheels/playwright-1.66.0-py3-none-macosx_11_0_arm64.whl!playwright/driver/node"
JIT = {"com.apple.security.cs.allow-jit": True}
# Review any change to the set of native files, including inside wheels, before signing.
NATIVE_PATHS = "8edd263792b6eaa2dbadaf55e4d95d40f56677beffc56abb0a0a592fc022455e"


def _run(*argv):
    try:
        return subprocess.run(argv, check=True, timeout=240, capture_output=True, stdin=subprocess.DEVNULL,
                              env={"PATH": "/usr/bin:/bin:/usr/sbin", "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"{Path(argv[0]).name} {argv[1]} 실패 · {Path(argv[-1]).name}") from exc


def _team(team):
    if not isinstance(team, str) or not re.fullmatch(r"[A-Z0-9]{10}", team):
        raise ValueError("Apple Developer Team ID 10자리를 확인하세요.")


def _identity(team, fingerprint):
    _team(team)
    if not isinstance(fingerprint, str) or not re.fullmatch(r"[A-F0-9]{40}", fingerprint):
        raise ValueError("Developer ID Application 인증서 지문 40자리가 필요합니다.")
    available = _run("/usr/bin/security", "find-identity", "-v", "-p", "codesigning").stdout.decode()
    if not re.search(rf'^\s*\d+\) {fingerprint} "Developer ID Application: .+ \({team}\)"\s*$', available, re.M):
        raise ValueError("해당 팀의 유효한 Developer ID Application 인증서와 개인 키를 확인하세요.")


def _requirement(team):
    _team(team)
    return (f'anchor apple generic and certificate leaf[subject.OU] = "{team}" '
            'and certificate leaf[field.1.2.840.113635.100.6.1.13] exists '
            'and certificate 1[field.1.2.840.113635.100.6.2.6] exists')


def _identifier(name):
    if name == LAUNCHER:
        return APP_ID
    if name == SETUP:
        return APP_ID + ".setup"
    return APP_ID + ".runtime." + sha256(name.encode()).hexdigest()[:24]


def _sign(target, name, fingerprint, jit_file):
    args = ["--force", "--sign", fingerprint or "-", "--options", "runtime",
            "--timestamp" if fingerprint else "--timestamp=none", "--identifier", _identifier(name)]
    if name == NODE:
        args.extend(["--entitlements", jit_file])
    _run(CODESIGN, *args, target)


def _policy(details, entitlements, name, team):
    runtime = re.search(r"^CodeDirectory .*?flags=0x[0-9a-f]+\(([^)]+)\)", details, re.M)
    if (not runtime or "runtime" not in runtime[1].split(",")
            or "Identifier=" + _identifier(name) not in details.splitlines()):
        raise ValueError(f"코드 식별자 또는 Hardened Runtime 오류 · {name}")
    try:
        granted = plistlib.loads(entitlements) if entitlements else {}
    except (ValueError, plistlib.InvalidFileException) as exc:
        raise ValueError(f"실행 권한 분석 오류 · {name}") from exc
    expected = JIT if name == NODE else {}
    if granted != expected or any(value is not True for value in granted.values()):
        raise ValueError(f"허용되지 않은 실행 권한 · {name}")
    if team is not None:
        if ("TeamIdentifier=" + team not in details.splitlines()
                or not re.search(rf"^Authority=Developer ID Application: .+ \({team}\)$", details, re.M)
                or not re.search(r"^Timestamp=\S.*[0-9]", details, re.M)
                or "Signature=adhoc" in details.splitlines()):
            raise ValueError(f"Developer ID 서명 또는 보안 타임스탬프 오류 · {name}")
    elif "Signature=adhoc" not in details.splitlines():
        raise ValueError("리허설에서는 임시 서명만 허용합니다.")


def _verify_code(target, name, team):
    requirement = ["-R=" + _requirement(team)] if team is not None else []
    _run(CODESIGN, "--verify", "--strict", "--all-architectures", *requirement, target)
    binary = target / "Contents/MacOS" / Path(name).name if name in (SETUP, LAUNCHER) else target
    architectures = _run("/usr/bin/lipo", "-archs", binary).stdout.decode().split()
    if "arm64" not in architectures or set(architectures) - {"arm64", "x86_64"}:
        raise ValueError(f"예상하지 못한 실행 아키텍처 · {name}")
    for arch in architectures:
        result = _run(CODESIGN, "--display", "--verbose=4", "--arch", arch, "--entitlements", "-", "--xml", target)
        _policy(result.stderr.decode(), result.stdout, name, team)
    return len(architectures)


def _manifest(archive, root):
    if (archive.getinfo("index.json").file_size > 6 << 20
            or archive.getinfo("__main__.py").file_size > 256 << 10):
        raise ValueError("설치 파일 목록 크기 오류")
    pin = sha256(archive.read("index.json")).hexdigest()
    if archive.read("__main__.py") != _entry(pin):
        raise ValueError("설치 시작 프로그램이 변경됐습니다.")
    index = install.inventory(archive, pin)
    install.transfer(archive, index, root)
    names = setup.compat.audit_payload(archive, index, setup.MINIMUM)
    info = plistlib.loads(archive.read(setup.CLASS + "Info.plist"))
    if (info.get("CFBundleIdentifier") != APP_ID or info.get("CFBundleExecutable") != "AutogradeTrial"
            or info.get("CFBundleShortVersionString") != setup.VERSION
            or info.get("CFBundleVersion") != setup.BUILD or info.get("LSMinimumSystemVersion") != setup.MINIMUM
            or not index[LAUNCHER][1] or ".local/" + install.GRADER not in index):
        raise ValueError("서명된 수업 앱의 버전과 구성 정보를 확인하세요.")
    identity = sha256(json.dumps(sorted(names), separators=(",", ":")).encode()).hexdigest()
    if identity != NATIVE_PATHS or not {NODE, LAUNCHER}.issubset(names):
        raise ValueError("검토된 실행 파일 목록이 변경됐습니다.")
    return index, names


def _entry(pin):
    return (setup.HERE / "install.py").read_bytes().replace(install.INDEX.encode(), pin.encode())

def _process(root, work, index, names, *, signing, team=None, fingerprint=None):
    seen = set()
    slices = 0
    jit_file = work / "jit.plist"
    if signing:
        jit_file.write_bytes(plistlib.dumps(JIT))

    def process(name, target):
        nonlocal slices
        if name in seen or name not in names:
            raise ValueError("실행 파일 중복 또는 누락")
        seen.add(name)
        if signing:
            _sign(target, name, fingerprint, jit_file)
        else:
            slices += _verify_code(target, name, team)

    def transform(name, raw):
        target = work / "native"
        with target.open("xb") as stream:
            stream.write(raw)
        target.chmod(0o700)
        try:
            process(name, target)
            return target.read_bytes() if signing else raw
        finally:
            target.unlink()

    for name in sorted(index):
        target = root / name
        if name.startswith("wheels/"):
            raw = target.read_bytes()
            wheel.verify_wheel(raw)
            sealed = wheel.rewrite_wheel(name, raw, transform)
            if sealed != raw:
                target.write_bytes(sealed)
        elif name in names and name != LAUNCHER:
            process(name, target)
    process(LAUNCHER, root / install.APP)
    if seen != names.keys():
        raise ValueError("일부 실행 파일이 검사되지 않았습니다.")
    return slices


def _repack(payload, work, fingerprint):
    root = work / "payload"
    with ZipFile(payload) as archive:
        index, names = _manifest(archive, root)
        setup.runtime.verify(index)
    _process(root, work, index, names, signing=True, fingerprint=fingerprint)
    # Never include new, unreviewed files. Keep the Python bootstrap ZIP attributes
    # at 0600, with installed executable bits supplied by the authenticated index.
    changed = {key.split("!", 1)[0] for key in names} | {setup.CLASS + "_CodeSignature/CodeResources"}
    with ZipFile(payload, "w", compression=ZIP_DEFLATED, compresslevel=5) as archive:
        for name, record in index.items():
            path = root / name
            if path.is_symlink() or not path.is_file():
                raise ValueError("서명 후 파일 형식 오류")
            raw = path.read_bytes()
            digest = sha256(raw).hexdigest()
            if name not in changed and digest != record[0]:
                raise ValueError("서명 대상 외의 파일이 변경됐습니다.")
            record[0] = digest
            archive.writestr(name, raw)
        data = json.dumps(index, sort_keys=True, separators=(",", ":")).encode()
        archive.writestr("index.json", data)
        archive.writestr("__main__.py", _entry(sha256(data).hexdigest()))
    pin = setup.digest(payload)
    payload.with_name("Trial.sha256").write_bytes(pin.encode())
    return pin


def _inspect(app, team):
    slices = _verify_code(app, SETUP, team)
    contents = app / "Contents"
    resources = contents / "Resources"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    if (info.get("CFBundleIdentifier") != _identifier(SETUP) or info.get("CFBundleExecutable") != setup.EXECUTABLE
            or info.get("CFBundleShortVersionString") != setup.VERSION or info.get("CFBundleVersion") != setup.BUILD):
        raise ValueError("설치 앱의 버전과 식별자를 확인하세요.")
    pin = (resources / "Trial.sha256").read_text("ascii")
    payload = resources / "Trial.pyz"
    if not re.fullmatch("[0-9a-f]{64}", pin) or not 0 < payload.stat().st_size <= install.LIMIT:
        raise ValueError("설치 파일 정보 오류")
    setup.verify(app, pin)
    with tempfile.TemporaryDirectory() as directory, ZipFile(payload) as archive:
        work = Path(directory)
        root = work / "verified"
        index, names = _manifest(archive, root)
        setup.notices.verify(archive, index)
        if any((item.external_attr >> 16) != 0o600 for item in archive.infolist()
               if item.filename.startswith(setup.runtime.RUNTIME)):
            raise ValueError("내장 Python ZIP 권한 오류")
        slices += _process(root, work, index, names, signing=False, team=team)
        return dict(version=setup.VERSION, native_files=len(names) + 1, architecture_signatures=slices,
                    wheels=sum(name.startswith("wheels/") for name in index),
                    installer_sha256=pin, python_tree_sha256=setup.runtime.tree_digest(index),
                    entitlements={NODE: JIT})


def verify_setup(app: Path, team_id: str):
    """Mandatory Developer ID gate for submission, status lookup and finalization."""
    _team(team_id)
    try:
        return _inspect(app, team_id)
    except (KeyError, TypeError, subprocess.SubprocessError, install.InstallationError, BadZipFile) as exc:
        raise ValueError("배포 서명 또는 설치 파일 검증 실패") from exc


def build(installer, pin, output, *, rehearsal, team=None, fingerprint=None):
    if rehearsal:
        if team is not None or fingerprint is not None:
            raise ValueError("리허설에는 서명 자격 증명을 지정하지 마세요.")
    else:
        _identity(team, fingerprint)
    if (platform.system() != "Darwin" or platform.machine() != "arm64" or sys.version_info[:2] != (3, 12)
            or int(platform.mac_ver()[0].split(".")[0]) < int(setup.MINIMUM.split(".")[0])):
        raise ValueError("macOS 15 이상 Apple Silicon과 Python 3.12가 필요합니다.")
    if (installer.suffix != ".pyz" or installer.is_symlink() or not installer.is_file()
            or not 0 < installer.stat().st_size <= install.LIMIT or not re.fullmatch("[a-f0-9]{64}", pin)):
        raise ValueError("검토한 .pyz 및 SHA-256을 확인하세요.")
    suffix = ".json" if rehearsal else ".zip"
    if not output.parent.is_dir() or output.suffix != suffix or os.path.lexists(output):
        raise ValueError(f"기존 폴더에 새 {suffix} 파일 이름을 지정하세요.")
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as scratch:
        stage = Path(scratch)
        # assemble() verifies the original SHA-256, CPython pin, entry point,
        # inventory, Mach-O versions and icon before compiling our local Swift.
        app = setup.assemble(stage, installer, pin)
        post = _repack(app / "Contents/Resources/Trial.pyz", stage, fingerprint)
        _sign(app, SETUP, fingerprint, stage / "jit.plist")
        archive = stage / "setup.zip"
        setup.run("/usr/bin/ditto", "-c", "-k", "--keepParent", "--norsrc", app, archive)
        expanded = stage / "extracted"
        setup.run("/usr/bin/ditto", "-x", "-k", archive, expanded)
        extracted = expanded / setup.APP
        if set(expanded.iterdir()) != {extracted}:
            raise ValueError("설치 ZIP 구조 오류")
        result = _inspect(extracted, None) if rehearsal else verify_setup(extracted, team)
        if result["installer_sha256"] != post:
            raise ValueError("압축 해제 후 설치 파일이 변경됐습니다.")
        result.update(source_sha256=pin, team_id=team, notarized=False, production_approved=False,
                      mode="rehearsal" if rehearsal else "developer-id")
        if rehearsal:
            # Ad hoc binaries have no Team ID for same-team library validation.
            # Structural evidence only. Never retain a non-runnable ZIP.
            report = stage / "report.json"
            report.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
            os.link(report, output)
        else:
            result["sha256"] = setup.digest(archive)
            os.link(archive, output)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("rehearse", "sign"):
        cmd = commands.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--installer", type=Path, required=True)
        cmd.add_argument("--sha256", type=str.lower, required=True)
        cmd.add_argument("--output", type=Path, required=True, help="New .json report" if action == "rehearse"
                         else "New .zip for notarization")
        if action == "sign":
            cmd.add_argument("--team-id", required=True)
            cmd.add_argument("--identity", type=str.upper, required=True, help="Certificate SHA-1, 40 hex digits")
    args = parser.parse_args(argv)
    try:
        result = build(args.installer, args.sha256, args.output, rehearsal=args.action == "rehearse",
                       team=getattr(args, "team_id", None), fingerprint=getattr(args, "identity", None))
    except (OSError, ValueError, KeyError, TypeError, BadZipFile, install.InstallationError,
            subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
