"""Boundaries between the offline teaching board and the private class."""
from pathlib import Path
import queue
import re
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_trial_board as board
    from scripts.portal_trial import trial
finally:
    sys.path.pop(0)


def test_standalone_policy_pins_same_public_style_and_script_as_the_app():
    html = board.board_bytes().decode()
    policy, = re.findall(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', html)
    headers = trial.guide_headers(html)
    assert set(policy.split("; ")) | {"frame-ancestors 'none'"} == set(headers["Content-Security-Policy"].split("; "))
    assert "default-src 'none'" in policy and policy.count("sha256-") == 2
    assert headers["Cache-Control"] == "no-store" and headers["Referrer-Policy"] == "no-referrer"
    assert not re.search(r"@@|localStorage|sessionStorage|fetch\(|XMLHttpRequest|trialAction|document\.cookie|"
                         r"student_key|submission_id|/courses/|99000[1-3]", html, re.I)


@pytest.mark.parametrize("marker", ["@@EXAMPLES@@", "@@script@@", "@@style@@", "</ScRiPt>"])
def test_template_must_have_unique_slots_and_cannot_be_escaped(tmp_path, monkeypatch, marker):
    template = (board.HERE / "teaching_board.html").read_text(encoding="utf-8")
    (tmp_path / "teaching_board.html").write_text(template + (marker if marker.startswith("@") else ""),
                                                  encoding="utf-8")
    (tmp_path / "teaching_examples.js").write_text(marker, encoding="utf-8")
    monkeypatch.setattr(board, "HERE", tmp_path)
    with pytest.raises(ValueError):
        board.board_bytes()


def test_build_writes_one_file_and_never_overwrites(tmp_path, monkeypatch):
    output = tmp_path / "demo.html"
    monkeypatch.setattr(sys, "argv", ["build_trial_board.py", "--output", str(output)])
    board.main()
    assert output.read_bytes() == board.board_bytes()
    output.write_bytes(b"reviewed")
    with pytest.raises(FileExistsError):
        board.main()
    assert output.read_bytes() == b"reviewed"


def test_only_guide_can_request_public_board_without_a_payload():
    ui = trial.Portals.__new__(trial.Portals)
    ui.guide_url = "https://example.invalid/guide"
    ui.guide = SimpleNamespace(main_frame=object(), url=ui.guide_url)
    ui.commands = queue.Queue()
    ui.display = {"stage": "ready"}
    source = {"page": ui.guide, "frame": ui.guide.main_frame}
    ui.action(source, "board")
    assert ui.commands.get_nowait() == "board"
    for caller, value in [(source, "student"), (source, []), (source | {"frame": object()}, None),
                          (source | {"page": object()}, None)]:
        with pytest.raises(ValueError):
            ui.action(caller, "board", value)
    ui.guide.url += "/elsewhere"
    with pytest.raises(ValueError):
        ui.action(source, "board")
    ui.guide.url = ui.guide_url
    ui.display["stage"] = "starting"
    with pytest.raises(ValueError):
        ui.action(source, "board")
    assert ui.commands.empty()


def test_leaving_the_public_board_open_does_not_keep_a_private_class_alive():
    ui = trial.Portals.__new__(trial.Portals)
    ui.profiles = {"board": SimpleNamespace(pages=[SimpleNamespace(is_closed=lambda: False)]),
                   "guide": SimpleNamespace(pages=[])}
    with pytest.raises(trial.WindowsClosed):
        ui.step()
