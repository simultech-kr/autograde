"""Checks for the retained operations-history review. No installation or source checkout."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("The offline candidate verifier runs on macOS and Ubuntu.", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated"))
    import check_operations_candidate as audit
finally:
    sys.path[:] = saved


@pytest.fixture
def inputs():
    reviewed = audit._reviewed()
    before = {"build": {name: "1" * 64 for name in audit.BUILD},
              "installation": {name: "2" * 64 for name in audit.REPORTS | audit.OPERATIONS}}
    before["installation"]["web/unchanged.ts"] = "3" * 64
    after = deepcopy(before)
    for path, pin in reviewed.items():
        after["build" if path in audit.BUILD else "installation"][path] = pin
    return before, after


def test_exact_delta_is_tied_to_earlier_review_records(inputs):
    before, after = inputs
    changed, added = audit._delta(before, after)
    assert len(changed) == 15 and set(changed) == audit.REPORTS | audit.OPERATIONS | audit.BUILD
    assert added == ["src/autograde/operations_history.py", "src/autograde/operations_reasons.py"]


@pytest.mark.parametrize("problem", ["removed", "added", "relocated", "extra_change", "changed_build",
                                     "wrong_marker", "reverted", "missing", "already_present"])
def test_matching_counts_are_not_sufficient(inputs, problem):
    before, after = inputs
    marker = "src/autograde/operations_reasons.py"
    source = "src/autograde/instructor_reports.py"
    values = after["installation"]
    if problem == "removed":
        del values["web/unchanged.ts"]
    elif problem == "added":
        values["more.txt"] = "2" * 64
    elif problem == "relocated":
        after["build"][source] = values.pop(source)
    elif problem == "extra_change":
        values["web/unchanged.ts"] = "a" * 64
    elif problem == "changed_build":
        after["build"]["scripts/build_python_institution.py"] = "0" * 64
    elif problem == "wrong_marker":
        values[marker] = values[source]
    elif problem == "reverted":
        values[source] = before["installation"][source]
    elif problem == "missing":
        del values[marker]
    elif problem == "already_present":
        before["installation"][marker] = values[marker]
    with pytest.raises(ValueError, match=audit.DELTA):
        audit._delta(before, after)


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_previous_wheel_qualification_is_specific_to_edition_and_file(edition, monkeypatch):
    audit._tested(edition, audit.WHEEL)
    with pytest.raises(ValueError):
        audit._tested(edition, "0" * 64)
    other = "standard" if edition == "google" else "google"
    old = (audit.ASSETS / "grade186" / (other + ".json")).read_bytes()
    monkeypatch.setattr(audit, "_read_proof", lambda path, pin: old)
    with pytest.raises(ValueError):
        audit._tested(edition, audit.WHEEL)


def test_replacing_an_archived_manifest_cannot_approve_new_sources(tmp_path, monkeypatch):
    path = tmp_path.resolve() / "grade184"
    path.mkdir()
    (path / "source.sha256").write_bytes(b"unreviewed\n")
    monkeypatch.setattr(audit, "ASSETS", path.parent)
    with pytest.raises(ValueError, match=audit.ERROR):
        audit._reviewed()


def test_current_is_an_explicit_additional_check(monkeypatch, inputs):
    old, new = inputs
    seen = []
    media = ROOT.parent / "fake"

    def candidate(directory, profile):
        assert directory == media
        seen.append(profile)
        data = old if profile is audit.PREVIOUS else new
        return directory, dict(inputs=data), {name: dict(wheel_sha256=audit.WHEEL) for name in audit.HISTORY}

    monkeypatch.setattr(audit, "_candidate", candidate)
    monkeypatch.setattr(audit.snapshot.source, "inspect", lambda root: (dict(inputs=old), {}))
    _, offline = audit.checked(media)
    assert seen == [audit.PREVIOUS, audit.PROFILE]
    assert offline["current_checked"] is False
    with pytest.raises(ValueError, match=audit.CURRENT):
        audit.checked(media, current=True)
    monkeypatch.setattr(audit.snapshot.source, "inspect", lambda root: (dict(inputs=new), {}))
    assert audit.checked(media, current=True)[1] == dict(offline, current_checked=True)
    with pytest.raises(ValueError):
        audit.checked(media, current=1)


@pytest.fixture(scope="module")
def media():
    requested = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    folder = Path(requested or ROOT.parent / "output").resolve()
    if not requested and not all((folder / ("Autograde-Portal-Review-" + profile.revision[:12])).is_dir()
                                 for profile in (audit.PROFILE, audit.PREVIOUS)):
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the two retained review editions")
    return folder


def test_original_four_zips_and_both_git_trees_without_working_copy(media, monkeypatch):
    def fail(*args):
        pytest.fail("Unexpected working copy inspection")

    monkeypatch.setattr(audit.snapshot.source, "inspect", fail)
    root, report = audit.checked(media)
    assert root == media / "Autograde-Portal-Review-3405e7cc80d5/candidate"
    assert report["passed"] is True and report["production_approved"] is report["installed_now"] is False
    assert report["current_checked"] is False and report["candidate_sha256"] == audit.PIN
    assert report["previous"] == audit.PREVIOUS.revision and report["source_commit"] == audit.REVISION
    assert report["inputs_sha256"] == audit.PROFILE.inputs_sha256
    assert len(report["changed"]) == 15 and len(report["added"]) == 2
    assert set(report["editions"]) == {"standard", "google"}
    for edition, result in report["editions"].items():
        archive = root / "portal" / ("Autograde-Portal-" + edition + ".zip")
        assert result["zip_sha256"] == sha256(archive.read_bytes()).hexdigest()
        assert result["source_files"] == 482 and result["python_modules"] == 280
        assert result["wheel_sha256"] == audit.WHEEL
    for field in ("zip_sha256", "manifest_sha256"):
        assert len({row[field] for row in report["editions"].values()}) == 2


@pytest.mark.parametrize("mistake", ["previous_as_current", "wrong_inputs", "wrong_revision", "file_count"])
def test_actual_archives_are_bound_to_their_own_snapshot(media, mistake):
    from dataclasses import replace

    incorrect = {"previous_as_current": dict(candidate=audit.PREVIOUS.candidate),
                 "wrong_inputs": dict(inputs_sha256=audit.PREVIOUS.inputs_sha256),
                 "wrong_revision": dict(revision=audit.REVISION[:12] + "0" * 28),
                 "file_count": dict(installation_files=482)}
    with pytest.raises(ValueError):
        audit._candidate(media, replace(audit.PROFILE, **incorrect[mistake]))


@pytest.mark.parametrize("problem", ["wrong_edition", "wrong_manifest", "prior_wheel", "wrong_revision"])
def test_real_zip_must_match_the_selected_metadata_and_wheel(media, problem):
    folder = media / ("Autograde-Portal-Review-" + audit.REVISION[:12]) / "candidate"
    meta = json.loads((folder / "portal/release.json").read_bytes())["editions"]
    selected = meta["standard"]
    payload = (folder / "portal" / selected["file"]).read_bytes()
    groups = json.loads((folder / "source/inputs.json").read_bytes())["inputs"]
    revision = audit.REVISION
    if problem == "wrong_edition":
        selected = meta["google"]
    elif problem == "wrong_manifest":
        selected["manifest_sha256"] = meta["google"]["manifest_sha256"]
    elif problem == "prior_wheel":
        selected["wheel_sha256"] = "95b6bfd21617abebd97a2a819ec44e8ad077a61a878a3f0f67dee51fa3be5f52"
    else:
        revision = audit.PREVIOUS.revision
    with pytest.raises(ValueError):
        audit._installer(payload, "standard", selected, revision, groups)
