"""Synthetic input checks for the Mac packager. No live browser, server or Docker."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
try:
    import prepare_faculty_live_4920 as demo
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX link checks")


def _zip(entries):
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for name, body in entries.items():
            archive.writestr(name, body)
    return out.getvalue()


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    standard, delivery = root / "standard", root / "delivery"
    teacher = "faculty/" + demo.live.host.TEACHER
    qa = _zip({name: name.encode() for name in (*demo.live.QA, "qa-requirements.txt")})
    runner = _zip({"check-python-institution.pyz": qa})
    names = dict(KIT=standard / "Autograde-Institution-Python.tar.gz", RUNNER=standard / "Web-Class.pyz",
                 STUDENT=root / "saved.zip", teacher=delivery / teacher,
                 offline=delivery / "operations/offline" / demo.live.OFFLINE)
    for key, path in names.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(runner if key == "RUNNER" else key.encode())
        digest = sha256(path.read_bytes()).hexdigest()
        if key == "teacher":
            monkeypatch.setitem(demo.live.PINS, teacher, digest)
        elif key == "offline":
            monkeypatch.setitem(demo.live.setup.OFFLINE, demo.live.OFFLINE, digest)
        else:
            monkeypatch.setattr(demo, key, digest)
    monkeypatch.setattr(demo, "CHECKER", sha256(qa).hexdigest())
    return names, (standard, delivery, names["STUDENT"])


def test_uses_the_new_student_handout_and_original_teacher(inputs):
    names, args = inputs
    kit, files, bundle = demo.verified_inputs(*args)
    assert kit == (b"KIT", b"qa-requirements.txt")
    assert files["student/" + demo.live.host.STUDENT] == b"STUDENT"
    assert files["faculty/" + demo.live.host.TEACHER] == b"teacher"
    assert bundle == names["offline"]


@pytest.mark.parametrize("item", ["KIT", "RUNNER", "STUDENT", "teacher", "offline", "CHECKER", "alias"])
def test_rejects_changed_or_aliased_inputs(inputs, monkeypatch, item):
    names, args = inputs
    if item == "CHECKER":
        monkeypatch.setattr(demo, "CHECKER", "0" * 64)
    elif item == "alias":
        target = names["STUDENT"]
        real = target.rename(target.with_name("same-bytes.zip"))
        target.symlink_to(real)
    else:
        names[item].write_bytes(b"replaced")
    with pytest.raises(ValueError):
        demo.verified_inputs(*args)
