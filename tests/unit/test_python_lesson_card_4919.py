"""The handout must never collect other release files, identities or staff material."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_lesson_card_4919 as handout
finally:
    sys.path.pop(0)


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for name, (src, _) in handout.PAGES.items():
        path = root / src
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(name.encode())
        monkeypatch.setitem(handout.PAGES, name, (src, sha256(path.read_bytes()).hexdigest()))
    return root


def test_bundle_contains_only_the_two_reviewed_pages_and_the_handout(source):
    (source / "faculty/private-groups.csv").write_bytes(b"private")
    (source / "passwords.csv").write_bytes(b"private")
    (source / "faculty/instructor.zip").write_bytes(b"private")
    payload = handout.faculty_kit(source, b"example")
    assert payload == handout.faculty_kit(source, b"example")
    with ZipFile(BytesIO(payload)) as kit:
        assert kit.namelist() == ["START.html", "Lesson.pdf", "9-steps.html"]
        assert kit.read("Lesson.pdf") == b"example"
        for name in ("9-steps.html", "START.html"):
            assert kit.read(name) == name.encode()


@pytest.mark.parametrize("path", ["START.html", "faculty/live-guide.html"])
def test_edited_page_rejected_even_when_the_filename_is_correct(source, path):
    (source / path).write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="모의 수업"):
        handout.faculty_kit(source, b"example")

