"""Exercise the live quiz with a synthetic student, then follow the teacher's score link.

Both pages are signed in by the disposable Mac classroom. The student programs
below use only the public starter and question, never the instructor archive.
"""
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect


TITLE = "02 · 70점 이상 최장 연속 통과"
HEADER = "THRESHOLD = 70\n\n\ndef longest_streak(scores):\n"
MAIN = "\n\nscores = list(map(int, input().split()))\nprint(longest_streak(scores))\n"
PARTIAL = HEADER + """    total = 0
    for score in scores:
        if score >= THRESHOLD:
            total += 1
    return total
""" + MAIN
CORRECTED = HEADER + """    run = 0
    best = 0
    for score in scores:
        if score < THRESHOLD:
            run = 0
        else:
            run += 1
            best = max(best, run)
    return best
""" + MAIN


def _capture(element, evidence, name):
    if evidence is None:
        return
    path = Path(evidence) / (name + ".png")
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    element.screenshot(path=path, animations="disabled")


def _feedback(article, evidence):
    expect(article.get_by_test_id("first-correction")).to_contain_text("수정할 항목 2개")
    _capture(article, evidence, "student-score-60")
    article.get_by_role("button", name="평가 항목·수정 힌트 보기", exact=True).click()
    failed = article.locator("details[data-status][open]")
    expect(failed).to_have_count(2)
    public = failed.filter(has_text="미통과 직후의 통과는 다시 1회부터 시작합니다.")
    expect(public).to_contain_text("입력: 71 72 69 70 70 75")
    expect(public).to_contain_text("예상 출력: 3")
    hidden = failed.filter(has_text="현재 횟수를 초기화할 때 최장 횟수는 그대로 남겨 두세요.")
    expect(hidden).to_be_visible()
    # Check for leaked input rows without copying private tests into the fixture.
    for token in ("입력:", "예상 출력:", re.compile(r"\d+(?:\s+\d+){2,}")):
        expect(hidden).not_to_contain_text(token)
    _capture(article, evidence, "student-feedback")
    article.get_by_text("과제로 돌아가기", exact=True).click()


def _review(teacher, submissions, evidence):
    teacher.bring_to_front()
    assert teacher.reload().ok
    panel = teacher.locator("#case-insights")
    for label in ("최신 제출 만점", "재제출로 만점 달성"):
        expect(panel.locator("dl > div").filter(has_text=label).locator("dd")).to_have_text("1명")
    _capture(panel, evidence, "teacher-insights")
    teacher.get_by_role("link", name="이 과제의 제출·미제출 명단", exact=True).click()
    modern = urlsplit(teacher.url).path == "/app"
    rows = teacher.get_by_test_id("result-row") if modern else teacher.locator("tr[data-result-key]")
    row = rows.filter(has_text="990001")
    expect(row).to_have_count(1)
    if modern:
        expect(row.get_by_test_id("current-score")).to_contain_text("100 / 100점")
        expect(row.get_by_test_id("previous-best")).to_contain_text("60 / 100점")
    else:
        expect(row).to_contain_text("100 / 100점")
    _capture(row, evidence, "teacher-scores")
    row.get_by_role("link", name=re.compile("이력·코드 확인|코드·제출 이력 확인")).click()
    first, last = submissions
    assert urlsplit(teacher.url).path.endswith("/submissions/" + last)
    header = teacher.locator(".review-head")
    expect(header).to_contain_text(TITLE)
    expect(header.locator(".review-score strong")).to_have_text(["100 / 100", "60 / 100"])
    _capture(header, evidence, "teacher-progress")
    history = teacher.locator("#review-history")
    expect(history.locator("tbody tr")).to_have_count(2)
    history.get_by_role("link", name="직전 제출과 코드 비교").click()
    assert urlsplit(teacher.url).path.endswith("/submissions/" + last + "/compare/" + first)
    expect(teacher.locator(".comparison-head")).to_contain_text("+40")
    expect(teacher.locator("#compare-files .diff-removed").filter(has_text="total += 1")).to_be_visible()
    expect(teacher.locator("#compare-files .diff-added").filter(has_text="best = max(best, run)")).to_be_visible()
    _capture(teacher.locator(".comparison-head"), evidence, "teacher-comparison")
    return modern


def exercise(student, teacher, assignment_id, evidence=None):
    """Run against a fresh py101 quiz on loopback only. Never accept a remote target."""
    if not __debug__ or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", assignment_id):
        raise ValueError("Use the disposable quiz classroom with assertions enabled")
    url = urlsplit(student.url)
    origin = f"{url.scheme}://{url.netloc}"
    query = parse_qs(url.query)
    course = query.get("course_key", [""])[0]
    if (not re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", origin)
            or url.path != "/app/student" or student.context is teacher.context
            or not re.fullmatch(r"py101(?:-[a-z0-9-]{1,90})?", course)
            or query != {"course_key": [course], "assignment": [assignment_id]}
            or teacher.url.split("#")[0] != f"{origin}/courses/{course}/instructor/assignments/{assignment_id}"):
        raise ValueError("Expected separate teacher and student profiles for the same local py101 quiz")
    scope = origin + f"/student/api/course/{course}/assignments/{assignment_id}"
    endpoint = scope + "/submissions"
    student.bring_to_front()
    close = student.get_by_role("button", name="나중에 선택하고 닫기")
    student.add_locator_handler(close, lambda: close.click())
    task = student.locator(f'article[data-assignment="{assignment_id}"]')
    article = student.locator(f'article[data-score-assignment="{assignment_id}"]')
    get = student.get_by_test_id
    attempts, submissions = [], []

    def track(request):
        if request.method == "POST" and request.url.endswith("/submissions"):
            attempts.append(request.url)

    student.on("request", track)
    try:
        expect(student.locator("header")).to_contain_text("990001", timeout=20_000)
        expect(task.locator("h3").first).to_have_text(TITLE, timeout=20_000)
        for version, (program, passed, score, prior) in enumerate(
                ((PARTIAL, 2, 60, "—"), (CORRECTED, 3, 100, "60 / 100점")), 1):
            with student.expect_response(scope + "/practice.zip") as package:
                task.get_by_test_id("practice-open").click()
            assert package.value.status == 200
            code = get("practice-editor-code")
            if version == 1:
                expect(code).to_have_value(re.compile(r"^THRESHOLD = 70\s+def longest_streak\(scores\):.*return -1", re.S))
            else:
                expect(code).to_have_value(PARTIAL)
            code.fill(program)
            get("practice-editor-run").click()
            expect(get("practice-editor-results")).to_have_text(f"{passed} / 3 통과", timeout=30_000)
            expect(get("practice-editor-case")).to_have_count(3)
            if version == 1:
                _capture(get("practice-editor"), evidence, "student-practice")
            get("practice-editor-use").click()
            preview = task.get_by_test_id("web-submission-preview")
            expect(preview).to_be_visible()
            assert preview.text_content() == program and len(attempts) == version - 1
            confirm = task.get_by_test_id("web-submission-confirm")
            send = task.get_by_test_id("web-submission-send")
            expect(send).to_be_disabled()
            expect(confirm).not_to_be_checked()
            confirm.check()
            with student.expect_response(endpoint) as result:
                send.click()
            assert result.value.status == 202
            receipt = result.value.json()["result"]
            sid = receipt["submission_id"]
            assert not receipt["replayed"] and sid not in submissions and attempts == [endpoint] * version
            submissions.append(sid)
            expect(get("web-submission-receipt")).to_have_attribute("data-submission-id", sid)
            expect(article.locator("dd").first).to_have_text(f"{score} / 100점", timeout=60_000)
            expect(article.locator("dd").nth(1)).to_have_text(prior)
            expect(article).to_contain_text(f"버전 {version}")
            expect(article.locator(f'a[href="#history-{sid}"]')).not_to_have_count(0)
            if version == 1:
                _feedback(article, evidence)
            else:
                expect(article.get_by_text("+40점", exact=True)).to_be_visible()
                expect(article.get_by_test_id("first-correction")).to_have_count(0)
                _capture(article, evidence, "student-score-100")
        assert student.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        modern = _review(teacher, submissions, evidence)
        return dict(practice_passed=[2, 3], scores=[60, 100], submissions=len(submissions),
                    previous_best=60, feedback_items=2, teacher_comparison=True, teacher_score_delta=40,
                    teacher_next=modern, student_next=True, browser_submission=True)
    finally:
        student.remove_listener("request", track)
        student.remove_locator_handler(close)
