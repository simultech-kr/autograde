import json

import pytest

from scripts.maintenance import publication_regression as regression


@pytest.mark.parametrize("condition", ("released", "busy", "changed", "probe_error", "test_failure"))
def test_retire_only_successful_unchanged_and_idle_trials(tmp_path, monkeypatch, condition):
    base = tmp_path.resolve()
    output, media = base / "new", base / "input"
    media.mkdir()
    source = media / "original"
    source.write_bytes(b"kept")
    probes = []

    def run(project, source_media, scratch, modules):
        assert source_media == media and modules == regression.MODULES
        (scratch / "results.xml").write_bytes(b"report")
        (scratch / "alias").symlink_to(source)
        if condition == "test_failure":
            raise RuntimeError()
        return 3

    def wait(scratch):
        probes.append("wait")
        if condition == "changed":
            (scratch / "results.xml").write_bytes(b"modified")
        if condition == "probe_error":
            raise OSError()
        if condition == "busy":
            raise regression.verified_builds.StillOpen("busy")

    def final(scratch):
        assert (output / "verified.json").is_file()
        probes.append("final")
        if condition == "busy":
            raise regression.verified_builds.StillOpen("busy")

    monkeypatch.setattr(regression.qa_run, "run_tests", run)
    monkeypatch.setattr(regression.verified_builds, "wait_idle", wait)
    monkeypatch.setattr(regression.verified_builds, "idle", final)
    if condition in {"released", "busy"}:
        regression.exercise(media, output)
        assert probes == (["wait", "final", "wait"] if condition == "busy" else ["wait", "final"])
        assert json.loads((output / "summary.json").read_bytes())["scratch_removed"] == (condition == "released")
    else:
        with pytest.raises((RuntimeError, ValueError, OSError)):
            regression.exercise(media, output)
        assert not (output / "summary.json").exists()
        assert probes == ([] if condition == "test_failure" else ["wait"])
    assert bool(list(output.glob("work-*"))) == (condition != "released")
    assert source.read_bytes() == b"kept"


@pytest.mark.parametrize("condition", ["released", "added", "modified", "replaced", "summary", "still-busy"])
def test_only_same_unchanged_regression_can_retry_without_repeating_tests(tmp_path, monkeypatch, condition):
    base = tmp_path.resolve()
    output, media = base / "proof", base / "input"
    media.mkdir()
    runs, checks = [], []

    def run(project, inputs, scratch, modules):
        runs.append(True)
        (scratch / "results.xml").write_bytes(b"passed")
        (scratch / "fixture").write_text("fixture")
        return 8

    def wait(scratch):
        if checks:
            if condition == "added":
                (scratch / "new").write_text("keep")
            if condition == "modified":
                (scratch / "fixture").write_text("changed")
            if condition == "summary":
                (output / "verified.json").write_text("{}")
            if condition == "replaced":
                scratch.rename(base / "moved")
                scratch.mkdir()
                (scratch / "new").write_text("keep")

    def idle(scratch):
        checks.append(True)
        if len(checks) == 1 or condition == "still-busy":
            raise regression.verified_builds.StillOpen("busy")

    monkeypatch.setattr(regression.qa_run, "run_tests", run)
    monkeypatch.setattr(regression.verified_builds, "wait_idle", wait)
    monkeypatch.setattr(regression.verified_builds, "idle", idle)
    if condition in ("released", "still-busy"):
        regression.exercise(media, output)
    else:
        with pytest.raises(ValueError):
            regression.exercise(media, output)
    assert len(runs) == 1
    assert bool(list(output.glob("work-*"))) == (condition != "released")
    assert (output / "cleanup.json").exists() == (condition == "released")
    assert json.loads((output / "summary.json").read_bytes())["busy_scratch"] is True
    if condition == "released":
        assert json.loads((output / "cleanup.json").read_bytes())["scratch_removed"] is True
