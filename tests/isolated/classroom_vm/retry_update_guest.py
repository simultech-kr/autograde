"""Exercise the reviewed batch recovery updater inside the disposable Ubuntu ARM64 guest."""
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
RESULT = Path("/tmp/ag-retry-check")
DISK = Path("/dev/vdb")
CHECKER = "b35a27437c020aea67b4b52bfc78b26e93a1664482ea16201f55323ef224849f"
UPDATER = "434552bb95a44cec317c8ef990213848c718244600629846e338c7c0bb4a5f67"
PHASE = "environment"


def digest(path):
    assert path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def bootstrap(edition):
    global PHASE
    PHASE = "offline-assets"
    checker = HOME / "checker.pyz"
    assert digest(checker) == CHECKER
    tools = runpy.run_path(str(checker), run_name="offline_assets")
    raw = (HOME / "old.zip").read_bytes()
    with ZipFile(BytesIO(raw)) as archive:
        pin = sha256(archive.read(edition + ".tar.gz")).hexdigest()
    src = tools["verified_server"](BytesIO(raw), edition, pin)
    cache, grader, driver = tools["payload"](checker.read_bytes())
    for name in ("mixed_class", "restore_class", "relocation_class", "check_login_upgrade", "check_progress_upgrade",
                 "check_retry_update"):
        driver[f"tests/isolated/{name}.py"] = (HOME / f"{name}.py").read_bytes()
    for name in ("progress_release", "login_release", "retry_release"):
        driver[f"scripts/portal_update/{name}.py"] = (HOME / f"{name}.py").read_bytes()
    WORK.mkdir(mode=0o700)
    (WORK / "grader.pyz").write_bytes(grader)
    tools["arm_cache"].extract(cache, WORK / "cache")
    env = tools["environment"]()
    env["HOME"] = str(HOME)
    python, *_ = tools["_driver"](WORK, src, driver, env)
    tools["prepare"](WORK, "arm64", True, env)
    print("AG-CACHE verified", flush=True)
    PHASE = "round-trip"
    subprocess.run([python, "-IB", __file__, edition, tools["IMAGE"]], cwd=WORK, env=env, check=True,
                   stdin=subprocess.DEVNULL)


def exercise(edition, image):
    global PHASE
    PHASE = "import"
    sys.path.insert(0, str(WORK / "driver/tests/isolated"))
    import check_retry_update as lesson
    from institution_guard import exclusive_rehearsal, check_ports

    PHASE = "preflight"
    args = SimpleNamespace(operator=edition, image=image, offline=WORK / "cache", archive=HOME / "old.zip",
                           target=HOME / "new.zip", updater=HOME / "update.pyz",
                           sha256=lesson.release.INSTALLERS[edition, 1])
    expected = {args.updater: UPDATER, args.archive: args.sha256, args.target: lesson.release.INSTALLERS[edition, 2],
                HOME / "checker.pyz": CHECKER}
    assert all(digest(path) == pin for path, pin in expected.items())
    with exclusive_rehearsal(), lesson.kit.qa_run.attempt(RESULT, HOME) as (work, log):
        stage = work / "ag-setup-progress"
        stage.mkdir(mode=0o700)
        app = lesson.kit.Installation(stage, args, log)
        PHASE = "class"
        result = lesson.exercise(app, args)
        PHASE = "postflight"
        check_ports()
        assert result["stopped"] and result["final_backup_receipts"] == 80
        assert result["login_panel"] == [True, True, True] and result["login_successes"] == [40, 40, 40]
        recovery = result["recovery"]
        assert recovery["interrupted"] == recovery["published"] == recovery["rollback_audits"] == 40
        assert recovery["stale_rejected"] and recovery["duplicate_rejected"]
        assert not app.invoke("status")["running"] and log["platform"] == "ubuntu"
        assert all(digest(path) == pin for path, pin in expected.items())
        assert not subprocess.check_output(["docker", "ps", "-aq"], timeout=30).strip()
        # _metrics checks the instructor's 403 on each of the three successful starts.
        guest = dict(ubuntu=platform.freedesktop_os_release()["VERSION_ID"], architecture=platform.machine(),
                     python=platform.python_version(), node=subprocess.check_output(
                         ["node", "--version"], text=True, timeout=15).strip(),
                     network_interfaces=os.listdir("/sys/class/net"), containers_remaining=0,
                     boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                     instructor_status_denials=len(result["login_panel"]), checker_sha256=CHECKER)
        assert guest["network_interfaces"] == ["lo"] and guest["node"] == "v26.15.1"
        log.update(result, updater_sha256=UPDATER, target_sha256=expected[args.target], guest=guest,
                   temporary_file_bytes=sum(s.st_size for p in work.rglob("*") if stat.S_ISREG((s := p.lstat()).st_mode)),
                   passed=True, production_approved=False)
        PHASE = "cleanup"
    assert not os.path.lexists(work) and sorted(p.name for p in RESULT.iterdir()) == ["summary.json", "verified.json"]
    report = json.loads((RESULT / "summary.json").read_bytes())
    assert report == dict(log, scratch_removed=True)
    assert log == json.loads((RESULT / "verified.json").read_bytes())
    PHASE = "report"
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
        print("AG-ERROR", PHASE, type(exc).__name__)
        for trace in traceback.extract_tb(exc.__traceback__)[-8:]:
            print("AG-TRACE", Path(trace.filename).name, trace.lineno, trace.name)
        raise SystemExit(1)
