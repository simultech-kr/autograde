"""Project only the selected, currently releasable teaching point over real local HTTP."""
import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from html import unescape
import io
import json
import re
from types import SimpleNamespace

import pytest

from autograde.assignment_admin import AssignmentAdminService, _document
from autograde.instructor_assignment_catalog import InstructorAssignmentCatalog
from autograde.instructor_case_insights import read_case_insights
from autograde.instructor_identity import InstructorIdentityStore
from autograde.python_workshop import build_workshop
from autograde.settings import AppPaths
from test_course_portal import WEB, connect, cookie, csrf, login, portal, request
from test_instructor_submission_review import AUTH
from test_instructor_web_api import PASSWORD, api


COURSE = "come3105"
TASK = "projection-lesson"
PATH = f"/courses/{COURSE}/instructor/assignments/{TASK}/teach/"
STUDENT = "20260001"


def _lesson(api, tmp_path, *, language="python", policy="immediate", count=5):
    (web, ide, services, _, bundles), instructor = api
    service = services[COURSE]
    state = service.state
    instructor.assignments = AssignmentAdminService(state, AppPaths(tmp_path))
    instructor.catalog = InstructorAssignmentCatalog(state)
    instructor.submissions = lambda key, auth: services[key].instructor_dashboard_page(auth, portal=True, fragment=True)
    template = state.get_bundle_assignment("asn_" + COURSE)
    shared = {key: getattr(template, key) for key in ("course_key", "starter_path", "starter_digest",
              "starter_size_bytes", "assessment_path", "assessment_digest", "runner_image")}
    due = datetime.now(timezone.utc) + timedelta(hours=1)
    document = build_workshop()["document"]
    tests = document["tests"]
    tests.extend(deepcopy(tests[-1]) for _ in range(count - len(tests)))
    for number, case in enumerate(tests, 1):
        case.update(title=f"secret-title-{number}", evaluation=f"criterion-{number}-end",
                    hint=f"hint-{number}-end", input=f"input-{number}-end\n", output=f"output-{number}-end\n",
                    weight=100 // count)
        if language != "python" or number == 3:
            case.pop("practice", None)
    if language == "python":
        tests[1]["practice"] = False  # public after grading, never approved for local practice
    tests[0]["input"] += "<b>not markup</b>\n"
    tests[0]["output"] += "<img src=x>\n"
    tests[3]["evaluation"] += " <script>not markup</script> & 수업"
    tests[3]["hint"] += " <em>text only</em>"
    document.update(language=language, description="secret-description", result_policy=policy, due_at=due)
    document = _document(document)
    state.register_bundle_assignment_release(**shared, assignment_id=TASK, assignment_key="lesson",
        release_id="release-private", title=document["title"], ready=True, result_policy=policy, due_at=due,
        rubric_version="fixed-stdio-v1" if language == "python" else "fixed-stdio-oci-v1", max_score=100)
    student = state.get_student_by_key(STUDENT)
    with state._write() as db:
        db.execute("UPDATE admin_courses SET name='secret-course-name' WHERE course_key=?", (COURSE,))
        db.execute("INSERT INTO admin_student_profiles VALUES (?, 'secret-student-name', 'now')", (student.id,))
        db.execute("""INSERT INTO instructor_assignment_drafts
                      (draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at)
                      VALUES('secret-draft',?,1,?,?,'now','now')""", (COURSE, json.dumps(document), TASK))

    status, headers, page = login(web, COURSE)
    assert status == 200
    student_cookie = cookie(headers)
    status, _, page = request(web, f"/courses/{COURSE}/claims", method="POST", cookie=student_cookie,
                              origin=WEB, data={"csrf": csrf(page), "assignment_id": TASK})
    assert status == 200
    _, session = connect(ide, re.search(rb"<code>(AK1-[A-Z0-9-]+)</code>", page)[1].decode())

    def submit(label):
        folder = tmp_path / label
        folder.mkdir()
        suffix = {"python": "py", "cpp": "cpp", "c": "c"}[language]
        (folder / ("main." + suffix)).write_text("secret-student-source-" + label)
        bundle = bundles.create_from_directory(folder, kind="submission")
        accepted = service.submit_bundle(session["access_token"], label, TASK,
                                         io.BytesIO(bundle.path.read_bytes()), bundle.compressed_bytes)
        return accepted["submission"]["submission_id"]

    def grade(sid, *, publish=True, complete=True):
        state.transition_bundle_submission(sid, "queued")
        state.transition_bundle_submission(sid, "running")
        # Case four sorts first in the instructor's failure aggregate. URL
        # indexes still refer to document order, not the aggregate's order.
        statuses = {f"case_{n}": {"status": "failed" if n == 4 else "passed", "feedback": "secret-feedback"}
                    for n in range(1, count + 1 if complete else count)}
        state.record_bundle_graded_result(sid, result_id="secret-result-" + sid, score=80, max_score=100,
                                          rubric=statuses)
        if publish:
            state.publish_bundle_result(sid)

    def insights():
        with state._connection() as db:
            return read_case_insights(db, COURSE, TASK)

    return SimpleNamespace(web=web, ide=ide, token=session["access_token"],
                           state=state, instructor=instructor, document=document, student=student,
                           submit=submit, grade=grade, insights=insights, student_cookie=student_cookie)


def _page(lesson, index, auth=AUTH):
    status, headers, raw = request(lesson.web, PATH + str(index), authorization=auth)
    assert status == 200
    assert headers["Cache-Control"] == "no-store" and headers["Content-Type"].startswith("text/html")
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    return raw.decode()


def _unavailable(lesson, suffix="4"):
    status, _, raw = request(lesson.web, PATH + suffix, authorization=AUTH)
    assert status == 404
    assert b"criterion-" not in raw and b"hint-" not in raw and b"secret-" not in raw
    assert b"csrf" not in raw and b"<form" not in raw


def _record_syntax_error(lesson):
    sid = lesson.submit("failed-compile")
    for step in ("queued", "running"):
        lesson.state.transition_bundle_submission(sid, step)
    statuses = {f"case_{i}": {"status": "blocked"} for i in range(1, 6)}
    statuses["compile"] = {"status": "failed", "feedback": "secret-compiler-text"}
    lesson.state.record_bundle_graded_result(sid, result_id="secret-" + sid, score=0, max_score=100,
                                             rubric=statuses)
    return sid


def test_precheck_teaches_only_fixed_examples_with_current_permission(api, tmp_path):
    from autograde.instructor_teaching import render_python_precheck

    lesson = _lesson(api, tmp_path)
    path = PATH + "precheck"
    sid = _record_syntax_error(lesson)
    _unavailable(lesson, "precheck")
    lesson.state.publish_bundle_result(sid)
    assert request(lesson.web, path)[0] == 401
    assert request(lesson.web, path, cookie=lesson.student_cookie)[0] == 401
    assert request(lesson.web, path.replace(COURSE, "come2201"), authorization=AUTH)[0] == 404
    assert request(lesson.web, path.replace("/teach/", "/practice/"), authorization=AUTH)[0] == 404
    status, _, invalid = request(lesson.web, path + "?student=" + STUDENT, authorization=AUTH)
    assert status == 400 and STUDENT.encode() not in invalid and b"python-precheck" not in invalid
    _unavailable(lesson, "precheck/1")
    detail = request(lesson.web, PATH.removesuffix("/teach/"), authorization=AUTH)[2].decode()
    assert f'href="{path}" target="_blank" rel="noopener noreferrer"' in detail
    assert 'data-testid="case-teach"' not in detail
    html = _page(lesson, "precheck")
    assert html == render_python_precheck()
    for secret in (sid, STUDENT, "secret-", "criterion-", "hint-", "input-", "<script", "<form", "href=", "csrf"):
        assert secret not in html
    assert html.count('type="radio"') == 4
    assert html.count("수정 예시 보기") == 4
    assert "<details open" not in html
    next_id = lesson.submit("second")
    _unavailable(lesson, "precheck")
    lesson.grade(next_id)
    _unavailable(lesson, "precheck")


@pytest.mark.parametrize("language,policy", [("c", "immediate"), ("cpp", "immediate"), ("python", "score_only")])
def test_precheck_excludes_other_languages_and_hidden_details(api, tmp_path, language, policy):
    lesson = _lesson(api, tmp_path, language=language, policy=policy)
    lesson.state.publish_bundle_result(_record_syntax_error(lesson))
    _unavailable(lesson, "precheck")


def test_projector_is_read_only_and_only_the_selected_example_is_explicitly_released(api, tmp_path):
    lesson = _lesson(api, tmp_path)
    sid = lesson.submit("first")
    lesson.grade(sid)
    assert lesson.insights().public["cases"][0]["index"] == 4
    status, _, detail = request(lesson.web, PATH.removesuffix("/teach/"), authorization=AUTH)
    assert status == 200
    content = detail.decode()
    overview = re.search(r'<section [^>]*data-testid="teaching-overview".*?</section>', content, re.S)[0]
    assert content.index(overview) < content.index('이 과제의 제출·미제출 명단') < content.index('id="case-insights"')
    assert '테스트 4에서 1명 실패' in overview and 'criterion-4-end' in overview
    assert '&lt;script&gt;not markup&lt;/script&gt;' in overview
    assert all(key not in overview for key in (sid, STUDENT, 'secret-', 'input-', 'hint-', '<script>'))
    assert f'href="{PATH}4" target="_blank" rel="noopener noreferrer"' in overview
    assert 'href="#case-insights"' in overview
    students = unescape(re.search(r'data-testid="teaching-students" href="([^"]+)"', overview)[1])
    assert students == f'/courses/{COURSE}/instructor/submissions?assignment_id={TASK}&case_filter=failed%3A4'
    status, headers, _ = request(lesson.web, students, authorization=AUTH)
    assert status == 303
    assert headers['Location'] == f'/app?course_key={COURSE}&assignment_id={TASK}&case_filter=failed%3A4'
    status, _, roster = request(lesson.web, students + '&legacy=1', authorization=AUTH)
    assert status == 200 and b'id="case-review"' in roster and STUDENT.encode() in roster
    assert f'/submissions/{sid}#review-case-4'.encode() in roster
    links = re.findall(r'<a [^>]*data-testid="case-teach"[^>]*>', detail.decode())
    assert links and f'href="{PATH}4"' in links[0]
    assert all('target="_blank"' in link and 'rel="noopener noreferrer"' in link for link in links)
    receipt = lesson.state.get_bundle_receipt(sid)
    with lesson.state._connection() as observer:
        before = observer.execute("PRAGMA data_version").fetchone()[0]
        for index in range(1, 6):
            html = _page(lesson, index)
            assert re.findall(r'<a href="([^"]+)"', html) == ["1", "2", "3", "4", "5"]
            assert html.count('aria-current="page"') == 1
            assert '<script' not in html and '<details open' not in html
            for number, test in enumerate(lesson.document["tests"], 1):
                assert (test["evaluation"] in unescape(html)) == (index == number)
                assert (test["hint"] in unescape(html)) == (index == number)
                for kind in ("input", "output"):
                    assert (f"{kind}-{number}-end" in html) == (number == index == 1)
            for secret in (sid, STUDENT, receipt.source_digest, receipt.receipt_id, "secret-", "release-private",
                           "csrf", "<form", "<script>not markup", "<em>text only", "<b>not markup", "<img src=x>"):
                assert secret not in html
            visible = unescape(re.sub(r"<[^>]*>", " ", html.split("</head>", 1)[-1]))
            assert not re.search(r"\d+\s*(명|점|%)|80\s*/\s*100", visible)
            assert COURSE not in visible and "공유 교수자" not in visible
            if index == 1:
                assert "&lt;b&gt;not markup&lt;/b&gt;" in html and "&lt;img src=x&gt;" in html
        assert observer.execute("PRAGMA data_version").fetchone()[0] == before


@pytest.mark.parametrize("language", ["c", "cpp"])
def test_native_direct_languages_have_guidance_without_examples(api, tmp_path, language):
    lesson = _lesson(api, tmp_path, language=language)
    lesson.grade(lesson.submit("first"))
    for index in (1, 4):
        html = _page(lesson, index)
        assert f"criterion-{index}-end" in html and f"hint-{index}-end" in html
        assert "input-" not in html and "output-" not in html and "secret-title" not in html


def test_only_latest_complete_published_feedback_for_active_enrollment_can_be_taught(api, tmp_path):
    lesson = _lesson(api, tmp_path)
    _unavailable(lesson)
    first = lesson.submit("first")
    lesson.grade(first, publish=False)
    assert lesson.insights() is None
    _unavailable(lesson)
    lesson.state.publish_bundle_result(first)
    assert "hint-4-end" in _page(lesson, 4)
    second = lesson.submit("second")
    assert lesson.insights() is None
    _unavailable(lesson)
    lesson.grade(second, complete=False)
    assert lesson.insights() is None
    _unavailable(lesson)


def test_score_only_never_unlocks_teaching(api, tmp_path):
    lesson = _lesson(api, tmp_path, policy="score_only")
    lesson.grade(lesson.submit("first"))
    assert lesson.insights() is None
    status, _, detail = request(lesson.web, PATH.removesuffix('/teach/'), authorization=AUTH)
    assert status == 200 and b'teaching-overview' not in detail and b'href="#case-insights"' not in detail
    _unavailable(lesson)


def test_course_auth_scope_revocation_and_no_management_shell(api, tmp_path):
    lesson = _lesson(api, tmp_path)
    lesson.grade(lesson.submit("first"))
    path = PATH + "4"
    assert request(lesson.web, path)[0] == 401
    assert request(lesson.web, path, cookie=lesson.student_cookie)[0] == 401
    assert request(lesson.web, path.replace(COURSE, "come2201"), authorization=AUTH)[0] == 404
    assert request(lesson.web, path.replace(TASK, "missing-task"), authorization=AUTH)[0] == 404
    identities = InstructorIdentityStore(tmp_path / "projector-identities.sqlite3")
    identities.initialize()
    identities.create("faculty", "secret-teacher", "instructor", PASSWORD)
    identities.set_grant("faculty", COURSE, allowed=True)
    lesson.instructor.identities = identities
    auth = "Basic " + base64.b64encode(("faculty:" + PASSWORD).encode()).decode()
    html = _page(lesson, 4, auth)
    assert "criterion-4-end" in html and "secret-" not in html and "faculty" not in html
    identities.set_grant("faculty", COURSE, allowed=False)
    status, _, raw = request(lesson.web, path, authorization=auth)
    assert status == 404 and b"criterion-4-end" not in raw


def test_verbose_grade_stays_in_class_analysis_and_student_result(api, tmp_path):
    from autograde.platform_grader import sanitize_grade_result

    lesson = _lesson(api, tmp_path, count=50)
    sid = lesson.submit("verbose")
    for step in ("queued", "running"):
        lesson.state.transition_bundle_submission(sid, step)
    rubric = {"compile": dict(status="passed", feedback="문법 통과")}
    for number in range(1, 51):
        rubric[f"case_{number}"] = dict(
            status="failed" if number <= 20 else "passed", score=0 if number <= 20 else 2, max_score=2,
            feedback="조건과 반복문 확인 " * 100, hint="경계 입력 확인 " * 50, stdout="secret-output",
        )
    grade = sanitize_grade_result(dict(score=60, max_score=100, rubric=rubric), assignment_max_score=100)
    lesson.state.record_bundle_graded_result(sid, result_id="result-" + sid, **grade.as_dict())
    assert lesson.insights() is None
    lesson.state.publish_bundle_result(sid)
    insights = lesson.insights().public
    assert insights["total"] == 1 and insights["perfect"] == 0
    assert sum(case["failed"] for case in insights["cases"]) == 20
    assert sum(case["passed"] for case in insights["cases"]) == 30
    assert "criterion-50-end" in _page(lesson, 50)
    status, _, raw = request(lesson.ide, f"/v1/submissions/{sid}/result", token=lesson.token)
    assert status == 200 and b"secret-output" not in raw
    result = json.loads(raw)["result"]
    assert result["rubric"] == grade.rubric
    assert sum(item.get("score", 0) for item in result["rubric"].values()) == result["score"] == 60


def test_invalid_paths_and_query_cannot_override_the_selected_test(api, tmp_path):
    lesson = _lesson(api, tmp_path, count=50)
    lesson.grade(lesson.submit("first"))
    assert "criterion-50-end" in _page(lesson, 50)
    for index in ("0", "01", "51", "-1", "1.0", "1/extra", "1/", "0000000000000000000001"):
        _unavailable(lesson, index)
    for suffix in ("4?index=1", "4?student=20260001", "1%2F4"):
        status, _, raw = request(lesson.web, PATH + suffix, authorization=AUTH)
        assert status in (400, 404) and b"criterion-" not in raw
    status, _, raw = request(lesson.web, PATH + "4", method="POST", data={}, origin=WEB, authorization=AUTH)
    assert status in (403, 404, 405) and b"criterion-" not in raw


def test_invalid_or_detached_publication_never_falls_back_to_other_tests(api, tmp_path):
    lesson = _lesson(api, tmp_path)
    lesson.grade(lesson.submit("first"))
    _unavailable(lesson, "6")

    def replace_document(value):
        with lesson.state._write() as db:
            db.execute("UPDATE instructor_assignment_drafts SET document_json=? WHERE published_assignment_id=?",
                       (value, TASK))

    for change in ({"practice": 1}, {"public": False, "practice": True}, {"input": ["invalid"]},
                   {"evaluation": None}, {"private_override": True}):
        corrupt = deepcopy(lesson.document)
        corrupt["tests"][0].update(change)
        replace_document(json.dumps(corrupt))
        _unavailable(lesson, "1")
        _unavailable(lesson, "4")  # One malformed field invalidates the entire document.
    for change in ({"language": "unknown"}, {"mode": "template"}, {"tests": []}):
        replace_document(json.dumps(lesson.document | change))
        _unavailable(lesson)
    replace_document("{invalid")
    _unavailable(lesson)
    # Python and SQLite can disagree about which duplicate field to use.
    raw = json.dumps(lesson.document)
    for key in ("public", "practice"):
        duplicate = raw.replace(f'"{key}": true', f'"{key}": false, "{key}": true', 1)
        assert duplicate != raw
        replace_document(duplicate)
        _unavailable(lesson, "1")
    replace_document('{"tests": [],' + raw[1:])
    _unavailable(lesson, "1")
    replace_document(json.dumps({k: v for k, v in lesson.document.items() if k != "description"}))
    _unavailable(lesson)
    replace_document(json.dumps(lesson.document))
    assert "criterion-4-end" in _page(lesson, 4)
    with lesson.state._write() as db:
        db.execute("""INSERT INTO instructor_assignment_drafts
                   (draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at)
                   VALUES('duplicate-draft',?,1,?,?,'now','now')""", (COURSE, json.dumps(lesson.document), TASK))
    _unavailable(lesson)
    with lesson.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET deleted_at='now' WHERE draft_id='duplicate-draft'")
    assert "criterion-4-end" in _page(lesson, 4)
    with lesson.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=NULL WHERE draft_id='secret-draft'")
    _unavailable(lesson)


def test_inactive_student_archive_and_deletion_immediately_revoke_teaching_link(api, tmp_path):
    lesson = _lesson(api, tmp_path)
    lesson.grade(lesson.submit("first"))
    assert "hint-4-end" in _page(lesson, 4)
    lesson.state.set_student_active(lesson.student.id, False)
    assert lesson.insights() is None
    _unavailable(lesson)
    lesson.state.set_student_active(lesson.student.id, True)
    assert "hint-4-end" in _page(lesson, 4)
    lesson.instructor.assignments.archive_release(COURSE, TASK)
    _unavailable(lesson)
    lesson.instructor.assignments.delete_release(COURSE, TASK)
    _unavailable(lesson)
