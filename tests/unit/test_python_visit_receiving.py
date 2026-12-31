"""The published .30 workshop and mixed-version .29.1 handoff have different trust boundaries."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_classroom_receiving as verify, build_python_visit as visit
finally:
    sys.path.pop(0)


@pytest.mark.parametrize("version, digest, instructor, student", [
    ("R10.49.31", "7fe16eb24d6a97de2472937d8bb33f88b30f19ca9bd76c4d75c75fb68d6a24af", "R10.49.31", "R10.49.31"),
    ("R10.49.30", "51466a0bca66c092c85162b1fea34c244e6530f045d96d3b47edcc2e7c1b83d4", "R10.49.30", "R10.49.30"),
    ("R10.49.29.1", "2b5af7f218372011dce7486836289f2cdc599d6bc12003cc7f7b10efcce178d1", "R10.49.29.1", "R10.49.29"),
])
def test_visit_audiences_have_exact_non_interchangeable_pins(version, digest, instructor, student):
    raw = verify.manifest(version)
    assert sha256(raw).hexdigest() == digest
    data = json.loads(raw)
    assert not data["production_approved"]
    rows = {row["audience"]: row for row in data["artifacts"]}
    assert len(rows) == 3
    assert rows["instructor"]["name"] == "Autograde-Python-Visit-" + instructor + ".zip"
    practice = version == "R10.49.31"
    assert rows["student"]["release"] == student
    assert rows["institution"]["release"] == (version if practice else visit.RELEASE)
    assert (rows["student"]["sha256"] == visit.LEARNER_ZIP) == (version != "R10.49.29.1")
    assert rows["institution"]["sha256"] == (verify.PRACTICE_PIN[1] if practice else visit.PACK)


def test_share_page_only_binds_a_single_student_artifact():
    raw = b"test fixture bytes"
    page = visit.welcome(raw).decode()
    assert "학생용 원본" in page and "자전거" not in page
    assert "@@" not in page and sha256(raw).hexdigest() in page
    assert "file.size!==" + str(len(raw)) in page and "data:application/zip" not in page
    assert not any(k in page for k in ("unsafe-eval", "unsafe-inline", "http://", "https://"))
    for tag in ("style", "script"):
        body = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0].encode()
        token = b64encode(sha256(body).digest()).decode()
        assert tag + "-src 'sha256-" + token + "'" in page


def test_coaching_catalog_binds_new_upload_kit_and_unchanged_student_lesson():
    from scripts import build_coaching_classroom as teacher

    spec = verify.catalog(teacher.RELEASE)
    raw = verify.manifest(teacher.RELEASE)
    assert sha256(raw).hexdigest() == "e006ece62011b9b0d94462b8838efdd52cd8356ea7e82b24cd642e4e3fb2048b"
    assert spec.instructor == teacher.NAME
    assert len(spec.packages) == 3
    assert spec.packages[spec.instructor] == ("instructor", "", *verify.COACHING_PROFESSOR)
    assert spec.packages[verify.COACHING_SERVER] == ("institution", "", *verify.COACHING_PIN)
    assert spec.packages[verify.STUDENT] == ("student", "student", *teacher.STUDENT_PIN)
    assert set(spec.versions.values()) == {"R10.49.32"}
    assert not json.loads(raw)["production_approved"]


@pytest.mark.parametrize("raw", [b"", b"changed", b'{"lessons":[]}', b"PK\x03\x04"])
def test_invalid_sources_rejected_before_any_page_runs(tmp_path, raw, monkeypatch):
    target = tmp_path / visit.CLASS
    bad = tmp_path / "bad.zip"
    bad.write_bytes(raw)
    monkeypatch.setattr(visit, "prepare_sample", lambda _: pytest.fail("unexpected browser"))
    with pytest.raises(ValueError):
        visit.build(bad, target, classroom=True)
    assert not target.exists()
    with pytest.raises(ValueError):
        visit.try_page(raw)


def test_classroom_rejects_existing_output_and_symlink(tmp_path):
    target = tmp_path.resolve() / visit.CLASS
    target.mkdir()
    untouched = target / "old.zip"
    untouched.write_bytes(b"old")
    with pytest.raises(FileExistsError):
        visit.build(untouched, target, classroom=True)
    assert untouched.read_bytes() == b"old"
    if sys.platform != "win32":
        side = tmp_path.resolve() / "other"
        side.mkdir()
        link = side / visit.CLASS
        link.symlink_to(target, target_is_directory=True)
        with pytest.raises(ValueError):
            visit.build(untouched, link, check=True, classroom=True)


@pytest.mark.parametrize("edition", list(verify.VISITS))
def test_optional_reader_uses_the_student_zip_inside_the_visit(tmp_path, monkeypatch, edition):
    base = tmp_path.resolve()
    (base / "student").mkdir()
    spec = verify.catalog(edition)
    student = b"only one exercise"
    (base / visit.STUDENT).write_bytes(student)
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr(visit.STUDENT, student)
    (base / spec.instructor).write_bytes(buf.getvalue())
    server = verify.PRACTICE_SERVER if edition == verify.PRACTICE_RELEASE else verify.FEEDBACK_SERVER
    (base / server).write_bytes(b"server")
    for name, (role, directory, _, _) in list(spec.packages.items()):
        raw = (base / directory / name).read_bytes()
        spec.packages[name] = (role, directory, len(raw), sha256(raw).hexdigest())
    monkeypatch.setattr(verify, "catalog", lambda _: spec)
    verify.prepare(base, base / "ready", edition=edition)
    page = (base / "ready/VERIFY.html").read_text(encoding="utf-8")
    assert "교수자용 시연 ZIP" in page
    assert ("문자열 과제 · 공개 예제 1개" in page) == (edition != verify.DELIVERY_RELEASE)
    assert ("자전거" in page) == (edition == verify.DELIVERY_RELEASE)
    assert server in (base / "ready/README.md").read_text(encoding="utf-8")
    (base / visit.STUDENT).write_bytes(b"other")
    spec.packages[verify.STUDENT] = ("student", "student", 5, sha256(b"other").hexdigest())
    with pytest.raises(ValueError, match="원본이 다릅니다"):
        verify.prepare(base, base / "invalid", edition=edition)
    assert not (base / "invalid").exists()
