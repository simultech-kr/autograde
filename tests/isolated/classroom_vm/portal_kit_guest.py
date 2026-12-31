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
PACKAGE = HOME / "Portal-Offline.pyz"
PIN = "@SHA256@"


def digest(path):
    assert path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def bootstrap(edition):
    checker = HOME / "checker.pyz"
    assert digest(checker) == CHECKER and digest(PACKAGE) == PIN
    tools = runpy.run_path(str(checker), run_name="offline_assets")
    raw = (HOME / "new.zip").read_bytes()
    with ZipFile(BytesIO(raw)) as archive:
        pin = sha256(archive.read(edition + ".tar.gz")).hexdigest()
    src = tools["verified_server"](BytesIO(raw), edition, pin)
    cache, grader, driver = tools["payload"](checker.read_bytes())
    for name in ("seat_lesson", "check_progress_upgrade", "seat_publications", "seat_transfer_records", "connection_update_ide", "installed_google_connection", "installed_gradebook"):
        driver[f"tests/isolated/{name}.py"] = (HOME / f"{name}.py").read_bytes()
    for name in ("progress_release", "operations_history_release"):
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


def exercise(edition, image):
    sys.path.insert(0, str(WORK / "driver/tests/isolated"))
    import seat_lesson as lesson
    from institution_guard import exclusive_rehearsal, check_ports
    from tempfile import TemporaryDirectory

    class Installation(lesson.kit.Installation):
        def step(self, action, state):
            command = ["/usr/bin/python3.12", "-ISB", PACKAGE, action]
            if action != "verify":
                command.extend(["--prepared", self.source.parent])
            # The QA driver has its own virtualenv. Give each installer invocation
            # a clean system interpreter and no references to QA wheels or npm.
            with TemporaryDirectory(dir=self.stage) as empty:
                env = dict(HOME=empty, TMPDIR=empty, PATH=os.environ["PATH"], LANG="C.UTF-8",
                           DOCKER_HOST="unix:///var/run/docker.sock")
                reply = subprocess.run(command, cwd=empty, stdin=subprocess.DEVNULL, env=env,
                                       capture_output=True, timeout=900)
                row = json.loads(reply.stdout)
                if reply.returncode:
                    print("offline step failed", action, row.get("code"), flush=True)
                assert reply.returncode == 0 and row["ok"] and row["status"] == state and row["action"] == action
                assert row["temporary_removed"] and os.listdir(empty) == []
                assert row["restore_pending"] is row["service_started"] is row["production_approved"] is False
                assert row["target"] == "ubuntu-arm64" and row["edition"] == edition and row["release"] == "3405e7cc80d5"
                assert row["installer_sha256"] == args.sha256 and row["python"] == (12 if edition == "standard" else 20)
                assert row["npm"] == 68 and row["sums_sha256"] == digest(self.source.parent / "SHA256SUMS")
                print("offline", state, flush=True)
                return row

        def install(self):
            assert not os.path.lexists(self.root)
            profile = self.source.parent / "classroom.local"
            with profile.open("xb") as f:
                f.write(self.profile.read_bytes())
            self.step("verify", "verified")
            check = self.step("preflight", "checked")
            assert check["digest_verified"] and check["node_version"] == "v26.15.1" and check["runner_platform"] == "linux/arm64"
            assert not os.path.lexists(self.root)
            first = self.step("install", "installed")
            state = digest(self.root / "installation.json")
            assert not self.invoke("status")["running"]
            second = self.step("install", "already-installed")
            assert first["web_sha256"] == second["web_sha256"] and digest(self.root / "installation.json") == state
            assert profile.read_bytes() == self.profile.read_bytes() and not self.invoke("status")["running"]
            lesson.kit._check_release(self.root, self.source, self.release, self.env)
            assert "instructor_rubric_web_enabled,true" in (self.root / "pilot.csv").read_text().splitlines()
            self.log["offline"] = dict(sha256=digest(PACKAGE), python=first["python"], npm=first["npm"],
                                       statuses=["verified", "checked", "installed", "already-installed"],
                                       changed_profile=False, temporary_removed=True, installed_stopped=True,
                                       repeated_install_unchanged=True, cold_home=True, default_profile=True)

    empty = WORK / "empty"
    (empty / "npm/_cacache").mkdir(parents=True)
    (empty / "wheels").mkdir()
    args = SimpleNamespace(operator=edition, image=image, offline=empty, archive=HOME / "new.zip",
                           sha256=lesson.connection_release.INSTALLERS[edition, 2])
    expected = {args.archive: args.sha256, HOME / "checker.pyz": CHECKER, PACKAGE: PIN}
    assert lesson.IMAGE == image and all(digest(p) == pin for p, pin in expected.items())
    with exclusive_rehearsal(), lesson.kit.qa_run.attempt(RESULT, HOME) as (work, log):
        stage = work / "ag-setup-history"
        stage.mkdir(mode=0o700)
        app = Installation(stage, args, log)
        lesson._lesson(app)
        check_ports()
        assert log["stopped"] and log["backup_receipts"] == 2
        assert not app.invoke("status")["running"] and log["platform"] == "ubuntu"
        assert all(digest(p) == pin for p, pin in expected.items())
        assert not subprocess.check_output(["docker", "ps", "-aq"], timeout=30).strip()
        guest = dict(ubuntu=platform.freedesktop_os_release()["VERSION_ID"], architecture=platform.machine(),
                     python=platform.python_version(), node=subprocess.check_output(
                         ["node", "--version"], text=True, timeout=15).strip(),
                     network_interfaces=os.listdir("/sys/class/net"), containers_remaining=0,
                     boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(), checker_sha256=CHECKER)
        assert guest["network_interfaces"] == ["lo"] and guest["node"] == "v26.15.1"
        log.update(guest=guest,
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
