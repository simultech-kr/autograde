"""The course archive bridge accepts commands only, never host paths or instructor records."""
import base64
from hashlib import sha256
from pathlib import Path
import queue
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial import trial, trial_term as term
finally:
    sys.path.pop(0)


class Selected:
    def __init__(self, data=b"", *, size=None, same=True):
        self.data, self.same = data, same
        self.size = size if size is not None else len(data)
        self.closed = False
        self.parts = []

    def evaluate(self, script, bounds=None):
        if bounds is not None:
            self.parts.append(bounds)
            return base64.b64encode(self.data[slice(*bounds)]).decode()
        return self.size if "size" in script else self.same

    def dispose(self):
        self.closed = True


@pytest.fixture
def desk(tmp_path):
    root = tmp_path.resolve()
    ui = trial.Portals.__new__(trial.Portals)
    ui.guide_url = "https://127.0.0.1/local-class-guide"
    ui.guide = Mock(url=ui.guide_url)
    ui.guide.is_closed.return_value = False
    ui.commands = queue.SimpleQueue()
    ui.downloads = root / "download"
    ui.profiles = {}
    ui.room = dict(base="https://127.0.0.1/courses/one/instructor", course="one",
                   assignment="sample", cookies={"teacher": "role=synthetic=credential"})
    ui.shelf = Mock(term_backups={})
    ui.term = term.TermArchive()
    return ui


def test_only_local_guide_can_start_a_transfer_and_confirmation_cannot_be_forged(desk):
    owner = dict(page=desk.guide, frame=desk.guide.main_frame)
    for token in ("../../secret.zip", "approved", None, {}, ["save"]):
        with pytest.raises(ValueError):
            desk.action(owner, "term", token)
    with pytest.raises(ValueError):
        desk.action(owner | {"frame": object()}, "term", "preview")
    assert desk.commands.empty()
    for verb in ("save", "restore"):
        desk.action(owner, "term", verb)
        assert desk.commands.get() == ("term", verb)
        assert not desk.term.run(verb, desk, trial.export_stream)["success"]
    desk.guide.evaluate_handle.assert_not_called()
    desk.shelf._access.assert_not_called()
    assert not desk.downloads.exists()


def test_file_reader_is_chunked_and_disposed(tmp_path):
    data = b"private" * (term._CHUNK // 7 + 1)
    picked = Selected(data)
    guide = Mock()
    guide.evaluate_handle.return_value = picked
    path = tmp_path / "staging"
    assert term._selection(guide, path) == sha256(data).digest()
    assert picked.closed and path.read_bytes() == data and not (path.stat().st_mode & 0o077)
    assert picked.parts == [[0, term._CHUNK], [term._CHUNK, len(data)]]


@pytest.mark.parametrize("size", [0, -1, False, 1.5, term.MAX_FILE + 1, "1"])
def test_invalid_or_overlarge_file_never_read(desk, tmp_path, size):
    picked = Selected(size=size)
    desk.guide.evaluate_handle.return_value = picked
    with pytest.raises(term.DraftError):
        term._selection(desk.guide, tmp_path / "staging")
    assert picked.closed and not picked.parts


def test_import_rechecks_same_selection_and_contents_and_never_persists_input(desk, monkeypatch):
    monkeypatch.setattr(term, "catalog", lambda *_: ())
    reader, library = Mock(return_value=(3, 2, 2)), Mock()
    monkeypatch.setattr(term, "inspect_archive", reader)
    monkeypatch.setattr(term, "AssignmentLibrary", library)
    for data, same, verb, expected in [(b"test", False, "inspect", "idle"),
                                       (b"original", True, "inspect", "restore"),
                                       (b"modified", True, "restore", "idle")]:
        desk.guide.evaluate_handle.return_value = Selected(data, same=same)
        result = desk.term.run(verb, desk, trial.export_stream)
        assert result["mode"] == expected and result["success"] == (expected != "idle")
        assert "credential" not in repr(result) and "original" not in repr(desk.term.pending)
    assert reader.call_count == 1 and not reader.call_args.args[0].parent.exists()
    assert desk.term.pending is None
    library.assert_not_called()


def test_no_implicit_login_or_read_if_authorization_lost(desk):
    assert desk.faculty_context()[0] == {"role": "synthetic=credential"}
    desk.profiles["teacher"] = Mock(pages=[])
    desk.profiles["teacher"].cookies.return_value = []
    desk.shelf._access.side_effect = RuntimeError("secret")
    result = desk.term.run("inspect", desk, trial.export_stream)
    assert not result["success"] and "secret" not in str(result)
    desk.shelf._access.assert_called_once_with({})
    desk.guide.evaluate_handle.assert_not_called()


def test_selection_expired_when_schedule_changes_and_cannot_be_replayed(desk, monkeypatch):
    before = (("a", 1, None, 0, None, "one"),)
    changed = (("a", 2, None, 0, None, "two"),)
    monkeypatch.setattr(term, "catalog", lambda *_: changed)
    desk.term.pending = ("save", before, b"manifest")
    assert not desk.term.run("save", desk, trial.export_stream)["success"]
    monkeypatch.setattr(term, "catalog", lambda *_: before)
    assert not desk.term.run("save", desk, trial.export_stream)["success"]
    assert not desk.downloads.exists()


def test_read_failure_and_guide_navigation_do_not_leave_private_files(desk, monkeypatch):
    monkeypatch.setattr(term, "catalog", lambda *_: ())
    desk.guide.url = "https://unrelated.invalid/"
    assert not desk.term.run("inspect", desk, trial.export_stream)["success"]
    desk.guide.evaluate_handle.assert_not_called()
    desk.guide.url = desk.guide_url
    picked = Selected(b"short", size=8)
    desk.guide.evaluate_handle.return_value = picked
    assert not desk.term.run("inspect", desk, trial.export_stream)["success"]
    assert picked.closed and desk.term.pending is None and not desk.downloads.exists()


def test_unlisted_dirty_draft_blocks_whole_class_but_unrelated_page_does_not(desk):
    prefix = desk.room["base"] + "/drafts/"
    hidden = Mock(url=prefix + "row-21")
    hidden.is_closed.return_value = False
    hidden.evaluate.return_value = True
    other = Mock(url="https://another.invalid/drafts/row-21")
    other.is_closed.return_value = False
    desk.faculty_context = lambda: ({"session": "synthetic"}, [other, hidden])
    result = desk.term.run("preview", desk, trial.export_stream)
    assert not result["success"] and "수정 중인" in result["notice"]
    other.evaluate.assert_not_called()
    hidden.evaluate.assert_called_once()


def test_exit_risk_tracks_live_versions_of_zip_and_recovery_without_reading_archives(desk, monkeypatch):
    original = ("secret-draft", 2, "published", 0, None, None)
    edited = ("secret-draft", 2, "published", 1, None, None)
    extra = ("another", 1, "second", 0, None, None)
    current = Mock(return_value=frozenset((original, extra)))
    monkeypatch.setattr(term, "published_keys", current)
    desk.display = {}
    risk = desk.term.published_risk
    assert risk(desk) == 2
    before = desk.exit_warning()
    current.return_value = frozenset((edited, extra))
    assert risk(desk) == 2 and before != desk.exit_warning()
    path = desk.downloads.with_suffix(".zip")
    path.write_bytes(b"private")
    desk.term.last_export = (path, term._stamp(path), (original, extra))
    monkeypatch.setattr(term, "ZipFile", Mock(side_effect=AssertionError("must not read ZIP")))
    assert risk(desk) == 1
    vault = Mock()
    vault.status.return_value = "stamp"
    desk.recovery = SimpleNamespace(vault=vault, blocked=False, stamp="stamp", bound="stamp", saved=(edited,))
    assert risk(desk) == 0 and not any(desk.exit_warning())
    vault.status.return_value = "different"
    assert risk(desk) == 1
    path.rename(path.with_suffix(".old"))
    path.write_bytes(b"changed")
    assert risk(desk) == 2
    desk.term.last_export = (path, term._stamp(path), (edited, extra))
    assert risk(desk) == 0
    path.unlink()
    assert risk(desk) == 2
    desk.shelf._access.side_effect = RuntimeError("private")
    assert risk(desk) is None and any(desk.exit_warning())
    assert "private" not in repr(desk.exit_warning())


def test_exit_command_cannot_delete_changed_published_content_without_reconfirmation(desk, monkeypatch):
    key = ("draft", 2, "published", 0, None, None)
    changed = ("draft", 2, "published", 1, None, None)
    monkeypatch.setattr(term, "published_keys", Mock(side_effect=[frozenset([key]), frozenset([changed]),
                                                                frozenset([changed])]))
    desk.profiles = {"guide": SimpleNamespace(pages=[desk.guide])}
    desk.display = dict(stage="ready", grading=False)
    desk.refresh = lambda: desk.update(publishedRisk=desk.term.published_risk(desk))
    desk.last_check = float("inf")
    desk.refresh()
    caller = {"page": desk.guide, "frame": desk.guide.main_frame}
    desk.action(caller, "finish")
    assert desk.step() and desk.display["stage"] == "ready"
    assert "보관 상태" in desk.display["message"] and "published" not in str(desk.display.values())
    desk.action(caller, "finish")
    assert not desk.step() and desk.display["stage"] == "closing"
