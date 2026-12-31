"""Check the one-command handoff without starting real servers."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytest.importorskip("tomllib")
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import python_web_rehearsal as web
finally:
    sys.path.pop(0)
build = runpy.run_path(str(ROOT / "scripts/build_python_acceptance.py"))["build"]
sample = runpy.run_path(str(Path(__file__).with_name("test_python_capacity_review.py")))["sample"]


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.chdir(root)
    path = root / "Web-Class.pyz"
    receipt = build(path, web_rehearsal=True)
    assert receipt["runner_sha256"] == web.CHECKER
    with zipfile.ZipFile(path) as archive:
        data = archive.read(web.NAME)
        assert hashlib.sha256(data).hexdigest() == web.CHECKER
        assert "errors.json" not in archive.namelist()
    return path


def test_portable_reproducible_and_no_implicit_start(launcher):
    other = launcher.with_name("copy.pyz")
    build(other, web_rehearsal=True)
    assert other.read_bytes() == launcher.read_bytes()
    with pytest.raises(ValueError):
        build(launcher, capacity_study=True, web_rehearsal=True)
    for args in ([], ["--run", "--verify-only"], ["--verify-only"], ["--help"]):
        result = subprocess.run([sys.executable, "-ISB", launcher, *args], capture_output=True, timeout=10)
        assert (result.returncode == 0) == (args == ["--help"])
        assert b"Traceback" not in result.stderr
    assert not list(launcher.parent.glob("Autograde-Web-*"))


@pytest.mark.parametrize("fault", ["symlink", "corrupt", "checker", "ok"])
def test_integrity_before_any_host_access(launcher, fault, monkeypatch):
    monkeypatch.setattr(web.host, "local_environment", lambda: pytest.fail("accessed host"))
    path = launcher.with_name(web.host.KIT)
    if fault == "symlink":
        path.symlink_to(launcher)
    else:
        path.write_bytes(b"test")
    if fault in ("checker", "ok"):
        monkeypatch.setattr(web, "EDITIONS", {hashlib.sha256(b"test").hexdigest(): "표준판"})
    if fault == "checker":
        monkeypatch.setattr(web, "CHECKER", "0" * 64)
    if fault == "ok":
        assert web.run(launcher, True) == 0
    else:
        with pytest.raises(web.host.Stop):
            web.run(launcher, False)
    assert not list(launcher.parent.glob("Autograde-Web-*"))


@pytest.mark.parametrize("outcome", ["pass", "failure", "missing-stage", "missing-output", "wrong-kit", "wrong-runner"])
def test_report_is_bound_to_this_run_only(launcher, monkeypatch, outcome):
    sample_bytes = b"fixture"
    kit = hashlib.sha256(sample_bytes).hexdigest()
    launcher.with_name(web.host.KIT).write_bytes(sample_bytes)
    monkeypatch.setattr(web, "EDITIONS", {kit: "표준판"})
    monkeypatch.setattr(web.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(web.sys, "platform", "darwin")
    monkeypatch.setattr(web.host, "local_environment", lambda: {"DOCKER_HOST": "unix:///tmp/mock"})
    monkeypatch.setattr(web.host, "check_tools", lambda path, env: None)
    record = sample(8, students=20)
    record.update(kit_sha256=kit, runner_sha256=web.CHECKER, image_sha256=web.host.IMAGES["arm64"])
    r = record["runs"][0]
    r["checks"].update(dict.fromkeys(web.report.REQUIRED, True))
    m = r["web_capacity"]
    m["retries"] = {"web_429": 0, "web_busy": 0}
    if outcome != "missing-stage":
        m["retry_stages"] = dict.fromkeys(web.report.capacity.WEB_RETRY_STAGES, m["retries"])
    if outcome.startswith("wrong-"):
        record[outcome.split("-")[1] + "_sha256"] = "0" * 64
    if outcome == "failure":
        record.update(passed=False, failed_stage="ports", guidance="private-message")

    def execute(command, env):
        assert env["DOCKER_HOST"].startswith("unix:")
        assert command[-7:-2] == ["--web-class-size", "20", "--workers", "8", "--phases"]
        assert command[-2] == "--report"
        assert web.host.IMAGES["arm64"] in command[command.index("--image") + 1]
        if outcome != "missing-output":
            command[-1].write_text(json.dumps(record))
        return SimpleNamespace(returncode=int(outcome == "failure"))

    monkeypatch.setattr(web.subprocess, "run", execute)
    for _ in range(2):
        assert web.run(launcher, False) == int(outcome != "pass")
    results = list(launcher.parent.glob("Autograde-Web-*/classroom-20.html"))
    assert len(results) == 2
    for result in results:
        html = result.read_text()
        assert ("모의 수업 통과" in html) == (outcome == "pass")
        assert ("18080~18082" in html) == (outcome == "failure")
        assert "private-message" not in html


@pytest.fixture
def pair(launcher, monkeypatch):
    old, new = b"old institution mock", b"candidate institution mock"
    previous, kit = (hashlib.sha256(k).hexdigest() for k in (old, new))
    old_path = launcher.parent / "previous" / web.host.KIT
    old_path.parent.mkdir()
    old_path.write_bytes(old)
    launcher.with_name(web.host.KIT).write_bytes(new)
    monkeypatch.setattr(web, "EDITIONS", {kit: "R10.49.3-u1 · 표준판"})
    checker = runpy.run_path(str(ROOT / "scripts/check_python_institution.py"))
    checker["CASE_UPDATES"] = {previous: kit}
    monkeypatch.setattr(web.runpy, "run_path", lambda name: checker)
    return launcher, previous, kit, checker


@pytest.mark.parametrize("fault", ("ok", "absent", "mixed", "symlink", "bad-current"))
def test_pairing_happens_before_any_services_or_results(pair, monkeypatch, fault):
    launcher, previous, kit, checker = pair
    monkeypatch.setattr(web.host, "local_environment", lambda: pytest.fail("started services"))
    old = launcher.parent / "previous" / web.host.KIT
    if fault == "ok":
        assert web.run(launcher, True, update=True) == 0
    else:
        if fault == "absent":
            old.unlink()
        elif fault == "mixed":
            old.write_bytes(b"other edition")
        elif fault == "symlink":
            moved = old.parent.rename(launcher.parent / "other")
            old.parent.symlink_to(moved, target_is_directory=True)
        else:
            checker["CASE_UPDATES"] = {previous: "not approved"}
        with pytest.raises(web.host.Stop):
            web.run(launcher, False, update=True)
    assert not list(launcher.parent.glob("Autograde-Update-*"))


@pytest.mark.parametrize("fault", ("ok", "missing", "wrong-previous", "wrong-current", "passed-integer",
                                   "lost-probe", "missing-revert", "false-check", "wrong-stage", "nonzero",
                                   "extra-key", "real", "failed", "mixed-events", "other-os"))
def test_update_report_does_not_infer_rollback_from_a_green_install(pair, monkeypatch, fault):
    launcher, previous, kit, checker = pair
    monkeypatch.setattr(web.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(web.sys, "platform", "darwin")
    monkeypatch.setattr(web.host, "local_environment", lambda: {"DOCKER_HOST": "unix:///tmp/mock"})
    monkeypatch.setattr(web.host, "check_tools", lambda path, env: None)
    record = sample(8, students=20)
    fresh = record["runs"][0]
    for key in ("phases", "web_capacity"):
        fresh.pop(key)
        fresh["checks"].pop(key)
    fresh["checks"].pop("worker_count")
    fresh["checks"].update(dict.fromkeys(web.report.REQUIRED, True))
    checks = dict.fromkeys(set(checker["COMMON"]) | checker["SWITCH"].keys() | checker["CASE_REVIEW"].keys()
                           | web.SHARED_CHECKS | web.SWITCH_CHECKS, True)
    upgrade = dict(scenario="upgrade", passed=True, checks=checks, seconds=134)
    record.update(previous_sha256=previous, kit_sha256=kit, runner_sha256=web.CHECKER,
                  image_sha256=web.host.IMAGES["arm64"], runs=[fresh, upgrade])
    if fault == "wrong-previous":
        record["previous_sha256"] = kit
    elif fault == "wrong-current":
        record["kit_sha256"] = previous
    elif fault == "passed-integer":
        upgrade["passed"] = 1
    elif fault == "lost-probe":
        del checks["probe"]
    elif fault == "missing-revert":
        del checks["case_review_rollback"]
    elif fault == "false-check":
        checks["missing_css"] = False
    elif fault == "wrong-stage":
        record["runs"].reverse()
    elif fault == "real":
        record["synthetic"] = False
    elif fault == "extra-key":
        record["secret"] = "private-test-value"
    elif fault == "other-os":
        record["os"] = "other"
    elif fault == "failed":
        record.update(passed=False, failed_stage="ports", guidance="private-test-value")
    elif fault == "mixed-events":
        record["runs"] = [fresh, fresh]

    def execute(command, env):
        assert "--web-class-size" not in command and "--profile" not in command
        assert command[command.index("--previous-sha256") + 1] == previous
        assert command[command.index("--previous") + 1].read_bytes() == b"old institution mock"
        if fault != "missing":
            command[-1].write_text(json.dumps(record))
        return SimpleNamespace(returncode=int(fault in ("nonzero", "failed")))

    monkeypatch.setattr(web.subprocess, "run", execute)
    assert web.run(launcher, False, update=True) == int(fault != "ok")
    result, = launcher.parent.glob("Autograde-Update-*/update.html")
    text = result.read_text()
    assert ("갱신·복귀 시험 통과" in text) == (fault == "ok")
    assert ("복귀 후 답안" in text) == (fault == "ok")
    assert ("18080~18082" in text) == (fault == "failed")
    assert "private-test-value" not in text


def test_feedback_evidence_rejects_missing_duplicate_and_partial_results():
    inst = runpy.run_path(str(ROOT / "scripts/check_python_institution.py"))
    parse = inst["_guidance_record"]
    marker = "WEB_GUIDANCE_METRICS "
    good = dict(messages=20, acknowledged=20, retained=20, other_student_denied=1, stale_denied=1, replay_verified=1)
    one = marker + json.dumps(good)
    assert parse([one], 20) == good
    assert inst["_active_class_stage"](["WEB_CLASS_STAGE guidance"], web=True) == "web_capacity_guidance"
    for lines in ([], [one, one], [one[:-1] + ', "retained":20}'], [marker + "false"], [marker + "{"],
                  [marker + json.dumps({**good, "replay_verified": True})],
                  [marker + json.dumps({**good, "messages": 19})],
                  [marker + json.dumps({**good, "email": "must-not-echo"})]):
        with pytest.raises(inst["Failure"], match="web_capacity_guidance"):
            parse(lines, 20)
    with pytest.raises(inst["Failure"], match="web_capacity_guidance"):
        parse([one], 21)
