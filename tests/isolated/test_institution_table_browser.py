"""Optional end-to-end authoring through an installed loopback HTTPS proxy."""
from base64 import b64encode
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
import runpy
import secrets
import tempfile
from urllib.parse import urlsplit

import pytest

import test_python_institution_install as installation
from test_python_teacher_browser import PARTIAL, SOLUTION, STARTER


STUDENT = "992001"
SAMPLES = {"starter": STARTER, "negative": PARTIAL, "solution": SOLUTION}


@contextmanager
def _teacher_page(teacher, root, web, base):
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from playwright.sync_api import sync_playwright

    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]+", origin)
    assert re.fullmatch(r"/courses/[a-z0-9_-]+/instructor", base)
    # Trust only this ephemeral public key in the disposable browser process.
    cert = x509.load_pem_x509_certificate((root.parent / "leaf.pem").read_bytes())
    key = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    spki = b64encode(sha256(key).digest()).decode("ascii")
    with sync_playwright() as pw, pw.chromium.launch(
        channel="chrome", args=["--ignore-certificate-errors-spki-list=" + spki]
    ) as browser, browser.new_context(locale="ko-KR", service_workers="block") as context:
        errors = []
        context.on("weberror", lambda _: errors.append("script error"))
        context.on("console", lambda msg: errors.append("CSP violation")
                   if "content security policy" in msg.text.lower() else None)
        context.route("**/*", lambda route: route.continue_() if
                      route.request.url.startswith(origin + "/") else route.abort())
        name, value = teacher.cookie.split("=", 1)
        context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True, sameSite="Strict")])
        page = context.new_page()
        yield page
        assert not errors


def _publish(teacher, root, web, base, course, admin, transfer, screens):
    guide = runpy.run_path(str(Path(__file__).with_name("verify_python_teaching_kit.py")))
    with _teacher_page(teacher, root, web, base) as page:
        assert page.goto(web.public_base_url + base + "/assignments/new").ok
        if transfer is None:
            guide["author_problem"](page, SAMPLES)
        else:
            from institution_transfer import import_review
            import_review(page, transfer, admin, course, screens)
        guide["verify_and_publish"](page, feedback_image=screens / "feedback.png" if screens and transfer else None)
        address = urlsplit(page.url)
        assert address.path.startswith(base + "/drafts/")
        draft_id = address.path.rsplit("/", 1)[1]
        draft = admin.get_draft(course, draft_id)
        assert draft["published_assignment_id"]
        if transfer:
            assert draft["published_assignment_id"] != transfer["info"]["assignment_id"]
        public, hidden = draft["tests"]
        assert public["public"] and public["practice"] and public["weight"] == 60
        assert not hidden["public"] and not hidden.get("practice") and hidden["weight"] == 40
        return draft["published_assignment_id"]


def _submit(demo, teacher, web, api, course, pin, assignment, transfer, root):
    student = "992002" if transfer else STUDENT
    portal = demo["Browser"](web)
    token = portal.request("/student/api/bootstrap")["result"]["csrf"]
    auth = portal.request("/student/api/login", form=dict(student_key=student, password=pin, csrf=token))
    assert auth["result"]["student"] == {"student_key": student, "verified": True}
    route = "/student/api/course/" + course
    if transfer:
        from institution_transfer import practice
        practice(teacher, portal, demo, course, assignment, transfer, root)
    token = portal.request(route)["result"]["csrf"]
    claim = portal.request(route + "/claims", form=dict(
        assignment_id=assignment, csrf=token, request_id=secrets.token_hex(16)))["result"]["claim"]
    assert claim["api_url"] == api.public_base_url
    client = demo["redeem"](api, claim["code"], assignment, starter_source=STARTER.encode())
    try:
        item, = client.request("/v1/accepted-assignments")["assignments"]
        public, = item["practice_examples"]
        assert public["title"] == "기본 덧셈" and public["output"] == "5\n"
        assert public["input"] == ("2 3\n" if transfer else "2 3")
        assert not any(secret in str(item) for secret in ("-10 1", "부호 확인", "print(abs(x + y))"))
        with tempfile.TemporaryDirectory() as tmp:
            bundles = installation.BundleStore(Path(tmp).resolve())
            records = []
            last = (PARTIAL + "# 세 번째 제출\n").encode()
            for source, expected, previous in ((PARTIAL.encode(), 60, None), (SOLUTION.encode(), 100, 60),
                                               (last, 60, 100)):
                sid, result = demo["submit"](client, assignment, bundles, source)
                assert result["score"] == expected and (result.get("previous_best") or {}).get("score") == previous
                record = sid, expected, result["source_sha256"]
                records.append(record)
                hidden = result["rubric"]["case_2"]
                assert ("합이 음수인 경우의 부호" in hidden.get("hint", "")) == (expected == 60)
                assert not any(secret in str(hidden) for secret in ("-10 1", "부호 확인", "-9"))
                overview = portal.request(route + "/assignments/" + assignment)["result"]["overview"]
                recent, = overview["latest"]
                assert recent["submission_id"] == sid and recent["score"] == expected
                assert recent.get("previous_best_score") == previous
            assert len({r[0] for r in records}) == len({r[2] for r in records}) == 3
            installation._check_grade_files(teacher, course, "latest", records[-1], last, student_key=student)
            installation._check_grade_files(teacher, course, "best", records[1], SOLUTION.encode(), student_key=student)
    finally:
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))
        portal.request("/student/api/logout", form=dict(csrf=auth["result"]["csrf"]))


def test_institution_table_browser(request, isolated_image, monkeypatch, tmp_path):
    option = request.config.getoption
    if not option("--rehearse-institution-install") or option("--python-editor-browser") != "chrome":
        pytest.skip("Requires an explicit disposable installation rehearsal and Chrome")
    if not option("--candidate-archive") or not option("--candidate-sha256"):
        pytest.skip("Provide the trusted installer and its independent SHA-256")
    if option("--upgrade-from-archive") or option("--upgrade-from-sha256") or option("--institution-class-size"):
        pytest.skip("Use a fresh browser rehearsal separate from rollback and timed classes")
    original = installation._check_precheck_lesson
    completed = []
    transfer = None
    screens = None
    if "AUTOGRADE_TRANSFER_ZIP" in os.environ or "AUTOGRADE_TRANSFER_SHA256" in os.environ:
        from institution_transfer import reviewed_sample
        transfer = reviewed_sample(os.environ["AUTOGRADE_TRANSFER_ZIP"], os.environ["AUTOGRADE_TRANSFER_SHA256"], SAMPLES)
        monkeypatch.delenv("AUTOGRADE_TRANSFER_ZIP")
        monkeypatch.delenv("AUTOGRADE_TRANSFER_SHA256")
        if "AUTOGRADE_TRANSFER_SCREENS" in os.environ:
            screens = Path(os.environ["AUTOGRADE_TRANSFER_SCREENS"])
            screens.mkdir(mode=0o700, exist_ok=False)
            monkeypatch.delenv("AUTOGRADE_TRANSFER_SCREENS")

    def exercise(demo, teacher, root, web, api, admin, phase, saved):
        original(demo, teacher, root, web, api, admin, phase, saved)
        if phase != "fresh":
            return
        exercise_course(demo, teacher, root, web, api, admin, None)
        if transfer:
            exercise_course(demo, teacher, root, web, api, admin, transfer)
        completed.append(phase)

    def exercise_course(demo, teacher, root, web, api, admin, sample):
        csrf = demo["field"](teacher.request("/instructor/admin"), "csrf")
        section = "04" if sample else "03"
        base = teacher.request("/instructor/courses", expected=(303,), form=dict(
            csrf=csrf, code="py1" + section, name="Python 과제 이동" if sample else "Python 표 시연",
            year="2026", semester="2", section=section, description="합성 수업"))
        course = base.split("/")[2]
        teacher.request(base + "/status", expected=(303,), form=dict(csrf=csrf, confirm="yes", status="active"))
        pin = installation.enroll_one(demo, teacher, course, "992002" if sample else STUDENT)
        assignment = _publish(teacher, root, web, base, course, admin, sample, screens)
        print("Installed HTTPS Chrome ·", "transfer" if sample else "table", "verified, preview and publication", flush=True)
        _submit(demo, teacher, web, api, course, pin, assignment, sample, root)
        print("Installed HTTPS Chrome · 60 → 100 → 60, latest and best CSV/ZIP matched", flush=True)
        if sample:
            from institution_transfer import grade_downloads
            with _teacher_page(teacher, root, web, base) as page:
                grade_downloads(page, web.public_base_url + base, screens)

    monkeypatch.setattr(installation, "_check_precheck_lesson", exercise)
    installation.test_python_institution_from_clean_archive(request, isolated_image, tmp_path)
    assert completed == ["fresh"], "The selected installer did not run the browser exercise"
