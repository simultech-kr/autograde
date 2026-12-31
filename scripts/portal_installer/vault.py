"""Scheduled cold backup of the one enabled institution portal owned by this account."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import sys
from types import SimpleNamespace

if __package__:
    from . import emergency as e, vault_journal as journal, vault_storage as store, vault_units as units
else:
    import emergency as e
    import vault_journal as journal
    import vault_storage as store
    import vault_units as units

require = e.require
HELP = {
    **e.HELP,
    "service": "자동 시작 설정은 유지하고 해당 수업 서비스만 정지했는지 확인하세요.",
    "configuration": "설치 계정의 자동 시작 설정과 예약 원본, 장치 번호를 확인하세요. 기존 설정을 덮어쓰지 않습니다.",
    "schedule": "UTC 예약 시각과 일시 중단 동의, 타이머 파일과 활성화 상태를 확인하세요.",
    "window": "승인한 UTC 시작 시각에서 5분 이상 지났습니다. 다음 예약과 서버 시계를 확인하세요.",
    "health": "수업 서버의 자동 시작 설정, 실제 동작 상태와 HTTPS 접속을 확인하세요.",
    "unit": units.ERROR,
    "queued": "접수 또는 채점 중인 제출이 있습니다. 작업 완료 후 점검 시간을 다시 정하세요.",
    "storage": "보관소와 대장의 연결, 장치 번호, 권한 및 분리 여부를 확인하세요.",
    "capacity": "설치 계정의 홈과 두 저장장치의 여유 공간과 할당량을 확인하세요.",
    "copy": "외부 사본의 파일, 권한 또는 지문이 맞지 않습니다. 이전 세대로 자동 전환하지 않습니다.",
    "ledger": "백업과 대장의 목록 또는 기록이 일치하지 않습니다. 중단된 전송과 별도 보관 기록을 확인하세요.",
    "stale": "마지막 보관 이후 변경이 감지됐거나 시각을 확인할 수 없습니다. 복구 결정을 보류하세요.",
    "work": "중단된 로컬 작업을 보존했습니다. 대장과 사본을 대조한 뒤 담당자가 별도 보관하세요.",
    "missing": "완료된 외부 보관 기록이 없습니다. 첫 예약과 서비스 실행 결과를 확인하세요.",
}
MONITOR = """import json,sqlite3,sys
from datetime import datetime,timezone
from pathlib import Path
from autograde.backup_health import observe, read_marker
data=Path(sys.argv[1])
marker=read_marker(data)
db=sqlite3.connect((data/'state.sqlite3').as_uri()+'?mode=ro',uri=True)
try:
    report=observe(data,db,datetime.now(timezone.utc))
    if marker != read_marker(data): raise ValueError()
    print(json.dumps(dict(ok=True,result=dict(snapshot_id=marker['snapshot_id'],coverage=report['coverage'],
                         delta=report.get('submission_delta',{}),age_seconds=report['age_seconds']))))
finally:
    db.close()
"""


def clock():
    return datetime.now(timezone.utc)


def on_time(at, now):
    hour, minute = map(int, at.split(":"))
    require(0 <= (now.hour * 60 + now.minute - hour * 60 - minute) % 1440 < 5, "window")


def environment(settings):
    os.environ.clear()
    os.environ.update(HOME=str(settings.parent), PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                      LANG="C.UTF-8", DOCKER_HOST="unix:///var/run/docker.sock",
                      DOCKER_CONFIG=str(units.TOOL.parent), PYTHONDONTWRITEBYTECODE="1", NEXT_TELEMETRY_DISABLED="1")


def options(settings):
    raw = e.boot.load(settings)
    values = json.loads(raw)
    root = Path(values["root"])
    require(root.resolve(strict=True) == root and e.boot.MANIFESTS[values["manifest"]][0] == e.RELEASE, "release")
    return SimpleNamespace(home=settings.parent / ".autograde-vault", root=root,
                           boot_sha256=e.digest(raw), site=values)


def healthy(cfg, unit):
    try:
        site = e.boot.inspect_site(cfg.site, starting=False)
        require(e.boot.check(site, unit)["ok"] is True, "health")
    except Exception:
        raise e.base.Stop("health") from None


def templates(at):
    try:
        return {f"autograde-vault@.{kind}": units.render(kind, value).encode()
                for kind, value in (("timer", at), ("service", None))}
    except ValueError:
        raise e.base.Stop("schedule") from None


def configure(cfg, unit, args):
    require(args.confirm_interruption == 1, "schedule")
    files = templates(args.at)
    require(not os.path.lexists(cfg.home) and not cfg.home.is_relative_to(cfg.root)
            and not cfg.root.is_relative_to(cfg.home), "configuration")
    healthy(cfg, unit)
    cfg.storage, cfg.ledger = args.storage, args.ledger
    cfg.store_id, cfg.ledger_id = secrets.token_hex(16), secrets.token_hex(16)
    for folder in (cfg.storage, cfg.ledger):
        journal.private(folder)
        require(not any(folder.iterdir()), "storage")
    journal.safe_devices(cfg, registering=True)
    cfg.home.mkdir(mode=0o700)
    journal.safe_devices(cfg)
    store.initialize(cfg.storage, cfg.root, cfg.store_id)
    store.initialize(cfg.ledger, cfg.root, cfg.ledger_id)
    config = dict(release=e.RELEASE, boot_sha256=cfg.boot_sha256, at=args.at, storage=str(cfg.storage),
                  ledger=str(cfg.ledger), store_id=cfg.store_id, ledger_id=cfg.ledger_id, interruption=True)
    for name, raw in files.items():
        with e.reports.directory(cfg.home / name) as target:
            e.reports.write_new(target, raw)
    journal.write(cfg.home / "config.json", config)
    return dict(ok=True, at=args.at, store_id=cfg.store_id, ledger_id=cfg.ledger_id, enabled=False,
                templates={name: e.digest(raw) for name, raw in files.items()})


def read_config(cfg):
    journal.private(cfg.home)
    raw = e.private_file(cfg.home / "config.json", 8192, "configuration")
    settings = json.loads(raw)
    require(type(settings) is dict and raw == e.reports.encode(settings) and
            set(settings) == {"release", "boot_sha256", "at", "storage", "ledger", "store_id",
                              "ledger_id", "interruption"} and settings["release"] == e.RELEASE
            and settings["interruption"] is True and settings["boot_sha256"] == cfg.boot_sha256
            and settings["store_id"] != settings["ledger_id"], "configuration")
    cfg.storage, cfg.ledger = Path(settings["storage"]), Path(settings["ledger"])
    cfg.store_id, cfg.ledger_id, cfg.at = settings["store_id"], settings["ledger_id"], settings["at"]
    for name, body in templates(cfg.at).items():
        require(e.private_file(cfg.home / name, 4096, "configuration") == body, "configuration")
    return cfg


def check_head(cfg):
    journal.available(cfg)
    latest = journal.latest(cfg)
    if latest:
        require(latest["snapshot_id"][:16] < clock().strftime("%Y%m%dT%H%M%SZ"), "clock")
    return latest


def capture(cfg, unit):
    """Only the unprivileged, stopped, enabled portal can supply the new generation."""
    e.check.site(cfg.root, False, unit)
    journal.idle(cfg.root)
    work = cfg.home / "pending"
    work.mkdir(mode=0o700)
    owner = work.lstat()
    result = e.command(cfg.root, ["/usr/bin/python3.12", "-ESB", cfg.root / "source/scripts/deploy/deploy.py",
                       "backup", "--profile", cfg.root / "deployment.json", "--destination", work], "backup")
    snapshot = result["snapshot_id"]
    archive = Path(result["archive"])
    pin = result["sha256"]
    require(result.get("backup") == "completed" and e.pin(pin) and journal.SNAPSHOT.fullmatch(snapshot)
            and archive == work / f"autograde-backup-{snapshot}.tar.gz", "backup")
    # A WAL-mode backup closes its last writer. The first read-only connection
    # can then create SQLite's empty WAL and shared-memory files. Perform that
    # read before indexing, so the closure export sees the exact same tree.
    journal.idle(cfg.root)
    source = e.review.run(SimpleNamespace(root=cfg.root, archive=archive, sha256=pin, phase="source",
                          report=work / "source.json", previous=None, previous_sha256=None, reference=None))
    require(source["ok"] is True and source["version"] == 2 and source["release"] == e.RELEASE and
            source["publication_checks"] == dict.fromkeys(e.review.GROUPS, True), "source")
    reserve = e.run(e.parse(["reserve", "--root", str(cfg.root), "--archive", str(archive), "--vault",
                             str(work), "--sha256", pin, "--source-sha256", source["report_sha256"]]))
    require(reserve["snapshot_id"] == snapshot and reserve["archive_sha256"] == pin, "reserve")
    row = journal.commit(cfg, archive, work, reserve)
    journal.retire(work, archive, row, owner)
    return row


def coverage(cfg, row):
    result = e.command(cfg.root, [cfg.root / ".venv/bin/python", "-IB", "-c", MONITOR, cfg.root / "data"], "stale")
    require(result.get("snapshot_id") == row["snapshot_id"], "stale")
    delta = result.get("delta", {})
    status = delta.get("status")
    require(status in ("changed", "same", "unknown", None)
            and re.fullmatch("[a-z_]{1,40}", result["coverage"]) and type(result["age_seconds"]) is int, "stale")
    for name in e.check.NAMES:
        require(delta.get(name) is None or type(delta[name]) is int and delta[name] >= 0, "stale")
    same = status == "same" and all(delta.get(k) == 0 for k in e.check.NAMES)
    return dict(age_seconds=result["age_seconds"], coverage=result["coverage"],
                delta={key: delta.get(key) for key in e.check.NAMES},
                changes_detected=not (same and result["coverage"] == "current" and result["age_seconds"] < 36 * 3600))


def scheduled(at, portal):
    try:
        name = portal.replace("portal@", "vault@").removesuffix(".service") + ".timer"
        template = units.UNITS / "autograde-vault@.timer"
        require(units._trusted(template).st_size <= 4096
                and template.read_bytes() == units.render("timer", at).encode(), "schedule")
        keys = "Id,UnitFileState,FragmentPath,ActiveState,NeedDaemonReload,DropInPaths,TimersCalendar"
        values = dict(line.split("=", 1) for line in units._system(
            "show", name, "--property=" + keys).splitlines())
        require(values.get("Id") == name and values.get("FragmentPath") == str(template)
                and values.get("UnitFileState") == "enabled" and values.get("ActiveState") == "active"
                and values.get("NeedDaemonReload") == "no" and not values.get("DropInPaths")
                and at + ":00" in values.get("TimersCalendar", ""), "schedule")
    except Exception:
        raise e.base.Stop("schedule") from None


def status(cfg, unit):
    healthy(cfg, unit)
    scheduled(cfg.at, unit)
    row = journal.inspect(cfg, journal.latest(cfg))
    attempt = json.loads(e.private_file(cfg.home / "attempt.json", 8192, "work"))
    attention = attempt.get("ok") is not True or attempt.get("snapshot_id") != row["snapshot_id"]
    monitoring = coverage(cfg, row)
    stale = monitoring["changes_detected"] or attention or os.path.lexists(cfg.home / "pending")
    return dict(row, **monitoring, last_attempt_ok=not attention, ok=not stale, copy_verified=True,
                **({"error": "stale", "message": HELP["stale"]} if stale else {}))


def run(args):
    action = args.action
    if action == "unit":
        try:
            sys.stdout.write(units.render(args.kind, args.at))
        except ValueError:
            raise e.base.Stop("schedule") from None
        return None
    if action in ("suspend", "resume"):
        try:
            units.control(action, args.account)
        except RuntimeError:
            raise e.base.Stop("unit") from None
        return dict(ok=True)
    try:
        settings, unit = e.boot.owner()
    except e.boot.Problem:
        raise e.base.Stop("owner") from None
    job = os.environ.get("INVOCATION_ID", "")
    environment(settings)
    if action == "verify":
        record = store.verify(args.storage, args.root, args.store_id, args.snapshot_id, args.reserve_sha256)
        return dict(journal.receipt(record, args.reserve_sha256, args.store_id), ok=True, copy_verified=True)
    cfg = options(settings)
    if action == "configure":
        return configure(cfg, unit, args)
    if action == "health":
        healthy(cfg, unit)
        return dict(ok=True, portal_online=True)
    read_config(cfg)
    if action == "status":
        return status(cfg, unit)
    require(os.getppid() == 1 and re.fullmatch("[0-9a-f]{32}", job) and
            any(unit.replace("portal@", "vault@") in line.split("/")
                for line in Path("/proc/self/cgroup").read_text().splitlines()), "unit")
    with e.exclusive(cfg.home):
        attempt = cfg.home / "attempt.json"
        try:
            if action == "preflight":
                check_head(cfg)
                on_time(cfg.at, clock())
                scheduled(cfg.at, unit)
                healthy(cfg, unit)
                journal.idle(cfg.root)
                on_time(cfg.at, clock())
                result = dict(ok=True, ready=True)
            else:
                before = json.loads(e.private_file(attempt, 8192, "work"))
                require(before.get("job") == job and before.get("phase") == "preflight"
                        and before.get("ready") is True and before.get("ok") is True, "unit")
                check_head(cfg)
                record = capture(cfg, unit)
                result = dict(ok=True, snapshot_id=record["snapshot_id"], local_stage_removed=True)
        except Exception as exc:
            journal.write(attempt, dict(failure(exc), phase=action, job=job), replace=True)
            raise
        journal.write(attempt, dict(result, phase=action, job=job), replace=True)
        return result


def failure(exc):
    code = str(exc) if isinstance(exc, e.base.Stop) and str(exc) in HELP else "unavailable"
    return dict(ok=False, error=code, message=HELP[code])


def parse(argv):
    parser = e.Parser(allow_abbrev=False, description="수업 서버의 정기 백업 및 외부 보관")
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("unit", "configure", "health", "status", "verify", "preflight", "save", "suspend", "resume"):
        cmd = sub.add_parser(name, allow_abbrev=False)
        if name in ("suspend", "resume"):
            cmd.add_argument("account")
        opts = {"unit": ("kind", "at"), "configure": ("storage", "ledger", "at"),
                "verify": ("storage", "store-id", "root", "snapshot-id", "reserve-sha256")}
        for key in opts.get(name, ()):
            cmd.add_argument("--" + key, action="append", required=(name, key) != ("unit", "at"),
                             type=Path if key in ("storage", "ledger", "root") else str)
        if name == "configure":
            cmd.add_argument("--confirm-interruption", action="count", default=0)
    args = parser.parse_args(argv)
    for name, values in vars(args).items():
        if isinstance(values, list):
            require(len(values) == 1, "input")
            setattr(args, name, values[0])
    return args


def main(argv=None):
    os.umask(0o077)
    try:
        args = parse(argv)
        result = run(args)
        if result is None:
            return 0
    except Exception as exc:
        result = failure(exc)
    result.update(production_approved=False, restore_authorized=False)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
