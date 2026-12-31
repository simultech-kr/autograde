"""The field wrapper only executes the pinned disposable trial after explicit selection."""
from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("POSIX field QA", allow_module_level=True)

from scripts import check_portal_classroom as station

MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", station.ROOT.parent / "output")).resolve()
FOLDER = "Autograde-Server-R10.49.54"
NAME = f"{FOLDER}-standard-ubuntu-arm64.zip"
TARGET = "ubuntu-arm64"
SECRET = "PRIVATE-CONTENT-never-log"


def sample(edition="standard", target=TARGET):
    data = json.loads((station.ROOT / f"docs/testing/assets/portal54/ubuntu-new/{edition}.json").read_bytes())
    if target != TARGET:  # Synthetic schema fixture, not an observation from an x64 device.
        data.update(target=target, grader=station.image_for("amd64"),
                    kit_sha256=station.fit._catalog()[f"Autograde-Compact-{edition}-{target}.zip"])
    return data


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("target", ["ubuntu-amd64", "ubuntu-arm64"])
def test_pinned_outer_zip_and_three_members(edition, target):
    path = MEDIA / FOLDER / f"{FOLDER}-{edition}-{target}.zip"
    if not path.exists():
        pytest.skip("external Ubuntu installers unavailable")
    selected, members = station.installer(path, edition)
    assert selected == target
    kit = f"Autograde-Compact-{edition}-{target}.zip"
    assert {name: sha256(data).hexdigest() for name, data in members.items()} == {
        station.SETUP: station.release.SETUP_PIN, station.OPERATE: station.release.OPERATIONS_PIN,
        kit: station.fit._catalog()[kit],
    }


@pytest.mark.parametrize("cpu", ["amd64", "arm64"])
def test_native_station_offline_qa_from_older_field_archive(cpu, tmp_path):
    field = MEDIA / station.FIELD / f"{station.FIELD}.zip"
    if not field.exists():
        pytest.skip("external field archive unavailable")
    output = tmp_path.resolve() / "qa"
    assert station.prepare_qa(field, output, MEDIA / FOLDER / NAME, cpu) == 25
    grader = output / f"Autograde-Python-Grader-linux-{cpu}.pyz"
    assert sha256(grader.read_bytes()).hexdigest() == station.GRADERS[cpu]
    assert set(output.iterdir()) == {output / "wheels", grader}
    wheels = {path.name for path in (output / "wheels").iterdir()}
    assert len(wheels) == 25 and all(name.endswith(".whl") for name in wheels)
    assert {"pytest", "uvicorn", "google_auth", "pyjevsim"} <= {name.split("-")[0] for name in wheels}
    assert any({"amd64": "x86_64", "arm64": "aarch64"}[cpu] in name for name in wheels)


def test_mixed_or_incomplete_field_inputs_leave_no_output(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    folder = root / "media"
    folder.mkdir()
    monkeypatch.setattr(station, "ZipFile", lambda _: pytest.fail("opened a modified archive"))
    for name in (NAME, station.FIELD + ".zip", station.FIELD + "-amd64.zip"):
        field = folder / name
        field.write_bytes(b"truncated")
        with pytest.raises(station.Stop, match="field"):
            station.prepare_qa(field, root / "qa", folder / NAME, "amd64")
        assert not (root / "qa").exists()


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("target", ["ubuntu-amd64", "ubuntu-arm64"])
def test_cpu_specific_receipt(edition, target):
    data = sample(edition, target)
    assert station.receipt(json.dumps(data), edition, target) == data
    for changes in (dict(tcg=True), dict(previous_best=60), dict(clean_stops=1), dict(restored=1),
                    dict(kit_sha256="0" * 64), dict(portal_and_api_history=[60, 100]), dict(log=SECRET)):
        with pytest.raises(station.Stop, match="receipt"):
            station.receipt(json.dumps({**data, **changes}), edition, target)
    with pytest.raises(station.Stop, match="receipt"):
        station.receipt('{"ok": false,' + json.dumps(data)[1:], edition, target)


def test_invalid_media_never_opens_zip(tmp_path, monkeypatch):
    path = tmp_path.resolve() / NAME
    path.write_bytes(b"forged archive")
    monkeypatch.setattr(station, "ZipFile", lambda _: pytest.fail("unverified zip opened"))
    with pytest.raises(station.Stop, match="media"):
        station.installer(path, "standard")
    monkeypatch.setitem(station.release.DELIVERIES, NAME, sha256(path.read_bytes()).hexdigest())
    with pytest.raises(station.Stop, match="media"):
        station.installer(path, "google")
    original = path.rename(path.with_name("alternate"))
    path.symlink_to(original)
    with pytest.raises(station.Stop, match="media"):
        station.installer(path, "standard")
    path.unlink()
    path.hardlink_to(original)
    with pytest.raises(station.Stop, match="media"):
        station.installer(path, "standard")


@pytest.fixture
def machine(monkeypatch):
    for name in ("AUTOGRADE_CONFIG", "AUTOGRADE_PILOT_CONFIG", "SUDO_USER", "DOCKER_CONTEXT", "DOCKER_HOST"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PATH", "/usr/bin:/usr/sbin")
    monkeypatch.setenv("AUTOGRADE_TOKEN", SECRET)
    monkeypatch.setenv("AG_QA_X86_TCG", "1")
    monkeypatch.setattr(station, "sys", SimpleNamespace(
        version_info=(3, 12), executable="/usr/bin/python3.12", dont_write_bytecode=True,
        flags=SimpleNamespace(isolated=True), stderr=sys.stderr))
    monkeypatch.setattr(station.os, "getuid", lambda: 2101)
    monkeypatch.setattr(station.os, "geteuid", lambda: 2101)
    monkeypatch.setattr(station.host, "machine", lambda: TARGET)
    monkeypatch.setattr(station, "exclusive_rehearsal", nullcontext)
    monkeypatch.setattr(station.shutil, "which", lambda name, path: name)
    monkeypatch.setattr(station.shutil, "disk_usage", lambda _: SimpleNamespace(free=7 << 30))
    monkeypatch.setattr(station.host, "local_engine", lambda env: env.update(DOCKER_HOST="unix:///mock"))
    monkeypatch.setattr(station, "installer", lambda archive, edition: (TARGET, {}))
    replies = {"node": "v24.15.0", "/usr/bin/python3.12": "",
               "info": "linux/aarch64", "ps": "", "image": json.dumps(["linux", "arm64", [station.image_for("arm64")]])}
    calls = []

    def respond(command, env):
        assert SECRET not in env.values() and "AG_QA_X86_TCG" not in env
        calls.append(command)
        return replies[command[1] if command[0] == "docker" else command[0]]

    monkeypatch.setattr(station, "run", respond)
    return replies, calls


def test_default_mode_checks_only_and_offline_mode_skips_host(tmp_path, machine, monkeypatch):
    _, calls = machine
    monkeypatch.setattr(station, "rehearse", lambda *a: pytest.fail("trial not requested"))
    args = SimpleNamespace(archive=tmp_path / NAME, edition="standard", verify_only=True, rehearse=None, prepare_qa=None)
    assert station.execute(args)["action"] == "verify" and not calls
    args.verify_only = False
    status = station.execute(args)
    assert status["action"] == "preflight" and status["ok"]
    assert not any(status[key] for key in ("services_started", "production_approved", "rehearsal_passed"))
    assert [c[1] for c in calls if c[0] == "docker"] == ["info", "ps", "image"]
    assert ["docker", "ps", "--all", "--quiet"] in calls
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("tool,answer,code", [
    ("node", "v24.14.0", "tools"), ("node", "v26.3.0-rc.1", "tools"),
    ("ps", "stopped-or-running-id", "station"), ("info", "linux/x86_64", "engine"),
    ("image", '["linux","arm64",["wrong"]]', "grader"), ("image", "invalid", "grader"),
])
def test_bad_host_never_rehearses(tmp_path, machine, tool, answer, code):
    machine[0][tool] = answer
    with pytest.raises(station.Stop, match=code):
        station.check_station(TARGET, (tmp_path,))


def test_os_mismatch_operational_data_and_busy_ports_are_left_alone(tmp_path, machine, monkeypatch):
    with pytest.raises(station.Stop, match="target"):
        station.check_station("ubuntu-amd64", ())
    marker = tmp_path / "pilot.csv"
    marker.write_text(SECRET)
    with pytest.raises(station.Stop, match="station"):
        station.check_station(TARGET, (tmp_path / "media",))
    assert marker.read_text() == SECRET
    monkeypatch.setattr(station, "exclusive_rehearsal", lambda: (_ for _ in ()).throw(OSError(SECRET)))
    with pytest.raises(station.Stop, match="ports"):
        station.check_station(TARGET, ())
    assert not machine[1]


def test_root_and_nonlocal_engine_blocked_before_trial(tmp_path, machine, monkeypatch, capsys):
    def remote(env):
        raise ValueError(SECRET)

    monkeypatch.setattr(station.host, "local_engine", remote)
    args = ["--archive", str(tmp_path / NAME), "--edition", "standard", "--rehearse", str(tmp_path / SECRET), "--json"]
    for code in ("engine", "python"):
        assert station.main(args) == 1
        captured = capsys.readouterr()
        assert SECRET not in captured.out + captured.err and json.loads(captured.out)["code"] == code
        monkeypatch.setattr(station.os, "getuid", lambda: 0)
        monkeypatch.setattr(station.os, "geteuid", lambda: 0)
    assert not [cmd for cmd in machine[1] if cmd[0] == "docker"]
    assert not list(tmp_path.iterdir())


def test_existing_or_aliased_output_never_runs(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media, previous = root / "source", root / "previous"
    media.mkdir()
    previous.mkdir()
    (previous / "rehearsal.json").write_text(SECRET)
    alias = root / "alias"
    alias.symlink_to(previous, target_is_directory=True)
    monkeypatch.setattr(station.subprocess, "run", lambda *a, **kw: pytest.fail("trial must not start"))
    for output in (previous, media / "new", alias / "new"):
        with pytest.raises(station.Stop, match="output"):
            station.rehearse(output, media / NAME, {}, "standard", TARGET, {})
    assert (previous / "rehearsal.json").read_text() == SECRET


@pytest.mark.parametrize("result", ["pass", "trial", "restore", "receipt"])
def test_private_stage_atomic_result_and_redaction(tmp_path, monkeypatch, capsys, result):
    root = tmp_path.resolve()
    tools, output = root / "tools", root / "new"
    tools.mkdir()
    work = []
    data = sample()
    kit = "Autograde-Compact-standard-ubuntu-arm64.zip"
    members = {station.SETUP: b"setup", station.OPERATE: b"operate", kit: b"kit"}

    def child(cmd, *, cwd, env, stdin, stdout, stderr):
        work.append(cwd)
        assert [env["HOME"], env["TMPDIR"]] == [str(cwd)] * 2
        assert cmd[1:4] == ["-IB", station.TRIAL, "--release"] and cmd[4] == "54"
        assert stdin == stdout == subprocess.DEVNULL and stderr == subprocess.PIPE
        assert cmd[cmd.index("--sha256") + 1] == station.release.SETUP_PIN
        assert cmd[cmd.index("--operations-sha256") + 1] == station.release.OPERATIONS_PIN
        assert (cwd / "kits" / kit).read_bytes() == members[kit]
        assert all((cwd / name).read_bytes() == members[name] for name in (station.SETUP, station.OPERATE))
        assert not output.exists()
        if result == "receipt":
            data.update(password=SECRET)
        cmd[-1].write_text(json.dumps(data))
        log = "standard · same-path replacement" if result == "restore" else ""
        return subprocess.CompletedProcess(cmd, int(result in ("trial", "restore")), b"", (log + SECRET).encode())

    monkeypatch.setattr(station.subprocess, "run", child)
    args = output, tools / NAME, members, "standard", TARGET, {}
    if result == "pass":
        assert station.rehearse(*args) == data
        report = output / "rehearsal.json"
        page = output / "RESULT.html"
        assert set(output.iterdir()) == {report, page} and json.loads(report.read_bytes()) == data
        assert page.read_bytes() == station.render_summary(data) and SECRET not in page.read_text()
        assert page.stat().st_mode & 0o077 == 0
        assert output.stat().st_mode & 0o077 == report.stat().st_mode & 0o077 == 0
    else:
        with pytest.raises(station.Stop, match=result):
            station.rehearse(*args)
        assert not output.exists()
    assert len(work) == 1 and not work[0].exists()
    assert not list(root.glob(".ag-receive-*"))
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err
