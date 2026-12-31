"""Exercise the administrator screen offline with public, withdrawn and re-backed-up marks."""
from datetime import timedelta
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from openpyxl import Workbook
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_backup_readiness_ui as view
from autograde import deployment_backup
from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.course_gradebook import CourseGradebook
from autograde.operations import OperationsService
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


def reports():
    with TemporaryDirectory(prefix="ag-visibility-") as temp:
        folder = Path(temp).resolve()
        paths = AppPaths(folder / "data").ensure()
        state = PlatformStateStore(paths.database)
        CourseAdminService(state)
        course = "come2201"
        student = "990001"
        secret = create_or_load_auth_secret(paths.platform_auth_secret)
        EnrollmentAdminService(state, secret).add_student(course, student_key=student, name="QA-student", password="284671")
        archive = folder / "backups"
        archive.mkdir(mode=0o700)
        grades = CourseGradebook(state)
        buffer = BytesIO()
        doc = Workbook()
        doc.active.append(["학번", "비공개 항목"])
        doc.active.append([student, 83])
        doc.save(buffer)
        doc.close()
        imported = grades.import_workbook(course, buffer.getvalue(), "private.xlsx")
        public = grades.publish(course, imported["draft_id"], imported["revision"])
        ops = OperationsService(paths)
        deployment_backup.create_snapshot(paths, archive)
        site = view.instructor()

        def render(code):
            backup = ops.snapshot(force=True)["backup"]
            assert backup["coverage"] == code
            backup["last_success_at"] = (view.NOW - timedelta(seconds=15)).isoformat()
            page, readiness, board = view.observed(site, code, backup=backup)
            raw = str(page) + json.dumps([readiness, board], ensure_ascii=False)
            for label in (student, "QA-student", "비공개 항목", public["draft_id"], "private.xlsx", "publication_stamp"):
                assert label not in raw
            return page, readiness, board

        render("current")
        grades.hide(course, public["draft_id"], public["revision"])
        changed = render("publication_changed")
        marker = paths.root / ".operations/backup-status.json"
        latest = json.loads(marker.read_bytes())
        del latest["publication_stamp"]
        marker.write_text(json.dumps(latest))
        unknown = render("publication_unknown")
        deployment_backup.create_snapshot(paths, archive)
        return {"changed": changed, "unknown": unknown, "same": render("current")}


def examine(browser, fixtures, folder, width, theme):
    state = "changed"
    errors = []
    context = browser.new_context(locale="ko-KR", color_scheme=theme, service_workers="block", offline=True,
                                  viewport={"width": width, "height": 950})
    try:
        def route(request):
            data = fixtures[state]
            target = view.ORIGIN + view.PATH
            url = request.request.url
            if url == target:
                return request.fulfill(body=data[0], content_type="text/html; charset=utf-8")
            if url == target + "/readiness/status":
                return request.fulfill(json=data[1])
            if url == target + "/status":
                return request.fulfill(json=data[2])
            if url == target + "/seats/status":
                return request.fulfill(json=dict(schema="autograde-seats-status-v1", available=True, seats=[],
                                                 observed_at=view.NOW.isoformat()))
            errors.append("unexpected request")
            request.abort()

        context.route("**/*", route)
        context.add_init_script("Object.defineProperty(navigator,'onLine',{value:true})")
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(view.ORIGIN + view.PATH)
        menu = view.navigation(page)
        page.locator("[data-readiness-jump=backup]").press("Enter")
        card = page.locator("[data-readiness-card=backup]")
        detail = card.locator("summary")
        health = page.locator("#operations-health")
        expect(detail).to_be_focused()
        expect(card.locator("[data-readiness-actions]")).to_contain_text("수신자")
        expect(page.locator(".operations-alerts li")).to_contain_text("성적표")
        expect(health).to_contain_text("변경 있음")
        view.geometry(page, width)
        if (width, theme) in ((1366, "light"), (375, "dark")):
            card.screenshot(path=folder / f"backup-{width}.png", animations="disabled")
        for state, expected, count in (("unknown", "비교 불가", 1), ("same", "변경 없음", 0), ("changed", "변경 있음", 1)):
            page.evaluate("window.dispatchEvent(new Event('online'))")
            expect(page.locator(".operations-alerts li")).to_have_count(count)
            for location in (card, health):
                expect(location).to_contain_text("백업 이후 성적표·개인 자료·시험지·과제 마감 · " + expected)
            expect(detail).to_be_focused()
            assert view.navigation(page) == menu
            view.geometry(page, width)
        assert not errors
    finally:
        context.close()


def main(dest):
    assert __debug__ and dest.is_absolute()
    dest.mkdir(mode=0o700)
    fixtures = reports()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            for theme in ("light", "dark"):
                for width in view.WIDTHS:
                    examine(browser, fixtures, dest, width, theme)
        finally:
            browser.close()
    (dest / "summary.json").write_text(json.dumps(dict(widths=view.WIDTHS, themes=["light", "dark"],
        states=["publication_changed", "publication_unknown", "current"], offline=True, synthetic=True,
        real_gradebook=True, real_backup=True, production_approved=False), indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]).absolute())
