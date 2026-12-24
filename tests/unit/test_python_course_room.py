"""Test the Python demo handoff using two complete small releases and real verifiers."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def classroom_fixture(base, module, monkeypatch):
    page = {"publicBody": b64encode(b"lesson").decode(), "lessons": []}
    for name in module.STUDENTS:
        key = name.removeprefix("Autograde-Python-").removesuffix(".zip")
        handout = dict(start=b64encode(key.encode()).decode(), end="", name=name,
                       digest=sha256(key.encode() + b"lesson").hexdigest())
        page["lessons"].append(dict(key=key, handout=handout, solution="CLASSROOM-SECRET"))
    body = b'<script type="application/json" id="data">' + json.dumps(page).encode() + b"</script>"
    archive = base / module.ARCHIVE
    with ZipFile(archive, "x") as z:
        z.writestr("교수자용-수업시작.html", body)
    report = base / module.REPORT
    report.write_bytes(b"mac evidence")
    monkeypatch.setattr(module, "ZIP_PIN", digest(archive))
    monkeypatch.setattr(module, "PAGE_PIN", sha256(body).hexdigest())
    monkeypatch.setattr(module.mac, "DELIVERY_PIN", digest(report))
    module.build(base / "classroom", archive, report)


def term_fixture(base, module, monkeypatch):
    instructor = module.PINS["instructor"]
    preview = base / module.semester.PREVIEW
    preview.write_bytes(b"obsolete preview")
    intro = base / module.INTRO
    with ZipFile(intro, "x") as z:
        z.writestr(preview.name, preview.read_bytes())
    pack = base / module.semester.PACK
    with ZipFile(pack, "x") as z:
        for name in module.semester.STUDENTS:
            z.writestr("student/" + name, b"obsolete handout")
    monkeypatch.setitem(module.semester.PINS, pack.name, digest(pack))
    for pins in (instructor, module.PINS["institution"]):
        for name in pins:
            source = base / name
            if not source.exists():
                source.write_bytes(name.encode())
            monkeypatch.setitem(pins, name, digest(source))
    module.build(base / "term", intro=intro, mac=base, catalog=pack,
                 install=base / module.INSTALL, notices=base / module.NOTICES)


@pytest.fixture
def room(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import build_python_course_room as tool
    base = tmp_path.resolve()
    classroom_fixture(base, tool.portable, monkeypatch)
    term_fixture(base, tool.term_kit, monkeypatch)
    samples = base / "samples"
    for role, pins in tool.SAMPLES.items():
        (samples / role).mkdir(parents=True)
        for name in pins:
            source = samples / role / name
            source.write_bytes((role + " " + name).encode())
            monkeypatch.setitem(pins, name, digest(source))
    (samples / "student" / "roster.csv").write_bytes(b"never distribute")
    (samples / "SHA256SUMS").write_bytes(b"ignore untrusted manifest")
    template = base / "template.html"
    template.write_bytes(b"<h1>@RELEASE@</h1><p>@MANIFEST@</p>")
    monkeypatch.setattr(tool, "TEMPLATE", template)
    return tool, base / "room", dict(classroom=base / "classroom", term=base / "term", samples=samples)


def test_cross_release_handoff(room):
    tool, out, inputs = room
    assert tool.portable.RELEASE == tool.RELEASE == "R10.26"
    result = tool.build(out, **inputs)
    assert result == tool.check(out)
    assert result["artifacts"] == 21 and result["production_approved"] is False
    manifest = out / "verification/delivery.json"
    assert digest(manifest) == result["manifest_sha256"]
    assert (out / tool.HOME).read_text() == f"<h1>R10.26</h1><p>{digest(manifest)}</p>"
    rows = json.loads(manifest.read_bytes())["artifacts"]
    assert sum(r["audience"] == "student" for r in rows) == 12
    assert sum(r["audience"] == "instructor" for r in rows) == 6
    assert sum(r["audience"] == "institution" for r in rows) == 3
    for row in rows:
        role, name = row["audience"], row["name"]
        assert row["sha256"] == digest(out / role / name)
        if role == "student":
            assert name.endswith(".zip") and row["release"] == tool.RELEASE
            data = (out / role / name).read_bytes()
            assert all(text not in data for text in (b"CLASSROOM-SECRET", b"obsolete", b"instructor"))
        if role == "institution" or name in ("START.html", tool.term_kit.semester.APP):
            assert row["release"] == "R10.23"
    assert not (out / "instructor" / tool.term_kit.semester.PREVIEW).exists()
    assert not (out / "instructor" / tool.term_kit.semester.PACK).exists()
    assert not list(out.rglob("*.csv"))
    with pytest.raises(ValueError):
        tool.build(out, **inputs)
    assert tool.check(out) == result


@pytest.mark.parametrize("fault", ["zip", "template", "missing", "hardlink", "symlink", "term", "classroom", "swapped"])
def test_bad_input_leaves_no_partial_delivery(room, fault):
    tool, out, inputs = room
    source = inputs["samples"] / "student/Autograde-Student-Bus.zip"
    if fault == "zip":
        source.write_bytes(b"not reviewed")
        (inputs["samples"] / "SHA256SUMS").write_text(f"{digest(source)}  student/{source.name}\n")
    elif fault == "template":
        tool.TEMPLATE.write_text("static text without the review digest")
    elif fault == "missing":
        source.unlink()
    elif fault == "hardlink":
        os.link(source, out.parent / "linked")
    elif fault == "symlink":
        moved = source.rename(out.parent / "student.zip")
        source.symlink_to(moved)
    elif fault == "term":
        (inputs["term"] / "verification/VERIFY.html").write_bytes(b"changed")
    elif fault == "classroom":
        (inputs["classroom"] / "student" / tool.portable.STUDENTS[0]).write_bytes(b"fake")
    elif fault == "swapped":
        source.write_bytes((inputs["samples"] / "instructor/Autograde-Instructor-Bus.zip").read_bytes())
    with pytest.raises((OSError, ValueError)):
        tool.build(out, **inputs)
    assert not out.exists() and not list(out.parent.glob(".course-room-*"))


@pytest.mark.parametrize("target", ["student/Autograde-Student-Loop.zip", "instructor/Autograde-Instructor-Bus.zip",
                                    "instructor/START.html", "institution/Autograde-Class-Notices-R10.23.zip",
                                    "START-HERE.html", "student/private.py", "verification/delivery.json",
                                    "verification/Autograde-Verify.pyz", "verification/VERIFY.html"])
def test_misplaced_or_changed_output_fails_check(room, target):
    tool, out, inputs = room
    tool.build(out, **inputs)
    (out / target).write_bytes(b"replacement")
    with pytest.raises(ValueError):
        tool.check(out)


def test_disallow_output_inside_any_input(room):
    tool, _, inputs = room
    for source in inputs.values():
        with pytest.raises(ValueError):
            tool.build(source / "new", **inputs)
        assert not (source / "new").exists()


def test_source_replaced_after_preflight_is_not_delivered(room, monkeypatch):
    tool, out, inputs = room
    copy = tool.term_kit._copy

    def switch_before_copy(source, *args):
        if source.name == tool.portable.STUDENTS[1]:
            source.write_bytes(b"late replacement")
        copy(source, *args)

    monkeypatch.setattr(tool.term_kit, "_copy", switch_before_copy)
    with pytest.raises(ValueError):
        tool.build(out, **inputs)
    assert not out.exists()


def test_concurrent_empty_destination_not_overwritten(room, monkeypatch):
    tool, out, inputs = room
    publish = tool._publish

    def reserve_then_publish(stage, destination):
        destination.mkdir()
        publish(stage, destination)

    monkeypatch.setattr(tool, "_publish", reserve_then_publish)
    with pytest.raises(FileExistsError):
        tool.build(out, **inputs)
    assert not list(out.iterdir())
    assert not list(out.parent.glob(".course-room-*"))
