"""The projected lesson accepts approved images and mirrors both Python answers."""
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
LESSON = ROOT / "src/autograde/workshops/python_bicycle/instructor"
preview = runpy.run_path(str(ROOT / "scripts/build_python_feedback_preview.py"))
render = preview["render"]


def test_unreviewed_screen_stops_before_output(tmp_path):
    name, _ = preview["SCREENS"]["FIRST"]
    (tmp_path / name).write_bytes(b"unreviewed classroom")
    with pytest.raises(ValueError, match="Review synthetic screenshot"):
        render(tmp_path)


def test_only_allowlisted_screens_are_embedded(tmp_path, monkeypatch):
    for key, (name, _) in preview["SCREENS"].items():
        data = key.encode()
        (tmp_path / name).write_bytes(data)
        monkeypatch.setitem(preview["SCREENS"], key, (name, hashlib.sha256(data).hexdigest()))
    (tmp_path / "private.png").write_bytes(b"not reviewed")
    page = render(tmp_path)
    assert page.count("data:image/png;base64,") == 3
    assert "@FIRST@" not in page and "@SECOND@" not in page and "@SCORES@" not in page
    assert "private.png" not in page


def test_both_versions_match_python_for_every_valid_input():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is needed to run the offline browser calculation")
    html = (ROOT / "scripts/python_feedback_preview.html").read_text(encoding="utf-8")
    script = html[html.index("function calculate("):html.index("function runExample(")]
    output = subprocess.check_output(
        [node, "-e", script + """
            console.log(JSON.stringify(Array.from({length:1440},
                (_,i)=>[calculate(i+1,false),calculate(i+1,true)])))
        """], timeout=10)
    answers = [runpy.run_path(str(LESSON / f"{name}.py"))["rental_fee"] for name in ("partial", "solution")]
    assert json.loads(output) == [[answer(m) for answer in answers] for m in range(1, 1441)]
