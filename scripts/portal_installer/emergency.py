"""Cold recovery with a separately retained destruction ledger and explicit review.

Only a reviewed, stopped installation may supply the operations command. The
old machine's full data tree is never required on the replacement. The source
receipt proves the backup at capture, not the absence of subsequent changes.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from types import SimpleNamespace

if __package__:
    from . import transfer_review as review
else:
    import transfer_review as review

check, reports, boot, base = review.check, review.reports, review.boot, review.base
require = base.require
RELEASE = "f199b2ad85c3"
FILES = {"reserve": "reserve.json", "rehearse": "rehearsal.json", "restore": "restored.json"}
HELP = {
    **review.ERRORS,
    "input": "단계에 필요한 옵션만 각각 한 번씩 지정하세요. 이전 결과는 보존하세요.",
    "busy": "같은 보관 폴더에서 다른 작업이 진행 중입니다. 완료 후 기록부터 확인하세요.",
    "source": "원본 점검기 2판의 source.json과 별도로 보관한 지문, 백업과 발급 장비를 확인하세요.",
    "closure": "설치 계정 소유의 closure.json과 최신 외부 파기 이력 지문을 대조하세요. 누락되거나 다르면 복원할 수 없습니다.",
    "reserve": "원본의 reserve.json, 별도 대장의 지문과 동일한 백업 조합을 확인하세요.",
    "rehearsal": "이 교체 장비에서 같은 백업으로 연습한 rehearsal.json과 별도의 지문을 확인하세요.",
    "review": "최신 권한·파기·제출·공개 이력을 대조한 뒤에만 연습한 백업 번호와 변경 확인 옵션을 지정하세요.",
    "restore": "복원 중 중단됐습니다. 기동·재설치·반복 복원을 멈추고 설치 상태, 데이터와 기록을 보존하세요.",
    "restored": "복원 직후의 데이터와 기록이 일치하지 않습니다. 기동과 재복원을 멈추고 담당자에게 문의하세요.",
    "history": "파기 이력 및 백업 연습 결과가 맞지 않습니다. 원본 기록, 백업 시점과 설치 환경을 확인하세요.",
    "publication": "발급 당시 자료·시험지·점수와 현재 기록이 일치하지 않습니다. 서비스를 열지 마세요.",
}
STEPS = {"reserve": "offsite", "rehearse": "review", "restore": "verify", "verify": "private_lesson"}


def pin(value):
    return type(value) is str and check.HEX.fullmatch(value) is not None


def digest(blob):
    return sha256(blob).hexdigest()


def private_file(path, limit, code):
    """Check identity, permissions and size before opening or parsing a receipt."""
    try:
        entry = path.lstat()
        require(stat.S_ISREG(entry.st_mode) and stat.S_IMODE(entry.st_mode) == 0o600
                and entry.st_uid == os.getuid() and entry.st_nlink == 1 and 0 < entry.st_size <= limit
                and path.resolve(strict=True) == path, code)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            stamp = base.stamp(entry)
            require(stamp == base.stamp(os.fstat(stream.fileno())), code)
            raw = stream.read(entry.st_size + 1)
            require(len(raw) == entry.st_size and stamp == base.stamp(os.fstat(stream.fileno()))
                    == base.stamp(path.lstat()), code)
        return raw
    except OSError:
        raise base.Stop(code) from None


def receipt(vault, name, expected, code):
    raw = private_file(vault / name, 8192, code)
    require(pin(expected) and digest(raw) == expected, code)
    try:
        obj = json.loads(raw)
        require(type(obj) is dict and raw == reports.encode(obj), code)
        return obj
    except (ValueError, RecursionError, TypeError):
        raise base.Stop(code) from None


def source(args):
    doc = receipt(args.vault, "source.json", args.source_sha256, "source")
    require(set(doc) == {"version", "transfer", "publications"} and type(doc["version"]) is int
            and doc["version"] == 2, "source")
    review.compare(doc["publications"], doc["publications"])
    t = doc["transfer"]
    require(type(t) is dict and set(t) == {"schema", "phase", "installation", "archive", "source_check",
            "content", "machine", "origin", "counts", "production_approved"}
            and type(t["schema"]) is int and t["schema"] == 1 and t["phase"] == "source"
            and t["production_approved"] is False and t["origin"] == t["machine"] and t["archive"] == args.sha256
            and all(pin(t[k]) for k in ("origin", "content", "archive", "source_check")), "source")
    cfg, totals = t["installation"], t["counts"]
    require(type(cfg) is dict and set(cfg) == {"release", "cpu", "edition", "rubrics", "configuration"}
            and cfg["release"] == RELEASE and cfg["edition"] in ("standard", "google")
            and cfg["cpu"] in ("arm64", "amd64") and type(cfg["rubrics"]) is bool and pin(cfg["configuration"])
            and type(totals) is dict and set(totals) == set(check.NAMES)
            and all(type(n) is int and 0 <= n <= 2**53 - 1 for n in totals.values()), "source")
    return doc


def record(phase, doc, backup, source_pin, closure_pin, machine, previous):
    t = doc["transfer"]
    cfg = t["installation"]
    return dict(schema="autograde.emergency.v1", phase=phase, release=RELEASE, edition=cfg["edition"], cpu=cfg["cpu"],
                snapshot_id=backup["snapshot_id"], created_at=backup["created_at"], archive_sha256=t["archive"],
                source_sha256=source_pin, closure_sha256=closure_pin, origin=t["origin"], machine=machine,
                previous_sha256=previous, counts=t["counts"], production_approved=False,
                access_review_confirmed=phase == "restore")


def exact(actual, expected, code):
    require(reports.encode(actual) == reports.encode(expected), code)


def command(root, words, code):
    """Do not leak child output, configuration, archive paths or exception details."""
    env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "LC_ALL", "USER") if k in os.environ}
    try:
        proc = subprocess.run(words, cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=7200, env=env)
        require(proc.returncode == 0 and len(proc.stdout) < 2 << 20, code)
        result = json.loads(proc.stdout)
        require(type(result) is dict and result.get("ok") is True and type(result.get("result")) is dict, code)
        return result["result"]
    except (OSError, ValueError, subprocess.SubprocessError):
        raise base.Stop(code) from None


def inspect_backup(args, release_id):
    info = base.command(args.root, "verify-backup", args.archive, "--sha256", args.sha256)
    sid, created = info.get("snapshot_id"), info.get("created_at")
    require(info.get("release_id") == release_id and info.get("source_root") == str(args.root / "data")
            and type(sid) is str and re.fullmatch("[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}", sid)
            and type(created) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                                                r"(?:\.[0-9]{1,6})?(?:Z|\+00:00)", created), "backup")
    try:
        start = datetime.strptime(sid[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        require(start <= datetime.fromisoformat(created) <= datetime.now(timezone.utc), "clock")
    except ValueError:
        raise base.Stop("clock") from None
    return info


def closure_check(checks):
    require(checks.get("closure_history_source") == "record" and checks.get("closure_history_compared") is True
            and checks.get("external_digest_checked") is True and all(
                checks.get(k + "_history_compared") is False for k in ("submission", "identity", "seat", "assignment")),
            "history")


def rehearse(args, closure, snapshot):
    result = base.command(args.root, "rehearse-restore", args.archive, "--sha256", args.sha256,
                          "--closure-history", args.vault / "closure.json", "--closure-sha256", closure)
    require(result.get("snapshot_id") == snapshot and result.get("services_started") is False
            and result.get("restored") is False and result.get("offline_checks_passed") is True
            and result.get("access_review_required") is True and result.get("access_review_confirmed") is False
            and "submission_comparison" in result and result["submission_comparison"] is None, "history")
    closure_check(result["checks"])


def capture(args, doc, unit):
    # Recompute the publication receipt; a previous source report or a newer
    # withdrawal must not be sealed against a mismatching point in time.
    point = SimpleNamespace(root=args.root, archive=args.archive, sha256=args.sha256, phase="source",
                            report=args.vault / "reserve.json", previous=None, reference=None)
    exact(review.review(point, unit, None, None), doc, "source")
    ledger = args.vault / "closure.json"
    require(not os.path.lexists(ledger), "closure")
    issued = command(args.root, [args.root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli",
                     "export-closure-history", "--config", args.root / "pilot.csv", "--output", ledger], "closure")
    raw = private_file(ledger, 4 << 20, "closure")
    require(issued.get("sha256") == digest(raw), "closure")
    return digest(raw)


def compare_restored(args, doc, backup):
    """Check B against the archive and original source commitments, never against a fabricated source tree."""
    tree = args.root / "data"
    files = base.index(tree)
    marker = base.read_file(tree / ".operations/backup-status.json", metadata=True)
    require(marker.get("status") == "restored" and marker.get("snapshot_id") == backup["snapshot_id"]
            and marker.get("last_success_at") == backup["created_at"], "restored")
    t = doc["transfer"]
    trial = base.command(args.root, "rehearse-restore", args.archive, "--sha256", args.sha256,
                         "--compare-data-root", tree)
    exact(check.counts(backup, trial, t["installation"]["rubrics"] or (tree / "rubric-catalog.sqlite3") in files),
          t["counts"], "restored")
    review.compare(doc["publications"], review.audit(tree))
    try:
        require(check.transfer_content.audit(tree, True) == t["content"], "access")
    except ValueError:
        raise base.Stop("access") from None
    require(files == base.index(tree), "changed")


def apply(args, snapshot, release):
    """One call to the installation's locked, empty-target-only restore."""
    root = args.root
    result = command(root, [sys.executable, "-ESB", root / "source/scripts/deploy/deploy.py", "restore",
                    "--profile", root / "deployment.json", "--archive", args.archive, "--sha256", args.sha256,
                    "--closure-history", args.vault / "closure.json", "--closure-sha256", args.closure_sha256,
                    "--confirm-access-review", snapshot], "restore")
    require(result.get("snapshot_id") == snapshot and result.get("started") is False
            and result.get("data_root") == str(root / "data") and result.get("release_id") == release
            and result.get("restored") is True and result.get("access_review_required") is True
            and result.get("access_review_confirmed") is True, "restored")
    closure_check(result["checks"])


@contextmanager
def exclusive(folder):
    try:
        with reports.directory(folder / "reserve.json") as (fd, _):
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise base.Stop("busy") from None
            yield fd
    except reports.Problem:
        raise base.Stop("report") from None


def validate(args):
    later = args.phase != "reserve"
    for name, needed, code in (
        ("sha256", True, "archive"), ("source_sha256", True, "source"),
        ("reserve_sha256", later, "reserve"), ("closure_sha256", later, "closure"),
        ("rehearsal_sha256", args.phase in ("restore", "verify"), "rehearsal"),
        ("restored_sha256", args.phase == "verify", "restored"),
    ):
        value = getattr(args, name)
        require(pin(value) if needed else value is None, code)
    if args.phase == "restore":
        require(args.confirm_changes_reviewed is True and args.confirm_access_review, "review")
    else:
        require(not args.confirm_changes_reviewed and args.confirm_access_review is None, "input")
    root, archive, vault = (base.physical(p) for p in (args.root, args.archive, args.vault))
    require(not (archive.is_relative_to(root) or vault.is_relative_to(root) or root.is_relative_to(vault)), "layout")
    boot.private(archive)
    boot.private(vault, directory=True)
    require(stat.S_IMODE(archive.lstat().st_mode) == 0o600, "archive")


def run(args):
    try:
        _, unit = boot.owner()
    except boot.Problem:
        raise base.Stop("owner") from None
    validate(args)
    with exclusive(args.vault) as fd:
        output = None
        if args.phase != "verify":
            output = fd, FILES[args.phase]
            reports.unused(output)
        return process(args, unit, fd, output)


def process(args, unit, fd, output):
    root, vault, phase = args.root, args.vault, args.phase
    pending = phase in ("rehearse", "restore")
    doc = source(args)
    original = doc["transfer"]
    ledger = vault / "closure.json"
    if phase != "reserve":
        receipt(vault, "reserve.json", args.reserve_sha256, "reserve")
        require(digest(private_file(ledger, 4 << 20, "closure")) == args.closure_sha256, "closure")
    stamp = base.stamp(args.archive.lstat())
    require(base.read_file(args.archive) == args.sha256, "archive")
    site = check.site(root, pending, unit)
    settings, release_id = site
    exact(settings, original["installation"], "release")
    host = check.machine(args.sha256)
    require((host == original["origin"]) == (phase == "reserve"), "machine")
    backup = inspect_backup(args, release_id)
    snapshot = backup["snapshot_id"]
    if phase == "restore":
        require(snapshot == args.confirm_access_review, "review")
    closure = capture(args, doc, unit) if phase == "reserve" else args.closure_sha256
    origin = original["origin"]
    common = (doc, backup, args.source_sha256, closure)
    reserve = record("reserve", *common, origin, args.source_sha256)
    rehearsal = record("rehearse", *common, host, digest(reports.encode(reserve)))
    restored = record("restore", *common, host, digest(reports.encode(rehearsal)))
    expected = {"reserve": reserve, "rehearse": rehearsal, "restore": restored, "verify": restored}

    def unchanged(is_pending):
        require(os.path.samestat(vault.lstat(), os.fstat(fd)) and vault.resolve(strict=True) == vault
                and stat.S_IMODE(vault.stat().st_mode) == 0o700 and vault.stat().st_uid == os.getuid(), "changed")
        require(base.stamp(args.archive.lstat()) == stamp and check.site(root, is_pending, unit) == site
                and check.machine(args.sha256) == host, "changed")
        exact(source(args), doc, "changed")
        require(digest(private_file(ledger, 4 << 20, "closure")) == closure, "closure")
        for name, pin_value, payload, code in (
            ("reserve.json", args.reserve_sha256, reserve, "reserve"),
            ("rehearsal.json", args.rehearsal_sha256, rehearsal, "rehearsal"),
            ("restored.json", args.restored_sha256, restored, "restored"),
        ):
            if pin_value is not None:
                exact(receipt(vault, name, pin_value, code), payload, code)
        if output:
            reports.unused(output)

    unchanged(pending)
    # Rehearse again immediately before real restoration. Never use an old
    # rehearsal as a substitute for the current archive and closure record.
    if phase != "verify":
        rehearse(args, closure, snapshot)
    if phase == "restore":
        unchanged(True)
        try:
            apply(args, snapshot, release_id)
            unchanged(False)
        except Exception:
            raise base.Stop("restore") from None
    if phase in ("restore", "verify"):
        try:
            compare_restored(args, doc, backup)
        except Exception:
            raise base.Stop("restored") from None
    unchanged(phase == "rehearse")
    if phase == "reserve":
        # Exporting the closure record may only read the original server.
        current, _ = base.inventory(root / "data", root / "data", release_id, settings["rubrics"], args.sha256)
        require(current == original["source_check"], "changed")
    raw = reports.encode(expected[phase])
    if output:
        try:
            reports.write_new(output, raw)
        except (OSError, reports.Problem):
            raise base.Stop("restored" if phase == "restore" else "report") from None
    return dict(ok=True, phase=phase, next=STEPS[phase], release=RELEASE, report_sha256=digest(raw),
                snapshot_id=snapshot, created_at=backup["created_at"], archive_sha256=args.sha256,
                source_sha256=args.source_sha256, closure_sha256=closure, counts=original["counts"],
                access_review_required=phase != "reserve", access_review_confirmed=phase in ("restore", "verify"),
                running=False, production_approved=False)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise base.Stop("input")


def parse(argv):
    cli = Parser(description="Ubuntu 수업 백업 사전 보관, 원본 장애 시 비공개 복구와 대조", allow_abbrev=False)
    cli.add_argument("phase", choices=tuple(STEPS))
    for name in ("root", "archive", "vault", "sha256", "source-sha256", "reserve-sha256",
                 "closure-sha256", "rehearsal-sha256", "restored-sha256", "confirm-access-review"):
        cli.add_argument("--" + name, required=name in ("root", "archive", "vault", "sha256", "source-sha256"),
                         type=Path if name in ("root", "archive", "vault") else str, action="append")
    cli.add_argument("--confirm-changes-reviewed", action="count", default=0)
    args = cli.parse_args(argv)
    for name, value in vars(args).items():
        if isinstance(value, list):
            require(len(value) == 1, "input")
            setattr(args, name, value[0])
    require(args.confirm_changes_reviewed in (0, 1), "input")
    args.confirm_changes_reviewed = bool(args.confirm_changes_reviewed)
    return args


def main(argv=None):
    os.umask(0o077)
    phase = None
    try:
        args = parse(argv)
        phase = args.phase
        reply = run(args)
    except Exception as error:
        code = str(error) if isinstance(error, base.Stop) and str(error) in HELP else "unavailable"
        reply = dict(ok=False, error=code, message=HELP[code], production_approved=False)
        if phase == "restore":
            reply["next"] = "stop_and_inspect"
            reply["message"] += " 서비스 시작과 복원 재시도 전 설치 상태부터 확인하세요."
    print(json.dumps(reply, ensure_ascii=False, sort_keys=True))
    return 0 if reply["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

