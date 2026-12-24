"""Classroom handoff tests use tiny ZIPs and no publisher credentials."""
from base64 import b64encode
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import sys
from unittest.mock import Mock, call
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_classroom_delivery as desk
finally:
    sys.path.pop(0)


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Packaging runs on the institution build host")

LAB = "Autograde-Python-Lab.zip"
CLASSROOM = "Autograde-Python-Classroom-R10.39.zip"
STUDENT = "student/" + LAB
INSTRUCTOR = "instructor/" + CLASSROOM
MANIFEST = "verification/delivery.json"
BROWSER = "verification/VERIFY.html"
TERMINAL = "verification/Autograde-Verify.pyz"
FILES = {STUDENT, INSTRUCTOR, MANIFEST, BROWSER, TERMINAL}


def pin(name, data):
    return name, len(data), sha256(data).hexdigest()


@pytest.fixture
def source(tmp_path, monkeypatch):
    lab = desk.portal._pack_preview({"Autograde-Python-Lab.html": b"public exercise"})
    classroom = desk.portal._pack_preview({"MAKE-LESSON.html": b"private solution", STUDENT: lab})
    monkeypatch.setattr(desk, "PINS", {"student": pin(LAB, lab), "instructor": pin(CLASSROOM, classroom)})
    teacher = tmp_path.resolve() / CLASSROOM
    teacher.write_bytes(classroom)
    return teacher, teacher.parent / "delivery", lab


@pytest.fixture
def delivery(source):
    teacher, root, _ = source
    desk.build(teacher, root)
    return root


def checksums(root):
    return "".join(f"{sha256((root / path).read_bytes()).hexdigest()}  {path}\n" for path in sorted(FILES))


def test_classroom_keeps_public_practice_and_replaces_portal_demo():
    assert desk.RELEASE == "R10.39"
    portal = desk.portal.RELEASES[desk.RELEASE]
    assert desk.PINS == {
        "student": portal["student"],
        "instructor": (CLASSROOM, 31253478, "9c177936e7fc5d64655f83772a120d34f992fb7260aba5877c2ff31eb3a7ac2b"),
    }
    assert desk.PINS["instructor"] != portal["instructor"]
    assert desk.PINS["student"][0] == LAB


def test_receiving_guide_pins_the_exact_manifest_and_both_standalone_verifiers():
    rows = [dict(name=name, size=size, sha256=digest, audience=role, release=desk.RELEASE)
            for role, (name, size, digest) in desk.PINS.items()]
    raw = desk.portal.shared._encode_manifest(rows)
    guide = Path(__file__).resolve().parents[2] / "docs/operations/python-portal-delivery.md"
    classroom = guide.read_text(encoding="utf-8").split("## R10.39 교수자 시연 자료")[0]
    for name, data in (
        ("delivery.json", raw), ("VERIFY.html", desk._page(raw)),
        ("Autograde-Verify.pyz", desk.portal.verifier._terminal(raw, False)),
    ):
        assert f"| `{name}` | `{sha256(data).hexdigest()}` |" in classroom
    assert desk.portal.verifier.EVALUATION in classroom


def test_handoff_copies_two_original_archives_and_binds_them_to_their_roles(source):
    teacher, root, lab = source
    result = desk.build(teacher, root)
    assert {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == FILES | {"SHA256SUMS"}
    assert (root / STUDENT).read_bytes() == lab
    assert (root / INSTRUCTOR).read_bytes() == teacher.read_bytes()
    assert (root / "SHA256SUMS").read_text() == checksums(root)
    raw = (root / MANIFEST).read_bytes()
    assert desk.check(root) == result == dict(
        release="R10.39", recipients=["student", "instructor"], files=6,
        manifest_sha256=sha256(raw).hexdigest(), publisher_signed=False, production_approved=False,
    )
    rows = json.loads(raw)["artifacts"]
    assert [row["audience"] for row in rows] == ["student", "instructor"]
    select = desk.portal.verifier.CLI["_select"]
    for row, wrong in zip(rows, ("instructor", "student")):
        role = row["audience"]
        name, size, digest = desk.PINS[role]
        assert row == dict(audience=role, name=name, size=size, sha256=digest, release="R10.39")
        assert select(raw, name, role) == row
        with pytest.raises(ValueError):
            select(raw, name, wrong)


def test_offline_verifiers_embed_same_manifest_and_browser_offers_only_classroom_roles(delivery):
    encoded = b64encode((delivery / MANIFEST).read_bytes())
    with zipfile.ZipFile(delivery / TERMINAL) as tool:
        main = tool.read("__main__.py")
        assert encoded in main and b"practice=False" in main
    page = (delivery / BROWSER).read_text(encoding="utf-8")
    assert encoded.decode() in page and desk.portal.verifier.EVALUATION in page
    assert re.findall(r'<option\b[^>]*value="([^"]+)"[^>]*>', page) == ["student", "instructor"]
    assert 'id="signed" aria-pressed="true"' in page
    assert 'id="rehearsal" aria-pressed="false"' in page
    assert "{{" not in page and "unsafe-inline" not in page and "unsafe-eval" not in page
    assert "default-src 'none'" in page and "connect-src 'none'" in page
    for tag in ("script", "style"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in page


@pytest.mark.parametrize("fault", ["renamed", "tampered", "symlink", "hardlink"])
def test_build_requires_the_exact_regular_instructor_archive(source, fault):
    teacher, root, _ = source
    if fault == "renamed":
        teacher = teacher.rename(teacher.with_name("Autograde-Python-Demo-R10.39.zip"))
    elif fault == "tampered":
        data = teacher.read_bytes()
        teacher.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    elif fault == "symlink":
        original = teacher.rename(teacher.with_suffix(".orig"))
        teacher.symlink_to(original)
    else:
        os.link(teacher, teacher.with_suffix(".alias"))
    with pytest.raises((ValueError, OSError)):
        desk.build(teacher, root)
    assert not root.exists()


def test_build_never_overlays_an_existing_directory(source):
    teacher, root, _ = source
    root.mkdir()
    with pytest.raises((ValueError, OSError)):
        desk.build(teacher, root)
    assert not list(root.iterdir())


@pytest.mark.parametrize("fault", ["wrong_digest", "wrong_path", "duplicate", "extra_in_lab"])
def test_matching_outer_digest_does_not_authorize_a_different_or_ambiguous_lab(source, fault):
    teacher, root, lab = source
    if fault == "wrong_digest":
        desk.PINS["student"] = LAB, len(lab), "0" * 64
    elif fault == "wrong_path":
        teacher.write_bytes(desk.portal._pack_preview({"private/" + LAB: lab}))
    elif fault == "duplicate":
        buf = io.BytesIO(teacher.read_bytes())
        with zipfile.ZipFile(buf, "a") as archive, pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr(STUDENT, lab)
        teacher.write_bytes(buf.getvalue())
    else:
        lab = desk.portal._pack_preview({"Autograde-Python-Lab.html": b"exercise", "solution.py": b"private"})
        teacher.write_bytes(desk.portal._pack_preview({STUDENT: lab}))
    desk.PINS["instructor"] = pin(CLASSROOM, teacher.read_bytes())
    with pytest.raises((ValueError, OSError)):
        desk.build(teacher, root)
    assert not root.exists()


@pytest.mark.parametrize("name", sorted(FILES | {"SHA256SUMS"}))
def test_recheck_rejects_changed_files_even_with_recalculated_checksums(delivery, name):
    target = delivery / name
    original = target.read_bytes()
    target.write_bytes(bytes([original[0] ^ 1]) + original[1:])
    if name != "SHA256SUMS":
        (delivery / "SHA256SUMS").write_text(checksums(delivery))
    with pytest.raises((ValueError, OSError)):
        desk.check(delivery)


@pytest.mark.parametrize("fault", [
    "teacher_in_student", "extra", "missing", "renamed", "symlink", "hardlink", "directory",
])
def test_recheck_rejects_mixed_recipients_and_aliases(delivery, fault):
    student = delivery / STUDENT
    outside = delivery.parent / "outside"
    if fault == "teacher_in_student":
        (student.parent / CLASSROOM).write_bytes((delivery / INSTRUCTOR).read_bytes())
    elif fault == "extra":
        (delivery / "verification/untrusted.pub").write_bytes(b"extra")
    elif fault == "missing":
        student.unlink()
    elif fault == "renamed":
        student.rename(student.with_name(CLASSROOM))
    elif fault == "symlink":
        student.rename(outside)
        student.symlink_to(outside)
    elif fault == "hardlink":
        os.link(student, outside)
    else:
        student.parent.rename(outside)
        student.parent.symlink_to(outside)
    with pytest.raises((ValueError, OSError)):
        desk.check(delivery)


def test_signed_check_requires_one_fingerprint_and_both_recipients(delivery, monkeypatch):
    verify = Mock()
    monkeypatch.setitem(desk.portal.verifier.CLI, "verify", verify)
    credentials = delivery.parent / "delivery.json.sig", delivery.parent / "signer.pub", "SHA256:" + "A" * 43
    raw = (delivery / MANIFEST).read_bytes()
    expected = desk.check(delivery)
    expected.pop("publisher_signed")
    expected["evaluation_signature_matches_fingerprint"] = True
    assert desk.check_signed(delivery, *credentials) == expected
    assert verify.call_args_list == [
        call(raw, *credentials, delivery / STUDENT, "student"),
        call(raw, *credentials, delivery / INSTRUCTOR, "instructor"),
    ]
    verify.side_effect = [None, ValueError("instructor mismatch")]
    with pytest.raises(ValueError, match="instructor mismatch"):
        desk.check_signed(delivery, *credentials)
    verify.reset_mock(side_effect=True)
    (delivery / "student/answer.py").write_bytes(b"private")
    with pytest.raises((ValueError, OSError)):
        desk.check_signed(delivery, *credentials)
    verify.assert_not_called()


def test_cli_rejects_ambiguous_identity_before_checking_the_folder(source, monkeypatch, capsys):
    _, root, _ = source
    signed = Mock()
    monkeypatch.setattr(desk, "check_signed", signed)
    with pytest.raises(SystemExit) as error:
        desk.main(["check-signed", str(root), "--signature", "delivery.json.sig", "--public-key", "signer.pub",
                   "--fingerprint", "SHA256:" + "A" * 43, "--fingerprint", "SHA256:" + "B" * 43])
    assert error.value.code == 2 and not capsys.readouterr().out
    signed.assert_not_called()
