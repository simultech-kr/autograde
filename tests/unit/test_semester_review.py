"""Synthetic semester acceptance tests. No Mac, signed package or Python runtime archive required."""
from hashlib import sha256
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest


@pytest.fixture
def modules(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import build_semester_review as build
    import semester_release_checks as checks
    return build, checks


def test_results_are_from_the_same_build_and_evaluation_mode(modules):
    _, checks = modules
    with pytest.raises(ValueError):
        checks._scores({"release": "R10.16"}, {})
    with pytest.raises(ValueError):
        checks._scores({"release": checks.RELEASE, "synthetic_only": False}, {})
    with pytest.raises(ValueError):
        checks._scores({"release": checks.RELEASE, "synthetic_only": True,
                        "approved_for_production": True}, {})


def _classroom(c, code):
    titles = {key: f"실습 {i}" for i, key in enumerate(c.STEPS)}
    batch = dict(cdhash=code, synthetic=True, approved_for_production=False, exercise="10-summary",
                 private_created=10, private_restored=10, roster=3, first=80, previous_best=80, revised=100,
                 selected_source_version=2, temporary_home_removed=True, new_draft_ids=True,
                 class_csv_matches_zip=True, duplicate_selection_blocked=True, sample_separate=True)
    offline = dict(ok=True, offline=True, unexpected_requests=0)
    teacher = dict(**offline, lessons=10)
    student = dict(**offline, verified_zips=10, lessons={
        k: dict(title=t, practice="2/2", reset=True) for k, t in titles.items()})
    faculty = dict(**offline, sha256=c.PINS[c.PREVIEW], official_grades=False, synthetic=True, lessons={
        k: dict(first=n, previous_best=n, revised=100) for k, n in zip(c.STEPS, c.FIRST)})
    return titles, batch, teacher, student, faculty


@pytest.mark.parametrize("bad", ["", "origin", "mixed", "forced", "discovery", "source", "link", "retained"])
def test_local_rehearsal_requires_verified_restart_and_correct_preview(modules, rehearsal19, bad):
    _, c = modules
    r, batch, live, titles = rehearsal19
    m = c.mac.R1020
    r.update(release=c.LOCAL, delivery_manifest_sha256=c.RECEIPT_20, app_sha256=m.SHA256)
    batch.update(release=c.LOCAL, cdhash=m.APP_CODE)
    local = dict(discovery_disabled=True, trusted_servers_empty=True, origins_match=True)
    live.update(**local, release=c.LOCAL, cdhash=m.APP_CODE, mac_zip_sha256=m.SHA256,
                discovery_hidden=True, demo_launcher_matches=True)
    records = r["results"]
    records["faculty"].update(sha256=c.instructor_pins(c.LOCAL)[c.PREVIEW], linked_entry=True,
                              unknown_lesson_notice=True)
    topics = {key.split("-")[1]: dict(started=True, reopened=True, claim_hidden=True, closed=True,
                                      partial=points, revised=100, end="app disconnected",
                                      installation="new" if key == "02-signal" else "reused")
              for key, points in zip(c.STEPS[:4], c.FIRST[:4], strict=True)}
    seat = records["seat"] = dict(**local, cdhash=m.APP_CODE, supervised_seat=True, synthetic=True,
                                  schema="autograde.class.mac.v1", approved_for_production=False, topics=topics)
    interruption = records["interruption"] = dict(seat, schema="autograde.class.mac.interruption.v1",
        states=["running", "interrupted", "running", "cleaned"], topics={"signal": topics["signal"]},
        isolated_child=True, warning_shown=True, fresh_session=True, intentional_shutdown=True,
        student_finish_action=True, temporary_home_removed=True)
    if not bad:
        assert len(c._semester_results(r, batch, live, titles, release=c.LOCAL)) == 10
        return
    row, key, value = {
        "origin": (seat, "origins_match", False), "mixed": (live, "cdhash", c.mac.APP_CODE),
        "forced": (interruption, "student_finish_action", False), "discovery": (live, "discovery_hidden", False),
        "source": (records["faculty"], "sha256", c.PINS[c.PREVIEW]),
        "link": (records["faculty"], "linked_entry", False), "retained": (interruption, "temporary_home_removed", False)
    }[bad]
    row[key] = value
    with pytest.raises(ValueError):
        c._semester_results(r, batch, live, titles, release=c.LOCAL)


@pytest.mark.parametrize("fault", ["", "seat", "open", "different", "unverified", "score", "student", "real",
                                    "swapped", "restore", "selection", "network", "wrong_cdhash"])
def test_rehearsal_is_bound_to_classroom_and_grades(modules, fault):
    _, c = modules
    titles, batch, teacher, student, faculty = _classroom(c, c.mac.APP_CODE)
    topics = {k.split("-")[1]: dict(started=True, reopened=True, claim_hidden=True, closed=True,
                                    partial=score, revised=100, end="app disconnected")
              for k, score in zip(c.STEPS[:4], c.FIRST[:4])}
    session = dict(cdhash=c.mac.APP_CODE, supervised_seat=False, approved_for_production=False,
                   synthetic=True, topics=topics)
    results = dict(release=c.RELEASE, synthetic_only=True, approved_for_production=False,
                   delivery_manifest_sha256=c.RECEIPT, app_sha256=c.mac.SHA256,
                   results={"batch": batch, "ide-mode": session, "student": student,
                            "teacher": teacher, "faculty": faculty})
    if not fault:
        assert [r["filename"] for r in c._scores(results, titles)] == list(c.STUDENTS)
        c._session({**session, "supervised_seat": True}, True)
        return
    if fault == "seat":
        with pytest.raises(ValueError):
            c._session(session, True)
        return
    row = faculty["lessons"][c.STEPS[-1]]
    target, key, value = {
        "open": (topics["signal"], "closed", False),
        "different": (results, "delivery_manifest_sha256", "stale"),
        "unverified": (results, "app_sha256", "wrong"),
        "score": (row, "previous_best", 100),
        "student": (student, "verified_zips", 9),
        "real": (faculty, "official_grades", True),
        "swapped": (student["lessons"]["01-studio"], "title", "실습 9"),
        "restore": (batch, "private_restored", 9),
        "selection": (batch, "selected_source_version", 1),
        "network": (teacher, "unexpected_requests", 1),
        "wrong_cdhash": (session, "cdhash", "stale"),
    }[fault]
    target[key] = value
    with pytest.raises(ValueError):
        c._scores(results, titles)


@pytest.fixture
def rehearsal19(modules):
    _, c = modules
    media = c.mac.R1019
    titles, batch, teacher, student, faculty = _classroom(c, media.APP_CODE)
    teacher.update(downloads=40, prints=50)
    faculty.update(draft_preserved=True, syntax_retry=True, stop_retry=True)
    record = dict(release="R10.19", synthetic_only=True, approved_for_production=False,
                  delivery_manifest_sha256=c.RECEIPT_19, app_sha256=media.SHA256,
                  results=dict(teacher=teacher, student=student, faculty=faculty))
    batch.update(schema="autograde.class.semester.v1", ide_installed=False,
                 matching_imports=2, wrong_file_cancelled=True)
    live = dict(release="R10.19", cdhash=media.APP_CODE, mac_zip_sha256=media.SHA256,
                production_approved=False, synthetic=True, exercise="10-summary",
                public_passed=[2, 2], scores=[80, 100, 80], previous=[None, 80, 100],
                wrong_file_cancelled=True, seat_clean=True, temporary_home_removed=True,
                receipts_match=True, exports=dict(
                    individual_sources=3,
                    best=dict(version=2, score=100, csv_matches_zip=True, source_matches=True),
                    latest=dict(version=3, score=80, csv_matches_zip=True, source_matches=True)))
    return record, batch, live, titles


def test_r1019_receipt_binds_the_three_rehearsals_and_all_ten_lesson_scores(
        modules, rehearsal19, tmp_path, monkeypatch):
    _, c = modules
    record, batch, live, titles = rehearsal19
    receipt = b"R10.19 synthetic manifest"
    record["delivery_manifest_sha256"] = sha256(receipt).hexdigest()
    monkeypatch.setattr(c, "RECEIPT_19", record["delivery_manifest_sha256"])
    monkeypatch.setattr(c, "lessons", lambda _: titles)
    root = tmp_path.resolve()
    expected = {"verification/delivery.json": receipt}
    paths = {}
    for name, data in (("results", record), ("batch", batch), ("live", live)):
        raw = json.dumps(data).encode()
        paths[name] = root / f"{name}.json"
        paths[name].write_bytes(raw)
        expected[f"verification/{name}.json"] = raw
        monkeypatch.setattr(c, name.upper() + "_19", sha256(raw).hexdigest())
    scores, files = c.checked_tests(root, receipt, seat=None, release="R10.19", **paths)
    assert files == expected
    assert scores == [dict(filename=name, title=title, first=first, revised=100)
                      for name, title, first in zip(c.STUDENTS, titles.values(), c.FIRST, strict=True)]
    for path in paths.values():
        raw = path.read_bytes()
        path.write_bytes(raw + b" ")
        with pytest.raises(ValueError, match="해시"):
            c.checked_tests(root, receipt, seat=None, release="R10.19", **paths)
        path.write_bytes(raw)


@pytest.mark.parametrize("path,value,reason", [
    ("record.release", "R10.18", "배포판"),
    ("record.synthetic_only", False, "배포판"),
    ("record.results.teacher.prints", 49, "복구 연습"),
    ("record.results.faculty.draft_preserved", False, "복구 연습"),
    ("record.results.faculty.lessons.10-summary.revised", 80, "모의 채점"),
    ("batch.matching_imports", 1, "일괄 등록"),
    ("batch.wrong_file_cancelled", False, "일괄 등록"),
    ("batch.first", 100, "성적 정산"),
    ("batch.previous_best", 100, "성적 정산"),
    ("batch.revised", 80, "성적 정산"),
    ("batch.selected_source_version", 3, "성적 정산"),
    ("live.release", "R10.18", "IDE 제출"),
    ("live.production_approved", True, "IDE 제출"),
    ("live.seat_clean", False, "IDE 제출"),
    ("live.receipts_match", False, "IDE 제출"),
    ("live.scores", [80, 100, 100], "IDE 제출"),
    ("live.previous", [None, 80, 80], "IDE 제출"),
    ("live.exports.individual_sources", 2, "개인 제출본"),
    ("live.exports.best.version", 3, "성적표"),
    ("live.exports.best.score", 80, "성적표"),
    ("live.exports.best.source_matches", False, "성적표"),
    ("live.exports.latest.version", 2, "성적표"),
    ("live.exports.latest.score", 100, "성적표"),
    ("live.exports.latest.csv_matches_zip", False, "성적표"),
    ("live.exports.latest.source_matches", False, "성적표"),
])
def test_r1019_rejects_inconsistent_scores_sources_and_classroom_evidence(
        modules, rehearsal19, path, value, reason):
    _, c = modules
    record, batch, live, _ = rehearsal19
    node = dict(record=record, batch=batch, live=live)
    *keys, field = path.split(".")
    for key in keys:
        node = node[key]
    node[field] = value
    with pytest.raises(ValueError, match=reason):
        c._semester_results(*rehearsal19)


def test_r1019_cannot_reuse_the_previous_app_or_evidence(modules, rehearsal19, monkeypatch):
    _, c = modules
    record, batch, live, titles = rehearsal19
    for target, field, old in ((record, "delivery_manifest_sha256", c.RECEIPT),
                               (record, "app_sha256", c.mac.SHA256), (batch, "cdhash", c.mac.APP_CODE),
                               (live, "cdhash", c.mac.APP_CODE), (live, "mac_zip_sha256", c.mac.SHA256)):
        original = target[field]
        target[field] = old
        with pytest.raises(ValueError):
            c._semester_results(record, batch, live, titles)
        target[field] = original
    receipt = b"synthetic"
    monkeypatch.setattr(c, "RECEIPT", sha256(receipt).hexdigest())
    monkeypatch.setattr(c, "RECEIPT_19", sha256(receipt).hexdigest())
    with pytest.raises(ValueError, match="R10.18"):
        c.checked_tests(None, receipt, None, "seat", live="live", batch="batch")
    for seat, live, batch in (("seat", "live", "batch"), (None, None, "batch"), (None, "live", None)):
        with pytest.raises(ValueError, match="R10.19"):
            c.checked_tests(None, receipt, None, seat, release="R10.19", live=live, batch=batch)


@pytest.mark.parametrize("fault", ["", "private", "worker", "wrong", "extra"])
def test_all_public_lessons_match_server_and_runtime(modules, tmp_path, monkeypatch, fault):
    from autograde.python_semester import public_lab
    _, c = modules
    teacher, student = tmp_path / "instructor", tmp_path / "student"
    teacher.mkdir()
    student.mkdir()

    def page(lessons, worker="test"):
        raw = json.dumps({"lessons": lessons, "worker": worker}).replace("<", r"\u003c").encode()
        return b'<script type="application/json" id="data">' + raw + b"</script>"

    with ZipFile(teacher / c.APP, "x") as package:
        package.writestr(c.mac.RESOURCES + "Lab.html", page([]))
    faculty = []
    for key, file in zip(c.STEPS, c.STUDENTS):
        lesson = public_lab(key)
        faculty.append(dict(key=key, title=lesson["title"], starter=lesson["starter"]))
        worker = "test"
        if key == c.STEPS[-1]:
            if fault == "private":
                lesson["answer"] = "sensitive"
            elif fault == "wrong":
                lesson = public_lab(c.STEPS[0])
            elif fault == "worker":
                worker = "different"
        with ZipFile(student / file, "x") as archive:
            archive.writestr("Autograde-Python-Lab.html", page([lesson] * (2 if fault == "extra" else 1), worker))
    body = page(faculty)
    (teacher / c.PREVIEW).write_bytes(body)
    monkeypatch.setitem(c.PINS, c.PREVIEW, sha256(body).hexdigest())
    if not fault:
        assert len(c.lessons(tmp_path)) == 10
    else:
        with pytest.raises(ValueError):
            c.lessons(tmp_path)


@pytest.mark.skipif(os.name != "posix", reason="POSIX handoff builder")
def test_new_manifest_only_adds_the_institutional_review(modules, tmp_path, monkeypatch):
    b, _ = modules
    root = tmp_path.resolve()
    artifacts, rows = {}, []
    for name, role in b.AUDIENCES.items():
        dest = root / name
        dest.write_bytes(name.encode())
        artifacts[name] = (role, dest)
        if name != b.REVIEW:
            rows.append(b.handoff._entry(name, role, dest, release=b.RELEASE))
    monkeypatch.setattr(b, "RECEIPT", sha256(b.handoff._encode_manifest(rows)).hexdigest())
    files = b.verifier_files(artifacts)
    assert set(files) == {"delivery.json", "VERIFY.html", "Autograde-Verify.pyz"}
    manifest = json.loads(files["delivery.json"])
    assert manifest["production_approved"] is False
    assert manifest["artifacts"][:-1] == rows
    assert manifest["artifacts"][-1]["audience"] == "institution"
    assert str(root).encode() not in files["delivery.json"]
    with pytest.raises(ValueError):
        b.verifier_files({**artifacts, b.PACK: ("student", root / b.PACK)})
    with pytest.raises(ValueError):
        b.verifier_files({**artifacts, "student.txt": ("student", root / "student.txt")})
    (root / b.STUDENTS[2]).write_bytes(b"changed")
    with pytest.raises(ValueError):
        b.verifier_files(artifacts)


def test_builder_preserves_existing_folder_and_discards_staging_on_error(modules, tmp_path, monkeypatch):
    b, _ = modules
    root = tmp_path.resolve()
    target = root / "delivery"
    target.mkdir()
    (target / "existing").write_bytes(b"test")
    with pytest.raises(ValueError):
        b.build(None, None, None, None, None, target)
    assert (target / "existing").read_bytes() == b"test"

    def fail(origin, package, *, release):
        assert release == b.RELEASE
        (package / "instructor/private").write_bytes(b"test")
        raise ValueError("synthetic")

    monkeypatch.setattr(b, "_stage", fail)
    with pytest.raises(ValueError, match="synthetic"):
        b.build(None, None, None, None, None, root / "other")
    assert list(root.iterdir()) == [target]


@pytest.mark.skipif(os.name != "posix", reason="POSIX handoff builder")
@pytest.mark.parametrize("fault", ["", "extra", "missing", "private", "symlink", "tamper", "tool", "manifest"])
def test_preflight_detects_incorrect_folder_contents(modules, monkeypatch, tmp_path, fault):
    b, _ = modules
    import check_semester_handoff as check

    root = tmp_path.resolve() / "release"
    tools = root / "verification"
    tools.mkdir(parents=True)
    rows = []
    for name, role in b.AUDIENCES.items():
        dest = root / role / name
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(name.encode())
        rows.append(b.handoff._entry(name, role, dest, release=b.RELEASE))
    for name in check.PINS:
        body = b.handoff._encode_manifest(rows) if name == "delivery.json" else name.encode()
        (tools / name).write_bytes(body)
        monkeypatch.setitem(check.PINS, name, sha256(body).hexdigest())
    student = root / "student" / b.STUDENTS[0]
    if not fault:
        result = check.check(root)
        assert result == dict(release="R10.18", production_approved=False,
                              counts=dict(instructor=4, student=10, institution=1), tools=3)
        return
    if fault == "extra":
        (root / "seat.json").write_bytes(b"unwanted")
    elif fault == "private":
        (student.parent / b.PACK).write_bytes((root / "instructor" / b.PACK).read_bytes())
    elif fault == "missing":
        student.unlink()
    elif fault == "tamper":
        student.write_bytes(b"?" * student.stat().st_size)
    elif fault == "symlink":
        foreign = root.parent / "other"
        student.rename(foreign)
        student.symlink_to(foreign)
    elif fault == "tool":
        (tools / "Autograde-Verify.pyz").write_bytes(b"unreviewed")
    elif fault == "manifest":
        (tools / "delivery.json").write_bytes(b"{}")
    with pytest.raises(ValueError):
        check.check(root)


@pytest.mark.skipif(os.name != "posix", reason="POSIX handoff builder")
def test_r1019_institutional_verifier_and_preflight_require_one_release(modules, tmp_path, monkeypatch):
    b, _ = modules
    import check_semester_handoff as check

    release = "R10.19"
    root = tmp_path.resolve()
    tools = root / "verification"
    tools.mkdir()
    review = "Autograde-Class-Mac-Review-R10.19.zip"
    artifacts, rows = {}, []
    for name, role in b._audiences(release).items():
        path = root / role / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(name.encode())
        artifacts[name] = (role, path)
        if name != review:
            rows.append(b.handoff._entry(name, role, path, release=release))
    assert len(rows) == 14 and artifacts[review][0] == "institution"
    with pytest.raises(ValueError, match="15개"):
        b.verifier_files(artifacts)
    # An R10.18 receipt cannot authenticate even the same inputs in a newer manifest.
    legacy = b.handoff._encode_manifest([dict(row, release=b.RELEASE) for row in rows])
    monkeypatch.setattr(b, "RECEIPT_19", sha256(legacy).hexdigest())
    with pytest.raises(ValueError, match="원본 14개"):
        b.verifier_files(artifacts, release=release)
    monkeypatch.setattr(b, "RECEIPT_19", sha256(b.handoff._encode_manifest(rows)).hexdigest())
    files = b.verifier_files(artifacts, release=release)
    for name, data in files.items():
        (tools / name).write_bytes(data)
        monkeypatch.setitem(check.PINS19, name, sha256(data).hexdigest())
    assert check.check(root, release=release) == dict(
        release=release, production_approved=False, counts=dict(instructor=4, student=10, institution=1), tools=3)
    with pytest.raises(ValueError, match="검증 도구"):
        check.check(root)
    # Re-pin just the synthetic manifest to also exercise the per-row release check.
    manifest = json.loads(files["delivery.json"])
    assert manifest["artifacts"][:-1] == rows and manifest["artifacts"][-1]["name"] == review
    manifest["artifacts"][0]["release"] = b.RELEASE
    mixed = json.dumps(manifest).encode()
    (tools / "delivery.json").write_bytes(mixed)
    monkeypatch.setitem(check.PINS19, "delivery.json", sha256(mixed).hexdigest())
    with pytest.raises(ValueError, match="크기 또는 내용"):
        check.check(root, release=release)
