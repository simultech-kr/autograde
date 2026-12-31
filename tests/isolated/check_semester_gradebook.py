"""Open a synthetic semester, settle a late grade and publish a reviewed workbook on loopback."""
from argparse import ArgumentParser
from contextlib import ExitStack, closing
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from autograde.gradebook_excel import parse_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
try:
    from test_course_portal import portal
    from test_instructor_download_http import attach_admin, BASE
    from test_instructor_semester_web import ROOT, _grade, _resubmit
    from test_instructor_submission_review import AUTH, submit
    from test_instructor_gradebook import excel
finally:
    sys.path.pop(0)


COURSE = "come3105"


def capture(page, element, output, label):
    for width, mode in ((375, "dark"), (1366, "light")):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme=mode)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, width)
        element.screenshot(path=output / f"{label}-{width}.png", animations="disabled")


def check(page, room, origin, work, output):
    ui, admin = attach_admin(room, work)
    state = admin.state
    ui.students.add_student(COURSE, student_key="0007", password="123456")
    earlier, token, _ = submit(room, work, {"main.py": b"print(9)"})
    _grade(state, earlier, 9, publish=False)
    latest = _resubmit(room, work, token, 2)
    _grade(state, latest, 6)
    first = ui.gradebook.import_workbook(COURSE, excel([
        ["학번", "중간고사", "출석", "교수자 기록"], ["0007", 0, 5, "internal-note"],
        ["20260001", 81, 8, "internal-note"]]), "before.xlsx")
    ui.gradebook.publish(COURSE, first["draft_id"], first["revision"], selected_columns=["column_2", "column_3"])
    ui.web_url = room[3].web_url = room[0].public_base_url = origin
    url = origin + ROOT + "?policy=best"
    assert page.goto(url).ok
    box = page.locator("[data-semester-prior]")
    expect(box).to_contain_text("이전 제출 미확정 1건")
    capture(page, box, output, "prior")
    box.get_by_role("link").click()
    expect(page.locator("#semester-matches tbody tr")).to_have_count(1)
    expect(page.locator("[data-prior-attempt] a")).to_have_attribute("href", BASE + "/submissions/" + earlier)
    state.publish_bundle_result(earlier)
    assert page.goto(url).ok
    expect(box).to_have_count(0)
    panel = page.locator('[aria-label="성적표용 엑셀"]')
    capture(page, panel, output, "export")
    with page.expect_download() as downloaded:
        panel.locator('[href*="gradebook.xlsx"]').click()
    blob = downloaded.value.path().read_bytes()
    parsed = parse_workbook(blob, "settled.xlsx")
    assert [(r["student_key"], r["values"]["column_3"]) for r in parsed["rows"]] == [("0007", None), ("20260001", 9)]
    panel.locator("summary").click()
    panel.get_by_role("link", name="시험·출석 성적표 관리").click()
    page.locator("#gradebook-file").set_input_files({"name": "settled.xlsx",
        "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "buffer": blob})
    page.get_by_role("button", name="업로드 · 미리보기").click()
    page.locator("#gradebook-columns input[name=column_column_3]").check()
    page.get_by_role("button", name="선택 항목으로 학생 화면 미리보기").click()
    alert = page.locator("[data-gradebook-withdrawal]")
    expect(alert).to_contain_text("중간고사, 출석")
    assert "internal-note" not in page.content()
    capture(page, alert, output, "withdrawal")
    form = page.locator('form[action$="/publish"]')
    form.locator("[name=confirm]").check()
    form.locator("button[type=submit]").click()
    assert form.locator("[name=confirm_withdrawal]").evaluate("input => !input.validity.valid")
    assert ui.gradebook.current_for_instructor(COURSE)["draft_id"] == first["draft_id"]
    form.locator("[name=confirm_withdrawal]").check()
    # A change after review must not publish. The teacher can re-open the same selection.
    ui.students.add_student(COURSE, student_key="0008", password="456789")
    with page.expect_response(lambda r: r.url.endswith("/publish")) as denied:
        form.locator("button[type=submit]").click()
    assert denied.value.status == 409
    assert ui.gradebook.current_for_instructor(COURSE)["draft_id"] == first["draft_id"]
    page.get_by_role("link", name="학생 공개 내용 다시 확인").click()
    expect(form.locator("[name=confirm]")).not_to_be_checked()
    for name in ("confirm", "confirm_withdrawal"):
        form.locator(f"[name={name}]").check()
    with page.expect_response(lambda r: r.url.endswith("/publish")) as published:
        form.locator("button[type=submit]").click()
    assert published.value.status == 303
    expect(page.locator("main")).to_contain_text("학생 공개 중")
    current = ui.gradebook.current_for_instructor(COURSE)
    assert current["version"] == 2 and current["selected_columns"] == ["column_3"]
    credential = state.get_student_password_credential(student_key="0007", course_key=COURSE)
    assert ui.gradebook.student_view(COURSE, credential)["items"] == [
        {"key": "column_3", "label": "총점", "value": None}]
    downloaded.value.delete()
    return dict(before=6, after=9, active_students=2, late_roster_change=409,
                published=303, visible_columns=["총점"])


def run(scenario, description):
    if not __debug__:
        raise RuntimeError("Run without -O")
    parser = ArgumentParser(description=description)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output.resolve()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    with ExitStack() as stack:
        work = Path(stack.enter_context(TemporaryDirectory())).resolve(strict=True)
        room = next(stack.enter_context(closing(portal.__wrapped__(work, None))))
        origin = f"http://127.0.0.1:{room[0].server_address[1]}"
        errors = []

        def local(route):
            if route.request.url.startswith(origin + "/"):
                route.continue_(headers={**route.request.headers, "Authorization": AUTH})
            else:
                errors.append("unexpected external request")
                route.abort()

        pw = stack.enter_context(sync_playwright())
        browser = stack.enter_context(pw.chromium.launch(channel="chrome", chromium_sandbox=True, headless=True))
        context = stack.enter_context(browser.new_context(locale="ko-KR", service_workers="block", accept_downloads=True))
        context.route("**/*", local)
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)[:100]))
        page.set_default_timeout(6000)
        checked = scenario(page, room, origin, work, output)
        assert not errors, errors
        record = dict(browser=browser.version, synthetic=True, **checked)
    (output / "check.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    run(check, __doc__)
    print("PASS semester → XLSX → gradebook review → stale roster refused → reviewed replacement")
