"""Focused checks of the instructor-only handoff without loading a Python runtime."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_rehearsal as kit
finally:
    sys.path.pop(0)


def fixture_editor():
    data = dict(worker="worker", bridge="<script>bridge</script>", assets={}, version="test",
                notices=[], pyodide="example", studentShell="do not copy")
    examples = [dict(key="bicycle" if i == 0 else str(i), task="</script><b>text</b>")
                for i in range(12)]
    return ('<script type="application/json" id="runtime">' + json.dumps(data).replace("<", r"\u003c") +
            '</script>\nconst lessons=' + json.dumps(examples) + ';\n').encode()


def test_data_cannot_add_markup_and_only_reviewed_scripts_are_permitted(monkeypatch):
    monkeypatch.setattr(kit.teaching, "_page", lambda *args: None)
    raw = kit.render(fixture_editor(), b"example")
    page = raw.decode()
    assert page.count("<script") == 2 and page.count("</script>") == 2
    assert not any(item in page for item in ("@@", "do not copy", "unsafe-inline", "<b>text</b>"))
    payload = kit.teaching.portal.block(raw, "runtime")
    assert len(payload["lessons"]) == 12
    assert payload["lessons"][0]["description"].startswith("</script>")
    assert kit._pin("bridge") in page and kit._pin(kit._script()) in page
    assert kit._pin(page.split("<style>")[1].split("</style>")[0]) in page
    assert "connect-src 'none'" in page


def test_unreviewed_input_rejected_before_render(tmp_path):
    name = kit.teaching.APPROVED_EDITIONS[kit.RELEASE]["teaching"][0]
    (tmp_path / name).write_bytes(b"not reviewed")
    with pytest.raises(ValueError):
        kit.build(tmp_path)


def test_only_instructor_files_and_a_separate_entry(tmp_path, monkeypatch):
    original = {name: name.encode() for name in kit.handoff.TEACHER_FILES}
    monkeypatch.setattr(kit.teaching, "_read", lambda *_: kit.delivery._pack_preview(original))
    monkeypatch.setattr(kit, "render", lambda editor, example: b"local rehearsal")
    (tmp_path/"unrelated.csv").write_text("private")
    files = kit.build(tmp_path)
    assert files == kit.build(tmp_path)
    assert all(path.startswith("instructor-only/") or path in {kit.BUNDLE, "SHA256SUMS"} for path in files)
    with ZipFile(BytesIO(files[kit.BUNDLE])) as portable:
        assert set(portable.namelist()) == original.keys() | {"examples.html", "README.md", "SHA256SUMS"}
        assert portable.read("examples.html") == original["START.html"]
        assert portable.read("START.html") == b"local rehearsal"
        for name in portable.namelist():
            assert portable.read(name) == files["instructor-only/" + name]
            if name != "SHA256SUMS":
                assert sha256(portable.read(name)).hexdigest().encode() in portable.read("SHA256SUMS")
    original["extra"] = b"unexpected"
    with pytest.raises(ValueError, match="교수자 원본"):
        kit.build(tmp_path)


def test_duplicate_catalog_or_missing_exercise_rejected():
    editor = fixture_editor()
    with pytest.raises(ValueError):
        kit._lessons(editor + editor)
    with pytest.raises(ValueError):
        kit._lessons(editor.replace(b'"key": "1"', b'"key": "bicycle"'))
