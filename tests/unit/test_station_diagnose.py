"""The diagnostic runner observes only its own two rehearsal web starts."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The diagnostic tool requires the POSIX Station runner", allow_module_level=True)

from scripts import build_station_diagnose as builder
from scripts import station_diagnose as diag
from scripts import web_trial_report as report
from scripts.station_one_entry import Stop

ROOT = Path(__file__).resolve().parents[2]
PROBE = (ROOT / "scripts/web_trial_probe.py").read_text()
ARGS = ["start", "--hostname", "127.0.0.1", "--port", "18082"]


def stage(path):
    path.mkdir()
    return diag.launcher(path, Path(sys.executable), PROBE)


def test_real_child_not_guard_result(tmp_path):
    """Test the actual process tree without a server, Docker, listening socket or TTY."""
    base = tmp_path.resolve()
    home = base / "private"
    env = stage(home)
    nextjs = base / "source/web/node_modules/next/dist/bin/next"
    nextjs.parent.mkdir(parents=True)
    node = home / "node"
    direct = subprocess.check_output([node, "-c", "import os;print(os.environ['PATH'])"], env=env, text=True)
    assert str(home) not in direct and not report.events(home)
    for index in (1, 2):
        nextjs.write_text("import signal\nprint('ready',flush=True)\nsignal.pause()\n")
        # The installed supervisor imports deployment_config from its own scripts directory.
        with subprocess.Popen([sys.executable, "-ESB", ROOT / "scripts/deploy/supervisor.py",
                               "--guard", node, nextjs, *ARGS], env=env, stdout=subprocess.PIPE,
                              start_new_session=True) as guard:
            import select
            try:
                assert select.select([guard.stdout], [], [], 12)[0] and guard.stdout.readline() == b"ready\n"
            finally:
                if guard.poll() is None:
                    os.killpg(guard.pid, signal.SIGTERM)
                guard.wait(timeout=15)
            assert guard.returncode == -signal.SIGKILL
        observed = report.events(home)
        assert observed[-1] == dict(phase=list(report.PHASES)[index - 1], result="signal", value=15,
                                    stop_requested=True)
        assert report.issue(observed) == ("incomplete" if index == 1 else None)
    assert subprocess.run([node, nextjs, *ARGS], env=env, timeout=5).returncode == 125
    with pytest.raises(ValueError):
        report.events(home)


@pytest.mark.parametrize("source,outcome,value", [
    ("import sys;sys.exit(5)", "exit", 5),
    ("import sys;sys.exit(0)", "exit", 0),
    ("import os,signal;os.kill(os.getpid(),signal.SIGTERM)", "signal", 15),
])
def test_exit_without_requested_stop(tmp_path, source, outcome, value):
    home = tmp_path.resolve() / "entry"
    env = stage(home)
    app = home / "source/web/node_modules/next/dist/bin/next"
    app.parent.mkdir(parents=True)
    app.write_text(source)
    subprocess.run([home / "node", app, *ARGS], env=env, timeout=8)
    runs = report.events(home)
    assert runs == [dict(phase="initial", result=outcome, value=value, stop_requested=False)]
    assert report.issue(runs) == "web_" + outcome


@pytest.mark.parametrize("code,issue", [(0, None), (143, None), (-15, None), (11, "web_exit"), (-11, "web_signal"),
                                         (-9, "web_signal"), (1, "web_exit")])
def test_decision_requires_two_completed_starts(tmp_path, code, issue):
    root = tmp_path.resolve()
    assert report.issue(report.events(root)) == "incomplete"
    for n in (1, 2):
        (root / f"{n}.started").touch()
        assert report.issue(report.events(root)) == "incomplete"
        (root / f"{n}.result").write_text(f"{code if n == 2 else 0} 1\n")
    runs = report.events(root)
    assert report.issue(runs) == issue
    stored = dict(runs=runs, node_version="v26.15.1")
    if issue:
        with pytest.raises(Stop):
            diag.validate_events({}, stored)
    else:
        diag.validate_events({}, stored)
        runs[0]["value"] = False
        with pytest.raises(Stop):
            diag.validate_events({}, stored)


@pytest.mark.parametrize("bad", ["-999 0\n", "-11 0\nextra", "0 2\n", "", "0 1"])
def test_invalid_event_cannot_be_approved(tmp_path, bad):
    home = tmp_path.resolve()
    (home / "1.started").touch()
    (home / "1.result").write_text(bad)
    with pytest.raises(ValueError):
        report.events(home)


def test_orphan_alias_and_extra_events(tmp_path):
    home = tmp_path.resolve()
    item = home / "2.result"
    item.write_text("0 1\n")
    with pytest.raises(ValueError):
        report.events(home)
    (home / "2.started").touch()
    with pytest.raises(ValueError):
        report.events(home)
    (home / "1.started").touch()
    (home / "1.result").symlink_to(item)
    with pytest.raises(ValueError):
        report.events(home)


def test_unapproved_media_not_executed(tmp_path):
    folder = tmp_path.resolve()
    prog = folder / "Autograde-Station-R10.49.62-ubuntu-amd64.pyz"
    server = folder / "Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip"
    prog.write_bytes(b"changed program")
    server.write_bytes(b"dummy")
    with pytest.raises(Stop, match="media"):
        diag.identify(prog, server, builder.STATION_TOOLS)
    with pytest.raises(Stop, match="server"):
        diag.identify(prog, server, {"amd64": sha256(prog.read_bytes()).hexdigest()})
    with pytest.raises(FileExistsError):
        diag.write(prog, b"new")
    assert prog.read_bytes() == b"changed program"


def test_bundle_has_no_local_files_and_refuses_existing_folder(tmp_path):
    base = tmp_path.resolve()
    package = builder.bundle()
    assert builder.bundle() == package
    with ZipFile(BytesIO(package)) as z:
        assert len(package) < 65536 and all(key.endswith(".py") for key in z.namelist())
        assert all(str(ROOT).encode() not in z.read(k) for k in z.namelist())
    program = base / builder.NAME
    program.write_bytes(package)
    for path, code in ((base, "output"), (base / "new", "media")):
        run = subprocess.run([sys.executable, "-ISB", program, "--station", program, "--server", program,
                              "--output", path, "--json"], capture_output=True)
        result = json.loads(run.stdout)
        assert run.returncode == 1 and not run.stderr and result["code"] == code
        assert not result["ok"] and not result["verified"] and result["scores"] == []
        assert not result["production_approved"] and str(base).encode() not in run.stdout
    assert set(base.iterdir()) == {program, base / "new"}
    assert report.encode(result) == (base / "new/diagnosis.json").read_bytes()
    page = (base / "new/INDEX.html").read_text()
    assert "점검이 필요합니다" in page and "href=" not in page and str(base) not in page


def success():
    return dict(verified=True, ok=True, code="passed", stage="verified", release=diag.RELEASE,
                node_version="v26.15.1", runs=[dict(phase=phase, result="exit", value=143, stop_requested=True)
                                              for phase in report.PHASES],
                scores=[60, 100, 60], previous_best=100, target="ubuntu-arm64", edition="standard")


@pytest.mark.parametrize("fault", ["json", "page", "full", "interrupted", "rename", "none"])
def test_report_publishes_no_partial_success_on_error(tmp_path, fault, monkeypatch):
    folder = tmp_path.resolve()
    stamp = folder.lstat()
    original = {"json": "diagnosis.json", "page": "INDEX.html"}.get(fault)
    if original:
        (folder / original).write_bytes(b"existing")
    if fault == "rename":
        folder.rename(folder / "../different")
        folder.mkdir()
    real_link, real_sync = os.link, os.fsync
    order = []

    def link(source, target, **kwargs):
        order.append(target)
        if fault == "interrupted" and target == "INDEX.html":
            raise KeyboardInterrupt()
        return real_link(source, target, **kwargs)

    def sync(fd):
        if fault == "full" and order == ["diagnosis.json"]:
            raise OSError(28, "test disk full")
        return real_sync(fd)

    monkeypatch.setattr(os, "link", link)
    monkeypatch.setattr(os, "fsync", sync)
    if fault == "none":
        diag.publish(folder, stamp, success(), builder.HINTS)
        assert order == ["diagnosis.json", "INDEX.html"]
        assert set(p.name for p in folder.iterdir()) == set(order)
        assert json.loads((folder / order[0]).read_bytes()) == success()
        assert "모의 수업 통과" in (folder / order[1]).read_text()
    else:
        with pytest.raises((OSError, KeyboardInterrupt, Stop)):
            diag.publish(folder, stamp, success(), builder.HINTS)
        assert {p.name: p.read_bytes() for p in folder.iterdir()} == ({original: b"existing"} if original else {})


@pytest.mark.parametrize("version", ["v24.0.1", "v24.14.999", "v26.01.01", "v26.1.1-beta.1", "v25.5.6"])
def test_recheck_rejects_node_version_the_station_cannot_run(version):
    with pytest.raises(Stop, match="receipt"):
        diag.validate_events({}, dict(success(), node_version=version))
