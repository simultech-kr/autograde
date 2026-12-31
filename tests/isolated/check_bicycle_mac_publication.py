"""Extend the installed Mac demo's disposable TLS lesson through grade publication.

Run its Contents/Resources/Engine/Python/bin/python3 -IBS with this script and
a new, private output directory. No changes to installed app files are made.
"""
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from unicodedata import normalize
from urllib.parse import urlsplit


def initial_scores():
    from openpyxl import Workbook
    data = BytesIO()
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["학번", "중간고사", "출석", "교수자 메모"])
    sheet.append(["990001", 87, 8, "private-A"])
    sheet.append(["990002", 0, 10, "private-B"])
    workbook.save(data)
    workbook.close()
    return data.getvalue()


def check_export(teacher, workspace):
    """Read the real instructor download and the copy saved by the native desk."""
    from autograde.gradebook_excel import parse_workbook
    from openpyxl import load_workbook

    panel = teacher.locator('[aria-label="성적표용 엑셀"]')
    with teacher.expect_download() as item:
        panel.locator('[href*="gradebook.xlsx"]').click()
    download = item.value
    assert not download.failure() and download.suggested_filename.endswith(".xlsx")
    data = download.path().read_bytes()
    saved, = (workspace / "받은 파일").glob("*/*/*.xlsx")
    assert normalize("NFC", saved.name) == normalize("NFC", download.suggested_filename)
    assert normalize("NFC", saved.parent.parent.name) == "교수자" and saved.read_bytes() == data
    workbook = load_workbook(BytesIO(data), read_only=True, data_only=False)
    try:
        header, *rows = workbook.active.iter_rows(values_only=True)
        assert len(header) == 3 and header[0] == "학번" and header[2] == "총점"
        assert "자전거" in header[1]
        assert sorted(rows) == [("990001", 100, 100), ("990002", None, None)]
    finally:
        workbook.close()
    parsed = parse_workbook(data, "semester.xlsx")
    assert sorted((r["student_key"], r["values"]["column_3"]) for r in parsed["rows"]) == [
        ("990001", 100), ("990002", None)]
    download.delete()


def check(trial, output):
    from playwright.sync_api import expect
    origin = urlsplit(trial.origin)
    assert trial.check and trial.active() and origin.scheme == "https" and origin.hostname == "127.0.0.1"
    path = trial.origin + f"/courses/{trial.course}/instructor"
    teacher = trial.views["teacher"]
    teacher.bring_to_front()
    teacher.set_viewport_size({"width": 1400, "height": 900})
    private = ("private-A", "private-B", "교수자 메모")
    student_link = trial.origin + f"/app/student?course_key={trial.course}&view=scores&tab=gradebook"

    def views(version):
        for name, values in (("a", ["87", "8", "100", "100"]), ("b", ["0", "10", "미입력", "미입력"])):
            page = trial.views[name]
            page.bring_to_front()
            page.set_viewport_size({"width": 1280 if name == "a" else 375, "height": 900})
            assert page.goto(student_link).ok
            panel = page.locator('section[aria-labelledby="instructor-gradebook-heading"]')
            scores = panel.locator("[data-gradebook-item] dd")
            if version:
                expect(panel).to_contain_text(f"공개본 v{version}")
                expect(scores).to_have_text(values[:2] if version == 1 else values)
                expect(panel).to_contain_text("재제출한 점수는 교수자가 다시 반영한 뒤")
            else:
                expect(panel).to_contain_text("아직 공개된 성적표가 없습니다")
                expect(scores).to_have_count(0)
            other = "990002" if name == "a" else "990001"
            assert all(word not in page.content() for word in (*private, other))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if version == 2:
                panel.screenshot(path=output / f"student-{name}.png", animations="disabled")
        teacher.bring_to_front()

    def publish():
        teacher.get_by_role("button", name="선택 항목으로 학생 화면 미리보기", exact=True).click()
        form = teacher.locator('form[action$="/publish"]')
        expect(form).to_have_count(1)
        assert all(word not in teacher.content() for word in private)
        expect(form.locator("[name=confirm]")).not_to_be_checked()
        assert form.locator("[name=confirm]").evaluate("field => field.required && !field.validity.valid")
        form.locator("[name=confirm]").check()
        with teacher.expect_response(lambda r: r.url.endswith("/publish")) as response:
            form.get_by_role("button", name="선택 항목 학생 공개").click()
        assert response.value.status == 303
        expect(teacher.locator("main")).to_contain_text("학생 공개 중")

    assert teacher.goto(path + "/gradebook").ok
    teacher.locator("#gradebook-file").set_input_files({"name": "midterm.xlsx",
        "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "buffer": initial_scores()})
    teacher.get_by_role("button", name="업로드 · 미리보기").click()
    initial = teacher.locator('#gradebook-columns input[type="checkbox"]')
    expect(initial).to_have_count(3)
    assert initial.evaluate_all("items => items.every(item => !item.checked)")
    views(None)
    for n in (2, 3):
        teacher.locator(f"#gradebook-columns [name=column_column_{n}]").check()
    publish()
    views(1)
    assert teacher.goto(path + "/semester-results?policy=best").ok
    check_export(teacher, trial.materials)
    teacher.get_by_role("button", name="성적표에 반영", exact=True).click()
    notice = teacher.locator("[data-semester-merge]")
    expect(notice).to_contain_text("실습 합계 빈칸 1명")
    assert teacher.locator("#gradebook-columns input[type=checkbox]").evaluate_all(
        "items => items.map(item => item.checked)") == [True, True, False, True, True]
    notice.screenshot(path=output / "teacher.png", animations="disabled")
    views(1)
    publish()
    url = teacher.get_by_role("link", name="학생용 시험·출석 성적 열기").first.get_attribute("href")
    assert url == student_link
    views(2)
    teacher.get_by_text("학생 공개 중지", exact=True).click()
    form = teacher.locator('form[action$="/hide"]')
    form.locator("[name=confirm]").check()
    with teacher.expect_response(lambda r: r.url.endswith("/hide")) as hidden:
        form.get_by_role("button", name="공개 중지", exact=True).click()
    assert hidden.value.status == 303
    expect(teacher.locator("main")).to_contain_text("공개 중지")
    views(None)
    assert trial.active() and not trial.errors


def main(output):
    if not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode or not __debug__:
        raise RuntimeError("Use the packaged Python with -IBS")
    resources = Path(sys.executable).resolve().parents[3]
    if not (resources / "Room/lesson_check.py").is_file() or output.resolve().is_relative_to(resources.parents[1]):
        raise ValueError("Use a trusted installed app and a new output outside it")
    output.mkdir(mode=0o700, parents=True)
    sys.path[:0] = [str(resources), str(resources / "Room")]
    import entry
    import lesson_check

    lesson = lesson_check.run
    stages = []
    exercise_paths = []
    authenticated = []
    receipts = []

    def record(name):
        stages.append(name)
        print(name, flush=True)

    def exercise(trial, notify):
        authenticate = trial.authenticate

        def login(role):
            cookie = authenticate(role)
            assert cookie["url"] == trial.origin and cookie["secure"] and cookie["httpOnly"]
            authenticated.append(role)
            return cookie

        def record_receipt(response):
            if response.request.method == "POST" and response.url.endswith("/submissions") and response.status == 202:
                receipts.append(response)

        def stage(name):
            if name == "FIRST":
                trial.views["a"].on("response", record_receipt)
            notify(name)

        exercise_paths.append(trial.materials.parent)
        trial.authenticate = login
        lesson(trial, stage)
        assert sorted(authenticated) == ["a", "a", "b", "teacher"]
        assert len(receipts) == 2 and receipts[0].url == receipts[1].url
        rows = [response.json()["result"] for response in receipts]
        assert all(row["student_key"] == "990001" and row["course_key"] == trial.course
                   and row["replayed"] is False and row["submission_id"] for row in rows)
        assert rows[0]["assignment_id"] == rows[1]["assignment_id"]
        assert rows[0]["submission_id"] != rows[1]["submission_id"]
        notify("GRADEBOOK")
        check(trial, output)
        notify("TWO_STUDENT_VIEWS")

    lesson_check.run = exercise
    assert entry.session("--check", record) == "PASSED"
    assert stages[-3:] == ["GRADEBOOK", "TWO_STUDENT_VIEWS", "CLEAN"]
    assert len(exercise_paths) == 1 and not os.path.lexists(exercise_paths[0])
    result = dict(synthetic=True, loopback_https=True, stages=stages, submissions=[60, 100], previous_best=60,
                  student_a=[87, 8, 100, 100], student_b=[0, 10, None, None], teacher_notes_visible=False,
                  logins=authenticated, official_receipts=[response.status for response in receipts],
                  distinct_submissions=True, corrected_example_passes=[2, 3], first_correction_checked=True,
                  workbook_export_total=[100, None], published_versions=[None, 1, 1, 2, None],
                  no_default_public_fields=True, publication_stopped=True, session_directory_removed=True)
    (output / "check.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    os.umask(0o077)
    main(Path(sys.argv[1]))
