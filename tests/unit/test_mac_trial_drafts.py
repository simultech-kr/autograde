"""Session boundaries and race checks for the synthetic instructor's draft ZIPs."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads
from autograde.platform_service import PlatformFileResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial.trial_drafts import DraftShelf, DraftError
finally:
    sys.path.pop(0)


def row(**updates):
    return dict(origin="web", draft_id="draft_internal", assignment_id=None, visibility="draft",
                title="음수의 합", revision=2, secret="instructor-only") | updates


@pytest.fixture
def desk():
    controller, scoped = Mock(), Mock()
    controller._scoped.return_value = scoped
    scoped.principal = SimpleNamespace(username="faculty", role="instructor")
    scoped.catalog.list.return_value = dict(items=[row()], pages=1)
    return DraftShelf(dict(instructor=controller, course="py101", base="https://127.0.0.1/courses/py101/instructor"))


def card(desk, pages=()):
    result, = desk.refresh({}, pages)["drafts"]
    return result


def test_metadata_only_and_draft_access_never_extends_instructor_session(desk):
    controller = desk.room["instructor"]
    scope = controller._scoped.return_value
    scope.catalog.list.return_value = dict(items=[
        row(draft_id="draft_second"), row(), row(assignment_id="release"),
        row(draft_id="draft_other", origin="cli"), row(draft_id="draft_deleted", visibility="deleted"),
        row(draft_id="../bad")], pages=2)
    info = desk.refresh({}, [])
    a, b = info["drafts"]
    assert a["token"] != b["token"] and a["title"] != b["title"]
    assert set(b) == {"token", "title", "revision", "dirty", "saved"}
    assert "internal" not in repr(info) and "instructor-only" not in repr(info)
    assert "20" in info["draftNotice"]
    assert all(not call.kwargs["touch_session"] for call in controller._scoped.call_args_list)
    scope.catalog.list.assert_called_once_with("py101", visibility="draft")
    scope.courses.get_course.assert_called_with("py101")
    controller.request.assert_not_called()


@pytest.mark.parametrize("reason", ["other", "role", "expired", "course"])
def test_lost_access_clears_previous_tokens_and_editor_handles(desk, reason):
    controller = desk.room["instructor"]
    scope = controller._scoped.return_value
    item = card(desk)
    if reason == "other":
        scope.principal.username = "other"
    elif reason == "role":
        scope.principal.role = "assistant"
    elif reason == "course":
        scope.courses.get_course.side_effect = ValueError("private")
    else:
        controller._scoped.side_effect = ValueError("private")
    info = desk.refresh({}, [])
    assert info["drafts"] == [] and info["draftNotice"] and "private" not in info["draftNotice"]
    assert not desk.visible and not desk.editors
    with pytest.raises(DraftError):
        desk.resolve(item["token"])


def test_only_exact_teacher_path_checked_and_dirty_one_of_two_tabs_wins(desk):
    url = desk.editor_url("draft_internal")
    def page(url, dirty):
        tab = Mock(url=url)
        tab.is_closed.return_value = False
        tab.evaluate.return_value = dirty
        return tab
    changed = page(url + "?q=2#draft-problem", True)
    clean, other, external = page(url, False), page(url + "/downloads", True), page("https://other.invalid", True)
    pages = [changed, other, clean, external]
    item = card(desk, pages)
    assert item["dirty"] and desk.editors["draft_internal"] == changed
    other.evaluate.assert_not_called()
    external.evaluate.assert_not_called()
    with pytest.raises(DraftError):
        desk.save(item["token"], {}, pages, Mock())
    desk.room["instructor"].request.assert_not_called()
    changed.evaluate.side_effect = RuntimeError("reloading")
    assert card(desk, pages)["dirty"]


@pytest.mark.parametrize("change", ["updated", "published", "removed", "revoked"])
def test_archive_preparation_never_writes_a_stale_version(desk, change):
    scope = desk.room["instructor"]._scoped.return_value
    item = card(desk)
    def prepare(*args):
        if change == "revoked":
            scope.courses.get_course.side_effect = ValueError("revoked")
        else:
            scope.catalog.list.return_value["items"] = {
                "published": [row(assignment_id="current")], "updated": [row(revision=3)], "removed": [],
            }[change]
        return b"bytes", "trial"
    desk._download = prepare
    write = Mock()
    with pytest.raises(DraftError):
        desk.save(item["token"], {}, [], write)
    write.assert_not_called()
    assert not desk.backups


@pytest.mark.parametrize("problem", ["unavailable", "wrong-draft", "published", "digest", "permission", "invalid"])
def test_unusable_private_archive_never_written(desk, tmp_path, monkeypatch, problem):
    controller = desk.room["instructor"]
    scope = controller._scoped.return_value
    monkeypatch.setattr(InstructorAssignmentDownloads, "catalog",
                        lambda *a, **kw: {"transfer_kind": None if problem == "unavailable" else "all"})
    source = tmp_path / "candidate.zip"
    with ZipFile(source, "w") as archive:
        archive.writestr("download-info.json", json.dumps({
            "assignment_id": "open" if problem == "published" else None,
            "draft_id": "draft_other" if problem == "wrong-draft" else "draft_internal",
        }))
    digest = sha256(source.read_bytes()).hexdigest()
    preview = scope.assignments.preview_assignment_archive
    if problem == "invalid":
        preview.side_effect = ValueError("invalid")
    preview.return_value = {"sha256": digest, "title": "trial"}
    controller.request.return_value = PlatformFileResponse(
        403 if problem == "permission" else 200, source, "application/zip",
        {"X-Autograde-SHA256": "0" * 64 if problem == "digest" else digest})
    write = Mock()
    with pytest.raises((DraftError, ValueError)):
        desk.save(card(desk)["token"], {}, [], write)
    write.assert_not_called()
    assert not desk.backups
