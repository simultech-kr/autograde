"""Python 수업 서버 · 갱신 전 백업과 복원 연습, 점검한 설치 전환, 갱신 후 백업"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


BUNDLE = Path(__file__).resolve().parent
# The packager embeds the instructor template, history guard and CLI fingerprint.
PINNED = {}
TEMPLATE = ""
PREVIOUS, CURRENT = "R10.49.45", "R10.49.46"
TRANSITION = "fast-classroom-r10.49.45-r10.49.46"
HEX = re.compile("[a-f0-9]{64}")
SNAPSHOT = re.compile("[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}")


class Stop(Exception):
    """Fixed messages only. Never forward server output or a user's file names."""


def require(ok, message="기록을 확인할 수 없습니다. 수업을 중지한 상태에서 설치와 백업을 점검하세요."):
    if not ok:
        raise Stop(message)


def physical(path, *, folder=True):
    require(path.is_absolute() and path.resolve(strict=True) == path, "심볼릭 링크가 없는 실제 절대 경로를 사용하세요.")
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            "폴더와 파일에 링크가 있는지 확인하세요.")
    return info


def private(path):
    info = physical(path)
    require(info.st_uid == os.geteuid() and not info.st_mode & 0o077, "설치 소유자만 접근 가능한 전용 폴더를 사용하세요.")


def verify_file(path, digest):
    require(isinstance(digest, str) and HEX.fullmatch(digest))
    physical(path, folder=False)
    with path.open("rb") as stream:
        h = sha256()
        while block := stream.read(1024 * 1024):
            h.update(block)
    require(h.hexdigest() == digest, "파일과 별도 기록한 SHA-256이 다릅니다. 갱신을 중지하고 원본을 대조하세요.")


def write(path, data):
    # Never replace an existing record, including on a failed/repeated operation.
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return sha256(data).hexdigest()


def encode(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def command(parts, stage):
    child = subprocess.run(parts, cwd=BUNDLE, stdin=subprocess.DEVNULL, capture_output=True)
    if child.returncode:
        raise Stop(stage)
    try:
        reply = json.loads(child.stdout.splitlines()[-1])
        require(reply.get("ok") is True and isinstance(reply.get("result"), dict), stage)
        return reply["result"]
    except (ValueError, IndexError, AttributeError):
        raise Stop(stage) from None


def maintain(root, action="upgrade-plan", *args):
    return command([sys.executable, "-ISB", BUNDLE / "maintain.py", "--root", root, action, *args],
                   "설치 검증 또는 전환에 실패했습니다. 중지 상태에서 upgrade-plan으로 현재 판과 전환 기록을 먼저 확인하세요.")


def deploy(root, action, *args):
    return command([sys.executable, "-ESB", root / "source/scripts/deploy/deploy.py", action,
                    "--profile", root / "deployment.json", *args],
                   "실행 상태 또는 백업을 확인하지 못했습니다. 모든 쓰기 작업 중지와 남은 디스크 공간을 확인하세요.")


def operations(root, action, *args):
    return command([root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli", action, *args],
                   "파기 이력 또는 백업 대조에 실패했습니다. 보존한 백업과 최신 수업 기록을 점검하세요.")


def plan(root, version):
    info = maintain(root)
    old = version == PREVIOUS
    require(info.get("status") == ("upgrade-available" if old else "up-to-date")
            and info["installed_version"] == info["inspected_version"] == version
            and info["requested_version"] == CURRENT and info["will_change"] is False
            and info["edition"] in ("standard", "google") and info["backup_required"] is old
            and (info["current_release"] != info["target_release"]) is old
            and (not old or info["compatibility"]["reviewed_transition"] == TRANSITION),
            "현재 설치가 이 작업의 대상이 아닙니다. upgrade-plan에서 판과 버전을 확인하세요.")
    require(deploy(root, "status").get("running") is False, "서버가 실행 중입니다. 채점과 저장이 끝난 뒤 서버를 중지하세요.")
    return {key: info[key] for key in ("edition", "installed_version", "current_release", "target_release")}


def archive(vault, item):
    require(isinstance(item["snapshot_id"], str) and SNAPSHOT.fullmatch(item["snapshot_id"]))
    path = vault / ("autograde-backup-" + item["snapshot_id"] + ".tar.gz")
    verify_file(path, item["sha256"])
    verify_file(vault / "closure-history.json", item["closure_sha256"])
    return path


def rehearsal(root, path, item):
    report = operations(root, "rehearse-restore", path, "--sha256", item["sha256"], "--compare-data-root", root / "data")
    require(report["snapshot_id"] == item["snapshot_id"] and report["offline_checks_passed"] is True
            and report["restored"] is False and report["services_started"] is False
            and report["access_review_required"] is False and report["access_review_confirmed"] is False)
    return preservation(report["checks"])


def prepare(root, vault, version):
    info = plan(root, version)
    vault.mkdir(mode=0o700)
    private(vault)
    backup = deploy(root, "backup", "--destination", vault)
    require(backup["backup"] == "completed")
    history = operations(root, "export-closure-history", "--config", root / "pilot.csv",
                         "--output", vault / "closure-history.json")
    info.update(snapshot_id=backup["snapshot_id"], sha256=backup["sha256"], closure_sha256=history["sha256"])
    path = archive(vault, info)
    require(str(path) == backup["archive"])
    counts = rehearsal(root, path, info)
    info.update(preservation=counts, schema="autograde.classroom-update.v1")
    digest = write(vault / "plan.json", encode(info))
    return dict(status="prepared" if version == PREVIOUS else "backed-up", version=version, edition=info["edition"],
                snapshot_id=info["snapshot_id"], backup_sha256=info["sha256"], closure_sha256=info["closure_sha256"],
                plan_sha256=digest, preservation=counts, switched=False, started=False)


def handoff(template, edition, checks):
    label = {"standard": "표준판", "google": "Google 연동판"}[edition]
    # No installation ID, path, student identity, filename, backup ID or credentials.
    text = template.replace("__EDITION__", label)
    for key in ("assignments", "submission_receipts", "material_objects"):
        text = text.replace("__" + key.upper() + "__", format(checks[key], ","))
    return text.encode()


def apply(root, vault, pin):
    private(vault)
    record = vault / "plan.json"
    require(not os.path.lexists(vault / "handoff.html"), "기존 확인서가 있습니다. 다시 적용하지 말고 현재 판을 확인하세요.")
    require(physical(record, folder=False).st_size <= 8192)
    data = record.read_bytes()
    require(sha256(data).hexdigest() == pin, "준비 기록이 다릅니다. prepare 결과의 plan_sha256을 대조하세요.")
    item = json.loads(data)
    require(encode(item) == data and item["schema"] == "autograde.classroom-update.v1")
    info = plan(root, PREVIOUS)
    require(all(item.get(k) == v for k, v in info.items()), "백업한 서버와 현재 설치가 다릅니다.")
    path = archive(vault, item)
    counts = rehearsal(root, path, item)
    require(encode(counts) == encode(item["preservation"]), "백업 이후 수업 기록이 달라졌습니다. 새 폴더에 다시 준비하세요.")
    page = handoff(TEMPLATE, info["edition"], counts)
    # Do not create a handoff unless the locked switcher checked the same
    # snapshot before and after building the new environment, and we can still
    # verify the installed program and the student's data after the commit.
    changed = maintain(root, "upgrade", "--backup", path, "--backup-sha256", item["sha256"])
    require(changed["status"] == "upgraded" and changed["edition"] == info["edition"]
            and changed["installed_version"] == CURRENT and changed["inspected_version"] == PREVIOUS
            and changed["reviewed_transition"] == TRANSITION and changed["snapshot_id"] == item["snapshot_id"]
            and changed["current_release"] == info["current_release"] and changed["target_release"] == info["target_release"]
            and changed["started"] is False and changed["data_restored"] is False
            and changed["migration_required"] is False and changed["portal_assets_verified"] is True
            and changed["backup_checks"] == 2 and encode(changed["preservation"]) == encode(counts)
            and encode(changed["schema_verification"]) == encode(dict(verified=True, data_changed=False,
                                                                    from_schema=28, to_schema=28)))
    after = plan(root, CURRENT)
    require(after["edition"] == info["edition"] and after["current_release"] == info["target_release"])
    require(rehearsal(root, archive(vault, item), item) == counts)
    write(vault / "handoff.html", page)
    return dict(status="upgraded", edition=after["edition"], installed_version=CURRENT, started=False,
                backup_checks=2, preservation=counts, handoff="handoff.html", class_reopened=False)


def main(args):
    require(sys.version_info[:2] == (3, 12) and os.geteuid() != 0, "설치 소유자 계정과 Python 3.12가 필요합니다.")
    for name, digest in PINNED.items():
        verify_file(BUNDLE / name, digest)
    require(set(PINNED) == {"maintain.py"} and TEMPLATE, "배포 ZIP의 classroom.py를 사용하세요.")
    root, vault = args.root, args.vault
    private(root)
    physical(vault.parent)
    require(vault.is_absolute() and vault.name not in ("", ".", "..")
            and not any(vault.is_relative_to(p) or p.is_relative_to(vault) for p in (root, BUNDLE)),
            "설치와 갱신 도구 폴더 밖에 백업 전용 절대 경로를 지정하세요.")
    if args.action == "apply":
        require(HEX.fullmatch(args.plan_sha256 or ""), "별도로 기록한 plan_sha256을 입력하세요.")
        return apply(root, vault, args.plan_sha256)
    require(args.plan_sha256 is None and not os.path.lexists(vault), "기존 폴더는 덮어쓰지 않습니다. 새 백업 폴더를 지정하세요.")
    return prepare(root, vault, PREVIOUS if args.action == "prepare" else CURRENT)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=["prepare", "apply", "backup"])
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--vault", required=True, type=Path)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    try:
        print(json.dumps({"ok": True, "result": main(args)}, ensure_ascii=False, indent=2))
    except (Stop, ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError, KeyboardInterrupt) as exc:
        message = str(exc) if isinstance(exc, Stop) else "설치·경로·권한·점검 기록을 확인하세요. 기존 백업을 보존하세요."
        if args.action == "apply":
            message += " 적용을 반복하지 말고 중지 상태에서 upgrade-plan으로 현재 판을 확인하세요."
        print(json.dumps({"ok": False, "message": message}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
