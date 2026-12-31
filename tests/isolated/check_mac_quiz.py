"""Acceptance check for the trusted, freshly built Mac quiz application.

Use the app's own Engine/Python/bin/python3 -IBS. Only this test supplies the
two sample answers. Nothing here is copied into the application.
"""
from __future__ import annotations

import argparse
import csv
from io import StringIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


def run(evidence):
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("Use the built app's Python with -IBS")
    resources = Path(sys.executable).resolve().parents[3]
    assert resources.name == "Resources" and not os.geteuid() == 0
    assert json.loads((resources / "Build.json").read_bytes())["server"] == "R10.49.44"
    sys.path[:0] = [str(resources), str(resources / "Room"), str(Path(__file__).resolve().parent)]
    import entry
    sys.path.insert(0, str(entry.PACKAGES))
    import faculty_live as live
    import quiz_room
    import quiz_student_journey as journey
    from playwright.sync_api import sync_playwright

    assert entry.ROOT == resources and live.ROOT.is_relative_to(resources)
    os.environ.update(PATH=os.pathsep.join([str(entry.PACKAGES / "playwright/driver"),
                      str(resources / "Engine/Proxy/bin"), str(entry.CLI), "/usr/bin", "/bin", "/usr/sbin", "/sbin"]),
                      PLAYWRIGHT_NODEJS_PATH=str(entry.PACKAGES / "playwright/driver/node"),
                      NEXT_TELEMETRY_DISABLED="1")
    entry.local_engine()
    entry.grader(False, live.IMAGE)
    with live.single_session(resources / "entry.py"), TemporaryDirectory(prefix="ag-quiz-") as tmp:
        temp = Path(tmp).resolve()
        with live.class_server(temp) as session, sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=True,
            args=[live.certificate_flag(session[1]), "--no-proxy-server"],
        ) as browser:
            desk = quiz_room.QuizDesk(browser, session, live.SEATS, checking=True)
            result = exercise(desk, journey, evidence)
            assert desk.finished() and not desk.errors
            assert all(Path(mod.__file__).resolve().is_relative_to(resources)
                       for name, mod in sys.modules.items() if name == "autograde" or name.startswith("autograde."))
            result.update(chrome=browser.version, local_https=True, next_js=True, mode="macOS-arm64", grader="Docker")
    assert not temp.exists()
    return dict(result, temporary_class_removed=True, production_approved=False)


def exercise(desk, journey, evidence):
    from playwright.sync_api import expect
    from workbook_room import _publish
    control, admin, course = desk.control, desk.admin, desk.course
    control.set_viewport_size({"width": 1100, "height": 850})

    def capture(name):
        if evidence:
            control.screenshot(path=evidence / (name + ".png"), full_page=True, animations="disabled")

    def focus(name, label):
        control.bring_to_front()
        control.locator("#" + name).click()
        expect(control.locator("#status")).to_contain_text(label + " 화면을 열었습니다.", timeout=30_000)
        page = desk.roles["teacher" if name == "results" else name].pages[-1]
        assert page.evaluate("typeof window.facultyAction") == "undefined"
        return page

    expect(control.locator("#connection")).to_have_text("연결됨")
    expect(control.locator("#a")).to_be_disabled()
    assert not desk.roles and not admin.list_drafts(course)
    capture("desk-start")
    teacher = focus("teacher", "교수자")
    form = teacher.locator("[data-term-import]")
    expect(form.locator("[name=file]")).to_be_disabled()
    form.locator("[data-include=best]").uncheck()
    form.locator("[data-value=streak]").select_option("70")
    form.locator("[data-term-preview]").click()
    expect(form.locator("[data-term-count]")).to_contain_text("합계 200점")
    assert not admin.list_drafts(course)
    form.locator("[name=confirmed]").check()
    form.locator("[type=submit]").click()
    links = teacher.locator('[data-transfer-receipt] a[href*="/drafts/"]')
    expect(links).to_have_count(2)
    receipt = teacher.url
    control.bring_to_front()
    expect(control.locator("#drafts")).to_have_text("2", timeout=12_000)
    expect(control.locator("#a")).to_be_disabled()
    assert not desk.keys
    assert focus("teacher", "교수자") is teacher and teacher.url == receipt
    first, _ = _publish(teacher, admin, course, 0)
    control.bring_to_front()
    expect(control.locator("#published")).to_have_text("1", timeout=12_000)
    expect(control.locator("#lesson")).to_have_value(desk.keys[first])
    teacher.bring_to_front()
    assert teacher.goto(receipt).ok
    assignment, _ = _publish(teacher, admin, course, 1)
    control.bring_to_front()
    expect(control.locator("#published")).to_have_text("2", timeout=12_000)
    expect(control.locator("#lesson")).to_have_value(desk.keys[first])
    control.locator("#lesson").select_option(label=journey.TITLE)
    assert control.locator("#lesson").input_value() == desk.keys[assignment]
    second = focus("b", "학생 B")
    expect(second.locator("header")).to_contain_text("990002", timeout=20_000)
    assert "990001" not in second.locator("body").inner_text()
    student = focus("a", "학생 A")
    assert student.context is not second.context and student.context is not teacher.context
    assert len({id(ctx) for ctx in desk.roles.values()}) == 3
    report = journey.exercise(student, teacher, assignment, evidence)
    # Return as B *after* A's two submissions. Do not rely on the stale
    # pre-submission dashboard to prove separation of work and grades.
    second.close()
    learner = focus("b", "학생 B")
    assert learner is not second and learner.context is not student.context
    expect(learner.locator("header")).to_contain_text("990002", timeout=20_000)
    task = learner.locator(f'article[data-assignment="{assignment}"]')
    expect(task.locator("h3").first).to_have_text(journey.TITLE, timeout=20_000)
    assert "990001" not in learner.locator("body").inner_text()
    expect(task).not_to_contain_text(re.compile(r"(60|100)\s*/\s*100"))
    consent = learner.get_by_role("button", name="나중에 선택하고 닫기")
    learner.add_locator_handler(consent, lambda: consent.click())
    task.get_by_test_id("practice-open").click()
    editor = learner.get_by_test_id("practice-editor-code")
    expect(editor).to_have_value(re.compile(r"^THRESHOLD = 70\s+def longest_streak\(scores\):.*return -1", re.S))
    assert "total += 1" not in editor.input_value() and "best = max" not in editor.input_value()
    learner.remove_locator_handler(consent)
    control.bring_to_front()
    expect(control.locator("#a-score")).to_have_text("2차 100점 · 이전 최고 60점", timeout=12_000)
    expect(control.locator("#b-score")).to_have_text("미제출")
    capture("desk-results")
    control.locator("#lesson").select_option(desk.keys[first])
    expect(control.locator("#a-score")).to_have_text("미제출")
    other = focus("a", "학생 A")
    assert other is not student and not student.is_closed()
    control.bring_to_front()
    control.locator("#lesson").select_option(desk.keys[assignment])
    comparison = teacher.url
    results = focus("results", "학기 정산")
    assert urlsplit(results.url).path.endswith("/semester-results") and teacher.url == comparison
    with results.expect_download() as download:
        results.get_by_role("link", name="전체 학생 점수 CSV", exact=True).click()
    rows = list(csv.DictReader(StringIO(download.value.path().read_bytes().decode("utf-8-sig"))))
    assert len(rows) == 2 and {r["학번"] for r in rows} == {"990001", "990002"}
    other_title, = set(rows[0]) - {"학번", "이름", "총점", journey.TITLE}
    for row in rows:
        # Neither student submitted the first exercise. Even the student who
        # earned 100 on the second has no settled semester total yet.
        assert row[other_title] == row["총점"] == ""
        if row["학번"] == "990001":
            assert float(row[journey.TITLE]) == 100
        else:
            assert row[journey.TITLE] == ""
    assert not control.evaluate("() => window.facultyAction('a:'+'0'.repeat(24))")["ok"]
    control.bring_to_front()
    control.locator("#end").click()
    control.locator("#cancel-end").click()
    assert not desk.finished()
    control.locator("#end").click()
    control.locator("#confirm-end").click()
    assert desk.closed
    return dict(report, active_students=2, two_private_drafts=True, explicit_publications=2,
                seat_isolation=True, reopened_b_clean_starter=True, preserved_selection=True, preserved_teacher_view=True,
                csv_student_a=100, csv_student_b_blank=True, incomplete_totals_blank=True,
                browser_errors=len(desk.errors))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    if args.evidence:
        args.evidence.mkdir(mode=0o700)
    result = run(args.evidence)
    if args.evidence:
        (args.evidence / "check.json").write_text(json.dumps(result, indent=2) + "\n")
    print("QUIZ_BROWSER_PASS")
