"""Final stopped .61 backup witness. Never substitute the archive for a live comparison."""

from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.delivery_signature.verify import _regular
from scripts.portal_setup import driver, operations as ops, ide_recovery as ide


SCHEMA = "autograde.final-backup.v1"
CURRENT_CHECK = "43cf5a607ce1602cc9aca29d9148f7e2866fd6a9594dd0446be0c974cda6b6ae"
STAMP = "%Y-%m-%dT%H:%M:%SZ"
GROUPS = ("official", "roster_counts", "ide_history", "history_counts")
KEYS = {"schema", "sealed_utc", "snapshot_id", "archive_sha256", "closure_sha256", "release_sha256", *GROUPS}


def require(test):
    if not test:
        raise ValueError("invalid final backup evidence")


def _counts(data, keys):
    require(type(data) is dict and set(data) == set(keys))
    require(all(type(n) is int and 0 <= n < 2**53 for n in data.values()))


def validate(record, sid, digest, release):
    """Only aggregates belong in this file. Reject extras and non-integer counts."""
    require(type(record) is dict and set(record) == KEYS and record["schema"] == SCHEMA)
    when = record["sealed_utc"]
    require(type(when) is str and len(when) == 20 and when.isascii()
            and datetime.strptime(when, STAMP).strftime(STAMP) == when)
    require(type(sid) is str and ops.ID.fullmatch(sid) and record["snapshot_id"] == sid)
    for field in ("archive_sha256", "closure_sha256", "release_sha256"):
        require(type(record[field]) is str and ops.HASH.fullmatch(record[field]))
    require(record["archive_sha256"] == digest and type(release) is str and release
            and record["release_sha256"] == sha256(release.encode()).hexdigest())
    totals, history, extensions = record["official"], record["history_counts"], record["ide_history"]
    _counts(totals, ("receipts", "results", "published"))
    _counts(record["roster_counts"], ide.TABLES)
    _counts(extensions, ide.IDE_COUNTS)
    require(type(history) is dict)
    reports = any(k in history for k in ide.REPORT_COUNTS)
    _counts(history, ide.CORE_COUNTS + (ide.REPORT_COUNTS if reports else ()))
    require(totals["published"] <= totals["results"] <= totals["receipts"]
            and totals["receipts"] >= history["submission_receipts"])
    require(extensions["ide_extensions_published"] <= extensions["ide_extension_releases"])


def match(result, record, *, restored):
    """The replacement knows only the closure ledger and the pre-loss aggregate counts."""
    require(type(result) is dict and result.get("restored") is restored
            and result.get("snapshot_id") == record["snapshot_id"]
            and result.get("access_review_required") is True
            and result.get("access_review_confirmed") is restored)
    if restored:
        release = result.get("release_id")
        require(result.get("started") is False and type(release) is str
                and sha256(release.encode()).hexdigest() == record["release_sha256"]
                and type(result.get("restored_course_count")) is int and 0 <= result["restored_course_count"] < 2**53)
    else:
        require(result.get("offline_checks_passed") is True and result.get("services_started") is False
                and "submission_comparison" in result and result["submission_comparison"] is None)
    checks = result.get("checks")
    require(type(checks) is dict and checks.get("external_digest_checked") is True
            and checks.get("closure_history_source") == "record" and checks.get("closure_history_compared") is True)
    for category in ("assignment", "submission", "seat", "identity", "extension", "checkpoint"):
        require(checks.get(category + "_history_compared") is False)
    expected = record["history_counts"] | record["ide_history"]
    if "report_templates" in expected:
        require(checks.get("report_history_compared") is False)
    else:
        require(not any(k in checks for k in (*ide.REPORT_COUNTS, "report_history_compared")))
    for name, count in expected.items():
        require(type(checks.get(name)) is int and checks[name] == count)


def _bytes(record):
    return (json.dumps(record, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def _publish(directory, record, closures):
    # This directory is never reused. Publish the proof only after writing and
    # re-reading the exact ledger the installed service already authenticated.
    directory.mkdir(mode=0o700)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for name, data in (("closures.json", closures), ("proof.json", _bytes(record))):
            flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW
            with os.fdopen(os.open(name, flags, 0o600, dir_fd=fd), "w+b") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
                output.seek(0)
                require(output.read() == data)
        os.fsync(fd)
        require(os.path.samestat(directory.lstat(), os.fstat(fd)))
    finally:
        os.close(fd)
    parent = os.open(directory.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def _load(folder, pin):
    require(ops._private(folder) and {f.name for f in folder.iterdir()} == {"proof.json", "closures.json"})
    raw = ops._read(folder / "proof.json", 8192)
    require(sha256(raw).hexdigest() == pin)
    record = ops._object(raw)
    require(raw == _bytes(record))
    closures = ops._read(folder / "closures.json", 4 << 20)
    require(sha256(closures).hexdigest() == record["closure_sha256"])
    return record


@contextmanager
def _frozen(root):
    # Same interlocks as administrator creation and normal service start.
    # A stopped installation may retain a released lock after shutdown.
    path = root / "run/supervisor.lock"
    with ExitStack() as stack:
        lock = stack.enter_context(os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                                                      0o600), "r+b"))
        require(ops._private(path, directory=False))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in ("installation.json", "deployment.json", "pilot.csv"):
            stream, _ = stack.enter_context(_regular(root / name))
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for service in sorted((root / "data").glob(".autograde-platform-*.lock")):
            stream, _ = stack.enter_context(_regular(service))
            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
        require(os.path.samestat(path.lstat(), os.fstat(lock.fileno())))
        yield
        require(os.path.samestat(path.lstat(), os.fstat(lock.fileno())))


def _exact_backup(root, archive, sid, digest, release, env):
    # Normal restoration tolerates some newer records. Sealing must also
    # reject unpublished changes, extra files and edits with identical counts.
    helper = root / "source/scripts/deploy/upgrade_backup.py"
    with _regular(helper) as (stream, size):
        ops.need(0 < size <= 64 << 10 and sha256(stream.read()).hexdigest() == CURRENT_CHECK, "integrity")
        process = driver.invoke([root / ".venv/bin/python", "-IB", helper, "--root", root,
                                 "--backup", archive, "--backup-sha256", digest, "--release-id", release],
                                root, env, timeout=7200)
        result = ops._object(process.stdout)
        require(process.returncode == 0 and result.get("verified") is True and result.get("snapshot_id") == sid)


def _issue_ledger(root, env, dest):
    cmd = [root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli",
           "export-closure-history", "--config", root / "pilot.csv", "--output", dest]
    process = driver.invoke(cmd, root, env, timeout=300)
    require(process.returncode == 0)
    reply = ops._object(process.stdout)
    require(reply["ok"] is True)
    ledger = ops._read(dest, 4 << 20)
    require(sha256(ledger).hexdigest() == reply["result"]["sha256"])
    return ledger, reply["result"]["closures"]


def _manual_args(archive, record, ledger):
    return (archive, "--sha256", record["archive_sha256"], "--closure-history", ledger,
            "--closure-sha256", record["closure_sha256"])


def seal(root, release, archive, sid, digest, folder, scratch, env, execute):
    from scripts.portal_setup import frozen_source

    ops.need(not os.path.lexists(folder) and ops._private(folder.parent), "destination")
    ops._stopped(execute)
    current = root / "data"
    ledger = scratch / "closures.json"
    with _frozen(root):
        original = frozen_source.capture(root, sid, digest)
        # Compare directly against the stopped installation. Do not derive
        # independent evidence by unpacking the backup as its own reference.
        result = execute("rehearse", archive, "--sha256", digest, "--compare-data-root", current)["result"]
        ops._history(result, sid, restored=False)
        require(result["services_started"] is False and result["offline_checks_passed"] is True)
        counts = ide.receipt(result)
        frozen_source.compare_counters(root, archive, digest)
        closures, closed = _issue_ledger(root, env, ledger)
        require(type(closed) is int and closed == counts["history_counts"]["reference_closures"])
        record = dict(schema=SCHEMA, snapshot_id=sid, archive_sha256=digest,
                      release_sha256=sha256(release.encode()).hexdigest(), closure_sha256=sha256(closures).hexdigest(),
                      sealed_utc=datetime.now(timezone.utc).strftime(STAMP), official=ide.official(result),
                      history_counts=counts["history_counts"], roster_counts=ide.compare_roster(archive, digest, current),
                      ide_history={k: counts["ide_history"][k] for k in ide.IDE_COUNTS})
        validate(record, sid, digest, release)
        # Verify the detached path works before publishing a recovery record.
        trial = execute("rehearse", *_manual_args(archive, record, ledger))["result"]
        match(trial, record, restored=False)
        _exact_backup(root, archive, sid, digest, release, env)
        require(original == frozen_source.capture(root, sid, digest))
        _publish(folder, record, closures)
        pin = sha256(_bytes(record)).hexdigest()
        require(_load(folder, pin) == record)
    return dict(ok=True, code="sealed", record_sha256=pin, latest_data_compared=True,
                message="원본과 최종 백업을 대조했습니다. 기록 지문과 백업 ID를 별도 대장에 보관하세요. "
                        "이후 쓰기가 발생하면 이 기록을 사용할 수 없습니다.")


def _fresh(root, execute):
    ops._stopped(execute)
    ops.need(not any((root / "data").iterdir()) and not os.path.lexists(root / "run/supervisor.lock")
             and not os.path.lexists(root / "run/control.sock"), "fresh")


def recover(root, release, archive, folder, pin, apply, confirmation, execute):
    record = _load(folder, pin)
    digest = record["archive_sha256"]
    sid = ops._identify(archive, digest, root, release)
    validate(record, sid, digest, release)
    if apply:
        ops.need(sid == confirmation, "confirmation")
    _fresh(root, execute)
    args = _manual_args(archive, record, folder / "closures.json")
    match(execute("rehearse", *args)["result"], record, restored=False)
    _fresh(root, execute)
    require(_load(folder, pin) == record)
    if apply:
        # The installed deployer rechecks both digests and the confirmed
        # snapshot under its exclusive setup lock. It never starts the portal.
        try:
            actual = execute("restore", "--archive", *args, "--confirm-access-review", sid)["result"]
            match(actual, record, restored=True)
        except (OSError, ValueError, KeyError, TypeError, ide.Incomplete):
            raise ops.Problem("restore") from None
    return record, dict(ok=True, code="restored" if apply else "rehearsed",
                        restored=apply, started=False, access_review_required=True,
                        access_review_confirmed=apply, latest_data_compared=False,
                        message=("복원 완료 · 서비스는 중지 상태입니다. 새 백업과 격리 시험 후 운영 재개를 검토하세요."
                                 if apply else "복원 연습 완료 · 최신 원본과 직접 대조하지 않았습니다. "
                                 "기관의 독립 기록에서 마지막 변경과 권한을 확인한 뒤 진행하세요."))


def operate(args, pins):
    with TemporaryDirectory(prefix="ag-final-") as work:
        scratch = Path(work).resolve()
        root, _, release = ops._inspect(args.profile.absolute(), args.kits.absolute(), pins, scratch)
        env = driver.environment(scratch)

        def execute(command, *values):
            return ops._execute(root, env, command, *values)

        folder, archive = args.record.absolute(), args.archive.absolute()
        ops.need(folder.resolve() == folder and not folder.is_relative_to(root)
                 and not root.is_relative_to(folder) and not archive.is_relative_to(folder)
                 and not archive.is_relative_to(root), "destination")
        if args.action == "seal":
            digest = args.sha256.lower()
            sid = ops._identify(archive, digest, root, release)
            reply = seal(root, release, archive, sid, digest, folder, scratch, env, execute)
            record = _load(folder, reply["record_sha256"])
        else:
            record, reply = recover(root, release, archive, folder, args.record_sha256.lower(),
                                    args.action == "restore", getattr(args, "confirm_access_review", None), execute)
        return dict(reply, snapshot_id=record["snapshot_id"], sealed_utc=record["sealed_utc"],
                    **{key: record[key] for key in GROUPS})
