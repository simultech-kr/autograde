"""Exercise gradebook recovery with a synthetic course and a local browser."""
from openpyxl import Workbook
from playwright.sync_api import expect

from check_semester_gradebook import BASE, COURSE, attach_admin, run


def compact(page, output, width):
    panel = page.locator("#restore-gradebook")
    page.set_viewport_size({"width": width, "height": 850})
    page.emulate_media(color_scheme="dark" if width < 600 else "light")
    expect(panel).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
    assert panel.evaluate("e => e.scrollWidth <= e.clientWidth"), width
    if width != 320:
        panel.screenshot(path=output / f"review-{width}.png", animations="disabled")


def check(page, room, origin, work, output):
    ui, admin = attach_admin(room, work)
    ui.students.add_student(COURSE, student_key="0007", password="123456")
    ui.web_url = room[3].web_url = room[0].public_base_url = origin
    credential = admin.state.get_student_password_credential(student_key="0007", course_key=COURSE)
    url = origin + BASE + "/gradebook"
    file = work / "grades.xlsx"
    book = Workbook()
    book.active.title = "표지"
    book.active.merge_cells("A1:B1")
    book.active["A1"] = "합성 성적표"
    sheet = book.create_sheet("학생별 결과")
    sheet.append(["학번", "출석률", "비공개 기록"])
    sheet.append(["0007", 0.95, "not-for-students"])
    sheet["B2"].number_format = "0.0%"
    book.save(file)

    def submit(target):
        form = page.locator(f'form[action$="/{target}"]')
        form.locator("[name=confirm]").check()
        with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/" + target)) as response:
            form.locator("button[type=submit]").click()
        assert response.value.status == 303

    def publish(version):
        page.get_by_role("button", name="선택 항목으로 학생 화면 미리보기").click()
        expect(page.locator("main")).to_contain_text("95.0%")
        assert "not-for-students" not in page.content()
        submit("publish")
        expect(page.locator("main")).to_contain_text("학생 공개 중")
        assert ui.gradebook.current_for_instructor(COURSE)["version"] == version
        items = ui.gradebook.student_view(COURSE, credential)["items"]
        assert [(item["label"], item["value"]) for item in items] == [("출석률", "95.0%")]

    assert page.goto(url).ok
    for retry in (False, True):
        if retry:
            expect(page.locator('[name="sheet_name"]')).to_be_visible()
            page.locator('[name="sheet_name"]').fill(sheet.title)
        page.locator("#gradebook-file").set_input_files(file)
        page.get_by_role("button", name="업로드 · 미리보기").click()
    expect(page.locator("#gradebook-columns input:checked")).to_have_count(0)
    page.locator("#gradebook-columns input[name=column_column_2]").check()
    publish(1)
    page.locator("summary").filter(has_text="학생 공개 중지").click()
    submit("hide")
    assert ui.gradebook.student_view(COURSE, credential) is None
    assert page.goto(url).ok
    page.get_by_role("link", name="공개본 1 복원 검토").click()
    for width in (1366, 320, 390):
        compact(page, output, width)
    expect(page.locator("#restore-gradebook")).to_contain_text("출석률")
    expect(page.locator("#restore-gradebook")).not_to_contain_text("비공개 기록")
    expect(page.locator("#restore-gradebook input[name=confirm]")).not_to_be_checked()
    submit("restore")
    expect(page.locator("#gradebook-columns input:checked")).to_have_count(1)
    expect(page.locator("main")).to_contain_text("공개본 1에서 복원한 성적표")
    assert "not-for-students" not in page.content() and "비공개 기록" not in page.content()
    assert ui.gradebook.student_view(COURSE, credential) is None
    publish(2)
    return dict(retry_sheet=True, manual_republication=True, unpublished_after_restore=True,
                versions=[1, 2], student_values=["95.0%"], review_widths=[1366, 320, 390])


if __name__ == "__main__":
    run(check, __doc__)
    print("PASS sheet retry → publish → hide → private restore → review → republish")
