"""Synthetic semester fixtures with optional offline checks of local Mac archives."""
import ast
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import plistlib
import runpy
import stat
import struct
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("semester_payload", ROOT / "scripts/semester_release_payload.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)
STUDENT = "student/Autograde-Python-09-undo.zip"
INSTRUCTOR = "instructor/09-undo-all.zip"


def literal(path, name):
    tree = ast.parse((ROOT / path).read_bytes())
    node, = [n for n in tree.body if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    return ast.literal_eval(node.value)


def test_independent_pins_agree_with_reviewed_inputs_and_do_not_move_r1016():
    raw = (ROOT / "ide/instructor-mac/Classroom.py").read_text(encoding="utf-8").encode()
    assert review._FILES[review.RESOURCES + "Classroom.py"] == (len(raw), sha256(raw).hexdigest())
    assert review._FILES[review.RESOURCES + "Library.py"] == (
        15943, literal("scripts/build_instructor_mac.py", "ARCHIVED_LIBRARY"))
    assert literal("ide/instructor-mac/Classroom.py", "TEACHER") == review.TEACHER
    assert literal("ide/instructor-mac/Classroom.py", "IDE") == review.IDE
    assert literal("scripts/build_instructor_mac.py", "SEMESTER") == review.SEMESTER
    assert literal("src/autograde/python_lab_browser.py", "PAGE_SHA256") == review.LAB
    assert len(review.STUDENT) == 10 and review.STUDENT.keys() == review.INSTRUCTOR.keys()
    assert not set(review.STUDENT.values()).intersection(review.INSTRUCTOR.values())
    assert review.mac.STUDENT.items() <= review.STUDENT.items()
    assert review.mac.SHA256 != review.SHA256 and review.mac.TEACHER != review.TEACHER
    assert len(review.mac._FILES) == 18 and len(review.mac.DIRECTORIES) == 5


def test_schedule_library_is_never_injected_into_an_archived_build(tmp_path):
    library = runpy.run_path(str(ROOT / "scripts/build_instructor_mac.py"))["library_source"]
    current = ROOT / "ide/instructor-mac/Library.py"
    assert library("R10.22") == current.read_bytes()
    assert literal("scripts/build_instructor_mac.py", "SCHEDULE_LIBRARY") == (
        "927ed27e31b1e68df3dfb548a6cdb30e83a17c240b4df942179e1d09bbea3914")
    assert sha256(library("R10.22")).hexdigest() == (
        "99a59cbae994e1a02d77ca8be951e4226fb874a28154be843e03e0b3aba09640")
    with pytest.raises(ValueError, match="Only archived"):
        library("R10.22", current)
    wrong = tmp_path / "Library.py"
    wrong.write_bytes(b"raise AssertionError()")
    for release in ("R10.18", "R10.19", "R10.20", "R10.21"):
        with pytest.raises(ValueError, match="--legacy-library"):
            library(release)
        for path in (current, wrong):
            with pytest.raises(ValueError, match="reviewed release"):
                library(release, path)


def _launcher(monkeypatch, variant, *, local=False):
    # Independent fixtures for the original and rebuilt signed page layouts.
    if local and variant != "legacy-layout":
        length, start, size, envelope, cd_size = 827_536, 825_616, 1920, 1908, 1852
    else:
        length, start, size, envelope, cd_size = 796_400, 794_544, 1856, 1844, 1788
    raw = bytearray(length)
    struct.pack_into("<II", raw, 0, 0xFEEDFACF, 0x0100000C)
    struct.pack_into("<4I", raw, 5232, 29, 16, start, size)
    struct.pack_into(">5I", raw, start, 0xFADE0CC0, envelope, 3, 0, 36)
    offset = start + 36
    struct.pack_into(">II", raw, offset, 0xFADE0C02, cd_size)
    monkeypatch.setattr(review, "APP_CODE", sha256(raw[offset:offset + cd_size]).hexdigest())
    corrupt = {"arch": 4, "slot": start + 16, "cdhash": offset + 99, "command": 5240,
               "envelope": start + 7, "last-page": offset + cd_size - 1}
    if variant in corrupt:
        raw[corrupt[variant]] ^= 1
    return bytes(raw)


def _fixture(tmp_path, monkeypatch, variant="ok", *, bundle=review._BUNDLE, local=False):
    root = tmp_path.resolve()
    (root / "mac").mkdir()
    folder = root / "semester"
    files = {name: name.encode() for name in review._FILES}
    files[review.LAUNCHER] = _launcher(monkeypatch, variant, local=local)
    info = bundle | ({"CFBundleVersion": "1016"} if variant == "old" else {})
    files[review.INFO] = plistlib.dumps(info)
    seals = {name.removeprefix(review.CONTENTS): {"hash2": sha256(raw).digest()}
             for name, raw in files.items() if name.startswith(review.RESOURCES)}
    if variant == "seal":
        seals.pop("Resources/Semester/" + STUDENT)
    files[review.SEAL] = plistlib.dumps({"files2": seals})
    monkeypatch.setattr(review, "_FILES", {n: (len(raw), sha256(raw).hexdigest()) for n, raw in files.items()})

    (root / "mac/START.html").write_bytes(files[review.RESOURCES + "START.html"])
    pack = folder / review.PACK
    folder.mkdir()
    with zipfile.ZipFile(pack, "w") as archive:
        for name in review._EXPORTS:
            raw = files[review.CATALOG + name]
            (folder / name).parent.mkdir(exist_ok=True)
            (folder / name).write_bytes(raw)
            archive.writestr(name, b"?" * len(raw) if name == STUDENT and variant == "pack" else raw)
        for name in ("SHA256SUMS", "README.md"):
            archive.writestr(name, b"notes")
    monkeypatch.setattr(review, "PACK_SIZE", pack.stat().st_size)
    monkeypatch.setattr(review, "SEMESTER", sha256(pack.read_bytes()).hexdigest())

    # Refresh only the outer pin for tampered members, exercising the independent gates.
    if variant == "extra":
        files[review.CATALOG + "student/answer.zip"] = b"private"
    if variant == "missing":
        del files[review.CATALOG + INSTRUCTOR]
    if variant in files:
        files[variant] = b"?" * len(files[variant])
    path = root / "mac" / review.ARCHIVE
    with zipfile.ZipFile(path, "w") as archive:
        def write(name, mode, content):
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = mode << 16
            entry.extra = b"UX\x08\x00" + bytes(8)
            entry.compress_type = zipfile.ZIP_DEFLATED if content else zipfile.ZIP_STORED
            archive.writestr(entry, content)
        for name in sorted(review.DIRECTORIES):
            write(name, stat.S_IFDIR | 0o700, b"")
        archive._seekable = False  # ditto data descriptors on regular files
        for name, raw in files.items():
            mode = stat.S_IFREG | (0o700 if name == review.LAUNCHER else 0o600)
            if name == review.CATALOG + STUDENT and variant == "link":
                mode = stat.S_IFLNK | 0o600
            write(name, mode, raw)
    monkeypatch.setattr(review, "SIZE", path.stat().st_size)
    monkeypatch.setattr(review, "SHA256", sha256(path.read_bytes()).hexdigest())
    return root


def test_report_checks_both_roles_with_no_extraction_or_path_disclosure(tmp_path, monkeypatch):
    root = _fixture(tmp_path, monkeypatch)
    before = sorted(root.rglob("*"))
    result = review.validate_delivery(root)
    assert result == review.validate(root / "mac" / review.ARCHIVE)
    assert result["release"] == result["teacher_release"] == "R10.18"
    assert result["version"] == "10.18.0" and result["ide_version"] == "0.5.36"
    assert len(result["members"]) == 35 and result["directory_count"] == 8
    assert result["members"][review.LAUNCHER]["mode"] == "0700"
    assert not result["approved_for_production"] and str(root) not in json.dumps(result)
    assert before == sorted(root.rglob("*"))


@pytest.mark.parametrize("variant", [
    "arch", "slot", "cdhash", "old", "seal", "missing", "extra", "link",
    review.CATALOG + STUDENT, review.CATALOG + INSTRUCTOR, review.RESOURCES + "Teacher.zip",
    review.RESOURCES + "IDE.zip", review.RESOURCES + "Library.py",
])
def test_repacking_does_not_bypass_member_or_code_checks(tmp_path, monkeypatch, variant):
    root = _fixture(tmp_path, monkeypatch, variant)
    with pytest.raises(ValueError):
        review.validate(root / "mac" / review.ARCHIVE)


@pytest.mark.parametrize("variant", [
    "pack", "mac/START.html", "semester/" + STUDENT, "semester/" + INSTRUCTOR, "semester/student/answer.zip",
])
def test_separate_exports_must_still_match_the_inspected_app(tmp_path, monkeypatch, variant):
    root = _fixture(tmp_path, monkeypatch, variant)
    if variant != "pack":
        path = root / variant
        path.write_bytes(b"?" * (path.stat().st_size if path.exists() else 100))
    with pytest.raises(ValueError):
        review.validate_delivery(root)


def test_hash_mismatch_blocks_zip_parser(tmp_path, monkeypatch):
    root = _fixture(tmp_path, monkeypatch)
    path = root / "mac" / review.ARCHIVE
    path.write_bytes(b"x" * review.SIZE)
    monkeypatch.setattr(zipfile, "ZipFile", lambda *_a, **_kw: pytest.fail("unexpected ZIP parser"))
    with pytest.raises(ValueError, match="hash mismatch"):
        review.validate(path)


@pytest.mark.parametrize("new", [review.R1019, review.R1020], ids=["R10.19", "R10.20"])
def test_pins_only_the_reviewed_replacements(new):
    assert new.SHA256 != review.SHA256 and new.APP_CODE != review.APP_CODE
    assert new.SEMESTER == review.SEMESTER and new.STUDENT == review.STUDENT
    assert new.files.keys() == review._FILES.keys()
    changed = {name for name, value in new.files.items() if value != review._FILES[name]}
    assert changed == {
        review.INFO, review.SEAL, review.LAUNCHER, review.RESOURCES + "Classroom.py",
        review.RESOURCES + "Teacher.zip", review.RESOURCES + "IDE.zip", review.RESOURCES + "START.html",
    }
    builder = runpy.run_path(str(ROOT / "scripts/build_instructor_mac.py"))
    source = builder["classroom_source"](new.release).decode().replace("\r\n", "\n").encode()
    assert new.files[review.RESOURCES + "Classroom.py"] == (len(source), sha256(source).hexdigest())
    assert new.TEACHER == builder["RELEASES"][new.release]["TEACHER"]
    assert new.IDE == builder["RELEASES"][new.release]["IDE"]
    if new is review.R1020:
        assert all(new.files[key] != review.R1019.files[key] for key in changed)


@pytest.mark.parametrize("variant", ["ok", "cdhash", "slot", "seal", "old", "pack", "mixed"])
def test_r1019_uses_its_own_version_signature_seal_and_lesson_checks(tmp_path, monkeypatch, variant):
    profile = review.R1019
    bundle = review._BUNDLE if variant == "mixed" else profile.bundle
    root = _fixture(tmp_path, monkeypatch, variant, bundle=bundle)
    media = profile._replace(SIZE=review.SIZE, SHA256=review.SHA256, files=review._FILES,
                             APP_CODE=review.APP_CODE)
    if variant != "ok":
        with pytest.raises(ValueError):
            media.validate_delivery(root)
        return
    result = media.validate_delivery(root)
    assert result["release"] == result["teacher_release"] == result["ide_release"] == "R10.19"
    assert (result["version"], result["build"], result["ide_version"]) == ("10.19.0", "1019", "0.5.37")
    assert not result["approved_for_production"]
    with pytest.raises(ValueError, match="application version"):
        review.validate(root / "mac" / review.ARCHIVE)


@pytest.mark.parametrize("variant", [
    "ok", "arch", "slot", "cdhash", "command", "envelope", "last-page", "legacy-layout", "seal",
    "mixed", "pack", review.RESOURCES + "Teacher.zip", review.RESOURCES + "IDE.zip",
    review.RESOURCES + "START.html", review.RESOURCES + "Classroom.py",
])
def test_r1020_rejects_mixed_launchers_and_repacked_members(tmp_path, monkeypatch, variant):
    profile = review.R1020
    bundle = review.R1019.bundle if variant == "mixed" else profile.bundle
    root = _fixture(tmp_path, monkeypatch, variant, bundle=bundle, local=True)
    media = profile._replace(SIZE=review.SIZE, SHA256=review.SHA256, files=review._FILES,
                             APP_CODE=review.APP_CODE)
    if variant != "ok":
        with pytest.raises(ValueError):
            media.validate_delivery(root)
        return
    result = media.validate_delivery(root)
    assert result["release"] == result["teacher_release"] == result["ide_release"] == "R10.20"
    assert (result["version"], result["build"], result["ide_version"]) == ("10.20.0", "1020", "0.5.38")
    assert not result["approved_for_production"]
    with pytest.raises(ValueError, match="launcher layout"):
        media._replace(release="R10.19").validate(root / "mac" / review.ARCHIVE)


@pytest.mark.parametrize("location,media", [
    ("python-semester-r1018/delivery/mac", review),
    ("python-handoff-037/trial", review.R1019),
    ("python-handoff-038/final-trial", review.R1020),
])
def test_real_mac_archives_are_not_interchangeable(location, media):
    path = ROOT / "build/python-class-demo" / location / media.ARCHIVE
    if not path.is_file():
        pytest.skip("requires local semester Mac trial")
    for other in (review, review.R1019, review.R1020):
        if other is not media:
            with pytest.raises(ValueError, match="path or size|hash mismatch"):
                other.validate(path)
    report = media.validate(path)
    assert sha256((path.parent / "START.html").read_bytes()).hexdigest() == media.GUIDE
    assert len(report["members"]) == 35
    for filename, pin in (("IDE.zip", media.IDE), ("Teacher.zip", media.TEACHER), ("START.html", media.GUIDE)):
        assert report["members"][media.RESOURCES + filename]["sha256"] == pin
