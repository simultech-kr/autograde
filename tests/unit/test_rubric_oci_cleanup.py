"""Keep failed classroom evidence and publish only verified, bounded previews."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Offline rubric rehearsal runs on POSIX hosts")


@pytest.fixture
def rehearsal():
    script = Path(__file__).resolve().parents[1] / "isolated/check_institution_rubrics.py"
    spec = importlib.util.spec_from_file_location("institution_rubric_check", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("problem", ["missing", "changed", "collision", None])
def test_rehearsal_matches_the_report_before_discarding_work(rehearsal, tmp_path, problem):
    from contextlib import nullcontext

    destination = tmp_path / "run"
    report_path = destination / "restore.html"
    raw = "교수자 비공개 평가 3건".encode()
    digest = sha256(raw).hexdigest()
    outcome = nullcontext() if not problem else pytest.raises((FileExistsError, ValueError))
    with outcome, rehearsal.qa_run.attempt(destination, tmp_path / "media") as (work, result):
        if problem == "collision":
            report_path.write_bytes(b"original")
        (work / "report.html").write_bytes(raw if problem != "changed" else raw + b"changed")
        field = "" if problem == "missing" else f'<property name="restore_sha256" value="{digest}"/>'
        (work / "results.xml").write_text(f"<testsuite><testcase><properties>{field}</properties></testcase></testsuite>")
        saved = rehearsal.check_restore(work, destination)
        result.update(passed=True, production_approved=False, restore=saved)
    if problem:
        assert (work / "report.html").is_file() and not (destination / "summary.json").exists()
        if problem == "collision":
            assert report_path.read_bytes() == b"original"
    else:
        assert report_path.read_bytes() == raw and not work.exists()
        assert json.loads((destination / "summary.json").read_text())["restore"]["sha256"] == digest


def preview(work, *, wrong=False):
    directory = work / "capture/python"
    directory.mkdir(parents=True)
    pictures = {}
    for name in ("partial.png", "corrected.png", "not-run.png"):
        data = b"\x89PNG\r\n\x1a\n" + name.encode()
        (directory / name).write_bytes(data)
        pictures[name] = sha256(data).hexdigest()
    summary = dict(language="python", cases=5, submissions=3, production_approved=False,
                   previous_best=60, official_before_after=[0, 60, 100], screenshots=pictures,
                   private_totals=[None, 60 if wrong else 50, 100])
    (directory / "result.json").write_text(json.dumps(summary))
    return directory


@pytest.mark.parametrize("problem", ["public", "missing", "changed", "occupied"])
def test_invalid_result_preserves_all_diagnostics(rehearsal, tmp_path, problem):
    output = tmp_path / "rehearsal"
    with pytest.raises((AssertionError, FileExistsError, FileNotFoundError)):
        with rehearsal.qa_run.attempt(output, tmp_path / "media") as (work, report):
            folder = preview(work, wrong=problem == "public")
            if problem == "missing":
                (folder / "not-run.png").unlink()
            if problem == "changed":
                (folder / "corrected.png").write_bytes(b"changed")
            if problem == "occupied":
                (output / "python-partial.png").write_bytes(b"original")
            rehearsal.check_evidence(work, output, "python")
            report.update(passed=True, production_approved=False)
    assert (folder / "result.json").is_file() and not (output / "summary.json").exists()
    if problem == "occupied":
        assert (output / "python-partial.png").read_bytes() == b"original"


def test_checked_result_keeps_one_copy_without_other_previews(rehearsal, tmp_path):
    output = tmp_path / "rehearsal"
    with rehearsal.qa_run.attempt(output, tmp_path / "media") as (work, report):
        preview(work)
        result = rehearsal.check_evidence(work, output, "python")
        report.update(passed=True, production_approved=False, result=result)
    assert not work.exists() and [x.name for x in output.glob("*.png")] == ["python-partial.png"]
    assert json.loads((output / "summary.json").read_bytes())["scratch_removed"] is True
