"""The instructor can distinguish a workbook from a single assignment before saving."""
from io import BytesIO
from zipfile import ZipFile

from test_instructor_term_import_browser import _choose, _reply, _response, page  # noqa: F401
from test_instructor_zip_recovery import _instructor


def test_single_import_redirects_the_teacher_without_uploading_student_or_workbook_files(request, monkeypatch):
    with _instructor(request, monkeypatch) as (tab, base, course, admin, _, expect):
        tab.set_viewport_size(dict(width=320, height=760))
        tab.emulate_media(color_scheme="dark")
        query = "?q=py&visibility=draft&page=1"
        for suffix in ("", "/new", "/import"):
            assert tab.goto(base + "/assignments" + suffix + query).ok
            link = tab.get_by_role("link", name="Python 학기 ZIP 가져오기", exact=True)
            expect(link).to_have_accessible_description("수업 묶음 지원")
            expect(link).to_have_attribute("href", base[base.index("/courses/"):] + "/assignments/import-term" + query)
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")

        posts = []
        tab.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
        status = tab.locator("[data-import-status]")
        for name, content, hint in [
            ("02-streak-80/main.py", "private-value", "학생용 시작 ZIP"),
            ("READ-ME.txt", "\ufeffAutograde · 교수자용 과제 등록 자료\r\nprivate-value", "수업 묶음"),
        ]:
            sample = BytesIO()
            with ZipFile(sample, "w") as archive:
                archive.writestr(name, content)
            tab.locator("[data-assignment-archive]").set_input_files(
                dict(name="renamed.zip", mimeType="application/zip", buffer=sample.getvalue()))
            tab.locator("[data-import-preview]").click()
            expect(status).to_contain_text(hint)
            expect(status).to_contain_text("전송하지 않았습니다")
            assert "private-value" not in tab.content()
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
        with tab.context.expect_page() as opening:
            status.get_by_role("link").click()
        view = opening.value
        expect(view.locator("form[data-term-import]")).to_be_visible()
        assert view.url == base + "/assignments/import-term" + query
        assert not posts and not admin.list_drafts(course)
        expect(view.locator("#term-file")).to_have_value("")
        view.close()


def test_workbook_selection_recounts_marks_and_requires_intact_preview(page):
    from playwright.sync_api import expect

    ui = page.locator
    preview = _response(3)["preview"]
    sample = dict(preview["items"][0], scheduled=False, public_count=3, practice_count=3, negative_score=60)
    preview.update(workbook=True, items=[dict(sample, index=i, title=f"0{i+1} · 실습") for i in range(3)])
    _choose(page)
    ui("[data-term-preview]").click()
    _reply(page, dict(preview=preview))
    expect(ui("[data-term-status]")).to_contain_text("수업 묶음 확인 완료")
    expect(ui("[data-term-count]")).to_contain_text("합계 300점")
    row = ui("[data-term-entry]").first
    expect(row).to_contain_text("공개 3개 · 비공개 2개 · 제출 전 연습 3개")
    expect(row).to_contain_text("예시 오답 예상 60점")
    expect(row).not_to_contain_text("1. 01")
    ui("[name=confirmed]").check()
    ui('[data-term-item="1"]').uncheck()
    expect(ui("[data-term-count]")).to_contain_text("합계 200점")
    expect(ui("[name=selection]")).to_have_value("0,2")
    expect(ui("[name=confirmed]")).not_to_be_checked()
    expect(ui("[type=submit]")).to_be_disabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    _choose(page, data=b"another file")
    ui("[data-term-preview]").click()
    preview["items"][1]["public_count"] = 6
    _reply(page, dict(preview=preview))
    expect(ui("[data-term-status]")).to_contain_text("결과를 읽지 못했습니다")
    expect(ui("[data-term-summary]")).to_be_hidden()
    expect(ui("[name=review_sha256]")).to_have_value("")
    expect(ui("[type=submit]")).to_be_disabled()
