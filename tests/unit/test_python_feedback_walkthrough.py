"""Keep the offline .30 presentation limited to the four reviewed synthetic panels."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from runpy import run_path

import pytest

walkthrough = run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_python_feedback_walkthrough.py"))


def test_reproduce_reviewed_feedback_from_synthetic_classroom():
    root = Path(__file__).resolve().parents[2]
    data = walkthrough["render"]((root / "docs/operations/python-feedback-1049-30").resolve())
    assert sha256(data).hexdigest() == "52920500be366a55d2f3ae86afa8ab2031fde96c4b6976eacac34546927de75b"


@pytest.fixture
def panels(tmp_path, monkeypatch):
    for key in walkthrough["CAPTURES"]:
        raw = b"demo-" + key.encode()
        (tmp_path / (key + ".png")).write_bytes(raw)
        monkeypatch.setitem(walkthrough["CAPTURES"], key, sha256(raw).hexdigest())
    return tmp_path.resolve()


def test_feedback_only_renders_pinned_panels_offline(panels):
    (panels / "other.png").write_bytes(b"other-data")
    html = walkthrough["render"](panels)
    assert len(walkthrough["CAPTURES"]) == html.count(b"data:image/png;base64,") == 4
    assert b64encode(b"other-data") not in html
    assert b"http:" not in html and b"https:" not in html and b"default-src 'none'" in html
    assert html.count(b"<section ") == html.count(b"aria-controls=") == 4
    for marker in ("410열", "비공개", "이전 최고점", "누적 제출 2회", "R10.49.30"):
        assert marker.encode() in html


@pytest.mark.parametrize("key", list(walkthrough["CAPTURES"]))
def test_feedback_rejects_a_different_student_or_capture(panels, key):
    (panels / (key + ".png")).write_bytes(b"unreviewed")
    with pytest.raises(ValueError, match="검토한 캡처"):
        walkthrough["render"](panels)


def test_feedback_rejects_missing_panel(panels):
    (panels / "teacher.png").unlink()
    with pytest.raises(ValueError, match="검토한 화면"):
        walkthrough["render"](panels)
