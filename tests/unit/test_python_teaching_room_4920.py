"""Offline professor handoff must contain only the exact inputs we reviewed."""
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_python_teaching_room_4920 as room
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="release assembly requires POSIX")


def digest(payload):
    return sha256(payload).hexdigest()


def sample(home, monkeypatch, extra=None):
    files = {
        "student/Autograde-Bicycle.zip": b"bicycle",
        "student/Autograde-Cafe.zip": b"cafe",
        "Instructor.zip": b"private-tests",
        "MAKE-LESSON.html": b"teacher",
        "START.html": b"workshop",
    }
    if extra:
        files[extra] = b"bad path"
    for group, (name, pin) in room.PACKAGES.items():
        data = room.packet(files if group == "faculty" else {"START.html": group.encode()})
        (home / f"{name}-R10.49.20.zip").write_bytes(data)
        monkeypatch.setitem(room.PACKAGES, group, (name, digest(data)))
    for name in room.SCREENS:
        data = name.encode()
        (home / name).write_bytes(data)
        monkeypatch.setitem(room.SCREENS, name, digest(data))
    real = room.approved

    def load(path, pin):
        if path.name == "수업 시연 안내.html":
            return b"guide"
        return real(path, pin)

    monkeypatch.setattr(room, "approved", load)
    (home / "real-students.csv").write_bytes(b"unreviewed-name")
    (home / "student.png").write_bytes(b"unreviewed-name")


def test_only_pinned_synthetic_files_are_bundled_and_csp_matches(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    sample(home, monkeypatch)
    packet = room.build(home, home)
    assert packet == room.build(home, home)
    with ZipFile(BytesIO(packet)) as z:
        assert all(b"unreviewed-name" not in z.read(f) for f in z.namelist())
        assert {f for f in z.namelist() if f.startswith("faculty/student/")} == {
            "faculty/student/Autograde-Bicycle.zip", "faculty/student/Autograde-Cafe.zip"}
        for name in ("START.html", "review.html"):
            source = z.read(name).decode()
            for tag in ("script", "style"):
                for code in re.findall(f"<{tag}>(.*?)</{tag}>", source, flags=re.S):
                    expected = b64encode(sha256(code.encode()).digest()).decode()
                    assert f"{tag}-src 'sha256-{expected}'" in source
            assert "@@" not in source and "default-src 'none'" in source
            # The static review page inherits the default. A scriptable page also sets it explicitly.
            assert all(value == "'none'" for value in re.findall(r"connect-src ([^;\"]+)", source))
            if "<script>" in source:
                assert "connect-src 'none'" in source
            for ref in re.findall(r'(?:href|src)="([^"]+)"', source):
                assert ref.partition("#")[0] in z.namelist()
        texts = json.loads(re.search(r"const downloads = (.*);", z.read("START.html").decode())[1])
        assert len(texts) == 4
        assert all(z.read(name) == b64decode(encoded, validate=True) for name, encoded in texts.items())
        handout = z.read("START.html").decode().split('<section id="handout"')[1].split("</section>")[0]
        assert set(re.findall(r'href="([^"]+)"', handout)) == {
            "faculty/student/Autograde-Bicycle.zip", "faculty/student/Autograde-Cafe.zip"}
        assert "Instructor.zip" not in handout


@pytest.mark.parametrize("target", ["third-score.png", "Autograde-Python-Teaching-R10.49.20.zip"])
def test_modified_proof_and_kit_are_rejected(tmp_path, monkeypatch, target):
    home = tmp_path.resolve()
    sample(home, monkeypatch)
    (home / target).write_bytes(b"other material")
    with pytest.raises(ValueError):
        room.build(home, home)


@pytest.mark.parametrize("name", ["../outside", "/outside", "nested/../outside", r"..\outside", "C:/outside"])
def test_path_mistakes_even_inside_a_pinned_kit_are_rejected(tmp_path, monkeypatch, name):
    home = tmp_path.resolve()
    sample(home, monkeypatch, name)
    with pytest.raises(ValueError, match="경로"):
        room.build(home, home)
