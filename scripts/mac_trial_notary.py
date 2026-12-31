"""Submit, inspect or finalize a Developer ID signed Autograde Python Setup ZIP.

Each command verifies a private copy before contacting Apple. Only an explicit
submit uploads software. Retain the input and its .notary.json sidecar together.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import build_mac_trial_setup as setup
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import build_mac_trial_setup as setup
    finally:
        sys.path.pop(0)


def verify_setup(app, team_id):
    # Keep --help usable even on a host without the release toolchain.
    if __package__:
        from .mac_trial_sign import verify_setup as verify
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            from mac_trial_sign import verify_setup as verify
        finally:
            sys.path.pop(0)
    return verify(app, team_id)


CONTENTS = setup.APP + "/Contents/"
BINARY = CONTENTS + "MacOS/" + setup.EXECUTABLE
FILES = {
    BINARY: 32 << 20, CONTENTS + "Info.plist": 1 << 20,
    CONTENTS + "_CodeSignature/CodeResources": 2 << 20,
    CONTENTS + "Resources/Class.icns": 8 << 20,
    CONTENTS + "Resources/Trial.pyz": setup.install.LIMIT,
    CONTENTS + "Resources/Trial.sha256": 64,
}
DIRECTORIES = {str(p) + "/" for name in FILES for p in Path(name).parents if p != Path(".")}
XCRUN = "/usr/bin/xcrun"


def extract(archive, root):
    """Materialize just the known regular files. Never let a ZIP choose the output path."""
    with ZipFile(archive) as source:
        names = set(source.namelist())
        if (len(names) != len(source.infolist()) or not FILES.keys() <= names
                or names - FILES.keys() - DIRECTORIES or source.comment
                or min(i.header_offset for i in source.infolist()) != 0):
            raise ValueError("설치 ZIP의 앱 구성 파일을 확인하세요.")
        for item in source.infolist():
            name, mode = item.filename, item.external_attr >> 16
            if (item.orig_filename != name or item.flag_bits & 1 or item.comment
                    or item.compress_type not in (0, 8) or mode & 0o7000
                    or (item.extra and not (len(item.extra) == 12 and item.extra[:4] == b"UX\x08\0"))):
                raise ValueError("설치 ZIP에 허용되지 않은 항목이 있습니다.")
            if item.is_dir():
                if not stat.S_ISDIR(mode) or item.file_size:
                    raise ValueError("설치 ZIP의 폴더 형식이 잘못되었습니다.")
                continue
            if (not stat.S_ISREG(mode) or bool(mode & 0o111) != (name == BINARY)
                    or not 0 < item.file_size <= FILES[name]):
                raise ValueError("설치 ZIP의 파일 형식, 크기와 실행 권한을 확인하세요.")
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with source.open(item) as reader, dest.open("xb") as writer:
                shutil.copyfileobj(reader, writer, length=1 << 20)
            dest.chmod(0o700 if name == BINARY else 0o600)
    return root / setup.APP


def run(label, *command, timeout=300):
    # Never print commands, profile names, logs or arbitrary tool output.
    try:
        return subprocess.run(command, check=True, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        raise ValueError(f"{label} 단계에 실패했습니다. 도구 및 네트워크 상태를 확인하세요.") from None


def apple(action, target, profile):
    options = ["--output-format", "json"] if action != "log" else []
    if action == "submit":
        options += ["--no-wait", "--no-progress"]
    raw = run(f"notarytool {action}", XCRUN, "notarytool", action, target,
              "--keychain-profile", profile, *options, timeout=1800 if action == "submit" else 300)
    try:
        result = json.loads(raw)
        if isinstance(result, dict):
            return result
    except (ValueError, UnicodeError):
        pass
    raise ValueError("Apple 공증 서버의 응답 형식을 확인할 수 없습니다.")


def job_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", value):
        raise ValueError("공증 제출 ID가 올바르지 않습니다.")
    return value.lower()


def receipt_path(archive):
    return archive.with_name(archive.name + ".notary.json")


def save(receipt, args, job, *, create):
    with tempfile.TemporaryDirectory(dir=receipt.parent) as scratch:
        file = Path(scratch) / "receipt"
        with file.open("x") as stream:
            json.dump(dict(sha256=args.sha256, team_id=args.team_id, submission_id=job), stream)
            stream.flush()
            os.fsync(stream.fileno())
        if create:
            os.link(file, receipt)  # exclusive reservation, even for concurrent invocations
        else:
            os.replace(file, receipt)


def submit(args, archive, receipt):
    if not args.submit_to_apple:
        raise ValueError("Apple에 제출하려면 --submit-to-apple 옵션이 필요합니다.")
    if os.path.lexists(receipt):
        raise ValueError("제출 기록이 있습니다. status로 확인하세요.")
    save(receipt, args, None, create=True)
    try:
        job = job_id(apple("submit", archive, args.keychain_profile).get("id"))
        save(receipt, args, job, create=False)
    except (OSError, ValueError) as exc:
        raise ValueError("제출 여부를 확인할 수 없습니다. 재제출하지 말고 Apple 제출 내역에서 "
                         "ID를 찾아 status --submission-id 로 확인하세요.") from exc
    return {"submission_id": job, "status": "Submitted"}


def check(args, receipt):
    saved = None
    exists = os.path.lexists(receipt)
    if exists:
        if receipt.is_symlink() or not receipt.is_file() or receipt.stat().st_size > 1024:
            raise ValueError("공증 제출 기록 파일을 확인하세요.")
        data = json.loads(receipt.read_bytes())
        if (not isinstance(data, dict) or data.get("team_id") != args.team_id
                or data.get("sha256") != args.sha256 or "submission_id" not in data):
            raise ValueError("공증 제출 기록의 ZIP 해시와 Team ID가 일치하지 않습니다.")
        if data["submission_id"] is not None:
            saved = job_id(data["submission_id"])
    job = job_id(args.submission_id) if args.submission_id else saved
    if job is None or (saved and saved != job):
        raise ValueError("해당 설치본의 제출 ID를 확인하세요. 복구하려면 status --submission-id 를 사용하세요.")
    info = apple("info", job, args.keychain_profile)
    status = info.get("status")
    if job_id(info.get("id")) != job or status not in ("Accepted", "In Progress", "Invalid", "Rejected"):
        raise ValueError("Apple 제출 ID와 처리 상태를 확인할 수 없습니다.")
    if status == "Accepted":
        # An ID alone, or even an accepted response for another ZIP, is insufficient.
        log = apple("log", job, args.keychain_profile)
        if (job_id(log.get("jobId")) != job or log.get("status") != "Accepted"
                or type(log.get("statusCode")) is not int or log["statusCode"] != 0
                or str(log.get("sha256")).lower() != args.sha256):
            raise ValueError("Apple 승인 로그의 제출 ID, 상태 또는 SHA-256이 일치하지 않습니다.")
        if not saved:
            save(receipt, args, job, create=not exists)
    return {"submission_id": job, "status": status}


def finalize(app, team, output):
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as scratch:
        stage = Path(scratch)
        archive, extracted = stage / "stapled.zip", stage / "unpacked"
        original = {name: setup.digest(app.parent / name) for name in FILES}
        run("공증 티켓 첨부", XCRUN, "stapler", "staple", app)
        run("최종 압축", "/usr/bin/ditto", "-c", "-k", "--keepParent", "--norsrc", app, archive)
        # ditto only extracts the ZIP we just created, never the operator's input.
        run("최종 압축 해제", "/usr/bin/ditto", "-x", "-k", archive, extracted)
        installed = extracted / setup.APP
        if set(extracted.iterdir()) != {installed} or installed.is_symlink():
            raise ValueError("공증된 앱의 ZIP 구성이 잘못되었습니다.")
        verify_setup(installed, team)
        if any(setup.digest(extracted / name) != pin for name, pin in original.items()):
            raise ValueError("공증 티켓을 첨부하는 동안 원본 앱 내용이 변경되었습니다.")
        run("공증 티켓 검증", XCRUN, "stapler", "validate", installed)
        run("Gatekeeper 검증", "/usr/sbin/spctl", "--assess", "--type", "execute",
            "--ignore-cache", "--no-cache", installed)
        digest = setup.digest(archive)
        os.link(archive, output)
        return digest


def process(args):
    if not re.fullmatch("[A-Z0-9]{10}", args.team_id) or not re.fullmatch("[a-f0-9]{64}", args.sha256):
        raise ValueError("10자리 Team ID와 별도로 확인한 64자리 SHA-256이 필요합니다.")
    if args.action != "verify":
        profile = args.keychain_profile
        if not profile.isprintable() or not profile.strip() or profile.startswith("-"):
            raise ValueError("키체인에 저장된 공증 프로필 이름이 필요합니다.")
    source = args.archive
    if (source.suffix != ".zip" or source.is_symlink() or not source.is_file()
            or not 0 < source.stat().st_size <= setup.install.LIMIT + (64 << 20)):
        raise ValueError("Developer ID로 서명한 설치 ZIP을 지정하세요.")
    if args.action == "finalize" and (args.output.suffix != ".zip" or os.path.lexists(args.output)
                                      or not args.output.parent.is_dir()):
        raise ValueError("기존 폴더 안에 새로운 배포용 ZIP 경로를 지정하세요.")
    receipt = receipt_path(source)
    with tempfile.TemporaryDirectory() as scratch:
        stage = Path(scratch)
        archive = stage / source.name
        shutil.copyfile(source, archive)
        if setup.digest(archive) != args.sha256:
            raise ValueError("설치 ZIP의 SHA-256이 다릅니다.")
        app = extract(archive, stage)
        signature = verify_setup(app, args.team_id)
        if args.action == "verify":
            return dict(status="Verified", sha256=args.sha256, team_id=args.team_id,
                        signature=signature, submitted=False, notarization_checked=False,
                        production_approved=False)
        if args.action == "submit":
            return submit(args, archive, receipt)
        result = check(args, receipt)
        if args.action == "finalize":
            if result["status"] != "Accepted":
                raise ValueError("Apple 승인 전에는 배포본을 만들 수 없습니다.")
            result["sha256"] = finalize(app, args.team_id, args.output)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("verify", "submit", "status", "finalize"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("--archive", type=Path, required=True)
        command.add_argument("--sha256", type=str.lower, required=True)
        command.add_argument("--team-id", required=True)
        if name == "verify":
            continue
        command.add_argument("--keychain-profile", required=True)
        if name == "submit":
            command.add_argument("--submit-to-apple", action="store_true", required=True)
        elif name == "finalize":
            command.add_argument("--output", type=Path, required=True)
        else:
            command.add_argument("--submission-id")
    parser.set_defaults(submission_id=None)
    args = parser.parse_args(argv)
    try:
        result = process(args)
    except (OSError, ValueError, BadZipFile, setup.install.InstallationError) as exc:
        parser.error(str(exc))
    print(json.dumps(result))
    return int(result["status"] in {"Invalid", "Rejected"})


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
