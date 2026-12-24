"""The R10.34.1 builder may only publish its original, reviewed bytes."""
from hashlib import sha256
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_portal as legacy
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Packaging runs on the institution build host")


def test_legacy_editor_must_match_even_when_supplied_explicitly(tmp_path, monkeypatch):
    reviewed = b"reviewed historical editor"
    monkeypatch.setattr(legacy, "EDITOR", sha256(reviewed).hexdigest())
    monkeypatch.setattr(legacy.python_faculty_lesson, "render", lambda: reviewed)
    assert legacy._editor(None) == reviewed
    monkeypatch.setattr(legacy.python_faculty_lesson, "render", lambda: b"newer editor")
    with pytest.raises(ValueError, match="--reviewed-editor"):
        legacy._editor(None)

    original = tmp_path / "MAKE-LESSON.html"
    original.write_bytes(reviewed)
    assert legacy._editor(original) == reviewed
    alias = tmp_path / "alias.html"
    alias.symlink_to(original)
    with pytest.raises(ValueError):
        legacy._editor(alias)
    original.write_bytes(reviewed + b" ")
    with pytest.raises(ValueError, match="--reviewed-editor"):
        legacy._editor(original)


@pytest.mark.parametrize("changed", ["student", "instructor"])
def test_unreviewed_output_never_published(tmp_path, monkeypatch, changed):
    old = legacy.delivery.RELEASES[legacy.BASE]
    new = legacy.delivery.RELEASES[legacy.VERSION]
    source = tmp_path / old["instructor"][0]
    target = tmp_path / legacy.NAME
    with ZipFile(source, "x") as z:
        for path in legacy.delivery.PREVIEWS[legacy.BASE]:
            z.writestr(path, b"old")
    for pins, role, content in ((old, "instructor", source.read_bytes()),
                                (old, "student", b"old"), (new, "student", b"practice")):
        monkeypatch.setitem(pins, role, (pins[role][0], len(content), sha256(content).hexdigest()))
    monkeypatch.setattr(legacy, "EDITOR", sha256(b"reviewed").hexdigest())
    editor = tmp_path / "MAKE-LESSON.html"
    editor.write_bytes(b"reviewed")
    lab = b"unreviewed" if changed == "student" else b"practice"
    monkeypatch.setattr(legacy.portal_labs, "build", lambda *args: (b"unreviewed", lab))
    with pytest.raises(ValueError, match=new[changed][0]):
        legacy.build(source, target, reviewed_editor=editor)
    assert set(tmp_path.iterdir()) == {source, editor}
