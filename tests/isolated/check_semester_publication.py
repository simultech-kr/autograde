"""Check direct semester publication, stale reviews and two students on loopback."""
from pathlib import Path
import sys

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from check_semester_gradebook import (COURSE, ROOT, _grade, _resubmit, attach_admin, capture,
                                           excel, run, submit)
finally:
    sys.path.pop(0)


def check(page, room, origin, work, output):
    ui, admin = attach_admin(room, work)
    state = admin.state
    ui.students.add_student(COURSE, student_key="0007", password="123456")
    sid, token, _ = submit(room, work, {"main.py": b"print(6)"})
    _grade(state, sid, 6)
    book = ui.gradebook
    first = book.import_workbook(COURSE, excel([
        ["학번", "중간고사", "출석", "교수자 메모"], ["0007", 0, 5, "note-b"],
        ["20260001", 81, 8, "note-a"]]), "before.xlsx")
    book.publish(COURSE, first["draft_id"], first["revision"], selected_columns=["column_2", "column_3"])
    ui.web_url = room[3].web_url = room[0].public_base_url = origin

    def own(key):
        student = state.get_student_password_credential(student_key=key, course_key=COURSE)
        view = book.student_view(COURSE, student)
        assert all(set(item) == {"key", "label", "value"} for item in view["items"])
        return [item["value"] for item in view["items"]]

    def preview():
        page.get_by_role("button", name="성적표에 반영", exact=True).click()
        expect(page.locator("[data-semester-merge]")).to_have_count(1)
        inputs = page.locator('#gradebook-columns input[type=checkbox]')
        assert inputs.evaluate_all("nodes => nodes.map(el => el.checked)") == [True, True, False, True, True]
        page.get_by_role("button", name="선택 항목으로 학생 화면 미리보기").click()
        expect(page.locator("#gradebook-review")).to_be_visible()
        assert all(value not in page.content() for value in ["note-a", "note-b", "교수자 메모"])
        expect(page.locator("[data-gradebook-withdrawal]")).to_have_count(0)

    def publish(status):
        form = page.locator('form[action$="/publish"]')
        form.locator("[name=confirm]").check()
        with page.expect_response(lambda r: r.url.endswith("/publish")) as result:
            form.locator("button[type=submit]").click()
        assert result.value.status == status
        if status == 303:
            expect(page.locator("main")).to_contain_text("학생 공개 중")

    url = origin + ROOT + "?policy=best"
    assert page.goto(url).ok
    capture(page, page.locator('[aria-label="성적표에 반영"]'), output, "action")
    preview()
    assert own("20260001") == [81, 8]
    publish(303)
    assert own("20260001") == [81, 8, 6, 6] and own("0007") == [0, 5, None, None]
    assert page.goto(url).ok
    preview()
    later = _resubmit(room, work, token, 2)
    _grade(state, later, 9)
    publish(409)
    expect(page.locator("main")).to_contain_text("이번 요청으로 공개된 점수는 없습니다.")
    assert own("20260001") == [81, 8, 6, 6]
    page.get_by_role("link", name="최신 정산에서 다시 반영").click()
    preview()
    expect(page.locator("[data-semester-merge]")).to_contain_text("갱신 2개")
    expect(page.locator("#gradebook-review")).to_contain_text("이전 공개값 6")
    capture(page, page.locator("#gradebook-review"), output, "review")
    publish(303)
    assert own("20260001") == [81, 8, 9, 9] and own("0007") == [0, 5, None, None]
    final = book.current_for_instructor(COURSE)
    assert final["version"] == 3 and len(final["columns"]) == 5
    assert {r["values"]["column_4"] for r in final["rows"]} == {"note-a", "note-b"}
    return dict(active_students=2, late_submission=409, published=303, publication=3,
                public_columns=4, hidden_columns=1, before=6, after=9, zero_and_blank_preserved=True)


if __name__ == "__main__":
    run(check, __doc__)
    print("PASS semester → private merge → stale review refused → refreshed review → publication")
