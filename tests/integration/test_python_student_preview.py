"""Open the instructor's pre-publication preview over HTTP, with real release files."""
from html import escape, unescape
import json
from pathlib import Path
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from autograde.assignment_admin import _archive_files
from autograde.assignment_documents import starter_readme
from autograde.fixed_stdio_grader import FixedStdioContainerGrader
from autograde.instructor_identity import InstructorPrincipal
from autograde.platform_bundle import BundleStore
from autograde.platform_grader import PublicGradeResult
from autograde.platform_runner_image import RunnerImageAvailabilityChecker
from test_instructor_python import isolated, unzip
from test_instructor_upload_http import download, http_setup
from test_instructor_web import BASE, setup


COURSE = "come2201"
STARTER = '# TODO </code><script>starter()</script>\ns = input()\n'
HINT = '경계값 확인 <img src=x onerror="hint()">'
CONTEXT = urlencode({"q": "문자열 & 조건", "visibility": "draft", "page": "2"})
PREVIEW_LINK = re.compile(r'<a [^>]*data-student-preview-link[^>]*href="([^"]+)"')


@pytest.fixture
def lesson(isolated, monkeypatch):
    """Substitute just the external container. Leave job, bundle and browser paths intact."""
    server, browser, admin = isolated
    browser.web.bundle_store = BundleStore(admin.paths.bundles)
    monkeypatch.setattr(RunnerImageAvailabilityChecker, "check_many", lambda *args: ())
    monkeypatch.setattr(FixedStdioContainerGrader, "reconcile_orphans", lambda self: 0)

    def example(self, *, workspace, max_score, runner_image):
        wrong = b"PRIVATE_NEGATIVE" in (workspace.submission_path / "main.py").read_bytes()
        return PublicGradeResult(4 if wrong else max_score, max_score, {
            "compile": {"title": "문법 확인", "status": "passed", "feedback": "문법 통과"},
            "case_1": {"title": "예제 확인", "status": "passed", "feedback": "정확합니다.",
                       "score": 4, "max_score": 4},
            "case_2": {"title": "추가 입력 <2>", "status": "failed" if wrong else "passed",
                       "score": 0 if wrong else 6, "max_score": 6,
                       "feedback": "문자열 <비교>" if wrong else "PRIVATE_SOLUTION_FEEDBACK",
                       "hint": HINT, "stdout": "PRIVATE_STDOUT"},
        }, ()), {}

    monkeypatch.setattr(FixedStdioContainerGrader, "check_python_example", example)

    def create(policy="immediate"):
        draft = admin.create_draft(
            COURSE, mode="direct", language="python", title="문자열 <확인>", description="조건 <a> & <b>",
            result_policy=policy, due_at="2099-12-17T04:50:00Z", negative_score=4, tests=[
                dict(title="연습 <1>", input="public-in\n", output="public-out\n", weight=4,
                     public=True, practice=True),
                dict(title="PRIVATE_TITLE", input="PRIVATE_INPUT", output="PRIVATE_EXPECTED", weight=6,
                     public=False, hint=HINT),
            ])
        path = BASE + "/drafts/" + draft["draft_id"]
        for role, files in (
            ("starter", {"main.py": STARTER.encode(), "README.md": b"PRIVATE_REPLACED_README",
                         "notes.txt": b"extra </code><script>notes()</script>"}),
            ("solution", {"main.py": b'print("PRIVATE_SOLUTION")\n'}),
            ("negative", {"main.py": b'print("PRIVATE_NEGATIVE")\n'}),
        ):
            draft = admin.upload_zip(COURSE, draft["draft_id"], draft["revision"], role, _archive_files(files))
        assert not PREVIEW_LINK.search(browser.get(path).body)
        assert browser.post(path + "/checks", revision=str(draft["revision"]), trusted_code="yes").status == 303
        assert admin.run_one()
        checked = admin.get_draft(COURSE, draft["draft_id"])
        assert checked["can_publish"], checked["latest_check"]
        return checked, path

    def read(url, **kwargs):
        status, headers, data = download(server, url, browser=browser, **kwargs)
        return status, headers, data.decode()

    return SimpleNamespace(create=create, read=read, admin=admin, browser=browser, server=server)


def preview_url(lesson, path):
    status, _, page = lesson.read(path + "?" + CONTEXT)
    assert status == 200
    [link] = PREVIEW_LINK.findall(page)
    return unescape(link)


@pytest.mark.parametrize("policy", ["immediate", "after_deadline", "score_only"])
def test_preview_matches_student_files_feedback_and_release_policy(lesson, policy):
    draft, path = lesson.create(policy)
    job = draft["latest_check"]
    url = preview_url(lesson, path)
    status, _, review = lesson.read(path)
    assert status == 200
    assert 'data-testid="publish-submission-method"' in review
    assert review.index("웹 제출은 자동으로 허용되지 않습니다.") < review.index('action="' + path + '/publish"')
    assert "연습 ZIP 배포와 웹 공식 제출을 모두 허용" in review
    assert urlsplit(url).path == path + "/student-preview"
    assert parse_qs(urlsplit(url).query) == parse_qs(CONTEXT) | {
        "revision": [str(draft["revision"])], "check": [job["job_id"]]}
    status, headers, html = lesson.read(url)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    assert escape(path + "?" + CONTEXT + "#draft-publish") in html
    assert "문자열 &lt;확인&gt;" in html and "2099.12.17 13:50 KST" in html
    assert "PRIVATE_" not in html and "4 / 10점" in html
    assert 'extra &lt;/code&gt;&lt;script&gt;notes()&lt;/script&gt;' in html
    assert "<script>starter()" not in html and "<script>notes()" not in html and HINT not in html
    assert "제출 전 연습 예제 1개" in html and "public-in" in html and "public-out" in html
    assert ("마감 전에는 공개 대기" in html) == (policy == "after_deadline")
    if policy == "score_only":
        assert "점수만 공개" in html and "학생용 피드백 기록이 없습니다" not in html
        assert "data-recheck hidden" in lesson.browser.get(path).body
        assert not any(text in html for text in ("경계값 확인", "추가 입력", "문법 통과"))
    else:
        assert escape(HINT) in html and "문자열 &lt;비교&gt;" in html
        assert html.index("추가 입력 &lt;2&gt;") < html.index("문법 통과")
    assert not lesson.admin.state.get_bundle_assignment(job["assignment_id"]).ready
    with lesson.admin.state._connection() as db:
        for table in ("platform_assignment_acceptances", "bundle_download_events", "bundle_submission_requests"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0

    # Compare the HTML to the actual student delivery ZIP after publishing in this temporary course.
    assert lesson.browser.post(path + "/publish", revision=str(draft["revision"]), confirm="yes").status == 303
    delivery = lesson.admin.state.get_bundle_assignment(job["assignment_id"])
    assert delivery.ready
    assert lesson.read(url)[0] == 409
    assert not PREVIEW_LINK.search(lesson.browser.get(path).body)
    export_url = BASE + "/assignments/" + job["assignment_id"] + "/downloads/delivery.zip"
    status, _, archive = download(lesson.server, export_url, browser=lesson.browser)
    assert status == 200
    files = unzip(archive)
    assert files["README.md"].decode() == starter_readme(draft)
    assert files["main.py"].decode() == STARTER
    for field, file in (("readme", "README.md"), ("source", "main.py")):
        assert f'<code data-preview-{field}>{escape(files[file].decode())}</code>' in html


def _replace_recorded_preview(lesson, job, value):
    negative = next(c for c in job["details"]["cases"] if c["case"] == "negative")
    if value is None:
        negative.pop("preview")
    else:
        negative["preview"] = value
    with lesson.admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_jobs SET details_json=? WHERE job_id=?",
                   (json.dumps(job["details"]), job["job_id"]))


def test_legacy_check_can_be_refreshed_without_reusing_stale_links(lesson):
    draft, path = lesson.create()
    job = draft["latest_check"]
    revision = str(draft["revision"])
    _replace_recorded_preview(lesson, job, None)
    url = preview_url(lesson, path)
    status, _, old = lesson.read(url)
    assert status == 200 and "학생용 피드백 기록이 없습니다" in old and "경계값 확인" not in old
    assert "data-recheck hidden" not in lesson.browser.get(path).body
    assert lesson.browser.post(path + "/checks", revision=revision, trusted_code="yes").status == 303
    assert lesson.read(url)[0] == 409
    assert lesson.admin.run_one()
    retry = preview_url(lesson, path)
    assert retry != url and lesson.read(url)[0] == 409
    assert escape(HINT) in lesson.read(retry)[2]
    assert lesson.admin.get_check(COURSE, job["job_id"]) == job
    lesson.admin.update_draft(COURSE, draft["draft_id"], draft["revision"], title="다음 버전")
    assert lesson.read(retry)[0] == 409
    assert not PREVIEW_LINK.search(lesson.browser.get(path).body)


@pytest.mark.parametrize("damage", ["missing", "moved", "no-score", "wrong-weight", "wrong-total"])
def test_incomplete_preview_needs_recheck_even_when_remaining_entries_are_valid(lesson, damage):
    draft, path = lesson.create()
    job = draft["latest_check"]
    preview = job["details"]["cases"][-1]["preview"]
    if damage == "missing":
        del preview["case_2"]
    elif damage == "moved":
        preview["case_3"] = preview.pop("case_2")
    elif damage == "no-score":
        del preview["case_1"]["score"], preview["case_1"]["max_score"]
    elif damage == "wrong-weight":
        preview["case_2"]["max_score"] = 10
    else:
        preview["case_2"].update(score=6, status="passed")
    _replace_recorded_preview(lesson, job, preview)
    url = preview_url(lesson, path)
    status, _, html = lesson.read(url)
    assert status == 409 and "data-preview-result" not in html
    assert "data-recheck hidden" not in lesson.browser.get(path).body and not lesson.admin.run_one()
    assert lesson.browser.post(path + "/checks", revision=str(draft["revision"]), trusted_code="yes").status == 303
    assert lesson.admin.run_one()
    retry = preview_url(lesson, path)
    assert retry != url and escape(HINT) in lesson.read(retry)[2]


def test_preview_requires_authenticated_teacher_same_course_and_exact_check(lesson):
    draft, path = lesson.create()
    url = preview_url(lesson, path)
    assert lesson.read(url, authorization=None)[0] == 401
    assert lesson.read(url.replace(COURSE, "come3105"))[0] == 404
    assert lesson.read(path + "/student-preview")[0] == 409
    assert lesson.read(url.replace(draft["latest_check"]["job_id"], "another"))[0] == 409
    assert lesson.read(url.replace("revision=" + str(draft["revision"]), "revision=0"))[0] == 409
    assert lesson.read(url + "&unsupported=1")[0] == 400
    lesson.browser.cookies.clear()
    assert lesson.read(url)[0] == 403
    principal = InstructorPrincipal("ta", "ta", "TA", "assistant", 1, frozenset({COURSE}))
    lesson.browser.web.identities = SimpleNamespace(browser_auth=False, authenticate=lambda _: principal)
    page = lesson.browser.get(path)
    assert page.status == 200 and not PREVIEW_LINK.search(page.body)
    assert lesson.read(url)[0] == 403


def test_score_only_does_not_display_a_stale_rubric_or_schedule_an_extra_check(lesson):
    draft, path = lesson.create("score_only")
    job = draft["latest_check"]
    _replace_recorded_preview(lesson, job, {
        "case_1": {"title": "PRIVATE_TITLE", "status": "failed", "feedback": "PRIVATE_TEXT", "hint": HINT}})
    url = preview_url(lesson, path)
    status, _, html = lesson.read(url)
    assert status == 200 and "4 / 10점" in html and "PRIVATE_" not in html and "경계값 확인" not in html
    assert lesson.browser.post(path + "/checks", revision=str(draft["revision"]), trusted_code="yes").status == 303
    assert not lesson.admin.run_one()
    assert preview_url(lesson, path) == url


def test_a_failed_release_recheck_invalidates_a_previously_valid_link(lesson):
    draft, path = lesson.create()
    url = preview_url(lesson, path)
    state = lesson.admin.state
    check = state.begin_bundle_release_check(draft["latest_check"]["assignment_id"], course_key=COURSE)
    state.finish_bundle_release_check(check, passed=False, details={"error_type": "PRIVATE_ERROR"})
    status, _, html = lesson.read(url)
    assert status == 409 and "data-preview-source" not in html and "PRIVATE_" not in html


def test_damaged_bundle_never_falls_back_to_the_uploaded_zip(lesson):
    draft, path = lesson.create()
    job = draft["latest_check"]
    url = preview_url(lesson, path)
    bundle = Path(lesson.admin.state.get_bundle_assignment(job["assignment_id"]).starter_path)
    bundle.chmod(0o600)
    bundle.write_bytes(b"damaged")
    status, _, html = lesson.read(url)
    assert status == 409 and "#draft-validation" in html
    assert "data-preview-source" not in html and "PRIVATE_" not in html
    assert "관리자에게 배포 파일 복구" in html
    blocked = lesson.browser.post(path + "/publish", revision=str(draft["revision"]), confirm="yes")
    assert blocked.status == 409
    assert not lesson.admin.state.get_bundle_assignment(job["assignment_id"]).ready
    assert not lesson.admin.get_draft(COURSE, draft["draft_id"])["published_assignment_id"]


@pytest.mark.parametrize("damage", [
    pytest.param(["invalid"], id="array"),
    pytest.param({"case_1": {"status": "failed", "title": "PRIVATE_TITLE"}}, id="missing-feedback"),
    pytest.param({"case_1": {"status": "unknown", "title": "PRIVATE_TITLE", "feedback": "PRIVATE_TEXT"}},
                 id="invalid-status"),
    pytest.param({"case_1": {"status": "passed", "title": "PRIVATE_TITLE", "feedback": "PRIVATE_TEXT",
                             "score": 10, "max_score": 5}}, id="score-out-of-range"),
])
def test_bad_feedback_can_only_be_recovered_by_explicit_validation(lesson, damage):
    draft, path = lesson.create()
    job = draft["latest_check"]
    url = preview_url(lesson, path)
    _replace_recorded_preview(lesson, job, damage)
    status, _, html = lesson.read(url)
    assert status == 409 and "#draft-validation" in html
    assert "data-preview-source" not in html and "PRIVATE_" not in html
    page = lesson.browser.get(path)
    assert page.status == 200 and 'action="' + path + '/checks"' in page.body
    assert "data-recheck hidden" not in page.body and not lesson.admin.run_one()
    assert lesson.browser.post(path + "/checks", revision=str(draft["revision"]), trusted_code="yes").status == 303
    assert lesson.admin.run_one()
    retry = preview_url(lesson, path)
    assert retry != url and lesson.read(url)[0] == 409
    status, _, html = lesson.read(retry)
    assert status == 200 and escape(HINT) in html and "PRIVATE_" not in html
