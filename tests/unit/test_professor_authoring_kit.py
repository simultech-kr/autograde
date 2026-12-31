from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_professor_authoring_kit as kit
finally:
    sys.path.pop(0)


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    instructor = root / "private"
    instructor.mkdir()
    editor, sample = instructor / kit.EDITOR, instructor / kit.SAMPLE
    editor.write_bytes(b"editor")
    sample.write_bytes(b"example")
    (instructor / "grades.csv").write_bytes(b"never exported")
    workshop = root / kit.WORKSHOP
    with ZipFile(workshop, "x") as archive:
        for name in kit.PAGES:
            archive.writestr(name, "exercise " + name)
    for path in (editor, sample, workshop):
        raw = path.read_bytes()
        monkeypatch.setitem(kit.PINS, path.name, (len(raw), sha256(raw).hexdigest()))
    return instructor, workshop, root / kit.ARCHIVE


def test_handoff_only_contains_teaching_materials_and_keeps_pages_exact(inputs):
    instructor, workshop, dest = inputs
    digest = kit.build(*inputs)
    assert sha256(dest.read_bytes()).hexdigest() == digest
    with ZipFile(dest) as archive:
        assert len(archive.infolist()) == 7
        assert archive.read("instructor-only/" + kit.EDITOR) == b"editor"
        assert archive.read("instructor-only/" + kit.BICYCLE) == b"example"
        with ZipFile(workshop) as pages:
            for name in kit.PAGES:
                assert archive.read("workshop/" + name) == pages.read(name)
        home = archive.read("START.html").decode()
        assert "교수자 전용" in home and "성적 반영" in home and "체크 지우기" in home
        assert "grades.csv" not in home and "https://" not in home and "@@" not in home
        assert "default-src 'none'" in home and home.count("sha256-") == 2
    with pytest.raises(ValueError):
        kit.build(*inputs)
    second = instructor / kit.ARCHIVE
    assert kit.build(instructor, workshop, second) == digest


@pytest.mark.parametrize("key", [kit.EDITOR, kit.SAMPLE, kit.WORKSHOP])
def test_wrong_input_digest_aborts_before_publish(inputs, key):
    instructor, workshop, dest = inputs
    path = workshop if key == kit.WORKSHOP else instructor / key
    path.write_bytes(b"x" + path.read_bytes()[1:])
    with pytest.raises(ValueError, match="원본"):
        kit.build(*inputs)
    assert not dest.exists()


def test_unplanned_workshop_member_refused_even_with_known_digest(inputs, monkeypatch):
    _, workshop, dest = inputs
    with ZipFile(workshop, "a") as archive:
        archive.writestr("private-roster.csv", b"unrelated")
    data = workshop.read_bytes()
    monkeypatch.setitem(kit.PINS, kit.WORKSHOP, (len(data), sha256(data).hexdigest()))
    with pytest.raises(ValueError, match="구성"):
        kit.build(*inputs)
    assert not dest.exists()


@pytest.mark.parametrize("typ", ["dangling", "external", "duplicate"])
def test_template_fails_on_broken_navigation(inputs, monkeypatch, typ):
    instructor, _, dest = inputs
    template = instructor / "guide.html"
    source = kit.TEMPLATE.read_text(encoding="utf-8")
    fragment = {"dangling": '<a href="#missing">', "external": '<a href="https://example.org">',
                "duplicate": '<section id="move">'}[typ]
    template.write_text(source + fragment, encoding="utf-8")
    monkeypatch.setattr(kit, "TEMPLATE", template)
    with pytest.raises(ValueError):
        kit.build(*inputs)
    assert not dest.exists()
