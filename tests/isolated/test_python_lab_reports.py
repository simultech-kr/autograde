"""Real HTTPS portal, Python browser execution, worker, and personal Git history."""
import csv
from io import BytesIO, StringIO
import re
import shutil
import subprocess
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest

from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, PRESET, _stock_lab


def test_lab_report_classroom(classroom_tls, request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select Chrome with --python-editor-browser")
    from playwright.sync_api import expect, sync_playwright
    from python_web_classroom import _grant_browser

    demo, _, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1"
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    assignment = demo["publish"](instructor, base, course, admin, preset=PRESET)
    workshop = demo["build_workshop"](PRESET)
    example = next(t for t in workshop["document"]["tests"] if t["public"] and t.get("practice"))
    with ZipFile(BytesIO(workshop["grading"])) as grading:
        answer = grading.read("solution/main.py").decode() + "\n# report test\n"
    failed, errors = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def profile():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda r: r.abort())
            ctx.on("weberror", lambda e: errors.append(str(e.error)))
            ctx.on("response", lambda r: failed.append(r.status) if "/report" in r.url and r.status >= 400 else None)
            ctx.set_default_timeout(12_000)
            return ctx

        staff = profile()
        name, value = instructor.cookie.split("=", 1)
        staff.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        teacher = staff.new_page()
        def check_location(page, depth, menu=""):
            nav = page.get_by_role("navigation", name="현재 위치", exact=True)
            expect(nav.locator("a, [aria-current=page]")).to_have_count(depth)
            if menu:
                current = page.locator('nav.portal-navigation a[aria-current="page"]')
                expect(current).to_have_count(1)
                expect(current).to_have_text(menu)

        assert teacher.goto(f"{origin}{base}/assignments/{assignment}").ok
        _grant_browser(teacher, tmp_path)
        teacher.get_by_test_id("report-settings-link").first.click()
        template = teacher.get_by_test_id("report-template")
        expect(template).to_be_visible()
        check_location(teacher, 3, "실습 보고서")
        template.locator("select[name=state]").select_option("on")
        template.locator('input[name=b1_title]').fill("신호 처리 목적")
        teacher.get_by_test_id("report-template-save").click()
        expect(teacher.locator("#report-status")).to_contain_text("사용")
        expect(teacher.locator("[data-parent-link]")).to_have_attribute("href", f"{base}/assignments/{assignment}")
        teacher.locator("[data-parent-link]").click()
        expect(teacher.get_by_test_id("report-settings-link").first).to_be_visible()
        assert teacher.goto(origin + "/instructor").ok
        teacher.locator(f'[data-course-key="{course}"]').get_by_test_id("course-reports").click()
        catalog = teacher.get_by_test_id("report-catalog")
        expect(catalog).to_contain_text("사용 중")
        check_location(teacher, 2, "실습 보고서")
        catalog.locator('input[name=q]').fill("수신")
        catalog.get_by_role("button", name="검색", exact=True).click()
        expect(catalog.get_by_test_id("report-manage").first).to_have_attribute("href", re.compile(r"reports\?q="))
        catalog_url = teacher.url
        catalog.get_by_test_id("report-manage").first.click()
        progress = teacher.locator("#report-list")
        expect(progress).to_contain_text("현재 수강생 3명")
        expect(progress.locator('[data-progress="unsaved"]')).to_contain_text("3명")
        expect(progress.locator('[data-progress="missing"]')).to_contain_text("3명")
        expect(progress.locator('[data-progress="submitted"]')).to_contain_text("0명")
        expect(progress).to_contain_text("990003")
        expect(template).to_be_hidden()
        teacher.get_by_text("보고서 양식과 사용 설정", exact=True).click()
        expect(template).to_be_visible()
        check_location(teacher, 3, "실습 보고서")

        student = profile().new_page()
        get = student.get_by_test_id
        assert student.goto(f"{origin}/app/student?course_key={course}").ok
        student.locator("form input[name=student_key]").fill("990003")
        student.locator("form input[name=password]").fill(pins["990003"])
        student.locator("form:has(input[name=student_key]) button").first.click()
        student.get_by_role("button", name="나중에 선택하고 닫기").click()
        card = student.locator(f'article[data-assignment="{assignment}"]')
        card.get_by_test_id("practice-open").click()
        get("practice-editor-code").fill(answer)
        get("practice-editor-custom").click()
        get("practice-editor-input").fill(example["input"])
        get("practice-editor-run").click()
        expect(get("practice-editor-results")).to_have_text("실행 완료 · 채점 안 함", timeout=30_000)
        output = get("practice-editor-output").text_content().strip()
        assert output == example["output"].strip()
        get("practice-editor-report").click()
        get("practice-editor-close").click()
        card.get_by_test_id("report-open").click()
        modal = get("report-editor")
        expect(modal).to_contain_text("신호 처리 목적")
        expect(get("report-location").locator("span")).to_have_count(3)
        expect(get("report-location")).to_contain_text("실습 과제")
        purpose = "신호가 70 이상인 구간 중 가장 긴 구간의 길이를 구한다."
        observation = "**관찰** 첫 세 값 75, 70, 99가 연속으로 기준을 충족해 3이 출력됐다."
        get("report-markdown").first.fill(purpose)
        experiment = get("report-block").nth(2)
        experiment.get_by_test_id("report-markdown").fill(observation)
        experiment.get_by_test_id("report-evidence").click()
        experiment.get_by_test_id("report-browser").click()
        saved = get("report-saved")
        expect(saved).to_contain_text("Git 저장 완료", timeout=10_000)
        assert not failed
        original = saved.get_attribute("data-commit")
        teacher.reload()
        progress.locator('[data-progress="saved"]').click()
        expect(progress).to_contain_text("990003")
        expect(progress).not_to_contain_text("990002")
        expect(progress.locator('[data-progress="saved"]')).to_contain_text("1명")
        expect(progress.locator('[data-progress="missing"]')).to_contain_text("3명")
        expect(progress).not_to_contain_text(observation)
        expect(modal).to_contain_text("서버 미검증")
        get("report-close").click()
        card.get_by_test_id("practice-open").click()
        expect(get("practice-editor-code")).to_have_value(answer)
        get("practice-editor-use").click()
        expect(get("web-submission-preview")).to_have_text(answer)
        get("web-submission-confirm").check()
        get("web-submission-send").click()
        expect(student.locator(f'[data-score-assignment="{assignment}"] dd').first).to_have_text(
            "100 / 100점", timeout=60_000)
        score_open = student.locator(f'[data-score-assignment="{assignment}"]').get_by_test_id("score-report-open")
        score_open.click()
        expect(get("report-location")).to_contain_text("내 점수")
        expect(get("report-location").locator("span")).to_have_count(3)
        expect(get("report-markdown").first).to_have_value(purpose)
        expect(get("report-markdown").nth(2)).to_have_value(observation)
        analysis = get("report-block").nth(3)
        analysis.get_by_test_id("report-markdown").fill("70도 성공에 포함해야 한다. 조건이 `> 70`이면 70에서 구간이 끊긴다.")
        analysis.get_by_test_id("report-evidence").click()
        expect(analysis.locator("option:checked")).to_contain_text("100 / 100점")
        analysis.get_by_test_id("report-link").click()
        expect(modal.locator("summary").filter(has_text="100 / 100점")).to_have_count(1)
        get("report-up").nth(2).click()
        expect(get("report-markdown").nth(1)).to_have_value(observation)
        get("report-add").click()
        get("report-markdown").last.fill("추가 관찰 기록")
        get("report-save").click()
        expect(saved).to_contain_text("Git 저장 완료")
        assert saved.get_attribute("data-commit") != original
        student.set_viewport_size({"width": 1280, "height": 1060})
        get("report-markdown").first.focus()
        modal.get_by_text("담당 교수자에게 보입니다.", exact=False).scroll_into_view_if_needed()
        modal.screenshot(path=tmp_path / "report-editor.png")
        get("report-preview").click()
        modal.screenshot(path=tmp_path / "report-preview.png")
        student.set_viewport_size({"width": 375, "height": 812})
        assert modal.evaluate("d => d.scrollWidth <= d.clientWidth + 1")
        expect(modal.locator("strong").filter(has_text="관찰")).to_have_count(1)
        student.screenshot(path=tmp_path / "report-mobile.png")
        get("report-preview").click()
        get("report-versions").click()
        get("report-export").click()
        with student.expect_download() as download:
            modal.get_by_role("button", name="ZIP 다운로드").click()
        with ZipFile(download.value.path()) as archive:
            archive.extractall(tmp_path)
        if shutil.which("git"):
            git = ["git", "--git-dir=" + str(tmp_path / "report.git")]
            subprocess.run(git + ["fsck", "--full", "--strict"], check=True)
            assert "추가 관찰 기록" in subprocess.check_output(git + ["show", "HEAD:report.md"]).decode()
        teacher.reload()
        # A full Korean template is larger than the default 64 KiB Nginx limit.
        teacher.get_by_text("보고서 양식과 사용 설정", exact=True).click()
        teacher.set_viewport_size({"width": 1280, "height": 1100})
        teacher.screenshot(path=tmp_path / "report-template.png")
        template.get_by_text("블록 추가 · 최대 16개", exact=True).click()
        for idx in range(1, 17):
            if idx > 6:
                template.get_by_text(f"블록 {idx} 작성", exact=True).click()
            template.locator(f'input[name=b{idx}_title]').fill("제목" * 40)
            template.locator(f'textarea[name=b{idx}_prompt]').fill("설명" * 200)
        with teacher.expect_response(lambda r: r.request.method == "POST" and "/reports" in r.url) as changed:
            teacher.get_by_test_id("report-template-save").click()
        assert changed.value.status == 303 and len(changed.value.request.post_data_buffer) > 65536
        expect(progress.locator('[data-progress="saved"]')).to_have_attribute("aria-current", "true")
        expect(progress.locator('[data-progress="submitted"]')).to_contain_text("1명")
        progress.locator('[data-progress="missing"]').click()
        expect(progress).not_to_contain_text("990003")
        expect(progress).to_contain_text("990002")
        progress.locator('[data-progress="submitted"]').click()
        for width in (320, 390, 768, 1280):
            teacher.set_viewport_size({"width": width, "height": 900})
            expect(progress.locator('[data-progress="submitted"]')).to_have_attribute("aria-current", "true")
            assert progress.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        expect(progress).to_contain_text("990003")
        teacher.get_by_role("link", name=re.compile(r"990003.*작성본 보기")).first.click()
        expect(teacher.locator("body")).to_contain_text("추가 관찰 기록")
        check_location(teacher, 3, "실습 보고서")
        expect(teacher.locator("body")).to_contain_text("신호 처리 목적")
        expect(teacher.locator("body")).to_contain_text("100 / 100점")
        expect(teacher.locator("body")).to_contain_text("브라우저 실행 기록")
        assert answer.strip() in teacher.locator("body").text_content()
        assert output in teacher.locator("body").text_content()
        teacher.locator("details.report-history > summary").click()
        teacher.locator("details.report-history a").last.click()
        check_location(teacher, 3, "실습 보고서")
        expect(teacher.locator("body")).to_contain_text("최신 작성본 열기")
        teacher.locator("[data-parent-link]").click()
        expect(progress).to_contain_text("990003")
        expect(progress.locator('[data-progress="submitted"]')).to_have_attribute("aria-current", "true")
        teacher.locator("[data-parent-link]").click()
        expect(teacher).to_have_url(catalog_url)
        expect(catalog.locator('input[name=q]')).to_have_value("수신")
        expect(catalog).to_contain_text("1명")
        teacher.screenshot(path=tmp_path / "report-catalog.png")
        get("report-history").select_option(original)
        get("report-restore").click()
        expect(get("report-markdown")).to_have_count(5)
        expect(saved).to_contain_text("Git 저장 완료")
        assert saved.get_attribute("data-commit") != original
        student.go_back()
        expect(modal).to_have_count(0)
        expect(score_open).to_be_focused()
        for shell in ("/app", "/app/classroom"):
            assert teacher.goto(f"{origin}{shell}?course_key={course}").ok
            link = teacher.locator(f'nav a[href="{base}/reports"]')
            expect(link).to_have_count(1, timeout=15_000)
            check_location(teacher, 2)
            link.click()
            expect(catalog).to_contain_text("1명")
        # Follow the same graded submission through the cross-assignment instructor view.
        assert teacher.goto(f"{origin}/app?course_key={course}").ok
        expect(teacher.get_by_test_id("student-results")).to_have_attribute(
            "href", f"{base}/semester-results?view=students")
        teacher.get_by_test_id("result-row").filter(has_text="990003").first.get_by_test_id(
            "student-all-assignments").click()
        check_location(teacher, 3, "학생별 결과·학기 정산")
        expect(teacher.locator(".student-overview h3")).to_contain_text("990003")
        with teacher.expect_download() as results:
            teacher.get_by_role("link", name="990003 결과 CSV").click()
        rows = list(csv.DictReader(StringIO(results.value.path().read_text(encoding="utf-8-sig"))))
        assert {row["학번"] for row in rows} == {"990003"}
        assert any(row["점수"] and float(row["점수"]) == 100 for row in rows)
        with teacher.expect_download() as submissions:
            teacher.get_by_role("link", name="990003 제출물 ZIP").click()
        with ZipFile(submissions.value.path()) as archive:
            assert any(answer.strip() in archive.read(name).decode() for name in archive.namelist()
                       if name.endswith("/main.py"))
        teacher.locator("[data-parent-link]").click()
        check_location(teacher, 2, "학생별 결과·학기 정산")
        expect(teacher.locator("#student-result-q")).to_be_visible()
        assert not errors and not failed
