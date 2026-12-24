"""Exercise the standalone demo builder without copying release data into Git."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_tryout as demo
finally:
    sys.path.pop(0)


@pytest.fixture
def sample(tmp_path, monkeypatch):
    folder = tmp_path / "sample"
    folder.mkdir()
    content = {"lessons": [{"cases": [{"input": n} for n in ("30", "50", "31")],
                             "unpublished": "do-not-include"}],
               "notices": ["demo"] * 14, "bridge": "<script>void 0</script>"}
    raw = ('<script type="application/json" id="data">' + demo.field._json(content) +
           '</script><script>privateShell()</script>').encode()
    (folder / "practice.html").write_bytes(raw)
    monkeypatch.setattr(demo, "EXERCISE", sha256(raw).hexdigest())
    shots = {}
    for label, (name, _) in demo.SHOTS.items():
        path = folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(label.encode())
        shots[label] = (name, sha256(label.encode()).hexdigest())
    monkeypatch.setattr(demo, "SHOTS", shots)
    (folder / "unrelated.txt").write_text("privateNotes", encoding="utf-8")
    return folder, tmp_path / "demo.html"


def test_reviewed_content_only_and_repeatable(sample):
    source, output = sample
    result = demo.build(source, output)
    raw = output.read_bytes()
    assert raw == demo.render(source)
    assert sha256(raw).hexdigest() == result["sha256"]
    assert result["offline"] and not result["production_approved"]
    assert b"connect-src 'none'" in raw and raw.count(b"data:image/png;base64,") == 4
    assert not any(v in raw for v in (b"privateShell", b"do-not-include", b"privateNotes", b"@@"))
    with pytest.raises(ValueError):
        demo.build(source, output)
    assert raw == output.read_bytes()


@pytest.mark.parametrize("asset", ["practice.html", "faculty/readiness.png", "hint.png"])
def test_unreviewed_or_absent_input_never_creates_output(sample, asset):
    source, output = sample
    path = source / asset
    path.write_bytes(b"unreviewed")
    with pytest.raises(ValueError):
        demo.build(source, output)
    assert not output.exists()
    path.unlink()
    with pytest.raises((ValueError, OSError)):
        demo.build(source, output)
    assert not output.exists()


def test_reject_changed_runner_and_non_html_destination(sample, monkeypatch):
    source, output = sample
    monkeypatch.setattr(demo.field, "RUNNER_HASH", "0" * 64)
    with pytest.raises(ValueError, match="실행기"):
        demo.build(source, output)
    with pytest.raises(ValueError, match="HTML"):
        demo.build(source, output.with_suffix(".zip"))
    assert not output.exists() and not output.with_suffix(".zip").exists()
