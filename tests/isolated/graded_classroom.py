"""Reconcile two pages of confirmed results while the classroom follows a real grading queue."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

import graded_lesson
import board_load_lesson as board
from check_board_classroom import validate


def _pages(results, assignment, roster, attempt):
    expect(results.get_by_test_id("assignment-select")).to_have_value(assignment)
    rows = results.get_by_test_id("result-row")
    expect(rows).to_have_count(20, timeout=15_000)
    seen = set()
    for page in (1, 2):
        if page == 2:
            results.get_by_test_id("next-page").click()
            expect(results.get_by_test_id("previous-page")).to_be_enabled(timeout=15_000)
            expect(rows).to_have_count(20)
        assert results.locator("table[data-snapshot-at]").count() == 0
        # Deduplicate by the student's own row header. Keep the IDs within this check.
        snapshot = rows.evaluate_all("""rows => rows.map(row => [
            row.querySelector('th strong').textContent.trim(),
            row.querySelector('[data-testid=current-score]').textContent.trim(),
            row.querySelector('[data-testid=previous-best]').textContent.trim(),
            row.querySelector('[data-testid=submission-download]').getAttribute('href')
        ])""")
        assert len(snapshot) == 20
        for student, current, previous, url in snapshot:
            assert student in roster and student not in seen
            seen.add(student)
            seq = roster[student]
            sid, score = seq[-1][:2]
            assert len(seq) == attempt and url.endswith("/" + sid + "/download.zip")
            assert current.startswith(f"{score} / 100점")
            if attempt == 1:
                assert previous == "공개된 이전 점수 없음"
            else:
                assert previous.startswith(f"{seq[0][1]} / 100점")
    assert seen == set(roster)
    expect(results.get_by_test_id("next-page")).to_be_disabled()
    assert results.evaluate("document.documentElement.scrollWidth <= innerWidth")


class LiveMonitor(board.Monitor):
    def __init__(self, teacher, session, base, assignment, output):
        super().__init__(teacher, session, base, assignment, output)
        graded_lesson._enable(session, self.course)
        self.room = teacher.context.new_page()
        self.errors = []
        self.room.context.on("weberror", lambda _: self.errors.append("page"))
        link = self.lesson.locator('a[href$="/classroom?assignment_id=' + assignment + '"]')
        expect(link).to_have_count(1)
        assert self.room.goto(link.get_attribute("href")).ok
        assert urlsplit(self.room.url).path == "/app/classroom"
        expect(self.room.locator('[data-stream="live"]')).to_be_visible()
        expect(self.room.get_by_test_id("room-receipts")).to_contain_text("미제출 40명")
        self.room.on("domcontentloaded", lambda _: self.errors.append("reload"))
        self.room.get_by_role("button", name="미제출만 보기").click()
        expect(self.room.locator("button[data-student]")).to_have_count(board.COUNT)

    def during(self, phase, operation, *args):
        data = super().during(phase, operation, *args)
        if phase == "connect":
            expect(self.room.get_by_test_id("classroom-counts")).to_contain_text("0 / 40명")
            return data
        attempt = 1 if phase == "first" else 2
        roster = args[-2]
        assert len(roster) == board.COUNT
        room = self.room
        expect(room.get_by_test_id("classroom-counts")).to_contain_text("40 / 40명", timeout=30_000)
        expect(room.get_by_test_id("room-receipts")).to_contain_text("미제출 0명")
        if attempt == 1:
            expect(room.locator("button[data-student]")).to_have_count(0)
            room.get_by_test_id("room-no-matches").get_by_role("button").click()
            expect(room.locator("button[data-student]")).to_have_count(board.COUNT)
            room.locator('button[data-student="' + min(roster) + '"]').click()
        expect(room.get_by_test_id("classroom-current-score")).to_have_text(
            "100 / 100점" if attempt == 1 else "0 / 100점", timeout=30_000)
        expect(room.get_by_test_id("classroom-previous-best")).to_contain_text(
            "공개된 이전 점수 없음" if attempt == 1 else "100 / 100점")
        expect(room.locator('[data-stream="live"]')).to_be_visible()
        results = room.context.new_page()
        try:
            url = room.get_by_test_id("room-receipts").get_by_role("link").get_attribute("href")
            assert url.startswith("/app?") and self.assignment in url
            assert results.goto(url).ok
            _pages(results, self.assignment, roster, attempt)
        finally:
            results.close()
        assert not self.errors
        print("PASS classroom and two result pages", attempt, flush=True)
        return data


def verify_classroom(web, lab):
    with TemporaryDirectory() as temp, board.first.first_course_server(web, board.first.IMAGE, lab=lab) as session, \
            sync_playwright() as pw, patch.object(board, "Monitor", LiveMonitor):
        result = board.lesson(pw, session, Path(temp))
    assert not Path(temp).exists() and not session.paths.root.parent.exists()
    validate(result)
    return {key: value for key, value in result.items() if key != "samples"} | {
        "board_observations": len(result["samples"]), "rows_compared": 80, "pages_compared": 4,
        "classroom_reloads": 0, "private_data_removed": True,
    }
