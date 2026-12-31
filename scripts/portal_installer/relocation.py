"""중지된 Autograde 평가판의 서버 이전 전후를 대조합니다. 서비스 시작과 데이터 복원은 하지 않습니다."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


# SHA-256 of the two canonical source inventories for 98d4db2c0858.
RELEASES = {
    "547849bd9ded744cf6680dd247ced4446994de13307272d392e88c995cedbf90": "standard",
    "f161888b786f15a2c14ac049788cce8be6403d8abf3951f45fc3918c883a2007": "google",
}
ERRORS = {
    "layout": "설치 소유자로 실제 절대 경로를 지정하세요. 링크와 공유된 파일은 사용할 수 없습니다.",
    "release": "같은 판의 98d4db2c0858 설치본과 기관 ID를 확인하세요.",
    "stage": "원본은 설치 완료, 대상은 install --for-restore로 준비한 빈 설치여야 합니다.",
    "stopped": "서비스와 쓰기 작업의 중지 상태를 확인하세요. 잠금 파일은 직접 지우지 마세요.",
    "archive": "백업을 만들 때 따로 보관한 SHA-256과 원본 파일을 확인하세요.",
    "backup": "설치 경로와 버전에 맞는 백업인지 verify-backup으로 확인하세요.",
    "history": "복원 연습에서 최신 자료와 대조하지 못했습니다. 파기 이력, 권한, 제출 내역과 여유 공간을 확인하세요.",
    "changed": "검사 중 자료가 변경됐습니다. 원본 쓰기를 중지한 뒤 백업과 사본을 다시 확인하세요.",
    "copy": "원본에서 받은 이전 확인값과 일치하지 않습니다. 백업, 최신 data 사본과 설치 조건을 확인하세요.",
    "unavailable": "점검을 마치지 못했습니다. 파일 권한과 설치 환경을 확인하세요.",
}


class Stop(Exception):
    pass


def require(condition, code):
    if not condition:
        raise Stop(code)


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def physical(path):
    require(path.is_absolute() and path.resolve(strict=True) == path
            and path.stat().st_uid == os.geteuid(), "layout")
    return path


def read_file(path, *, metadata=False):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid(), "layout")
    with os.fdopen(os.open(path, os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY), "rb") as stream:
        require(stamp(info) == stamp(os.fstat(stream.fileno())), "changed")
        if metadata:
            require(0 < info.st_size <= 2 << 20, "layout")
            value = json.loads(stream.read(info.st_size + 1))
            require(isinstance(value, dict), "layout")
        else:
            value = hashlib.file_digest(stream, "sha256").hexdigest()
        require(stamp(info) == stamp(os.fstat(stream.fileno())) == stamp(path.lstat()), "changed")
        return value


def index(folder):
    """Track local identity during the check. The portable digest excludes inode and timestamps."""
    physical(folder)
    device = folder.stat().st_dev
    items = {}

    def visit(path):
        info = path.lstat()
        require(info.st_dev == device and info.st_uid == os.geteuid() and
                (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1), "layout")
        items[path] = stamp(info)
        if stat.S_ISDIR(info.st_mode):
            for entry in sorted(path.iterdir()):
                visit(entry)
        elif info.st_size and path.name.endswith((".sqlite3-wal", ".sqlite3-journal")):
            raise Stop("stopped")

    visit(folder)
    require((folder / "state.sqlite3").is_file(), "layout")
    return items


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def inventory(folder, installed_path, release, rubrics, archive_hash):
    before = index(folder)
    digest = hashlib.sha256(canonical(["autograde-relocation-v1", str(installed_path), release, rubrics, archive_hash]))
    for path, entry in before.items():
        directory = stat.S_ISDIR(entry[2])
        require(path.resolve(strict=True) == path, "changed")
        content = None if directory else read_file(path)
        digest.update(canonical([path.relative_to(folder).as_posix(), content]))
    require(before == index(folder), "changed")
    return digest.hexdigest(), before


def command(root, name, *args):
    code = {"status": "stopped", "verify-backup": "backup", "rehearse-restore": "history"}[name]
    if name == "status":
        argv = [sys.executable, "-B", root / "source/scripts/deploy/deploy.py", name,
                "--profile", root / "deployment.json"]
    else:
        argv = [root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli", name, *args]
    env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "LC_ALL", "USER") if k in os.environ}
    try:
        run = subprocess.run(argv, cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=7200)
        require(run.returncode == 0 and len(run.stdout) < 2 << 20, code)
        answer = json.loads(run.stdout)
        require(type(answer) is dict and answer.get("ok") is True and type(answer.get("result")) is dict, code)
        return answer["result"]
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Stop(code) from None


def inspect_installation(root, target):
    settings = read_file(root / "deployment.json", metadata=True)
    original = read_file(root / "installation.json", metadata=True)
    manifest = original.get("source_manifest")
    require(type(manifest) is dict and settings.get("install_dir") == str(root), "layout")
    fingerprint = hashlib.sha256(canonical(manifest)).hexdigest()
    install_key = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    release = original.get("release_id")
    require(fingerprint in RELEASES and release == settings["installation_id"] + "-" + install_key, "release")
    require(original.get("status") == ("restore-pending" if target else "installed"), "stage")
    data = physical(root / "data")
    if target:
        require(not any(data.iterdir()), "stage")
    state = command(root, "status")
    require(state.get("running") is False and state.get("restore_pending", False) is target, "stopped")
    rubrics = settings.get("instructor_rubric_web_enabled", False)
    require(type(rubrics) is bool, "layout")
    return release, RELEASES[fingerprint], rubrics


def check(options):
    target = options.phase == "target"
    require(target == (options.reference is not None) == (options.source_check is not None), "layout")
    root, archive = physical(options.root), physical(options.archive)
    reference = physical(options.reference) if target else root / "data"
    require(root.is_dir() and reference.is_dir() and not archive.is_relative_to(root)
            and not archive.is_relative_to(reference)
            and (not target or not reference.is_relative_to(root) and not root.is_relative_to(reference)), "layout")

    def inputs():
        return tuple(stamp(path.lstat()) for path in
                     (archive, root / "installation.json", root / "deployment.json", root / "pilot.csv")
                     if os.path.lexists(path))

    initial = inputs()
    require(re.fullmatch("[0-9a-f]{64}", options.sha256) and read_file(archive) == options.sha256, "archive")
    setup = inspect_installation(root, target)
    release, edition, rubrics = setup
    check_id, files = inventory(reference, root / "data", release, rubrics, options.sha256)
    if target:
        require(check_id == options.source_check, "copy")
    args = [archive, "--sha256", options.sha256]
    verified = command(root, "verify-backup", *args)
    require(verified.get("release_id") == release and verified.get("source_root") == str(root / "data")
            and type(verified.get("snapshot_id")) is str
            and re.fullmatch("[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}", verified["snapshot_id"]), "backup")
    trial = command(root, "rehearse-restore", *args, "--compare-data-root", reference)
    require(trial.get("snapshot_id") == verified["snapshot_id"] and trial.get("services_started") is False
            and trial.get("restored") is False and trial.get("offline_checks_passed") is True, "history")
    checks = trial["checks"]
    for name in ("submission_history", "identity_history", "closure_history"):
        require(checks.get(name + "_compared") is True, "history")
    # The installer omits rubric metrics only when neither side has a catalog.
    # A partial response, a disabled but retained catalog or an enabled plugin
    # still requires the explicit history comparison.
    if (rubrics or (reference / "rubric-catalog.sqlite3") in files
            or any(key.startswith("rubric_") for key in checks)
            or any(key.startswith("rubric_") for key in verified.get("checks", {}))):
        require(checks.get("rubric_history_compared") is True, "history")
    counts = {}
    for name in ("receipts", "results", "published"):
        row = trial["submission_comparison"][name]
        require(all(type(row[k]) is int for k in ("backup", "reference", "missing", "extra", "changed"))
                and row["backup"] >= 0 and row["backup"] == row["reference"]
                and all(row[k] == 0 for k in ("missing", "extra", "changed")), "history")
        counts[name] = row["backup"]
    require(inspect_installation(root, target) == setup and read_file(archive) == options.sha256
            and files == index(reference) and initial == inputs(), "changed")
    return dict(ok=True, phase=options.phase, edition=edition, source_check=check_id, counts=counts,
                running=False, restore_pending=target, restored=False, production_approved=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("phase", choices=("source", "target"), help="source 원본, target 교체 서버")
    parser.add_argument("--root", type=Path, required=True, help="신뢰하는 기존 설치의 절대 경로")
    parser.add_argument("--archive", type=Path, required=True, help="중지 후 생성한 백업")
    parser.add_argument("--sha256", required=True, help="백업 생성 시 별도 보관한 SHA-256")
    parser.add_argument("--reference", type=Path, help="대상에서 대조할 원본 data 사본")
    parser.add_argument("--source-check", help="원본 점검이 출력한 이전 확인값")
    args = parser.parse_args()
    if (not sys.flags.isolated or not sys.flags.no_site or sys.version_info[:2] != (3, 12)
            or not __debug__ or os.name != "posix" or os.geteuid() == 0):
        parser.error("설치 소유자가 python3.12 -ISB 로 실행하세요.")
    os.umask(0o077)
    try:
        print(json.dumps(check(args), sort_keys=True))
        return 0
    except Stop as exc:
        code = exc.args[0]
    except (OSError, ValueError, TypeError, KeyError, RecursionError, RuntimeError, AttributeError):
        code = "unavailable"
    print(json.dumps(dict(ok=False, error=code, message=ERRORS[code]), ensure_ascii=False))
    return 1


if __name__ == "__main__":
    sys.exit(main())
