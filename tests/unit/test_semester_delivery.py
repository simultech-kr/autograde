"""Verify the evaluation handoff with non-executable synthetic lesson data and no signing keys."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest


pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX delivery builder")
SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import semester_delivery as tool

    source = tmp_path.resolve() / "delivery"
    mac, term = source / "mac", source / "semester"
    mac.mkdir(parents=True)
    (term / "student").mkdir(parents=True)
    (mac / tool.APP).write_bytes(b"synthetic application")
    (mac / "START.html").write_bytes(b"synthetic guide")
    (source / tool.PREVIEW).write_bytes(b"synthetic private preview")
    with ZipFile(term / tool.PACK, "x") as packed:
        packed.writestr("instructor/private.py", b"private synthetic instructor data")
        for i, name in enumerate(tool.STUDENTS):
            blob = f"synthetic exercise {i}".encode()
            packed.writestr("student/" + name, blob)
            (term / "student" / name).write_bytes(blob)
    for path in (mac / tool.APP, mac / "START.html", term / tool.PACK, source / tool.PREVIEW):
        monkeypatch.setitem(tool.PINS, path.name, sha256(path.read_bytes()).hexdigest())
    return tool, source, source / "verification"


def test_only_three_unsigned_evaluation_tools_with_exact_roles_and_same_manifest(delivery):
    tool, source, output = delivery
    result = tool.stage(source, output)
    assert result == tool.stage(source, output, check=True)
    assert set(result) == {p.name for p in output.iterdir()} == {
        "delivery.json", "Autograde-Verify.pyz", "VERIFY.html"}
    raw = (output / "delivery.json").read_bytes()
    manifest = json.loads(raw)
    assert manifest["production_approved"] is False
    entries = manifest["artifacts"]
    assert len(entries) == 14 and {row["release"] for row in entries} == {"R10.18"}
    assert {row["name"] for row in entries if row["audience"] == "instructor"} == {
        "Autograde-Class-Mac-arm64.zip", "START.html", "Autograde-Python-Semester-Teacher.zip",
        "Autograde-Python-Faculty.html"}
    for row in entries:
        if row["name"] in tool.STUDENTS:
            source_file = source / "semester" / "student" / row["name"]
            assert row["audience"] == "student"
            assert row["sha256"] == sha256(source_file.read_bytes()).hexdigest()
    cli = (output / "Autograde-Verify.pyz").read_bytes()
    with ZipFile(BytesIO(cli)) as archive:
        main = archive.read("__main__.py")
        assert b64encode(raw) in main and b"practice=False" in main
    screen = (output / "VERIFY.html").read_bytes()
    assert b64encode(raw) in screen and b'delivery.json.sig' in screen
    assert b'autograde-evaluation-v1@' in screen and b'autograde-practice-v1@' not in screen
    assert b'<option value="institution">' not in screen and b"01~10" in screen
    assert b"connect-src 'none'" in screen
    assert b"private synthetic" not in raw + cli + screen
    for tag in (b"script", b"style"):
        body, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", screen, re.S)
        assert tag + b"-src 'sha256-" + b64encode(sha256(body).digest()) + b"'" in screen
    # A missing detached signature cannot be treated as classroom approval.
    check = subprocess.run([sys.executable, "-IB", output / "Autograde-Verify.pyz",
                            "--audience", "student", "--artifact", source / "semester/student" / tool.STUDENTS[0]],
                           capture_output=True, timeout=10)
    assert check.returncode == 2 and b"--signature" in check.stderr
    with pytest.raises(ValueError):
        tool.stage(source, output)
    (output / "VERIFY.html").write_bytes(b"changed")
    with pytest.raises(ValueError):
        tool.stage(source, output, check=True)
    assert (output / "VERIFY.html").read_bytes() == b"changed"


@pytest.mark.parametrize("problem", ["application", "pack", "guide", "student", "swapped", "extra", "preview",
                                    "missing", "linked", "hardlinked", "new_member", "guide_as_student"])
def test_refuse_unreviewed_or_misrouted_files_before_creating_output(delivery, problem, monkeypatch):
    tool, source, output = delivery
    mac, term = source / "mac", source / "semester"
    pack = term / tool.PACK
    student = term / "student" / tool.STUDENTS[0]
    other = student.with_name(tool.STUDENTS[1])
    if problem in {"application", "pack", "guide", "student", "preview"}:
        path = {"application": mac / tool.APP, "pack": pack, "guide": mac / "START.html",
                "student": student, "preview": source / tool.PREVIEW}[problem]
        path.write_bytes(path.read_bytes() + b"tampered")
    elif problem == "swapped":
        student.write_bytes(other.read_bytes())
    elif problem == "extra":
        (student.parent / "answers.zip").write_bytes(pack.read_bytes())
    elif problem == "new_member":
        with ZipFile(pack, "a") as bundle:
            bundle.writestr("student/extra.zip", b"extra")
        monkeypatch.setitem(tool.PINS, tool.PACK, sha256(pack.read_bytes()).hexdigest())
    elif problem == "guide_as_student":
        student.write_bytes((mac / "START.html").read_bytes())
    elif problem == "linked":
        original = student.rename(term / "copy")
        student.symlink_to(original)
    elif problem == "hardlinked":
        os.link(pack, source / "copy")
    elif problem == "missing":
        student.unlink()
    with pytest.raises(ValueError):
        tool.stage(source, output)
    assert not output.exists()


def test_r1019_pin_selection_is_explicit_and_only_changes_the_app_and_guide(delivery):
    tool, source, output = delivery
    from semester_release_payload import R1019

    pins = tool.instructor_pins("R10.19")
    assert pins == {**tool.PINS, tool.APP: R1019.SHA256, "START.html": R1019.GUIDE}
    assert tool.instructor_pins("R10.18") == tool.PINS
    with pytest.raises(ValueError, match="버전"):
        tool.stage(source, output, release="R10.21")
    from semester_release_payload import R1020
    pins = tool.instructor_pins("R10.20")
    assert pins[tool.APP] == R1020.SHA256 and pins["START.html"] == R1020.GUIDE
    assert pins[tool.PREVIEW] != tool.PINS[tool.PREVIEW]
    assert pins[tool.PACK] == tool.PINS[tool.PACK]
    with pytest.raises(ValueError, match=tool.APP):
        tool.stage(source, output, release="R10.19")
    assert not output.exists()


def test_r1019_cannot_mix_legacy_guide_or_verifier_with_updated_app(delivery, monkeypatch):
    tool, source, legacy = delivery
    tool.stage(source, legacy)
    output = source / "verification19"
    app = source / "mac" / tool.APP
    guide = source / "mac/START.html"
    new_guide = b"synthetic R10.19 guide"
    app.write_bytes(b"synthetic R10.19 app")
    pins = tool.instructor_pins("R10.19")
    pins[tool.APP] = sha256(app.read_bytes()).hexdigest()
    pins["START.html"] = sha256(new_guide).hexdigest()
    original = tool.instructor_pins
    monkeypatch.setattr(tool, "instructor_pins", lambda version: pins if version == "R10.19" else original(version))

    with pytest.raises(ValueError, match="START.html"):
        tool.stage(source, output, release="R10.19")
    assert not output.exists()
    guide.write_bytes(new_guide)
    with pytest.raises(ValueError, match="R10.18"):
        tool.stage(source, output)
    with pytest.raises(ValueError, match="검증 도구"):
        tool.stage(source, legacy, check=True, release="R10.19")

    tools = tool.stage(source, output, release="R10.19")
    assert tools == tool.stage(source, output, check=True, release="R10.19")
    raw = (output / "delivery.json").read_bytes()
    rows = json.loads(raw)["artifacts"]
    assert len(rows) == 14 and {row["release"] for row in rows} == {"R10.19"}
    assert {row["name"]: row["sha256"] for row in rows if row["audience"] == "instructor"} == pins
    assert b64encode(raw) in (output / "VERIFY.html").read_bytes()
    with ZipFile(output / "Autograde-Verify.pyz") as archive:
        assert b64encode(raw) in archive.read("__main__.py")
