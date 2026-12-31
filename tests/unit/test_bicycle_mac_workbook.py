"""Workbook mode, stage and shutdown contracts without touching a real browser or Docker."""
from hashlib import sha256
from pathlib import Path
from queue import SimpleQueue
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_bicycle_mac_entry import classroom, entry, launch  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.bicycle_mac import workbook_room as room
    from scripts.portal_trial import live_supervisor
finally:
    sys.path.pop(0)


@pytest.mark.parametrize("option", ["--workbook", "--workbook-check", "--workbook-desk-check"])
def test_only_requested_modes_can_enter_workbook_classroom(classroom, monkeypatch, option):
    checking = option == "--workbook-check"

    def run(live, directory, mode, commands, checkpoint, progress):
        assert live is classroom.live and mode == option
        assert commands.empty() is checking
        classroom.temp = directory
        (directory / "trial-synthetic").write_bytes(b"private")
        checkpoint("BROWSER")
        checkpoint("PREVIEW")
        if checking:
            for step in ("CHECKDRAFT", "CHECKGRADE", "CHECKRESULTS"):
                checkpoint(step)
        else:
            progress("READY")
            progress("GUIDE")

    monkeypatch.setitem(sys.modules, "workbook_room", SimpleNamespace(run=run))
    classroom.sys.argv[1] = option
    assert entry.main() == 0
    outcome = ["ENGINE", "FILES", "PORTAL", "BROWSER", "PREVIEW"]
    if checking:
        outcome += ["CHECKDRAFT", "CHECKGRADE", "CHECKRESULTS"]
    elif option == "--workbook-desk-check":
        outcome += ["READY", "GUIDE"]
    else:
        outcome += ["READY"]
    assert classroom.sys.stdout.getvalue().splitlines() == outcome + ["CLEAN", "PASSED" if checking else "CLOSED"]
    assert not classroom.temp.exists()
    classroom.lesson.assert_not_called()
    classroom.supervisor.assert_not_called()


@pytest.mark.skipif(not hasattr(room.os, "O_NOFOLLOW"), reason="Mac file descriptor checks")
def test_private_package_cannot_be_swapped_or_redirected(monkeypatch, tmp_path):
    folder = tmp_path / "Faculty"
    folder.mkdir()
    data = b"inert fixture"
    monkeypatch.setattr(room, "DIGEST", sha256(data).hexdigest())
    target = folder / "Workbook-instructor.zip"
    target.write_bytes(data)
    assert room._package(tmp_path) == data
    target.write_bytes(data + b"extra")
    with pytest.raises(ValueError):
        room._package(tmp_path)
    target.unlink()
    original = tmp_path / "outside"
    original.write_bytes(data)
    target.symlink_to(original)
    with pytest.raises(OSError):
        room._package(tmp_path)


@pytest.fixture
def desk(monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright.sync_api", SimpleNamespace(Error=RuntimeError))
    monkeypatch.setitem(sys.modules, "live_supervisor", live_supervisor)
    origin = "https://127.0.0.1:1234"
    active = Mock(url=origin + "/draft")
    other = Mock(url="https://example.invalid")
    return Mock(is_connected=lambda: True), SimpleNamespace(pages=[other, active]), origin, SimpleQueue(), []


@pytest.mark.parametrize("end", ["finish", "last-window", "wall-clock", "monotonic"])
def test_focus_is_local_and_last_window_or_either_clock_ends_trial(monkeypatch, desk, end):
    browser, ctx, origin, pipe, stages = desk
    other, active = ctx.pages
    clock = dict(monotonic=0, wall=0)
    monkeypatch.setattr(room, "time", SimpleNamespace(monotonic=lambda: clock["monotonic"], time=lambda: clock["wall"]))
    room_seconds = 30 * 60

    def command(*_):
        if end == "finish":
            pipe.put("finish")
        elif end == "last-window":
            ctx.pages.clear()
        elif end == "wall-clock":
            clock["wall"] += room_seconds
        else:
            clock["monotonic"] += room_seconds
        if other.wait_for_timeout.call_count > 1:
            pytest.fail("Did not close at deadline")

    def report(stage):
        stages.append(stage)
        pipe.put("show-guide")

    other.wait_for_timeout.side_effect = command
    room._present(browser, ctx, origin, pipe, report, checking=True)
    assert stages == ["READY", "GUIDE"]
    other.bring_to_front.assert_not_called()
    active.bring_to_front.assert_called_once_with()


def test_parent_eof_prevents_ready(desk):
    browser, ctx, origin, pipe, stages = desk
    pipe.put("finish")
    room._present(browser, ctx, origin, pipe, stages.append, checking=False)
    assert not stages
