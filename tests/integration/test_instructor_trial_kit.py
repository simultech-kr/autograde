"""Request the instructor kit over HTTP, then use those exact bytes in a synthetic class."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import re
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from autograde.assignment_admin import AssignmentAdminService, RunnerImageAvailabilityChecker
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_sessions import totp
from autograde.instructor_web import InstructorWeb
from autograde.platform_portal import CoursePortal
from autograde.platform_service import StudentPlatformService
from autograde.student_materials import StudentMaterialService
from autograde.student_registration import StudentRegistration
from test_course_portal import request, serving
from test_instructor_browser_auth import PASSWORD, login
from test_instructor_gradebook import multipart as grades_form
from test_instructor_upload_http import multipart, send
from test_instructor_web import AUTH, BASE, WEB, Forms, setup
from test_student_material_http import COURSE, MaterialBrowser, download_path, publish_material, student_login


KIT = "/instructor/trial-kit"
FILES = {
    "roster.csv": "text/csv; charset=utf-8",
    "materials.zip": "application/zip",
    "grades.xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


@pytest.fixture
def trial(setup, tmp_path, monkeypatch):
    _, state, courses, students, local = setup
    # Only the runner availability probe is simulated. No grading or code execution is requested.
    monkeypatch.setattr(RunnerImageAvailabilityChecker, "check", lambda self, image: None)
    python = AssignmentAdminService(
        state, local.paths, course_status=courses.get_course, grading_runtime="docker",
        runner_image="registry.example.edu/autograde/fixed-stdio@sha256:" + "a" * 64)
    identities = InstructorIdentityStore(tmp_path / "identities.sqlite", browser_auth=True)
    identities.initialize()
    for username, role in (("owner", "admin"), ("teacher", "instructor"),
                           ("reader", "assistant"), ("unassigned", "instructor")):
        identities.create(username, "Synthetic " + username, role, PASSWORD)
    for username in ("teacher", "reader"):
        identities.set_grant(username, COURSE, allowed=True)
    identities.check_ready()
    materials = StudentMaterialService(state, tmp_path / "materials",
                                       clock=lambda: datetime(2026, 10, 21, tzinfo=timezone.utc))
    api = "https://grade.example.edu:20000"
    secret = b"w" * 32
    service = StudentPlatformService(state=state, server_secret=secret, course_key=COURSE, public_base_url=api,
                                     instructor_token="synthetic-instructor-token-1234567890")
    web = InstructorWeb(courses, students, python, authorize=service._authorize_instructor, secret=secret,
                        web_url=WEB, student_materials=materials, identities=identities)
    portal = CoursePortal({COURSE: service}, secret, WEB, api, courses=courses,
                          instructor=web, student_materials=materials)
    with serving(portal, WEB) as server:
        yield SimpleNamespace(server=server, web=web, identities=identities, state=state,
                              local=local, students=students, materials=materials)


def signed_in(env, username):
    browser = MaterialBrowser(env.server)
    assert browser._remember(login(env.server, username))[0] == 303
    if username == "owner":
        # A first-login administrator cannot receive files until MFA enrollment completes.
        status, headers, _ = browser.get(KIT)
        assert status == 303 and headers["Location"] == "/instructor/account"
        assert browser.get("/instructor/account")[0] == 200
        status, _, page = browser.post("/instructor/account/mfa")
        assert status == 200
        seed = re.search(rb"<code>([A-Z2-7]{32})</code>", page)[1].decode()
        factor = totp(seed, int(env.identities.browser.clock()) // 30)
        assert browser.post("/instructor/account/mfa/confirm", factor=factor)[0] == 200
    return browser


def attachment(response, name, mime):
    status, headers, body = response
    assert status == 200
    assert headers["Content-Type"] == mime
    assert headers["Content-Disposition"] == f'attachment; filename="{name}"'
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Autograde-SHA256"] == sha256(body).hexdigest()
    assert int(headers["Content-Length"]) == len(body)
    return body


def test_authentication_scope_and_revocation_cover_both_download_paths(trial):
    for target in (KIT, KIT + "?file=roster.csv"):
        for authorization in (None, AUTH):
            status, headers, body = request(trial.server, target, authorization=authorization)
            assert status == 303 and headers["Location"] == "/instructor/login"
            assert "Content-Disposition" not in headers and b"990001" not in body
    for role in ("reader", "unassigned"):
        browser = signed_in(trial, role)
        assert KIT.encode() not in browser.get("/instructor")[2]
        for target in (KIT, KIT + "?file=grades.xlsx"):
            status, headers, body = browser.get(target)
            assert status == 403
            assert "Content-Disposition" not in headers and b"990001" not in body
    teacher = signed_in(trial, "teacher")
    assert teacher.get(KIT)[0] == 200
    trial.identities.set_grant("teacher", COURSE, allowed=False)
    assert teacher.get(KIT)[0] == 303
    assert teacher.get(KIT + "?file=materials.zip")[0] == 303


@pytest.mark.parametrize("component", ["assignments", "student_materials", "gradebook"])
def test_incomplete_trial_has_no_kit(trial, component):
    setattr(trial.web, component, trial.local if component == "assignments" else None)
    browser = signed_in(trial, "owner")
    status, _, body = browser.get("/instructor")
    assert status == 200 and KIT.encode() not in body
    assert browser.get(KIT)[0] == 403
    assert browser.get(KIT + "?file=materials.zip")[0] == 403


def test_only_the_three_specific_names_are_allowed(trial):
    teacher = signed_in(trial, "teacher")
    for suffix in ("?file=", "?file=START.html", "?file=other.csv", "?file=roster.csv&course=come2201",
                   "?file=roster.csv&file=grades.xlsx", "?file=..%2Froster.csv", "?other=roster.csv"):
        status, headers, body = teacher.get(KIT + suffix)
        assert status in (400, 404), suffix
        assert "Content-Disposition" not in headers and b"990001" not in body
    assert teacher.get("/instructor")[0] == 200
    assert teacher.post(KIT)[0] in (404, 405)


def test_bundle_and_individual_downloads_are_identical_and_create_no_course_records(trial):
    teacher = signed_in(trial, "teacher")
    status, _, home = teacher.get("/instructor")
    assert status == 200 and b'data-testid="instructor-trial-kit"' in home
    raw = attachment(teacher.get(KIT), "Autograde-First-Class.zip", "application/zip")
    assert attachment(signed_in(trial, "owner").get(KIT), "Autograde-First-Class.zip", "application/zip") == raw
    with ZipFile(BytesIO(raw)) as archive:
        assert sorted(archive.namelist()) == sorted(["START.html", *FILES])
        html = archive.read("START.html")
        assert KIT.encode() not in html and b"<script" not in html
        for name, mime in FILES.items():
            path = KIT + "?file=" + name
            assert f'href="{path}"'.encode() in home and f'href="{name}"'.encode() in html
            assert attachment(teacher.get(path), name, mime) == archive.read(name)
    assert not trial.students.list_students(COURSE)
    assert not trial.web.gradebook.list_for_instructor(COURSE)
    with trial.state._connection() as db:
        for table in ("student_course_eligibility", "student_materials"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def hidden(page, action):
    form, = [form for form in Forms(page.decode()).forms if form.get("action") == action]
    return form["fields"]


def test_real_roster_review_batch_upload_and_private_grade_publication(trial):
    teacher = trial.admin = signed_in(trial, "teacher")
    files = {name: attachment(teacher.get(KIT + "?file=" + name), name, mime) for name, mime in FILES.items()}
    assert teacher.get(BASE + "/registrations")[0] == 200
    roster = BASE + "/registrations/roster"
    mime, body = multipart([("csrf", teacher.csrf), ("mode", "add"), ("file", files["roster.csv"])])
    status, _, html = send(trial.server, roster, body, mime, browser=teacher, authorization=None)
    assert status == 200 and "새 학번".encode() in html
    fields = hidden(html, roster + "/confirm")
    assert teacher.post(roster + "/confirm", **fields, confirm="yes")[0] == 200
    # Activate only accounts matched by the CSV. Do not upsert eligibility via a fixture.
    members = StudentRegistration(trial.state)
    for key in ("990001", "990002"):
        account = members.register(key, "student-pass-2026")
        members.request_course(account, COURSE)
        code = members.issue_token(COURSE, key, "activate", actor="teacher", reason="Synthetic seat trial")
        members.activate_token(account, code["token"])
    path = publish_material(trial, batch=True, filename="materials.zip", content=files["materials.zip"])
    gradebook = BASE + "/gradebook"
    assert teacher.get(gradebook)[0] == 200
    mime, body = grades_form(teacher, files["grades.xlsx"])
    status, headers, _ = send(trial.server, gradebook + "/import", body, mime, browser=teacher, authorization=None)
    assert status == 303
    grades = headers["Location"]
    status, _, review = teacher.get(grades)
    assert status == 200 and b"FACULTY_ONLY" in review
    fields = hidden(review, grades + "/preview")
    status, headers, _ = teacher.post(grades + "/preview", **fields, column_column_2="yes", column_column_3="yes")
    assert status == 303
    status, _, preview = teacher.get(headers["Location"])
    assert status == 200 and b"FACULTY_ONLY" not in preview
    assert teacher.post(grades + "/publish", **hidden(preview, grades + "/publish"), confirm="yes")[0] == 303
    for key, score, marker, other in (("990001", 72, b"SEAT_ALPHA", b"SEAT_BRAVO"),
                                      ("990002", 98, b"SEAT_BRAVO", b"SEAT_ALPHA")):
        student = student_login(trial, key=key)
        assert student.get(KIT)[0] == 303
        status, _, data = student.post(download_path(path))
        assert status == 200
        with ZipFile(BytesIO(files["materials.zip"])) as archive:
            assert data == archive.read(key + ".pdf") and f"(Seat {key})".encode() in data
        status, _, page = student.get(f"/courses/{COURSE}/results")
        assert status == 200
        assert re.findall(rb'<p class="portal-score"[^>]*>([^<]*)</p>', page) == [str(score).encode(), marker]
        assert other not in page and b"FACULTY_ONLY" not in page and "교수자 메모".encode() not in page
