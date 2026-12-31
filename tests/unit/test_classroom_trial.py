"""End-to-end orchestration with synthetic files, in-process renderer and no real processes or sockets."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call
import zipfile

import pytest

from test_render_python_capacity import synthetic


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
LOCAL = "unix:///tmp/classroom test/docker.sock"
SECRET = "private.invalid"


@pytest.mark.parametrize("release", ["R9.5", "R9.8", "R10.4", "R10.8", "R10.10"])
def test_builder_binds_one_reviewed_pair_and_defaults_to_current(tmp_path, release):
    build = runpy.run_path(str(SCRIPTS / "build_classroom_trial.py"))["build"]
    releases = runpy.run_path(str(SCRIPTS / "render_python_capacity.py"))["RELEASES"]
    expected, = [(tag, kit, runner) for kit, (tag, runner) in releases.items() if tag == release]
    output = tmp_path / "trial.pyz"
    digest = build(output, **({} if release == "R10.10" else {"release": release}))
    if release == "R10.8":
        assert digest == "880552109ad67ccd3790f568b8d0189e7a190282b0ee84740c19c2bfeee5e302"
    if release == "R10.10":
        assert expected[2] == "fbece6d3aa8530a14fd74dec6d450d000a4fdb45a35ec1e0bc15f5be8031b9cb"
        assert digest == "8462cba9ad4d0be693db1407c7b5e6d183f5d425d71ee9b93cbaf9030a410361"
    assert sha256(output.read_bytes()).hexdigest() == digest
    with zipfile.ZipFile(output) as archive:
        assert repr(expected).encode() in archive.read("__main__.py")
    help_page = subprocess.run([sys.executable, "-IB", output, "--help"], check=True,
                               cwd=tmp_path, capture_output=True, timeout=10)
    assert b"--class-size" in help_page.stdout and b"--release" not in help_page.stdout
    with pytest.raises(ValueError):
        build(tmp_path / "unknown.pyz", release="unreviewed")


@pytest.mark.parametrize("change", ["kit", "runner", "launcher"])
def test_table_launcher_rejects_changed_inputs_and_output_before_publication(tmp_path, monkeypatch, change):
    build = runpy.run_path(str(SCRIPTS / "build_classroom_trial.py"))["build"]
    if change == "launcher":
        render = build.__globals__["_table_renderer"]
        monkeypatch.setitem(build.__globals__, "_table_renderer", lambda *args: render(*args) + b"\n")
    else:
        read = runpy.run_path

        def changed(path, *args, **kwargs):
            result = read(path, *args, **kwargs)
            if Path(path).name == "render_python_capacity.py":
                entries = result["RELEASES"]
                kit, = (key for key, pair in entries.items() if pair[0] == "R10.10")
                tag, runner = entries.pop(kit)
                if change == "kit":
                    kit = "0" * 64
                else:
                    runner = "0" * 64
                entries[kit] = tag, runner
            return result

        monkeypatch.setattr(runpy, "run_path", changed)
    target = tmp_path / "new" / "classroom.pyz"
    with pytest.raises(ValueError, match="release pin"):
        build(target, release="R10.10")
    assert not target.parent.exists()


@pytest.fixture
def trial(tmp_path, monkeypatch):
    """Redirect every host interaction, including discovery and the CLI's process-wide umask."""
    spec = importlib.util.spec_from_file_location("trial", SCRIPTS / "classroom_trial.py")
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    monkeypatch.chdir(tmp_path)
    temp = tmp_path / "임시 공간"
    temp.mkdir()

    def temporary_directory(**options):
        options.setdefault("dir", temp)
        return tempfile.TemporaryDirectory(**options)

    def node_version(command, **kwargs):
        assert command == ["node", "--version"]
        assert kwargs["env"]["DOCKER_HOST"] == LOCAL and "DOCKER_CONTEXT" not in kwargs["env"]
        return "v26.13.0\n"

    app.tempfile = SimpleNamespace(TemporaryDirectory=temporary_directory, mkdtemp=tempfile.mkdtemp)
    app.importlib = SimpleNamespace(util=SimpleNamespace(find_spec=Mock(return_value=object())))
    app.sys = SimpleNamespace(executable=sys.executable, platform="darwin", version_info=(3, 12, 7))
    app.os = SimpleNamespace(environ={"DOCKER_HOST": LOCAL}, path=os.path, umask=Mock(), geteuid=lambda: 501)
    app.platform = SimpleNamespace(machine=lambda: "arm64", freedesktop_os_release=lambda: {
        "ID": "ubuntu", "VERSION_ID": "24.04", "PRETTY_NAME": "Ubuntu 24.04.5 LTS"})
    app.shutil = SimpleNamespace(which=lambda program: "/tools/" + program, copyfile=shutil.copyfile)
    app.socket = MagicMock()
    app.subprocess = SimpleNamespace(
        run=Mock(side_effect=AssertionError("unexpected child process")),
        check_output=Mock(side_effect=node_version),
        DEVNULL=subprocess.DEVNULL, SubprocessError=subprocess.SubprocessError,
    )
    package = tmp_path / "시험 도구"
    package.mkdir()
    tool = package / "trial.pyz"
    with zipfile.ZipFile(tool, "x") as z:
        z.write(SCRIPTS / "classroom_trial.py", "__main__.py")
        z.write(SCRIPTS / "render_python_capacity.py", "render_python_capacity.py")
        z.writestr("../unrelated.txt", b"never extract")
    with zipfile.ZipFile(package / app.RUNNER, "x") as z:
        z.write(SCRIPTS / "check_python_institution.py", "__main__.py")
        z.writestr("ignored.py", b"unexpected")
    (package / app.KIT).write_bytes(b"synthetic kit")
    app.KIT_SHA = sha256((package / app.KIT).read_bytes()).hexdigest()
    app.RUNNER_SHA = sha256((package / app.RUNNER).read_bytes()).hexdigest()
    for arch in ("arm64", "amd64"):
        body = b"synthetic grader " + arch.encode()
        (package / f"Autograde-Python-Grader-linux-{arch}.pyz").write_bytes(body)
        app.GRADERS[arch] = sha256(body).hexdigest()
    app.tool = tool

    def invoke(*args):
        argv = [str(tool), *map(str, args)]
        monkeypatch.setattr(sys, "argv", argv)
        app.sys.argv = argv
        app.sys.stderr = sys.stderr
        return app.main()

    app.invoke = invoke
    yield app
    assert not list(temp.iterdir())


def grader_result(app, arch="arm64", status="reused"):
    pin = app.IMAGES[arch]
    return dict(ok=True, arch=arch, probe="ok", status=status, production_approved=False,
                runner_image=f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}")


def completed(body, code=0):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return subprocess.CompletedProcess([], code, stdout=raw, stderr=SECRET.encode())


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_staging_copies_only_verified_local_files_into_a_separate_directory(trial, tmp_path, arch):
    stage = tmp_path / "stage"
    stage.mkdir()
    (trial.tool.parent / "private.env").write_bytes(b"ignore me")
    trial.stage_package(trial.tool, stage, arch)
    assert {p.name for p in stage.iterdir()} == {
        trial.KIT, trial.RUNNER, "grader.pyz", "render_python_capacity.py", "check_python_institution.py"}
    for name in (trial.KIT, trial.RUNNER):
        original = trial.tool.with_name(name)
        assert (stage / name).read_bytes() == original.read_bytes() and not original.samefile(stage / name)
    assert (stage / "grader.pyz").read_bytes() == b"synthetic grader " + arch.encode()
    for module in ("render_python_capacity.py", "check_python_institution.py"):
        assert (stage / module).read_bytes() == (SCRIPTS / module).read_bytes()
    assert not (tmp_path / "unrelated.txt").exists()


@pytest.mark.parametrize("name", ["Autograde-Python-Grader-linux-arm64.pyz", "Autograde-Check.pyz",
                                  "Autograde-Institution-Python.tar.gz"])
@pytest.mark.parametrize("fault", ["missing", "tampered", "empty", "linked"])
def test_untrusted_input_aborts_before_docker_or_other_children(trial, tmp_path, monkeypatch, name, fault):
    item = trial.tool.with_name(name)
    if fault == "missing":
        item.unlink()
    elif fault == "linked":
        # Model a linked input even on Windows accounts without symlink creation rights.
        original = Path.is_symlink
        monkeypatch.setattr(Path, "is_symlink", lambda p: p == item or original(p))
    else:
        item.write_bytes(b"" if fault == "empty" else b"changed")
    assert trial.invoke("--install-grader", "--output", "out") == 1
    assert not (tmp_path / "out").exists()
    trial.socket.socket.assert_not_called()
    trial.subprocess.run.assert_not_called()


def test_verification_only_never_probes_environment_or_executes_a_source_file(trial, tmp_path):
    trial.shutil.which = lambda _: pytest.fail("queried local tools")
    trial.subprocess.run.side_effect = None
    assert trial.invoke("--verify-only", "--output", "out") == 0
    assert not (tmp_path / "out").exists()
    trial.socket.socket.assert_not_called()
    trial.subprocess.check_output.assert_not_called()
    trial.importlib.util.find_spec.assert_not_called()
    args, kwargs = trial.subprocess.run.call_args
    exe, flags, staged, mode = args[0]
    assert (exe, flags, mode) == (sys.executable, "-ISB", "--verify-only")
    assert kwargs["check"] is True and staged.name == "grader.pyz"
    assert staged.parent != trial.tool.parent and not staged.exists()


def test_verification_failure_is_not_reported_as_success(trial, tmp_path, capsys):
    trial.subprocess.run.side_effect = subprocess.CalledProcessError(1, SECRET)
    assert trial.invoke("--verify-only") == 1
    trial.socket.socket.assert_not_called()
    assert not list(tmp_path.glob("Autograde-Trial-*"))
    output = capsys.readouterr()
    assert output.err and SECRET not in output.err


def test_tampering_during_staging_rechecks_the_private_copy(trial, tmp_path):
    def modified_copy(source, dest):
        shutil.copyfile(source, dest)
        if dest.name == trial.RUNNER:
            with dest.open("ab") as stream:
                stream.write(b"changed")

    trial.shutil.copyfile = modified_copy
    assert trial.invoke("--verify-only") == 1
    trial.subprocess.run.assert_not_called()
    assert trial.digest(trial.tool.with_name(trial.RUNNER)) == trial.RUNNER_SHA


@pytest.mark.parametrize("args", [("--install",), ("--install-grader", "--verify-only"),
                                   ("--class-size", "19"), ("--class-size", "61")])
def test_invalid_invocations_do_not_start_preparation(trial, args):
    with pytest.raises(SystemExit) as exc:
        trial.invoke(*args)
    assert exc.value.code == 2
    trial.subprocess.run.assert_not_called()


@pytest.mark.parametrize("fault", ["root", "platform", "distro", "arch", "python", "tool", "port", "remote", "context"])
def test_host_failures_stop_before_installation(trial, tmp_path, fault, capsys):
    if fault == "root":
        trial.os.geteuid = lambda: 0
    elif fault == "platform":
        trial.sys.platform = "win32"
    elif fault == "distro":
        trial.sys.platform = "linux"
        trial.platform.freedesktop_os_release = lambda: {"PRETTY_NAME": "Ubuntu 22.04.5 LTS"}
    elif fault == "arch":
        trial.platform.machine = lambda: "unknown"
    elif fault == "python":
        trial.sys.version_info = (3, 11, 9)
    elif fault == "tool":
        trial.shutil.which = lambda name: None if name == "nginx" else name
    elif fault == "port":
        trial.socket.socket.return_value.__enter__.return_value.bind.side_effect = OSError(SECRET)
    elif fault == "remote":
        trial.os.environ["DOCKER_HOST"] = "ssh://" + SECRET
    elif fault == "context":
        trial.os.environ["DOCKER_CONTEXT"] = "custom"
        trial.subprocess.check_output.side_effect = subprocess.TimeoutExpired(SECRET, 15)
    assert trial.invoke("--install-grader", "--output", "out") == 1
    assert SECRET not in capsys.readouterr().err
    assert not (tmp_path / "out").exists()
    trial.subprocess.run.assert_not_called()


def test_local_context_wins_and_is_pinned_for_children_without_mutating_parent(trial):
    parent = {"DOCKER_HOST": "tcp://" + SECRET, "DOCKER_CONTEXT": "teaching"}
    trial.os.environ = parent.copy()
    trial.subprocess.check_output.side_effect = [LOCAL + "\n"]
    assert trial.local_environment() == {"DOCKER_HOST": LOCAL}
    assert trial.os.environ == parent
    assert trial.subprocess.check_output.call_args.args[0][:3] == ["docker", "context", "inspect"]
    bind = trial.socket.socket.return_value.__enter__.return_value.bind
    assert bind.call_args_list == [call(("127.0.0.1", port)) for port in (18080, 18081, 18082)]


@pytest.mark.parametrize("version", ["v24.15.0\n", "v24.18.1\n", "v26.0.0\n", "v26.13.1\n"])
def test_supported_stable_node_and_python_tools_leave_no_probe_files(trial, tmp_path, version):
    trial.subprocess.check_output.side_effect = [version]
    parent = tmp_path / "결과 저장"
    parent.mkdir()
    trial.check_tools(parent / "new", trial.os.environ)
    trial.subprocess.check_output.assert_called_once_with(
        ["node", "--version"], env=trial.os.environ, stderr=subprocess.DEVNULL, timeout=10, text=True)
    assert {c.args[0] for c in trial.importlib.util.find_spec.call_args_list} == {"venv", "ensurepip"}
    assert not list(parent.iterdir())
    trial.subprocess.run.assert_not_called()


@pytest.mark.parametrize("reply", [
    "v22.19.0", "v24.14.99", "v24.15.0-rc.1", "v25.1.0", "v26.0.0-nightly", "v27.0.0",
    "v26", "v26.0", "v26.0.1\n" + SECRET, "", subprocess.TimeoutExpired(SECRET, 10),
    subprocess.CalledProcessError(1, SECRET, stderr=SECRET.encode()),
])
def test_node_failure_stops_before_image_install_and_results(trial, tmp_path, capsys, reply):
    trial.subprocess.check_output.side_effect = [reply]
    assert trial.invoke("--install-grader", "--output", "result") == 1
    trial.subprocess.run.assert_not_called()
    assert not (tmp_path / "result").exists() and not list(tmp_path.glob(".autograde-write-*"))
    output = capsys.readouterr()
    assert "Node.js" in output.err and SECRET not in output.out + output.err


@pytest.mark.parametrize("missing", ["venv", "ensurepip"])
def test_missing_python_module_stops_before_install_and_default_output(trial, tmp_path, capsys, missing):
    trial.importlib.util.find_spec.side_effect = lambda name: None if name == missing else object()
    assert trial.invoke("--install-grader") == 1
    trial.subprocess.run.assert_not_called()
    assert missing in capsys.readouterr().err
    assert not list(tmp_path.glob("Autograde-Trial-*")) and not list(tmp_path.glob(".autograde-write-*"))


@pytest.mark.parametrize("explicit", [True, False])
def test_unwritable_results_parent_stops_before_install_and_removes_probe(
        trial, tmp_path, monkeypatch, capsys, explicit):
    parent = tmp_path / "별도 폴더" if explicit else tmp_path
    parent.mkdir(exist_ok=True)
    args = ("--output", parent / "new") if explicit else ()
    original = Path.write_bytes
    probes = []

    def write(path, data):
        if path.name == "check" and path.parent.name.startswith(".autograde-write-"):
            probes.append(path)
            raise PermissionError(SECRET)
        return original(path, data)

    monkeypatch.setattr(Path, "write_bytes", write)
    before = set(parent.iterdir())
    assert trial.invoke("--install-grader", *args) == 1
    trial.subprocess.run.assert_not_called()
    assert len(probes) == 1 and probes[0].parent.parent.resolve() == parent.resolve()
    assert set(parent.iterdir()) == before
    output = capsys.readouterr()
    assert "쓰기 권한" in output.err and SECRET not in output.out + output.err


@pytest.mark.parametrize("patch", [
    {"ok": 1}, {"status": "installed"}, {"status": "unknown"}, {"production_approved": True},
    {"arch": "amd64"}, {"runner_image": "private.invalid:latest"}, {"probe": "failed"},
])
def test_prepare_denies_ambiguous_or_unapproved_image_results(trial, tmp_path, patch):
    trial.subprocess.run.side_effect = [completed({**grader_result(trial), **patch})]
    with pytest.raises(trial.Stop):
        trial.prepare(tmp_path, "arm64", False, trial.os.environ)
    trial.subprocess.run.assert_called_once_with(
        [sys.executable, "-ISB", tmp_path / "grader.pyz", "--check", "--json"],
        env=trial.os.environ, capture_output=True, timeout=420)


@pytest.mark.parametrize("reply", [
    completed({"ok": False, "error": "missing", "message": SECRET}, 1),
    completed({"ok": False, "error": "unexpected", "message": SECRET}, 1),
    completed({"ok": True}, 1), completed(b"not JSON"), completed([]),
    subprocess.TimeoutExpired(SECRET, 420),
])
def test_prepare_error_leaves_no_empty_results_or_raw_child_messages(trial, tmp_path, reply, capsys):
    trial.subprocess.run.side_effect = [reply]
    assert trial.invoke() == 1
    assert not list(tmp_path.glob("Autograde-Trial-*"))
    output = capsys.readouterr()
    assert output.err and SECRET not in output.err + output.out and "Traceback" not in output.err
    if isinstance(reply, subprocess.CompletedProcess) and b"missing" in reply.stdout:
        assert "--install-grader" in output.err


def fake_children(trial, *, arch="arm64", size=40, install=False, fault=None):
    """Simulate the two trusted child processes but exercise the actual packaged report renderer."""
    answer = grader_result(trial, arch, "installed" if install else "reused")
    stages = []

    def run(argv, *, env, **kwargs):
        assert env == {"DOCKER_HOST": LOCAL} and argv[0] == sys.executable
        stage = argv[2].parent
        assert stage != trial.tool.parent and stage.is_dir()
        if not stages:
            assert argv[1:] == ["-ISB", stage / "grader.pyz", "--install" if install else "--check", "--json"]
            assert (stage / "grader.pyz").read_bytes() == b"synthetic grader " + arch.encode()
            stages.append(stage)
            return completed(answer)
        assert stages == [stage]
        stages.append(stage)
        report = argv[-1]
        assert not report.exists() and report.name == "class.json" and report.parent.is_dir()
        assert argv[1:] == ["-IB", stage / trial.RUNNER, "--kit", stage / trial.KIT, "--sha256", trial.KIT_SHA,
                           "--image", answer["runner_image"], "--class-size", str(size), "--report", report]
        if fault == "missing":
            return completed({})
        data = synthetic(size + 1 if fault == "size" else size)
        if arch == "amd64":
            data.update(os="Ubuntu 24.04.5 LTS", arch="x86_64", image_platform="linux/amd64")
        data.update(kit_sha256=trial.KIT_SHA, runner_sha256=trial.RUNNER_SHA, image_sha256=trial.IMAGES[arch])
        if fault in ("image", "runner", "kit"):
            data[fault + "_sha256"] = "f" * 64
        if fault == "partial":
            data["runs"][0]["checks"]["capacity"] = False
        report.write_text(json.dumps(data))
        return completed({}, int(fault == "failed"))

    trial.subprocess.run.side_effect = run
    return stages


@pytest.mark.parametrize("machine,arch,install,size", [
    ("arm64", "arm64", False, 40), ("aarch64", "arm64", True, 20), ("x86_64", "amd64", True, 60),
])
def test_orchestration_stages_executes_and_renders_only_fresh_results(trial, tmp_path, machine, arch, install, size):
    trial.platform.machine = lambda: machine
    if machine != "arm64":
        trial.sys.platform = "linux"
    stages = fake_children(trial, arch=arch, size=size, install=install)
    if install:
        folder = tmp_path / "새 결과"
        assert trial.invoke("--class-size", size, "--install-grader", "--output", folder) == 0
    else:
        assert trial.invoke() == 0
        folder, = tmp_path.glob("Autograde-Trial-*")
    assert len(stages) == 2 and not stages[0].exists()
    assert {p.name for p in folder.iterdir()} == {"class.json", "class.html"}
    assert f"모의 학생 {size}명" in (folder / "class.html").read_text(encoding="utf-8")
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    assert trial.invoke("--install-grader", "--output", folder) == 1
    assert trial.subprocess.run.call_count == 2
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_automatic_repeat_creates_distinct_results_without_changing_the_first(trial, tmp_path):
    fake_children(trial)
    assert trial.invoke() == 0
    first, = tmp_path.glob("Autograde-Trial-*")
    before = {p.name: p.read_bytes() for p in first.iterdir()}
    fake_children(trial, size=21)
    assert trial.invoke("--class-size", "21") == 0
    second, = set(tmp_path.glob("Autograde-Trial-*")) - {first}
    assert "모의 학생 21명" in (second / "class.html").read_text(encoding="utf-8")
    assert {p.name: p.read_bytes() for p in first.iterdir()} == before


@pytest.mark.parametrize("fault", ["file", "empty-folder", "missing-parent"])
def test_output_preflight_blocks_invalid_paths_before_any_install(trial, tmp_path, fault):
    target = tmp_path / "results"
    if fault == "file":
        target.write_bytes(b"previous")
    elif fault == "empty-folder":
        target.mkdir()
    else:
        target = target / "subfolder"
    assert trial.invoke("--output", target, "--install-grader") == 1
    trial.subprocess.run.assert_not_called()
    trial.socket.socket.assert_not_called()


@pytest.mark.parametrize("fault", ["failed", "missing", "partial", "image", "size", "runner", "kit"])
def test_runner_failure_or_unrelated_report_never_produces_success_html(trial, tmp_path, capsys, fault):
    fake_children(trial, fault=fault)
    target = tmp_path / "results"
    assert trial.invoke("--output", target) == 1
    assert not (target / "class.html").exists()
    assert (target / "class.json").exists() is (fault != "missing")
    output = capsys.readouterr()
    assert "3/3" not in output.out and output.err
