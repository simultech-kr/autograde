"""Run only on the disposable VZ guest. No class data leaves this guest."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import runpy
import stat
import subprocess
import sys
import traceback
from types import SimpleNamespace
from zipfile import ZipFile

HOME = Path(__file__).resolve().parent
WORK = HOME / "offline"
RESULT = Path("/tmp/ag-seat-check")
DISK = Path("/dev/vdb")
CHECKER = "b35a27437c020aea67b4b52bfc78b26e93a1664482ea16201f55323ef224849f"
UPDATER = "271beab84897cd3258f6d650374d7ebb79a1925389599943cf4cb6347b01a73f"


def digest(path):
    assert path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def bootstrap(edition):
    checker = HOME / "checker.pyz"
    assert digest(checker) == CHECKER and digest(HOME / "update.pyz") == UPDATER
    tools = runpy.run_path(str(checker), run_name="offline_assets")
    raw = (HOME / "old.zip").read_bytes()
    with ZipFile(BytesIO(raw)) as archive:
        pin = sha256(archive.read(edition + ".tar.gz")).hexdigest()
    src = tools["verified_server"](BytesIO(raw), edition, pin)
    cache, grader, driver = tools["payload"](checker.read_bytes())
    for name in ("seat_lesson", "check_progress_upgrade", "seat_publications", "seat_transfer_records"):
        driver[f"tests/isolated/{name}.py"] = (HOME / f"{name}.py").read_bytes()
    for name in ("progress_release", "seat_release"):
        driver[f"scripts/portal_update/{name}.py"] = (HOME / f"{name}.py").read_bytes()
    WORK.mkdir(mode=0o700)
    (WORK / "grader.pyz").write_bytes(grader)
    tools["arm_cache"].extract(cache, WORK / "cache")
    env = tools["environment"]()
    env["HOME"] = str(HOME)
    python, *_ = tools["_driver"](WORK, src, driver, env)
    tools["prepare"](WORK, "arm64", True, env)
    print("AG-CACHE verified", flush=True)
    subprocess.run([python, "-IB", __file__, edition, tools["IMAGE"]], cwd=WORK, env=env, check=True,
                   stdin=subprocess.DEVNULL)


INTERRUPT = """
import os, pathlib, sys
assert pathlib.Path('/dev/vdb').is_block_device() and os.listdir('/sys/class/net') == ['lo']
sys.path.insert(0, sys.argv.pop(1))
import deploy, upgrade_release
base = pathlib.Path(sys.argv[sys.argv.index("--profile") + 1]).parent
assert base == pathlib.Path.cwd().parent / "server" and base.resolve(strict=True) == base
assert base.parent.name == "ag-setup-progress" and base.parents[2] == pathlib.Path("/tmp/ag-seat-check")
move = upgrade_release._move
def interrupt(source, target):
    move(source, target)
    if source == base / "source":
        os._exit(86)
upgrade_release._move = interrupt
raise SystemExit(deploy.main())
"""


def interrupted_switch(app, args, lesson):
    """After resubmission and rollback, force a real journal recovery on the guest."""
    root = app.root
    assert root == app.stage / "server" and root.parents[2] == RESULT
    assert root.resolve(strict=True) == root and not app.invoke("status")["running"]
    journal = root / "run/upgrade.json"
    record = root / "installation.json"
    assert not os.path.lexists(journal)
    backup = app.backup(0, receipts=4)
    before = lesson.fingerprint(root), record.read_bytes()
    runtime = {name: (root / name).stat() for name in ("source", ".venv")}
    folder = app.stage / "interruption"
    folder.mkdir(mode=0o700)
    assert digest(args.updater) == UPDATER
    stage = runpy.run_path(str(args.updater), run_name="offline")["stage"]
    original = sys.argv[0]
    try:
        sys.argv[0] = str(args.updater)
        tool, source = stage(args.target, args.operator, folder)
    finally:
        sys.argv[0] = original
    cmd = [sys.executable, "-ISB", "-c", INTERRUPT, tool.parent, "upgrade", "--profile", app.profile,
           "--source-root", source, "--backup", backup[0], "--backup-sha256", backup[-1]]
    result = subprocess.run(cmd, cwd=folder, env=app.env, capture_output=True, timeout=900,
                            stdin=subprocess.DEVNULL)
    assert result.returncode == 86 and not os.path.lexists(root / "source") and journal.is_file()
    assert json.loads(record.read_bytes())["status"] == "switching" and (root / ".venv").is_dir()
    print("interruption confirmed after source move", flush=True)
    recovered = lesson.update._invoke(app, args, "recover-upgrade")
    assert recovered["status"] == "previous-restored" and recovered["started"] is False
    assert recovered["release"] == app.release and recovered["installed_version"] == lesson.seat_release.COMMITS[1][:12]
    assert lesson.update._invoke(app, args, "recover-upgrade")["status"] == "no-pending-upgrade"
    assert not os.path.lexists(journal) and before == (lesson.fingerprint(root), record.read_bytes())
    assert all(os.path.samestat(info, (root / name).stat()) for name, info in runtime.items())
    lesson.update._use_installed(app, app.manifest)
    assert digest(backup[0]) == backup[-1]
    fresh = app.backup(0, receipts=4)
    proof = app.invoke("rehearse-restore", *fresh, "--compare-data-root", root / "data", ops=True)
    assert proof["offline_checks_passed"] and not proof["restored"] and not proof["services_started"]
    assert proof["checks"]["submission_receipts"] == 4 and proof["checks"]["report_revisions"] == 2
    with app.serving():
        assert app.invoke("status")["running"] is True
    app.log["interruption"] = dict(after_source_move=True, recovered=recovered["status"],
                                   repeat_no_pending=True, same_runtime=True, data_config_unchanged=True,
                                   restore_rehearsal=True, submission_receipts=4, report_revisions=2)


def exercise(edition, image):
    sys.path.insert(0, str(WORK / "driver/tests/isolated"))
    import seat_lesson as lesson
    from institution_guard import exclusive_rehearsal, check_ports

    args = SimpleNamespace(operator=edition, image=image, offline=WORK / "cache", archive=HOME / "old.zip",
                           target=HOME / "new.zip", updater=HOME / "update.pyz",
                           sha256=lesson.seat_release.INSTALLERS[edition, 1])
    expected = {args.updater: UPDATER, args.archive: args.sha256,
                args.target: lesson.seat_release.INSTALLERS[edition, 2], HOME / "checker.pyz": CHECKER}
    assert lesson.IMAGE == image and all(digest(p) == pin for p, pin in expected.items())
    with exclusive_rehearsal(), lesson.kit.qa_run.attempt(RESULT, HOME) as (work, log):
        stage = work / "ag-setup-progress"
        stage.mkdir(mode=0o700)
        app = lesson.kit.Installation(stage, args, log)
        lesson.exercise(app, args)
        interrupted_switch(app, args, lesson)
        check_ports()
        assert log["stopped"] and log["final_backup_receipts"] == 4
        assert not app.invoke("status")["running"] and log["platform"] == "ubuntu"
        assert all(digest(p) == pin for p, pin in expected.items())
        assert not subprocess.check_output(["docker", "ps", "-aq"], timeout=30).strip()
        guest = dict(ubuntu=platform.freedesktop_os_release()["VERSION_ID"], architecture=platform.machine(),
                     python=platform.python_version(), node=subprocess.check_output(
                         ["node", "--version"], text=True, timeout=15).strip(),
                     network_interfaces=os.listdir("/sys/class/net"), containers_remaining=0,
                     boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(), checker_sha256=CHECKER)
        assert guest["network_interfaces"] == ["lo"] and guest["node"] == "v26.15.1"
        log.update(updater_sha256=UPDATER, target_sha256=expected[args.target], guest=guest,
                   bytes=sum(s.st_size for p in work.rglob("*") if stat.S_ISREG((s := p.lstat()).st_mode)),
                   passed=True, synthetic=True, local_https=True, production_approved=False)
    assert not os.path.lexists(work) and sorted(p.name for p in RESULT.iterdir()) == ["summary.json", "verified.json"]
    report = json.loads((RESULT / "summary.json").read_bytes())
    assert report == dict(log, scratch_removed=True) and log == json.loads((RESULT / "verified.json").read_bytes())
    raw = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    assert 0 < len(raw) < 65536
    with DISK.open("r+b", buffering=0) as stream:
        assert stream.seek(0, os.SEEK_END) == 4 << 20
        stream.seek(0)
        assert stream.read(10).isdigit() and not any(stream.read())
        stream.seek(1 << 20)
        assert stream.write(raw) == len(raw)
        os.fsync(stream.fileno())
    print("AG-REPORT " + sha256(raw).hexdigest(), flush=True)


if __name__ == "__main__":
    try:
        assert __debug__ and sys.flags.isolated and sys.version_info[:2] == (3, 12)
        assert sys.platform == "linux" and os.getuid() == 1000 and platform.machine() == "aarch64"
        assert os.listdir("/sys/class/net") == ["lo"] and DISK.is_block_device() and Path("/dev/vdc").is_block_device()
        assert sys.argv[1] in ("standard", "google")
        os.umask(0o077)
        if len(sys.argv) == 2:
            bootstrap(sys.argv[1])
        else:
            exercise(*sys.argv[1:])
    except BaseException as exc:
        print("AG-ERROR", type(exc).__name__)
        for trace in traceback.extract_tb(exc.__traceback__)[-10:]:
            print("AG-TRACE", Path(trace.filename).name, trace.lineno, trace.name)
        raise SystemExit(1)
