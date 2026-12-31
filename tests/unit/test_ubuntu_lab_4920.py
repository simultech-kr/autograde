"""Exercise the shipped CLI and its evidence gates without starting a host daemon."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import package_ubuntu_lab_4920 as pack
    from scripts import ubuntu_lab_4920 as lab
    from scripts import ubuntu_grader_probe_4920 as capacity
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu lab tool requires POSIX")
NOW = datetime.now(timezone.utc)
START = NOW - timedelta(seconds=30)
END = NOW + timedelta(seconds=30)


def proof(edition="standard"):
    spec = lab.common.offline.WEB_RELEASES[lab.RELEASE + "-" + edition]
    return dict(schema="autograde.batch-feedback-check.v2", release=lab.RELEASE, edition=edition,
                mode="run", passed=True, synthetic=True, production_approved=False, workers=8,
                started_utc=NOW.isoformat(), metrics=dict(lab.common.COUNTS),
                kit_sha256=spec.kit, image_sha256=lab.common.GRADER,
                image_platform="linux/amd64", runner_sha256=spec.checker, tool_sha256=lab.FEEDBACK_PIN,
                test_sha256=lab.TEST_PIN)


def test_previous_published_kit_reproducible_and_version_bound():
    assert sha256(pack.transport.lab.archive()).hexdigest() == (
        "153cb8aefa478aa7f603f0ccd8757714f579165baff63005ff0e44af8b153544")
    assert len(pack.ORIGINALS) == 3 and lab.SETUP in pack.ORIGINALS
    assert pack.transport.ready.SETUP not in pack.ORIGINALS


@pytest.fixture(scope="module")
def helper():
    return pack.helper()


def test_real_built_cli_accepts_only_the_expected_release_and_feedback(helper, tmp_path):
    path = tmp_path.resolve() / "Ubuntu-Lab.pyz"
    path.write_bytes(helper)
    assert helper == pack.helper()
    with ZipFile(io.BytesIO(helper)) as z:
        assert sha256(z.read("maintenance/Feedback-Check.pyz")).hexdigest() == lab.FEEDBACK_PIN
        assert "ubuntu_trial_guard_4920.py" in z.namelist()
        assert lab.common.GRADER.encode() in z.read("ubuntu_grader_probe_4920.py")
        assert lab.SETUP.encode() in z.read("ubuntu_readiness_4919.py")
        assert lab.SETUP_PIN[1].encode() in z.read("ubuntu_readiness_4919.py")
        assert lab.RELEASE.encode() in z.read("ubuntu_lab_4919.py")
    # No inputs are present. This must be an actionable preflight failure
    # even on a machine that happens to satisfy all runtime checks.
    for ed in ("standard", "google"):
        p = subprocess.run([sys.executable, "-ISB", str(path), "--edition", ed, "--json"],
                           capture_output=True, timeout=50)
        assert p.returncode == 1, p.stderr
        data = json.loads(p.stdout)
        assert not data["ok"] and len(data["checks"]) == 18
        assert not data["production_approved"] and not data["grading_verified"]
        assert data["release"] == lab.RELEASE and data["edition"] == ed
        assert lab.SETUP in data["checks"][0]["action"]
        assert f"offline/{ed}/ubuntu-amd64.zip" in data["checks"][1]["action"]
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("item,bad", [
    ("passed", 1), ("synthetic", 1), ("workers", 8.0), ("production_approved", 0),
    ("release", "R10.49.19"), ("tool_sha256", lab.common.FEEDBACK_SHA),
    ("runner_sha256", "bad"), ("test_sha256", "bad"), ("kit_sha256", "bad"),
    ("edition", "google"), ("mode", "verify-only"), ("image_platform", "linux/arm64"),
    ("started_utc", (START - timedelta(seconds=1)).isoformat()),
    ("started_utc", (END + timedelta(seconds=1)).isoformat()),
    ("started_utc", NOW.replace(tzinfo=None).isoformat()), ("failed_stage", "cleanup"),
])
def test_feedback_must_be_fresh_complete_and_from_this_trial(item, bad):
    data = proof()
    lab.verify_feedback(data, "standard", START, END)
    data[item] = bad
    with pytest.raises(lab.Stop):
        lab.verify_feedback(data, "standard", START, END)


@pytest.mark.parametrize("count,bad", [("publications", True), ("followup_improved", 19),
                                        ("pending_after", 1), ("students", "20")])
def test_counts_must_be_integers_and_match_every_student(count, bad):
    data = proof("google")
    data["metrics"][count] = bad
    with pytest.raises(lab.Stop):
        lab.verify_feedback(data, "google", START, END)


@pytest.mark.parametrize("payload", ['{"passed":false,"passed":true}', '{"a":NaN}', '[]'])
def test_ambiguous_files_fail_closed(tmp_path, payload):
    file = tmp_path.resolve() / "record"
    file.write_text(payload)
    with pytest.raises(lab.Stop):
        lab.record(file)


@pytest.mark.parametrize("options", [["--feedback-only", "--install-grader"], ["--feedback-only", "--run"],
                                     ["--prepare", "--install-grader"], ["--prepare", "--feedback-only"]])
def test_retry_never_registers_or_runs_two_modes(options):
    with pytest.raises(SystemExit):
        lab.options(["--edition", "google", *options])


@pytest.mark.parametrize("only", [False, True])
def test_trial_sequence_and_feedback_only_retry(tmp_path, monkeypatch, only, capsys):
    folder = tmp_path.resolve()
    calls = []
    def child(argv, *, cwd, env):
        assert env == {"EXAMPLE": "yes"} and cwd == folder
        assert argv[:2] == [sys.executable, "-ISB"]
        calls.append(argv[2].name)
        if argv[2].name == lab.common.UBUNTU:
            report = folder / "Ubuntu-google-new/Autograde-Web-one/classroom-20.json"
            report.parent.mkdir(parents=True)
            report.write_text("{}")
            report.with_suffix(".html").touch()
            assert argv[-1] == "--install-grader"
        else:
            assert argv[2] == folder / "maintenance/Feedback-Check.pyz"
            assert "--install-grader" not in argv
            data = proof("google")
            data["started_utc"] = datetime.now(timezone.utc).isoformat()
            (folder/"feedback.json").write_text(json.dumps(data))
        return 0
    monkeypatch.setattr(lab.guard, "run", child)
    lab.rehearse(folder, {"EXAMPLE":"yes"}, "google", folder / "maintenance/Feedback-Check.pyz",
                 register=not only, feedback_only=only)
    assert calls == ([] if only else [lab.common.UBUNTU]) + [lab.FEEDBACK]
    assert ("모의 수업 결과" in capsys.readouterr().out) == (not only)


@pytest.mark.parametrize("stage,reason", [("web_capacity_first", "--probe-workers 2"),
                                          ("install_timeout", "900초"), ("repeat_install_timeout", "120초"),
                                          ("cleanup", "정리"), ("sensitive-data", "터미널")])
def test_abnormal_exit_beats_a_passing_record(tmp_path, monkeypatch, stage, reason):
    folder = tmp_path.resolve()
    calls = []
    def interrupted(argv, **kwargs):
        calls.append(argv[2].name)
        report = folder/"Ubuntu-standard-new/Autograde-Web-a/classroom-20.json"
        report.parent.mkdir(parents=True)
        report.write_text(json.dumps({"passed":True, "failed_stage":stage}))
        return 125
    monkeypatch.setattr(lab.guard, "run", interrupted)
    with pytest.raises(lab.Stop, match=reason) as exc:
        lab.rehearse(folder, {}, "standard", folder/"Feedback-Check.pyz")
    assert "sensitive-data" not in str(exc.value)
    assert calls == [lab.common.UBUNTU]


@pytest.mark.parametrize("count", [1, 2, 4, 8])
def test_synthetic_grader_uses_disjoint_private_folders(count, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    paths = []

    def exercise(work, engine, image):
        assert work.is_dir() and not work.stat().st_mode & 0o077
        assert engine == "docker" and image == "synthetic"
        paths.append(work)
        return True

    assert lab.options(["--edition", "standard", "--probe-workers", str(count)]).probe_workers == count
    assert capacity.probe(count, exercise, RuntimeError, "synthetic")
    assert len(set(paths)) == count and all(not folder.exists() for folder in paths)
    assert f"{count}/{count}개 정상" in capsys.readouterr().out


@pytest.mark.parametrize("options", [["--install-grader"], ["--run"], ["--feedback-only"], ["--prepare"],
                                     ["--json"]])
def test_probe_does_not_change_a_profile_or_register_images(options):
    with pytest.raises(SystemExit):
        lab.options(["--edition", "standard", "--probe-workers", "2", *options])


@pytest.mark.parametrize("count", ["0", "3", "5", "9", "-1"])
def test_probe_refuses_unknown_concurrency(count):
    with pytest.raises(SystemExit):
        lab.options(["--edition", "google", "--probe-workers", count])


@pytest.mark.parametrize("code", ["fixed_stdio_execution_failed", "private-debug-detail"])
def test_probe_suppresses_exception_text_and_rejects_partial_success(code, capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    calls = iter((True, False))

    class Failure(RuntimeError):
        pass

    def fail_once(*args):
        if next(calls):
            return True
        error = Failure("untrusted-email@example.com")
        error.code = code
        raise error

    assert not capacity.probe(2, fail_once, Failure, "synthetic")
    output = capsys.readouterr().out
    assert "1/2개 정상" in output and "private-debug-detail" not in output and "untrusted-email" not in output
    assert ("fixed_stdio_execution_failed" if code == "fixed_stdio_execution_failed" else "other") in output
    assert not list(tmp_path.iterdir())


def test_probe_is_temporary_and_failure_is_never_recorded_as_whole_class(tmp_path, monkeypatch, capsys):
    home = tmp_path.resolve()
    probe = home / "Ubuntu-Lab.pyz"

    def stage(tool, source, edition, folder):
        assert (tool, source, edition) == (probe, home, "standard")
        (folder / "probe.py").touch()

    def child(argv, *, cwd, env):
        assert argv == [sys.executable, "-ISB", cwd / "probe.py", "2"]
        assert cwd.parent == home and (cwd / "probe.py").exists()
        assert env == {"test": "local"}
        return 1

    monkeypatch.setattr(lab, "_stage_probe", stage)
    monkeypatch.setattr(lab.guard, "run", child)
    with pytest.raises(lab.Stop, match="채점기 점검 실패"):
        lab.probe_workers(probe, home, "standard", {"test": "local"}, 2)
    assert not any(home.iterdir()) and "시험 통과" not in capsys.readouterr().out
