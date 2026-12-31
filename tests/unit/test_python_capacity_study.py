"""Single-file institution study. Never run students or install anything in unit tests."""
import hashlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
from types import SimpleNamespace
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
build = runpy.run_path(str(SCRIPTS / "build_python_acceptance.py"))["build"]
sample = runpy.run_path(str(Path(__file__).with_name("test_python_capacity_review.py")))["sample"]
IMAGE = "school.example.edu/grade/python@sha256:" + "c" * 64


def test_companion_is_deterministic_and_uses_standalone_runner(tmp_path):
    runner, first, second = [tmp_path / (n + ".pyz") for n in ("runner", "first", "second")]
    standard = build(runner)
    info = build(first, capacity_study=True)
    assert info["runner_sha256"] == standard["sha256"]
    assert build(second, capacity_study=True)["sha256"] == info["sha256"]
    with zipfile.ZipFile(first) as archive:
        assert archive.read("check-python-capacity.pyz") == runner.read_bytes()
        assert set(archive.namelist()) == {"__main__.py", "check-python-capacity.pyz", "python_capacity_review.py",
                                           "classroom_trial.py", "python_web_rehearsal.py", "ubuntu_rehearsal_report.py"}
    assert "--compare" in subprocess.check_output([sys.executable, "-IB", first, "--help"], text=True)
    with pytest.raises(ValueError):
        build(first, capacity_study=True)


@pytest.mark.parametrize("args", [
    ["--students", "19"], ["--students", "61"], ["--compare", "4", "4"],
    ["--compare", "0", "4"], ["--compare", "4", "17"], ["--image", "tag:latest"],
    ["--target-seconds", "0"], ["--target-seconds", "361"], ["--target-seconds", "1.5"],
])
def test_study_rejects_invalid_inputs_before_writing(tmp_path, args):
    archive, output = tmp_path / "check.pyz", tmp_path / "results"
    build(archive, capacity_study=True)
    reply = subprocess.run([sys.executable, "-IB", archive, "--image", IMAGE, "--kit", "missing",
                            "--output", output, "--students", "60", *args], capture_output=True)
    assert reply.returncode == 2 and b"Traceback" not in reply.stderr and not output.exists()


@pytest.fixture
def fake_host(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    study = runpy.run_path(str(SCRIPTS / "python_capacity_study.py"))["study"]
    kit = tmp_path / "server.tar.gz"
    with tarfile.open(kit, "w:gz") as archive:
        for host in ("macos", "ubuntu"):
            template = dict(platform=host, deployment="institution", http_server="uvicorn-asgi",
                            worker_count=4, instructor_assignment_languages="python",
                            runner_image="PLACEHOLDER", web_url="https://classroom.example.edu")
            data = json.dumps(template).encode()
            name = f"Autograde-Institution-Python/source/config/deployment/institution-{host}.example.json"
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    sha = hashlib.sha256(kit.read_bytes()).hexdigest()
    monkeypatch.setitem(study.__globals__["SERVERS"], "test", sha)
    args = SimpleNamespace(kit=kit, compare=[4, 8], route="both", students=21, target_seconds=15,
                           image=IMAGE, output=tmp_path / "class results")
    state = SimpleNamespace(args=args, study=study, calls=[], fault=None)

    def fake(cmd, env):
        assert "--phases" in cmd and cmd[1] == "-ISB"
        assert Path(cmd[cmd.index("--kit")+1]).read_bytes() == kit.read_bytes()
        assert cmd[cmd.index("--sha256")+1] == sha
        web = "--web-class-size" in cmd
        count = int(cmd[cmd.index("--workers")+1])
        state.calls.append((web, count))
        if state.fault == "failed" and len(state.calls) == 2:
            return SimpleNamespace(returncode=1)
        report = sample(count, web=web)
        report.update(kit_sha256=sha, runner_sha256=hashlib.sha256(b"runner").hexdigest())
        if state.fault in ("kit_sha256", "runner_sha256", "image_sha256"):
            report[state.fault] = "d"*64
        if state.fault == "workers":
            report["runs"][0]["web_capacity"]["workers"] = 1
        Path(cmd[cmd.index("--report")+1]).write_text(json.dumps(report))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", fake)
    return state


@pytest.mark.parametrize("route, expected", [
    ("web", [(True, 4), (True, 8)]), ("ide", [(False, 8), (False, 4)]),
    ("both", [(True, 4), (True, 8), (False, 8), (False, 4)]),
])
def test_real_report_and_new_example_profiles_only(fake_host, route, expected):
    f = fake_host
    f.args.route = route
    f.study(f.args, b"runner")
    assert f.calls == expected
    output = f.args.output
    html = (output / "START.html").read_text()
    assert "채점 작업자 4개와 8개" in html and IMAGE not in html
    assert "P95 15초 이내" in html
    for n in (4, 8):
        profile = json.loads((output / f"workers-{n}.example.json").read_bytes())
        assert profile["worker_count"] == n and profile["runner_image"] == "PLACEHOLDER"
    with pytest.raises(FileExistsError):
        f.study(f.args, b"runner")
    assert f.calls == expected


@pytest.mark.parametrize("fault", ["workers", "runner_sha256", "image_sha256", "kit_sha256", "failed"])
def test_stop_before_writing_recommendations_on_partial_or_other_run(fake_host, fault):
    f = fake_host
    f.fault = fault
    with pytest.raises(ValueError):
        f.study(f.args, b"runner")
    assert len(f.calls) == (2 if fault == "failed" else 1)
    assert not (f.args.output / "START.html").exists()
    assert not list(f.args.output.glob("*.example.json"))


def test_kit_mismatch_fails_before_any_install(fake_host):
    f = fake_host
    f.args.kit.write_bytes(b"changed")
    with pytest.raises(ValueError, match="R10.42"):
        f.study(f.args, b"runner")
    assert not f.calls and not f.args.output.exists()


@pytest.fixture
def current(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return runpy.run_path(str(SCRIPTS / 'python_capacity_study.py'))


@pytest.mark.parametrize("edition", ["google", "standard"])
def test_verified_carrier_uses_only_the_selected_edition_and_local_grader(tmp_path, current, monkeypatch, edition):
    builder = runpy.run_path(str(SCRIPTS / "build_ubuntu_classroom.py"))
    assert current["CARRIER_PIN"] == builder["RELEASES"]["R10.49.17"]
    assert len(current["CURRENT"]) == 2
    assert set(current["FEEDBACK_KITS"].values()) == {
        f"R10.49.{version} · {label}" for version in (13, 14, 15, 16, 17) for label in ("표준판", "Google 선택판")
    }
    server, grader = b"selected server", b"local image checker"
    monkeypatch.setitem(current["CURRENT"], hashlib.sha256(server).hexdigest(),
                        "R10.49.17 · " + current['LABELS'][edition])
    monkeypatch.setitem(current["host"].GRADERS, "arm64", hashlib.sha256(grader).hexdigest())
    path = tmp_path / current["CARRIER"]
    with zipfile.ZipFile(path, "w") as archive:
        for label in ("standard", "google"):
            archive.writestr(label + "/" + current["host"].KIT, server)
        archive.writestr("arm64/Autograde-Python-Grader-linux-arm64.pyz", grader)
    load = current["_component"]
    monkeypatch.setitem(load.__globals__, "CARRIER_PIN", hashlib.sha256(path.read_bytes()).hexdigest())
    assert load(path, edition, "arm64") == (server, grader)
    with pytest.raises(ValueError):
        load(path, "google" if edition == "standard" else "standard", "arm64")
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="기관 ZIP"):
        load(path, edition, "arm64")


@pytest.mark.parametrize("missing", [None, "guidance", "restore", "retry_stages", "web_results_scope"])
def test_current_records_need_all_classroom_checks(tmp_path, current, missing):
    report = sample(4, students=20)
    digest = next(iter(current["CURRENT"]))
    runner = current["web"].CHECKER
    report.update(kit_sha256=digest, runner_sha256=runner)
    run = report["runs"][0]
    run["checks"].update(dict.fromkeys(current["rehearsal"].REQUIRED, True))
    m = run["web_capacity"]
    stages = {key: dict(web_429=0, web_busy=0) for key in current["review"].WEB_RETRY_STAGES}
    stages["first"] = m["retries"].copy()
    m.update(retry_stages=stages,
             guidance=dict(messages=20, acknowledged=20, retained=20, other_student_denied=1,
                           stale_denied=1, replay_verified=1),
             restore=dict(verified_latest=20, stale_denied=1, other_student_denied=1,
                          restore_seconds=dict(p95=.2, max=.5)))
    if missing:
        del (m if missing in m else run["checks"])[missing]
    path = tmp_path / "classroom.json"
    path.write_text(json.dumps(report))
    check = current["_evidence"]
    arguments = path, digest, runner, "c"*64, "web", 4, 20
    if missing:
        with pytest.raises(ValueError):
            check(*arguments)
    else:
        assert check(*arguments) == report
        report["runner_sha256"] = "a"*64
        path.write_text(json.dumps(report))
        with pytest.raises(ValueError):
            check(path, digest, "a"*64, "c"*64, "web", 4, 20)


@pytest.mark.parametrize("count", [4, 8])
def test_current_baseline_exercises_installed_default(current, tmp_path, count, monkeypatch):
    runner = tmp_path / "checker.pyz"
    runner.write_bytes(b"checker")
    pin = next(iter(current["CURRENT"]))
    args = SimpleNamespace(output=tmp_path, students=20, image=IMAGE)
    calls = []
    def fake(cmd, *, env):
        calls.append(cmd)
        assert env["DOCKER_HOST"] == "unix:///example"
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(subprocess, "run", fake)
    measure = current["_measure"]
    monkeypatch.setitem(measure.__globals__, "_evidence", lambda *args: True)
    assert measure(runner, tmp_path/"a", pin, args, "web", count, {"DOCKER_HOST": "unix:///example"})
    cmd, = calls
    if count == 4:
        assert "--workers" not in cmd
    else:
        assert cmd[cmd.index("--workers")+1] == "8"
