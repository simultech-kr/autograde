"""HTTPS bicycle class, from a professor's login to a real student's in-browser fix.

Select --classroom-nginx native --classroom-next WEB --python-editor-browser chrome
and --isolated-grading-image with an installed grading image. Requires the public
offline Python lab runtime used by the institution installer. No real credentials.
"""
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit

import pytest

from python_web_classroom import _grant_browser, _seat_login
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, _stock_lab

WORKSHOP = Path(__file__).resolve().parents[2] / "src/autograde/workshops/python_bicycle"
NAME = "캠퍼스 자전거 대여료 계산하기"
TITLE = "1주차 · " + NAME
BEFORE = "extra_minutes // 10"
AFTER = "(extra_minutes + 9) // 10"
KEY = "990003"


def _prepare(page, origin, course, password, output, *, combined):
    assert page.goto(origin + "/instructor/login").ok
    page.locator("input[name=username]").fill("faculty")
    page.locator("input[name=password]").fill(password)
    page.get_by_role("button", name="로그인", exact=True).click()
    page.locator(f'[data-course-key="{course}"]').get_by_role("link", name="수업 열기").click()
    page.get_by_role("link", name=re.compile("과제 준비·공개")).first.click()
    return _from_catalog(page, origin, course, output, combined=combined)


def _from_catalog(page, origin, course, output, *, combined=False):
    """Author and publish from the signed-in teacher's assignment list."""
    from playwright.sync_api import expect

    page.get_by_role("link", name="새 과제 등록", exact=True).click()
    entry = page.locator('[data-workshop="python-bicycle"]')
    expect(entry.get_by_role("button", name="예제 초안 만들기")).to_be_in_viewport()
    page.screenshot(path=output / "author.png")
    entry.locator("summary").click()
    expect(entry).to_contain_text(NAME)
    expect(entry.locator("code")).to_have_text(["30", "0", "50", "1000", "31", "500"])
    entry.screenshot(path=output / "catalog.png")
    entry.get_by_role("button", name="예제 초안 만들기").click()
    problem = page.locator("#draft-problem")
    expect(problem.locator("[name=title]")).to_have_value(NAME)
    problem.locator("[name=title]").fill(TITLE)
    problem.locator("button[type=submit]").click()
    expect(page.locator("[data-draft-title]")).to_have_text(TITLE)
    expect(problem.locator("[name=description]")).to_have_value(re.compile("^# " + TITLE + "\n"))
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    preview = page.locator("[data-student-preview-link]")
    expect(preview).to_be_visible(timeout=120000)
    with page.context.expect_page() as tab:
        preview.click()
    participant = tab.value
    expect(participant.locator("[data-preview-readme]")).to_contain_text("# " + TITLE)
    assert participant.locator("[data-preview-source]").text_content() == (WORKSHOP / "starter/main.py").read_text(encoding="utf-8")
    assert "세 구간을 채운 뒤 남은 시간" not in participant.content()
    participant.close()
    publish = page.locator('form[action$="/publish"]')
    if combined:
        publish.locator('[name=delivery][value=browser]').check()
        for name in ("confirm_practice", "confirm_web"):
            field = publish.locator(f"[name={name}]")
            expect(field).not_to_be_checked()
            field.check()
        expect(publish.locator("button[type=submit]")).to_have_text("과제와 브라우저 실습 함께 공개")
    publish.locator("[name=confirm]").check()
    publish.locator("button[type=submit]").click()
    if combined:
        expect(page.locator("#browser-setup")).to_contain_text("2/2")
        page.locator("#browser-setup").screenshot(path=output / "browser-ready.png")
    else:
        page.get_by_test_id("browser-setup-link").click()
        _grant_browser(page, output)
    page.get_by_role("link", name="학생 수령 안내 확인").click()
    expect(page.locator("#student-handoff")).to_contain_text(TITLE)
    link = page.locator("[data-handoff-url]").input_value()
    assignment = urlsplit(page.url).path.rsplit("/", 1)[1]
    assert link == f"{origin}/app/student?course_key={course}&assignment={assignment}"
    return link, assignment


def _submit(page, source, public, grade, posts, output, *, restored=False):
    from playwright.sync_api import expect

    page.bring_to_front()
    get = page.get_by_test_id
    earlier = len(posts)
    get("practice-open").click()
    editor = get("practice-editor-code")
    if restored:
        assert not earlier and editor.input_value() == source
    elif earlier:
        assert editor.input_value() == source.replace(AFTER, BEFORE)
    else:
        assert editor.input_value() == (WORKSHOP / "starter/main.py").read_text(encoding="utf-8")
    if not restored:
        editor.fill(source)
    get("practice-editor-run").click()
    expect(get("practice-editor-results")).to_have_text(f"{public} / 3 통과", timeout=30000)
    assert "세 구간을 채운 뒤 남은 시간" not in get("practice-editor").inner_text()
    get("practice-editor").screenshot(path=output / f"practice-{public}.png")
    get("practice-editor-use").click()
    assert get("web-submission-preview").text_content() == source
    send = get("web-submission-send")
    expect(send).to_be_disabled()
    get("web-submission-confirm").check()
    assert len(posts) == earlier
    with page.expect_response("**/assignments/*/submissions") as receipt:
        send.click()
    assert receipt.value.status == 202 and len(posts) == earlier + 1
    sid = receipt.value.json()["result"]["submission_id"]
    article = page.locator("article[data-score-assignment]")
    expect(article).to_contain_text(TITLE, timeout=60000)
    expect(article.locator("dd").first).to_have_text(f"{grade} / 100점", timeout=60000)
    expect(article.locator("dd").nth(1)).to_have_text("60 / 100점" if earlier else "—")
    if earlier:
        expect(article.get_by_text("+40점", exact=True)).to_be_visible()
        expect(article.get_by_test_id("first-correction")).to_have_count(0)
    else:
        expect(article.get_by_test_id("first-correction")).to_contain_text("1 // 10")
        article.screenshot(path=output / "first-hint.png")
        article.get_by_role("button", name=re.compile("^평가 항목")).first.click()
        expect(article.locator("details[data-status][open]")).to_have_count(2)
        expect(article).to_contain_text("1 // 10")
    article.screenshot(path=output / f"student-{grade}.png")
    return sid


@pytest.mark.parametrize("live", (False, True), ids=("review", "live"))
def test_bicycle_portal(classroom_tls, faculty, request, tmp_path, live):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select a browser with --python-editor-browser chrome")
    from playwright.sync_api import expect, sync_playwright

    _, _, session, _, _ = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:\d{1,5}", origin)
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    partial = (WORKSHOP / "instructor/partial.py").read_text(encoding="utf-8")
    errors, posts = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel, chromium_sandbox=True) as browser:
        def seat():
            ctx = browser.new_context(locale="ko-KR", ignore_https_errors=True, service_workers="block",
                                      viewport={"width": 1366, "height": 850})
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            ctx.set_default_timeout(9000)
            return ctx.new_page()

        teacher = seat()
        link, assignment = _prepare(teacher, origin, course, faculty[2], tmp_path, combined=live)
        student = seat()
        endpoint = f"{origin}/student/api/course/{course}/assignments/{assignment}/submissions"
        student.on("request", lambda req: posts.append(1) if req.url == endpoint and req.method == "POST" else None)
        assert student.goto(link).ok
        _seat_login(student, KEY, pins[KEY])
        expect(student.locator(f'article[data-assignment="{assignment}"]')).to_contain_text(TITLE)
        first = _submit(student, partial, 2, 60, posts, tmp_path)
        teacher.bring_to_front()
        assert teacher.reload().ok
        summary = teacher.get_by_test_id("teaching-overview")
        expect(summary).to_contain_text("테스트 3에서 1명 실패")
        expect(summary).to_contain_text("무료 시간을 단 1분")
        summary.screenshot(path=tmp_path / "teaching-summary.png")
        with teacher.context.expect_page() as popup:
            summary.get_by_test_id("teaching-projection").click()
        projector = popup.value
        expect(projector.locator("body")).to_contain_text("무료 시간")
        assert KEY not in projector.content() and "연습생 다" not in projector.content()
        assert not projector.evaluate("Boolean(window.opener)")
        projector.close()
        teacher.get_by_role("link", name="이 과제의 제출·미제출 명단", exact=True).click()
        row = teacher.get_by_test_id("result-row").filter(has_text=KEY)
        expect(row.get_by_test_id("current-score")).to_contain_text("60 / 100점")
        expect(teacher.get_by_test_id("case-failed-3")).to_contain_text("1명")
        toggle = teacher.get_by_test_id("live-results-toggle")
        expect(toggle).not_to_be_checked()
        if live:
            toggle.check()
            expect(toggle).to_be_checked()
            teacher.get_by_test_id("live-results-status").screenshot(path=tmp_path / "live.png")
        row.screenshot(path=tmp_path / "teacher-60.png")
        student.bring_to_front()
        student.get_by_text("과제로 돌아가기", exact=True).click()
        second = _submit(student, partial.replace(BEFORE, AFTER), 3, 100, posts, tmp_path)
        assert first != second and len(posts) == 2
        teacher.bring_to_front()
        if not live:
            # The default view keeps an instructor's place until they opt in.
            notice = teacher.get_by_test_id("update-notice")
            expect(notice).to_be_visible(timeout=30000)
            expect(row.get_by_test_id("current-score")).to_contain_text("60 / 100점")
            notice.screenshot(path=tmp_path / "teacher-update.png")
            notice.get_by_role("button", name="최신 결과 반영").click()
        expect(row.get_by_test_id("current-score")).to_contain_text("100 / 100점", timeout=30000)
        expect(row.get_by_test_id("previous-best")).to_contain_text("60 / 100점")
        expect(row).to_contain_text("누적 제출 2회")
        expect(teacher.get_by_test_id("case-insights")).to_contain_text("재제출로 만점 1명", timeout=12000)
        row.screenshot(path=tmp_path / "teacher-100.png")
        row.get_by_role("link", name=re.compile("이력·코드 확인")).click()
        history = teacher.locator("#review-history")
        expect(history.locator("tbody tr")).to_have_count(2)
        history.get_by_role("link", name="직전 제출과 코드 비교").click()
        assert teacher.url.split("#", 1)[0].endswith(f"/submissions/{second}/compare/{first}")
        expect(teacher.locator(".comparison-head")).to_contain_text("+40")
        expect(teacher.locator("#compare-files .diff-removed").filter(has_text=BEFORE)).to_be_visible()
        expect(teacher.locator("#compare-files .diff-added").filter(has_text=AFTER)).to_be_visible()
        teacher.locator(".comparison-grid").screenshot(path=tmp_path / "code-diff.png")
        assert not errors, errors
        print("PASS · sign in, built-in lesson, rename, preview, publish, 2/3 → 3/3, 60 → 100, first hint, +40 and code diff",
              "· automatic" if live else "· manual")
