"""Runs only inside a disposable ARM64 Ubuntu guest. Never export the private transfer as evidence."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import subprocess
import sys
import tarfile
import traceback
from types import SimpleNamespace
from zipfile import ZipFile

HOME = Path(__file__).resolve().parent
WORK = HOME / "offline"
STAGE = Path("/tmp/ag-setup-relocation")
DISK = Path("/dev/vdb")
LIMIT = 31 << 20


def bootstrap(phase, edition):
    # Reuse verified wheels, npm mirror and grading image only. The customer
    # checker itself remains pinned to its own earlier server version.
    tools = runpy.run_path(str(HOME / "checker.pyz"), run_name="offline_assets")
    raw = (HOME / "server.zip").read_bytes()
    with ZipFile(BytesIO(raw)) as package:
        pin = sha256(package.read(edition + ".tar.gz")).hexdigest()
    src = tools["verified_server"](BytesIO(raw), edition, pin)
    cache, grader, driver = tools["payload"]((HOME / "checker.pyz").read_bytes())
    for name in ("mixed_class", "restore_class", "relocation_class"):
        driver["tests/isolated/" + name + ".py"] = (HOME / (name + ".py")).read_bytes()
    WORK.mkdir(mode=0o700)
    (WORK / "grader.pyz").write_bytes(grader)
    tools["arm_cache"].extract(cache, WORK / "cache")
    env = tools["environment"]()
    env["HOME"] = str(HOME)
    python, *_ = tools["_driver"](WORK, src, driver, env)
    tools["prepare"](WORK, "arm64", True, env)
    print("AG-CACHE verified", flush=True)
    subprocess.run([python, "-IB", __file__, phase, edition, tools["IMAGE"]],
                   cwd=WORK, env=env, check=True, stdin=subprocess.DEVNULL)


def inspector(app, phase, state, *, deny=None):
    args = [sys.executable, "-ISB", HOME / "relocation.py", phase,
            "--root", app.root, "--archive", app.vault / state["backup_file"],
            "--sha256", state["backup_sha256"]]
    if phase == "target":
        args += ["--reference", STAGE / "reference", "--source-check", state["source_check"]]
    result = subprocess.run(args, env=app.env, capture_output=True, timeout=90)
    value = json.loads(result.stdout)
    if deny:
        assert result.returncode == 1 and value["error"] == deny
        return
    if result.returncode:
        code = value.get("error")
        if re.fullmatch("[a-z_]+", code or ""):
            print("AG-INSPECTION " + code, flush=True)
    assert result.returncode == 0 and value["ok"] and value["phase"] == phase
    assert value["edition"] == app.log["operator_zip"] and not value["running"] and not value["restored"]
    assert value["restore_pending"] is (phase == "target")
    assert value["counts"] == dict.fromkeys(("receipts", "results", "published"), 80)
    return value["source_check"]


def pack(app, state):
    raw = json.dumps(state, ensure_ascii=False, allow_nan=False).encode()
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        item = tarfile.TarInfo("private.json")
        item.mode, item.size = 0o600, len(raw)
        archive.addfile(item, BytesIO(raw))
        archive.add(app.vault / state["backup_file"], arcname="backup")
        archive.add(app.root / "data", arcname="reference")
    blob = buf.getvalue()
    assert 0 < len(blob) <= LIMIT
    return blob


def unpack(app, blob):
    assert not (STAGE / "reference").exists() and not any(app.vault.iterdir())
    names = set()
    total = 0
    with tarfile.open(fileobj=BytesIO(blob), mode="r:gz") as archive:
        for item in archive:
            name = PurePosixPath(item.name)
            total += item.size
            assert (str(name) == item.name and not name.is_absolute() and ".." not in name.parts and name.parts
                    and item.name not in names and len(names) < 8192 and 0 <= item.size and total <= 128 << 20
                    and (item.isreg() or item.isdir()))
            names.add(item.name)
            if item.name == "private.json":
                state = json.load(archive.extractfile(item))
                continue
            if item.name == "backup":
                assert re.fullmatch(r"autograde-backup-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}\.tar\.gz", state["backup_file"])
                path = app.vault / state["backup_file"]
            else:
                assert name.parts[0] == "reference"
                path = STAGE / name
            if item.isdir():
                path.mkdir(mode=0o700)
            else:
                with path.open("xb") as stream:
                    assert stream.write(archive.extractfile(item).read()) == item.size
    assert {"backup", "private.json", "reference/state.sqlite3"} <= names
    return state


def replace(app, kit, state):
    from restore_class import _pending
    assert not app.root.exists() and app.invoke("preflight")["digest_verified"]
    for step, extra in (("installed", ("--for-restore",)), ("already-installed", ())):
        info = app.invoke("install", *extra)
        assert info["status"] == step and info["restore_pending"] and not info["started"]
    for args in (("init-admin", "--username", "blocked", "--name", "blocked"),
                 ("start",), ("proxy-start",), ("backup", "--destination", app.vault)):
        app.invoke(*args, denied="restore_pending")
    failed = subprocess.run([app.python, "-B", app.root / "source/scripts/deploy/supervisor.py",
                             "--root", app.root], cwd=app.root, env=app.env,
                            capture_output=True, stdin=subprocess.DEVNULL, timeout=15)
    assert failed.returncode != 0 and b"restore_pending" in failed.stderr
    _pending(app)
    ref = STAGE / "reference"
    compare = ["--compare-data-root", ref]
    archive = app.vault / state["backup_file"]
    app.invoke("restore", "--archive", archive, "--sha256", "0" * 64, *compare, denied="backup_digest_mismatch")
    _pending(app)
    # A foreign file that the backup contents check would not normally cover.
    extra = ref / ".unexpected-copy"
    with extra.open("xb") as stream:
        stream.write(b"synthetic")
    inspector(app, "target", state, deny="copy")
    _pending(app)
    extra.unlink()
    assert inspector(app, "target", state) == state["source_check"]
    _pending(app)
    args = [archive, "--sha256", state["backup_sha256"], *compare]
    report = STAGE / "rehearsal.html"
    preview = app.invoke("rehearse-restore", *args, "--report", report, ops=True)
    assert preview["offline_checks_passed"] and report.read_text().count(">80건</dd>") >= 6
    _pending(app)
    result = app.invoke("restore", "--archive", *args)
    assert result["restored"] and not result["started"] and result["snapshot_id"] == preview["snapshot_id"]
    assert not os.path.samefile(ref / "state.sqlite3", app.root / "data/state.sqlite3")
    kit._check_release(app.root, app.source, app.release, app.env)
    portal = (app.root / "pilot.csv").read_text()
    assert "instructor_next_results_enabled,true" in portal
    assert "instructor_next_course_keys," + state["course"] in portal
    assert all(s.public_base_url in portal for s in (app.web, app.api))
    print("AG-RESTORED checked", flush=True)


def exercise(phase, edition, image):
    sys.path.insert(0, str(WORK / "driver/tests/isolated"))
    import check_rubric_installation as kit
    from institution_guard import exclusive_rehearsal, check_ports
    import relocation_class as sessions
    demo = runpy.run_path(str(kit.ROOT / "scripts/demo_python_class.py"))
    args = SimpleNamespace(operator=edition, image=image, offline=WORK / "cache", archive=HOME / "server.zip",
                           sha256=sha256((HOME / "server.zip").read_bytes()).hexdigest())
    with exclusive_rehearsal():
        assert not STAGE.exists() and not (HOME / "source-marker").exists()
        STAGE.mkdir(mode=0o700)
        app = kit.Installation(STAGE, args, {})
        # The pinned fixture opts into rubrics. Exercise the shipped default
        # in the standard edition and the opt-in configuration in the other.
        app.log["rubric_enabled"] = edition == "google"
        if not app.log["rubric_enabled"]:
            profile = json.loads(app.profile.read_bytes())
            assert profile.pop("instructor_rubric_web_enabled") is True
            app.profile.write_text(json.dumps(profile))
        assert app.log["source_commit"].startswith("98d4db2c0858") and not app.log["modified"]
        issuer = sha256((STAGE / "ca.pem").read_bytes()).hexdigest()
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        check_ports()
        if phase == "source":
            (HOME / "source-marker").write_text(boot)
            assert not (HOME / "transfer.tar.gz").exists()
            state = sessions.source(app, demo)
            state.update(source_check=inspector(app, phase, state), source_boot=boot, source_issuer=issuer)
            blob = pack(app, state)
        else:
            blob = (HOME / "transfer.tar.gz").read_bytes()
            state = unpack(app, blob)
            assert state["source_boot"] != boot and state["source_issuer"] != issuer
            replace(app, kit, state)
            app.log["replacement"] = sessions.target(app, demo, state)
            app.log["replacement"].update(protected_setup=True, direct_launch_denied=True, report_checked=True,
                                          blocked_bad_digest=True, blocked_altered_copy=True,
                                          separate_database=True, separate_physical_host=False,
                                          scoped_results_preserved=True, target_endpoints_preserved=True)
        check_ports()
        assert not app.invoke("status")["running"]
        receipt = dict(phase=phase, edition=edition, synthetic=True, passed=True, production_approved=False,
                       boot_id=boot, issuer_sha256=issuer, transfer_bytes=len(blob),
                       transfer_sha256=sha256(blob).hexdigest(), source_check=state["source_check"], trial=app.log)
        raw = json.dumps(receipt, sort_keys=True, allow_nan=False).encode()
        assert 0 < len(raw) <= 65532
        with DISK.open("r+b", buffering=0) as stream:
            if phase == "source":
                stream.seek(1 << 20)
                assert stream.write(blob) == len(blob)
            stream.seek(65536)
            assert stream.write(len(raw).to_bytes(4, "big") + raw) == 4 + len(raw)
            os.fsync(stream.fileno())
        print("AG-REPORT " + sha256(raw).hexdigest(), flush=True)


if __name__ == "__main__":
    try:
        assert __debug__ and sys.flags.isolated and sys.version_info[:2] == (3, 12)
        assert sys.platform == "linux" and os.getuid() == 1000 and DISK.is_block_device()
        assert os.listdir("/sys/class/net") == ["lo"] and Path("/dev/vdc").is_block_device()
        assert sys.argv[1] in ("source", "target") and sys.argv[2] in ("standard", "google")
        os.umask(0o077)
        if len(sys.argv) == 3:
            bootstrap(*sys.argv[1:])
        else:
            exercise(*sys.argv[1:])
    except BaseException as exc:
        print("AG-ERROR", type(exc).__name__)
        for trace in traceback.extract_tb(exc.__traceback__)[-8:]:
            print("AG-TRACE", Path(trace.filename).name, trace.lineno, trace.name)
        raise SystemExit(1) from None
