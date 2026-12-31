"""Reject a receipt for the wrong delivery or a plain Linux seat run."""
import json
from hashlib import sha256
from zipfile import ZipFile

import pytest

from scripts.ide import collect_windows_seat as handoff

IMAGE = "sha256:" + "a" * 64


def events():
    rows = [dict(event="archive-verified", image=IMAGE, sha256=handoff.PINS[handoff.seat.LINUX])]
    for i in (1, 2):
        rows.append(dict(seat=i, terminal=True, event="seat-ready", version="0.5.41",
                         gui="x11", sandbox="user-namespace"))
        rows.append(dict(seat=i, event="session-cleaned"))
    rows.append(dict(event="rotation-verified", seats=2, outsideFile="preserved", wslg=False,
                     payload="wsl2", display="ubuntu-x11", lateHistoryWrite="rejected"))
    return rows


def encode(rows):
    return "\n".join(map(json.dumps, rows)).encode()


def test_exit_and_interrupted_tests_cannot_substitute_for_each_other():
    rows = events()
    assert handoff.rotation(encode(rows), False, IMAGE) == rows
    with pytest.raises(ValueError):
        handoff.rotation(encode(rows), True, IMAGE)
    rows[-1].update(firstEditorExit="SIGKILL", localStudentBindings=2, staleBinding="rejected", concurrentLaunch="blocked")
    assert handoff.rotation(encode(rows), True, IMAGE) == rows
    with pytest.raises(ValueError):
        handoff.rotation(encode(rows), False, IMAGE)


@pytest.mark.parametrize("row,key,value", [
    (0, "image", "different"), (0, "sha256", "a"*64), (1, "version", "0.5.38"),
    (1, "terminal", 1), (2, "seat", 2), (3, "sandbox", "none"), (3, "gui", "wayland"),
    (4, "event", "pending"), (-1, "display", "wslg"), (-1, "wslg", True),
    (-1, "outsideFile", "gone"), (-1, "payload", "linux"), (-1, "lateHistoryWrite", "accepted"),
])
def test_wrong_evidence_rejected(row, key, value):
    rows = events()
    rows[row][key] = value
    with pytest.raises(ValueError):
        handoff.rotation(encode(rows), False, IMAGE)


def test_only_expected_files_from_one_directory(tmp_path):
    path = tmp_path / "test.zip"
    with ZipFile(path, "w") as z:
        z.writestr(handoff.NAME + "/file", b"verified")
    good = {"file": sha256(b"verified").hexdigest()}
    handoff.verify_zip(path, good)
    with pytest.raises(ValueError):
        handoff.verify_zip(path, {"file": sha256(b"other").hexdigest()})
    with ZipFile(path, "a") as z:
        z.writestr("private.log", b"never ship")
    with pytest.raises(ValueError):
        handoff.verify_zip(path, good)
