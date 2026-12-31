"""Offline, exact-backup rehearsal for an already verified R10.49.24 installation.

Run once as its owner with Python 3.12 -ISB after stopping all writers. This
uses the release's own backup checker in a private scratch directory. It never
starts a service, replaces data, or runs student code. First verify the installed
dependencies with the installation comparison tool. Do not use an untrusted PC.
"""
import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import socket
import stat
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


MANIFESTS = {
    "bafe0edc8b52dcd07aa240cbb880bdafbd5aaee19a843a094ba62617808b5ffc": "standard",
    "3f50acb9160c82a68f0b1b6137b38471a96992c25733564af6e4e014ffd29961": "google",
}
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
CHECKER = "scripts/deploy/upgrade_backup.py"
ACTIONS = {
    "ok": "최신 백업과 중지한 설치본의 자료·설정이 일치합니다. 별도 장비 복원과 접속 시험은 따로 진행하세요.",
    "installation": "설치 소유자로 R10.49.24 설치 파일 대조를 먼저 마치고 실제 설치 경로와 권한을 확인하세요.",
    "busy": "모든 서버, 작업자, 설정 편집과 갱신을 마치고 중지 상태를 확인하세요. 잠금 파일을 삭제하지 마세요.",
    "backup_path": "설치 밖의 소유자 전용 폴더에 보관한 백업 원본의 실제 절대 경로와 권한을 확인하세요.",
    "backup_digest_mismatch": "백업 대장의 별도 SHA-256과 사본을 대조하세요. 손상된 파일의 해시로 교체하지 마세요.",
    "backup_not_latest": "마지막으로 검증한 백업과 그때 기록한 SHA-256을 함께 사용하세요.",
    "backup_installation_mismatch": "같은 버전·기관·설치 경로에서 만든 백업을 사용하세요.",
    "backup_not_current": "백업 이후 설정이나 수업 자료가 달라졌습니다. 쓰기를 중지한 상태로 다시 백업하세요.",
    "offline_database_required": "중지 상태에서 SQLite 저널과 WAL을 점검하세요. 파일을 직접 삭제하지 마세요.",
    "authority": "계정·권한·동의·좌석 이력이 다릅니다. 마지막 변경 이후의 백업을 확인하세요.",
    "history": "제출·피드백·공개 기록 또는 원본 자료가 다릅니다. 최종 변경 이후의 백업을 확인하세요.",
    "deletion": "삭제·보관 기록을 확인하세요. 정리를 완료한 뒤 만든 백업으로 다시 점검하세요.",
    "failed": "검증에 실패했습니다. 설치 파일과 임시 공간, 백업 상태를 확인하고 원본을 보존하세요.",
}
GROUPS = {
    "authority": {"instructor_authority_mismatch", "student_authority_mismatch", "consent_history_mismatch",
                  "seat_authority_mismatch", "mfa_key_mismatch", "identity_database_invalid"},
    "history": {"submission_history_mismatch", "guidance_history_invalid", "student_publication_mismatch",
                "class_artifact_mismatch", "material_mismatch", "distribution_mismatch"},
    "deletion": {"cleanup_pending", "restore_would_revive_data"},
}


class Failure(Exception):
    pass


def require(condition, code="installation"):
    if not condition:
        raise Failure(code)


def private(path, code="installation"):
    require(path.is_absolute() and path.resolve() == path and path.is_dir()
            and path.stat().st_uid == os.geteuid() and not path.stat().st_mode & 0o077, code)


def outside(root, path):
    # Path comparisons alone miss aliases on case-insensitive classroom Macs.
    return (root.is_absolute() and root.resolve() == root and path.is_absolute()
            and path.parent.resolve() == path.parent and not path.is_relative_to(root)
            and not any(parent.samefile(root) for parent in path.parents))


def regular(path, *, mask=0o022, code="installation"):
    require(path.resolve() == path and path.is_file(), code)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid()
            and not info.st_mode & mask, code)
    return info


def read(path, limit=1 << 20):
    info = regular(path)
    require(0 < info.st_size <= limit)
    with path.open("rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())))
        data = stream.read(limit + 1)
    require(len(data) == info.st_size)
    return data


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result))
    return result


def installation(root):
    profile = json.loads(read(root / "deployment.json", 65536), object_pairs_hook=unique)
    state = json.loads(read(root / "installation.json"), object_pairs_hook=unique)
    manifest = state["source_manifest"]
    digest = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(digest in MANIFESTS and state["status"] == "installed"
            and profile["schema"] == "autograde.deployment.v1" and profile["deployment"] == "institution"
            and profile["platform"] == ("macos" if sys.platform == "darwin" else "ubuntu")
            and profile["install_dir"] == str(root)
            and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?", profile["installation_id"]))
    release = profile["installation_id"] + "-" + sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    require(state["release_id"] == release)
    return manifest, release, MANIFESTS[digest]


@contextmanager
def maintenance(root):
    """Same order as upgrade_release._maintenance, without creating lock files."""
    import fcntl

    private(root)
    for name in ("run", "data"):
        private(root / name)
    require(not os.path.lexists(root / "run/upgrade.json"), "busy")
    with ExitStack() as stack:
        def lock(path):
            info = regular(path)
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            stack.callback(os.close, fd)
            require(os.path.samestat(info, os.fstat(fd)))
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Failure("busy") from None
            require(os.path.samestat(info, path.lstat()), "busy")

        lock(root / "run/supervisor.lock")
        require(not any(os.path.lexists(root / "run" / item) for item in ("control.sock", "upgrade.json")), "busy")
        for name in ("installation.json", "deployment.json", "pilot.csv"):
            lock(root / name)
        for path in sorted((root / "data").glob(".autograde-platform-*.lock")):
            lock(path)
        # No connections or listeners. Test the same three addresses as deploy.py.
        for port in (18080, 18081, 18082):
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    sock.bind(("127.0.0.1", port))
                except OSError:
                    raise Failure("busy") from None
        yield


def checked_error(code):
    if code in {"backup_not_latest", "backup_digest_mismatch", "backup_installation_mismatch",
                "backup_not_current", "offline_database_required"}:
        return code
    return next((key for key, codes in GROUPS.items() if code in codes), "failed")


def rehearse(root, backup, digest, manifest, release):
    # Copy only checked bytes. No importing deployment siblings, stale installed
    # autograde bytecode, user site files or executable .pth entries.
    site = root / ".venv/lib/python3.12/site-packages"
    require(site.resolve() == site and site.is_dir() and site.stat().st_uid == os.geteuid()
            and not site.stat().st_mode & 0o022 and "autograde" not in sys.modules)
    with TemporaryDirectory(dir=root, prefix=".check-restore-") as temp:
        work = Path(temp)
        for item in (WHEEL, CHECKER):
            payload = read(root / "source" / item, 32 << 20)
            require(sha256(payload).hexdigest() == manifest[item])
            (work / Path(item).name).write_bytes(payload)
        # The grading recipe reads its own files by path. Only unpack code
        # from the reviewed release wheel; this is never the operator backup.
        with ZipFile(work / Path(WHEEL).name) as package:
            for member in package.namelist():
                if member.startswith("autograde/"):
                    require(".." not in Path(member).parts and "\\" not in member)
                    package.extract(member, work)
        require((work / "autograde/__init__.py").is_file())
        original = sys.path.copy()
        try:
            sys.path.insert(0, str(work))
            sys.path.append(str(site))
            tool = runpy.run_path(str(work / Path(CHECKER).name))
            try:
                result = tool["verify"](root, backup, digest, release)
            except (tool["CheckFailed"], tool["SnapshotCheckError"]) as exc:
                raise Failure(checked_error(exc.code)) from None
            require(result["verified"] is True and result["databases"] > 0 and result["files"] > 0, "failed")
        finally:
            sys.path[:] = original


def check(root, backup, digest):
    require(sys.platform in {"darwin", "linux"} and sys.version_info[:2] == (3, 12)
            and os.geteuid() != 0 and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(outside(root, backup), "backup_path")
    private(backup.parent, "backup_path")
    require(regular(backup, mask=0o077, code="backup_path").st_size > 0, "backup_path")
    with maintenance(root):
        manifest, release, edition = installation(root)
        rehearse(root, backup, digest, manifest, release)
        require(installation(root) == (manifest, release, edition), "busy")
        return edition


class Arguments(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError()


def main(argv=None):
    parser = Arguments(allow_abbrev=False, description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="중지한 R10.49.24 설치 폴더의 절대 경로")
    parser.add_argument("--backup", required=True, type=Path, help="설치 폴더 외부의 최신 백업 파일 절대 경로")
    parser.add_argument("--backup-sha256", required=True, help="백업 대장에 별도로 기록한 SHA-256")
    parser.add_argument("--report", type=Path, help="설치 폴더 외부의 새 JSON 절대 경로")
    try:
        args = parser.parse_args(argv)
        require(re.fullmatch("[0-9a-fA-F]{64}", args.backup_sha256))
        if args.report:
            require(outside(args.root, args.report) and not os.path.lexists(args.report))
    except (ValueError, Failure, OSError, RuntimeError):
        print("경로와 SHA-256을 확인하세요. 보고서는 설치 밖의 새 파일에 저장하세요.", file=sys.stderr)
        return 1

    code, edition = "ok", None
    try:
        edition = check(args.root, args.backup, args.backup_sha256)
    except Failure as exc:
        code = exc.args[0]
    except Exception:
        code = "failed"
    report = {"schema": "autograde.cohort-restore.v1", "checked_at": datetime.now(timezone.utc).isoformat(),
              "ok": code == "ok", "code": code, "action": ACTIONS[code], "edition": edition,
              "restored": False, "services_started": False, "production_approved": False}
    if args.report:
        try:
            with os.fdopen(os.open(args.report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf8") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        except OSError:
            print("보고서 저장에 실패했습니다. 설치 밖의 새 파일과 여유 공간을 확인하세요.", file=sys.stderr)
            return 1
    print(f"{'최신 백업 대조 통과' if report['ok'] else '확인 필요'} · {code} · {ACTIONS[code]}")
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("점검이 중단되었습니다. 원본을 유지하고 다시 확인하세요.")
