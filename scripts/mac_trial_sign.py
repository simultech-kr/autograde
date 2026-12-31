"""Sign a reviewed Python classroom installer from the inside out on Apple Silicon.

rehearse discards every staged binary. Only sign can emit a ZIP. This program
never uploads a submission or grants permission to distribute it.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import subprocess
import sys
import tempfile
from typing import NamedTuple
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

if __package__:
    from . import build_mac_trial_setup as setup, build_mac_static_setup as classroom, mac_trial_wheel as wheel
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_mac_trial_setup as setup
        import build_mac_static_setup as classroom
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
LIVE = "10.49.7"
LESSON_SIZE = 157_799_438
LESSON_PIN = "5fcdd4fb9967e1b2081f6f01e52dbe5371b0426baa41bb69dd8fb503710def46"
SETUP_PIN = "9532f21a2609630272a5baf8c1b57eef71b00c5f074428be502cf8dfefcc6f8d"
INSTALLER_PIN = "0d9c1f9f014b27cf547541b3284c18a2f85850874494306b48590d0518685cec"
LIVE_PATHS = "3238e68ae1f043c06aa567f48e3e8b96f2f7269e3f0b2bdd0ab927fc9618c546"
LIVE_CONTENTS = "79b5237f8052128361345a51a39fa474414be821afe658d5cbc49241d64de4b1"


class Lesson(NamedTuple):
    size: int
    professor: str
    setup: str
    payload: str
    preserved: str


def reviewed_lessons():
    # Each input chain is a single review. Matching a previous signature profile
    # does not authorize substituting the other edition's portal or server.
    return {
        LIVE: Lesson(LESSON_SIZE, LESSON_PIN, SETUP_PIN, INSTALLER_PIN, LIVE_CONTENTS),
        "10.49.8": Lesson(
            142_649_676,
            "b4003a8d753c5a116464d3444e23d5846c4d0489ec2ac6cd2803f7c9e79a84ad",
            "95691670c6e49acbc5de074fdb7c139d602ab13151868538c954f6e2570ec353",
            "57f14b8bdbcb1ca3d02166aec190601f8c3bcbd7f0cb07f5b68e924259d41f25",
            "170e8e3f598ac10a0e33230f49d749aa497f4f91cc5f135bf63b3aa07f364dc5",
        ),
        "10.49.14": Lesson(
            178_488_007,
            "826fc377de11f2694d9061443619de3a1eb9b2af384d285e81381fe3dee7d07e",
            "9c10b52bf33acc3459f6479f02bc60e4cdf2c79008d1429a1c9525355b07328a",
            "2b7d13a2ab1e1ece824cc27994a5b8109040ba10210e2a80dda7cef1ab1a8be1",
            "9aa7ca49d96df803966eaa812a673a6a18d38f43ad40a9ce4d6e5f19fc3cdde1",
        ),
    }


@contextmanager
def _finder(release):
    if release == setup.VERSION:
        yield setup
    elif release in reviewed_lessons():
        with tempfile.TemporaryDirectory() as tmp:
            yield classroom.finder(Path(tmp) / "sources", release=release)
    else:
        raise ValueError("지원하지 않는 Mac 설치판입니다.")


def _pinned_member(raw, name, pin):
    with ZipFile(BytesIO(raw)) as z:
        if z.namelist().count(name) != 1 or z.getinfo(name).file_size > 160 << 20:
            raise ValueError("교수자 ZIP 안의 설치 파일을 확인하세요.")
        data = z.read(name)
    if sha256(data).hexdigest() != pin:
        raise ValueError("검토한 설치 파일과 SHA-256이 다릅니다.")
    return data


def build_from_lesson(lesson, pin, output, **kwargs):
    """Read only the exact reviewed nested payload. Never re-sign the demo materials."""
    release = next((k for k, v in reviewed_lessons().items() if v.professor == pin), None)
    reviewed = reviewed_lessons().get(release)
    if (reviewed is None or lesson.is_symlink() or not lesson.is_file()
            or lesson.stat().st_size != reviewed.size):
        raise ValueError("검토된 Mac 교수자 통합 ZIP과 검증값을 확인하세요.")
    with lesson.open("rb") as file:
        raw = file.read(reviewed.size + 1)
    if sha256(raw).hexdigest() != reviewed.professor:
        raise ValueError("Mac 교수자 통합 ZIP의 SHA-256이 다릅니다.")
    installer = _pinned_member(raw, f"mac/Autograde-Python-Classroom-Setup-{release}-arm64.zip", reviewed.setup)
    payload = _pinned_member(installer, setup.APP + "/Contents/Resources/Trial.pyz", reviewed.payload)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Trial.pyz"
        path.write_bytes(payload)
        return build(path, reviewed.payload, output, **kwargs)


def _signature_targets(names):
    return {name.split("!", 1)[0] for name in names} | {setup.CLASS + "_CodeSignature/CodeResources"}


def _preserved_digest(archive, index, names):
    """Pin all paths, install modes, non-native bytes and wheel member modes.

    Signing changes the native hashes, the app resource seal and native wheel
    RECORDs. _process checks each executable and validates each RECORD.
    """
    changed = _signature_targets(names)
    fixed = {k: [None if k in changed else pin, mode] for k, (pin, mode) in index.items()}
    for name in changed:
        if not name.startswith("wheels/"):
            continue
        with ZipFile(BytesIO(archive.read(name))) as inner:
            for item in inner.infolist():
                key = name + "!" + item.filename
                if key in fixed:
                    raise ValueError("패키지의 파일 경로가 중복되었습니다.")
                resealed = key in names or item.filename.endswith(".dist-info/RECORD")
                checksum = None if resealed else sha256(inner.read(item)).hexdigest()
                fixed[key] = [checksum, item.external_attr]
    return sha256(json.dumps(fixed, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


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
    sign_native(target, _identifier(name), fingerprint, jit_file if name == NODE else None)


def sign_native(target, identifier, fingerprint, entitlements=None):
    args = ["--force", "--sign", fingerprint or "-", "--options", "runtime",
            "--timestamp" if fingerprint else "--timestamp=none", "--identifier", identifier]
    if entitlements is not None:
        args.extend(["--entitlements", entitlements])
    _run(CODESIGN, *args, target)


def _policy(details, entitlements, name, team):
    check_policy(details, entitlements, name, team, _identifier(name), JIT if name == NODE else {})


def check_policy(details, entitlements, name, team, identifier, expected):
    runtime = re.search(r"^CodeDirectory .*?flags=0x[0-9a-f]+\(([^)]+)\)", details, re.M)
    if (not runtime or "runtime" not in runtime[1].split(",")
            or "Identifier=" + identifier not in details.splitlines()):
        raise ValueError(f"코드 식별자 또는 Hardened Runtime 오류 · {name}")
    try:
        granted = plistlib.loads(entitlements) if entitlements else {}
    except (ValueError, plistlib.InvalidFileException) as exc:
        raise ValueError(f"실행 권한 분석 오류 · {name}") from exc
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
    binary = target / "Contents/MacOS" / Path(name).name if name in (SETUP, LAUNCHER) else target
    return verify_native(target, binary, name, team, _identifier(name), JIT if name == NODE else {})


def verify_native(target, binary, name, team, identifier, expected):
    requirement = ["-R=" + _requirement(team)] if team is not None else []
    _run(CODESIGN, "--verify", "--strict", "--all-architectures", *requirement, target)
    architectures = _run("/usr/bin/lipo", "-archs", binary).stdout.decode().split()
    if "arm64" not in architectures or set(architectures) - {"arm64", "x86_64"}:
        raise ValueError(f"예상하지 못한 실행 아키텍처 · {name}")
    for arch in architectures:
        result = _run(CODESIGN, "--display", "--verbose=4", "--arch", arch, "--entitlements", "-", "--xml", target)
        check_policy(result.stderr.decode(), result.stdout, name, team, identifier, expected)
    return len(architectures)


def _manifest(archive, root, profile=setup):
    if (archive.getinfo("index.json").file_size > 6 << 20
            or archive.getinfo("__main__.py").file_size > 256 << 10):
        raise ValueError("설치 파일 목록 크기 오류")
    pin = sha256(archive.read("index.json")).hexdigest()
    if archive.read("__main__.py") != _entry(pin, profile):
        raise ValueError("설치 시작 프로그램이 변경됐습니다.")
    index = install.inventory(archive, pin)
    install.transfer(archive, index, root)
    names = setup.compat.audit_payload(archive, index, setup.MINIMUM)
    info = plistlib.loads(archive.read(setup.CLASS + "Info.plist"))
    if (info.get("CFBundleIdentifier") != APP_ID or info.get("CFBundleExecutable") != "AutogradeTrial"
            or info.get("CFBundleShortVersionString") != profile.VERSION
            or info.get("CFBundleVersion") != profile.BUILD or info.get("LSMinimumSystemVersion") != setup.MINIMUM
            or not index[LAUNCHER][1] or ".local/" + install.GRADER not in index):
        raise ValueError("서명된 수업 앱의 버전과 구성 정보를 확인하세요.")
    identity = sha256(json.dumps(sorted(names), separators=(",", ":")).encode()).hexdigest()
    lesson = reviewed_lessons().get(profile.VERSION)
    expected = LIVE_PATHS if lesson else NATIVE_PATHS
    if identity != expected or not {NODE, LAUNCHER}.issubset(names):
        raise ValueError("검토된 실행 파일 목록이 변경됐습니다.")
    if lesson and _preserved_digest(archive, index, names) != lesson.preserved:
        raise ValueError("수업 서버, 포털, 고지, Python 패키지 또는 설치 권한이 검토본과 다릅니다.")
    return index, names


def _entry(pin, profile=setup):
    return (profile.HERE / "install.py").read_bytes().replace(install.INDEX.encode(), pin.encode())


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


def _repack(payload, work, fingerprint, profile=setup):
    root = work / "payload"
    with ZipFile(payload) as archive:
        index, names = _manifest(archive, root, profile)
        setup.runtime.verify(index)
    _process(root, work, index, names, signing=True, fingerprint=fingerprint)
    # Never include new, unreviewed files. Keep the Python bootstrap ZIP attributes
    # at 0600, with installed executable bits supplied by the authenticated index.
    changed = _signature_targets(names)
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
        archive.writestr("__main__.py", _entry(sha256(data).hexdigest(), profile))
    pin = setup.digest(payload)
    payload.with_name("Trial.sha256").write_bytes(pin.encode())
    return pin


def _inspect(app, team):
    slices = _verify_code(app, SETUP, team)
    contents = app / "Contents"
    resources = contents / "Resources"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    if (not isinstance(info, dict) or info.get("CFBundleIdentifier") != _identifier(SETUP)
            or info.get("CFBundleExecutable") != setup.EXECUTABLE):
        raise ValueError("설치 앱의 버전과 식별자를 확인하세요.")
    pin = (resources / "Trial.sha256").read_text("ascii")
    payload = resources / "Trial.pyz"
    if not re.fullmatch("[0-9a-f]{64}", pin) or not 0 < payload.stat().st_size <= install.LIMIT:
        raise ValueError("설치 파일 정보 오류")
    with (_finder(info.get("CFBundleShortVersionString")) as profile,
          tempfile.TemporaryDirectory() as directory, ZipFile(payload) as archive):
        profile.verify(app, pin)
        work = Path(directory)
        root = work / "verified"
        index, names = _manifest(archive, root, profile)
        # The original Mac static verifier checks the pre-signing Python and
        # launcher bytes. The live post-signing invariant is enforced by
        # _manifest, including every original and supplemental notice.
        lesson = reviewed_lessons().get(profile.VERSION)
        if not lesson:
            profile.notices.verify(archive, index)
        if any((item.external_attr >> 16) != 0o600 for item in archive.infolist()
               if item.filename.startswith(setup.runtime.RUNTIME)):
            raise ValueError("내장 Python ZIP 권한 오류")
        slices += _process(root, work, index, names, signing=False, team=team)
        report = dict(version=profile.VERSION, native_files=len(names) + 1, architecture_signatures=slices,
                    wheels=sum(name.startswith("wheels/") for name in index),
                    installer_sha256=pin, python_tree_sha256=setup.runtime.tree_digest(index),
                    entitlements={NODE: JIT})
        if lesson:
            if (report["native_files"], slices, report["wheels"]) != (75, 78, 14):
                raise ValueError("Mac 설치본의 실행 파일, 아키텍처 또는 패키지 수가 다릅니다.")
            report.update(profile="static-classroom", preserved_sha256=lesson.preserved,
                          professor_zip_sha256=lesson.professor)
        return report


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
    release = next((k for k, v in reviewed_lessons().items() if v.payload == pin), setup.VERSION)
    with _finder(release) as profile, tempfile.TemporaryDirectory(dir=output.parent.resolve()) as scratch:
        stage = Path(scratch)
        # assemble() verifies the original SHA-256, CPython pin, entry point,
        # inventory, Mach-O versions and icon before compiling our local Swift.
        app = profile.assemble(stage, installer, pin)
        post = _repack(app / "Contents/Resources/Trial.pyz", stage, fingerprint, profile)
        _sign(app, SETUP, fingerprint, stage / "jit.plist")
        archive = stage / "setup.zip"
        setup.run("/usr/bin/ditto", "-c", "-k", "--keepParent", "--norsrc", app, archive)
        expanded = stage / "extracted"
        setup.run("/usr/bin/ditto", "-x", "-k", archive, expanded)
        extracted = expanded / setup.APP
        if set(expanded.iterdir()) != {extracted}:
            raise ValueError("설치 ZIP 구조 오류")
        result = _inspect(extracted, None) if rehearsal else verify_setup(extracted, team)
        if result["installer_sha256"] != post or result["version"] != release:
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
        source = cmd.add_mutually_exclusive_group(required=True)
        source.add_argument("--installer", type=Path)
        source.add_argument("--professor-zip", type=Path, help="검증한 Mac 교수자 통합 ZIP (" + ", ".join(reviewed_lessons()) + ")")
        cmd.add_argument("--sha256", type=str.lower, required=True)
        cmd.add_argument("--output", type=Path, required=True, help="New .json report" if action == "rehearse"
                         else "New .zip for notarization")
        if action == "sign":
            cmd.add_argument("--team-id", required=True)
            cmd.add_argument("--identity", type=str.upper, required=True, help="Certificate SHA-1, 40 hex digits")
    args = parser.parse_args(argv)
    try:
        build_source = build_from_lesson if args.professor_zip else build
        result = build_source(args.professor_zip or args.installer, args.sha256, args.output,
                              rehearsal=args.action == "rehearse", team=getattr(args, "team_id", None),
                              fingerprint=getattr(args, "identity", None))
    except (OSError, ValueError, KeyError, TypeError, BadZipFile, install.InstallationError,
            subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
