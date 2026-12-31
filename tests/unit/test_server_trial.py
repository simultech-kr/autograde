"""Test the boundaries of the release check without loading the vendor or course kits."""
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Server media require POSIX", allow_module_level=True)

from scripts import check_server_trial as checks


@pytest.fixture
def media(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    data = root / "input"
    data.mkdir()
    (data / "original").write_bytes(b"reference")
    monkeypatch.setattr(checks.trial, "check", lambda *a, **kw: {"production_approved": False, "verified_artifacts": 7})
    monkeypatch.setattr(checks.release, "inspect_source", lambda *a: {"checkout_inputs": 440})
    monkeypatch.setattr(checks.first_party, "collect", lambda *a, **kw: {
        "comparison": {"changed_payload_members": {"member": True}, "added_members": []}})
    monkeypatch.setattr(checks.release, "reproduce", lambda *a: None)

    def simulate(media, board, work):
        (work / "generated").write_bytes(b"working copy")
        return {"test.zip": "example"}

    monkeypatch.setattr(checks, "inspect_updater", simulate)
    return data, root / "verification"


def test_only_success_with_explicit_history_records_test_count(media, monkeypatch):
    data, output = media
    monkeypatch.setattr(checks, "check_history", lambda *a: 145)
    record = checks.verify(data, output, 60)
    assert record["history_passed"] is None and record["passed"] and record["scratch_removed"]
    assert set(p.name for p in output.iterdir()) == {"summary.json", "verified.json"}
    other = checks.verify(data, output.with_name("other"), 60, history=True, compare=True)
    assert other["history_passed"] == 145
    assert not other["production_approved"] and other["previous"] == "R10.49.59"
    assert json.loads((output / "summary.json").read_bytes()) == record


@pytest.mark.parametrize("fault", ["source", "inventory", "tests", "reproduce"])
def test_incomplete_release_keeps_diagnostics_and_cannot_overwrite_a_previous_run(media, fault, monkeypatch):
    data, output = media

    def stop(*_):
        raise ValueError("interrupted")

    values = iter([{"production_approved": False}, {"production_approved": False, "different": True}])

    def change(*a, **kw):
        return next(values)

    if fault == "inventory":
        monkeypatch.setattr(checks.trial, "check", change)
    if fault == "source":
        monkeypatch.setattr(checks.release, "inspect_source", change)
    if fault == "reproduce":
        monkeypatch.setattr(checks.release, "reproduce", stop)
    if fault == "tests":
        monkeypatch.setattr(checks, "check_history", stop)
    with pytest.raises(ValueError):
        checks.verify(data, output, 60, compare=True, history=fault == "tests")
    with pytest.raises(FileExistsError):
        checks.verify(data, output, 60)
    saved, = output.iterdir()
    assert (saved / "generated").read_bytes() == b"working copy"
    assert (data / "original").read_bytes() == b"reference"


@pytest.mark.parametrize("case", ["missing", "skipped", "failure", "error", "suite-error", "ok"])
def test_no_silent_coverage_loss_in_successful_subprocess(tmp_path, monkeypatch, case):
    dest = tmp_path.resolve()
    monkeypatch.setattr(checks, "TESTS", ("one", "two"))

    def finished(command, **kwargs):
        assert kwargs["check"] is True
        assert kwargs["env"]["AUTOGRADE_SOURCE_TEST_KITS"] == str(dest)
        assert command[command.index("--basetemp") + 1] == dest / "pytest"
        extra = "" if case == "ok" else f"<{case}/>"
        second = "" if case == "missing" else f'<testcase classname="test_two">{extra}</testcase>'
        errors = int(case == "suite-error")
        xml = f'<testsuite errors="{errors}"><testcase classname="unit.test_one"/>{second}</testsuite>'
        Path(command[command.index("--junitxml") + 1]).write_text(xml)

    monkeypatch.setattr(checks.subprocess, "run", finished)
    if case == "ok":
        assert checks.check_history(dest, dest) == 2
    else:
        with pytest.raises(ValueError, match="회귀시험"):
            checks.check_history(dest, dest)


def test_helper_is_authenticated_before_any_subprocess(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    intake = checks.trial.folder(root, "Intake", 60)
    intake.mkdir()
    with ZipFile(intake / "Autograde-Rebuild.pyz", "w") as z:
        z.writestr("__main__.py", "raise SystemExit(0)")
    monkeypatch.setattr(checks.subprocess, "run", lambda *a, **kw: pytest.fail("must not execute"))
    with pytest.raises(ValueError):
        checks.inspect_updater(root, checks.for_number(60), root)


@pytest.mark.parametrize("issue", ["none", "size", "hash", "missing", "renamed"])
def test_composed_grader_is_checked_without_retaining_an_archive(tmp_path, monkeypatch, issue):
    from scripts import build_classroom55 as kits, build_classroom55_receipt as receipt

    expected = json.loads(receipt.manifests(60)["classroom"])["artifacts"]
    pins = {r["name"]: (r["sha256"], r["size"]) for r in expected}
    if issue == "size":
        expected[0]["size"] += 1
    elif issue == "hash":
        expected[0]["sha256"] = "0" * 64
    elif issue == "missing":
        expected.pop()
    elif issue == "renamed":
        expected[0]["name"] = "unknown.zip"

    def assembly(media, platform, edition, number):
        return f"Autograde-Classroom-R10.49.{number}-{edition}-{platform}.zip"

    def manifest(number):
        return {"classroom": json.dumps({"artifacts": expected})}

    monkeypatch.setattr(receipt, "manifests", manifest)
    monkeypatch.setattr(kits, "assemble", assembly)
    monkeypatch.setattr(kits, "serialize", pins.__getitem__)
    if issue == "none":
        result = checks.verify_graders(tmp_path, 60)
        assert result["archives"] == 6 and result["bytes"] == sum(size for _, size in pins.values())
        assert not result["written_to_disk"] and not result["installed"]
    else:
        with pytest.raises(ValueError):
            checks.verify_graders(tmp_path, 60)
    assert list(tmp_path.iterdir()) == []
