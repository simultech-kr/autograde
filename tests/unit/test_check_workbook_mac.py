"""Read-only guards for the 1.11 and 1.12 Mac previews. No applications or account tools run."""
from base64 import b64decode, b64encode
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys

import pytest

if sys.version_info < (3, 12) or os.name != "posix":
    pytest.skip("The preview audit uses Python 3.12 on POSIX", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_workbook_mac as audit
finally:
    sys.path.pop(0)


@pytest.fixture(autouse=True)
def local_only(monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", lambda *_a, **_k: pytest.fail("unexpected program"))


def test_outdated_app_is_rejected_before_any_external_check(tmp_path):
    app = tmp_path.resolve() / audit.payload.APP
    (app / "Contents").mkdir(parents=True)
    info = dict(CFBundleShortVersionString="1.10.0", CFBundleVersion="11", CFBundleIdentifier=audit.IDENTITY,
                CFBundleExecutable="AutogradePython", LSMinimumSystemVersion="15.0")
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    with pytest.raises(ValueError, match="1.11.0"):
        audit.verify(app, tmp_path / "missing-server", tmp_path / "missing-book")


@pytest.mark.parametrize("bad", ["raw", "base64", "private-file", "symbolic", "hardlink", "link-directory"])
def test_unsafe_or_private_data_outside_faculty_does_not_pass_scan(tmp_path, bad):
    app = tmp_path.resolve() / audit.payload.APP
    faculty = app / audit.FACULTY
    faculty.mkdir(parents=True)
    marker = b"private instructor ZIP data"
    raw = faculty / "Workbook-instructor.zip"
    raw.write_bytes(marker)
    student = app / audit.RES / "Room/Samples/student"
    student.mkdir(parents=True)
    target = student / "handout.html"
    if bad == "symbolic":
        target.symlink_to(raw)
    elif bad == "hardlink":
        target.hardlink_to(raw)
    elif bad == "link-directory":
        target.symlink_to(faculty, target_is_directory=True)
    elif bad == "private-file":
        (student / "class.sqlite").write_bytes(b"secret")
    else:
        target.write_bytes(b"<html>" + (marker if bad == "raw" else b64encode(marker)))
    with pytest.raises((OSError, ValueError)):
        list(audit._scan(app, {}, [marker, b64encode(marker)], dict(directories=0)))
    assert raw.read_bytes() == marker


def test_student_retry_check_does_not_accept_old_bundle_or_source_only(tmp_path):
    root = tmp_path.resolve() / audit.payload.APP
    folder = root / audit.SOURCE / "web"
    client = folder / ".next/static/chunks/app/student/page-example.js"
    client.parent.mkdir(parents=True)
    source = folder / "src/PracticeDraftPanel.tsx"
    source.parent.mkdir()
    source.write_text("요청이 많아 임시본 처리가 지연됐습니다.", encoding="utf-8")
    for updated in (False, True):
        client.write_text(source.read_text() if updated else "retryAt")
        counts = dict(directories=0, student_bundle=False)
        list(audit._scan(root, {}, [], counts))
        assert counts["student_bundle"] is updated


def test_altered_book_or_edition_is_rejected_before_opening_archives(tmp_path):
    root = tmp_path.resolve()
    (root / "standard.tar.gz").write_bytes(b"changed")
    (root / "SHA256SUMS").write_bytes(b"changed")
    with pytest.raises(ValueError, match="원본"):
        audit._servers(root)
    with pytest.raises(ValueError, match="SHA256SUMS"):
        audit._book(root)


@pytest.mark.parametrize("profile", (audit.WORKBOOK, audit.QUIZ))
def test_version_binds_exact_build_number_and_server_reader(tmp_path, monkeypatch, profile):
    info = dict(CFBundleShortVersionString=profile.version, CFBundleVersion=profile.build,
                CFBundleIdentifier=audit.IDENTITY, CFBundleExecutable="AutogradePython",
                LSMinimumSystemVersion="15.0")
    assert audit._profile(info) == profile
    other = audit.WORKBOOK if profile == audit.QUIZ else audit.QUIZ
    with pytest.raises(ValueError):
        audit._profile(dict(info, CFBundleVersion=other.build))
    with pytest.raises(ValueError):
        audit._profile(dict(info, CFBundleIdentifier="example.unreviewed"))
    release = audit.quizzes if profile == audit.QUIZ else audit.server
    assert release.VERSION == profile.edition
    index = []

    def stop_on_read(folder, edition):
        index.append((folder, edition))
        raise ValueError("profile reader")

    monkeypatch.setattr(release, "read_verified", stop_on_read)
    with pytest.raises(ValueError, match="profile reader"):
        audit._servers(tmp_path, profile)
    assert index == [(tmp_path, "standard")]


@pytest.mark.parametrize("asset", ("quiz-desk.html", "quiz_room.py", "catalog"))
@pytest.mark.parametrize("empty", (True, False))
def test_new_room_requires_both_switcher_files_and_private_catalog(asset, empty):
    hashes = {audit.RES + name: audit.sha(b"present") for name in ("Room/workbook_room.py", "entry.py")}
    audit._room(hashes, audit.WORKBOOK)
    hashes[audit.CATALOG] = audit.CATALOG_PIN
    for name in ("quiz-desk.html", "quiz_room.py"):
        hashes[audit.RES + "Room/" + name] = audit.sha(b"room")
    audit._room(hashes, audit.QUIZ)
    key = audit.CATALOG if asset == "catalog" else audit.RES + "Room/" + asset
    if empty:
        hashes[key] = audit.sha(b"")
    else:
        del hashes[key]
    with pytest.raises(ValueError, match="전환 창"):
        audit._room(hashes, audit.QUIZ)


@pytest.fixture(scope="module")
def catalog():
    raw = (Path(__file__).resolve().parents[2] / "src/autograde/workshops/python_score_catalog.json").read_bytes()
    assert audit.sha(raw) == audit.CATALOG_PIN
    return raw


def _offline(catalog):
    rows = [dict(kind=k.split("-")[0], value=int(k.split("-")[1]), instructor=encoded)
            for k, encoded in catalog.items()]
    return (b'<script id="workshopData" type="application/json">' +
            json.dumps(dict(rows=rows)).encode("ascii") + b"</script>")


def test_reconstruct_all_22_blobs_from_the_separate_faculty_workshop(catalog):
    values = json.loads(catalog)
    blobs = audit._lesson_blobs(_offline(values))
    assert len(blobs) == len(set(blobs)) == 22
    assert blobs == [b64decode(value) for value in values.values()]
    for bad in ({}, values | {"best-5": values["best-4"]}):
        with pytest.raises(ValueError, match="22"):
            audit._lesson_blobs(_offline(bad))


@pytest.mark.parametrize("profile", (audit.WORKBOOK, audit.QUIZ))
@pytest.mark.parametrize("encoded", (False, True))
def test_private_alternatives_cannot_appear_in_public_web_sources(tmp_path, profile, encoded, catalog):
    site = tmp_path.resolve()
    handout = site / audit.SOURCE / "web/public/handout.js"
    handout.parent.mkdir(parents=True)
    blobs = audit._lesson_blobs(_offline(json.loads(catalog)))
    markers = audit._markers(b"reviewed workbook", blobs)
    for raw in blobs:
        handout.write_bytes(b"prefix " + (b64encode(raw) if encoded else raw) + b" suffix")
        with pytest.raises(ValueError, match="비공개"):
            list(audit._scan(site, {}, markers, dict(directories=0), profile))


def test_approved_catalog_is_private_to_one_server_path_and_one_release(tmp_path, catalog):
    site = tmp_path.resolve()
    target = site / audit.CATALOG
    target.parent.mkdir(parents=True)
    marker = json.loads(catalog)["count-50"].encode()
    target.write_bytes(catalog)
    target.chmod(0o600)
    files = {}
    list(audit._scan(site, files, [marker], dict(directories=0), audit.QUIZ))
    assert files == {audit.CATALOG: (audit.CATALOG_PIN, False)}
    with pytest.raises(ValueError, match="서버 전용"):
        list(audit._scan(site, {}, [marker], dict(directories=0), audit.WORKBOOK))
    target.chmod(0o700)
    with pytest.raises(ValueError, match="서버 전용"):
        list(audit._scan(site, {}, [marker], dict(directories=0), audit.QUIZ))
    target.chmod(0o600)
    target.write_bytes(catalog + b" ")
    with pytest.raises(ValueError, match="서버 전용"):
        list(audit._scan(site, {}, [marker], dict(directories=0), audit.QUIZ))
    target.write_bytes(catalog)
    target.rename(target.with_suffix(".backup.json"))
    with pytest.raises(ValueError, match="비공개"):
        list(audit._scan(site, {}, [marker], dict(directories=0), audit.QUIZ))
