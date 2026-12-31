"""Exercise administrator menus across Next and Python with isolated synthetic courses."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from autograde.operations import OperationsService

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_nextjs_pilot as pilot
from check_student_portal_fixture import accept_assignment, seed

PRIMARY = ["/instructor", "/instructor/admin", "/instructor/operations"]


def check_pagination(page, fixture, origin, width, number):
    """Use real submissions while a teacher reviews the second page."""
    page.set_viewport_size(dict(width=width, height=920))
    page.goto(origin + "/app?course_key=come2201&assignment_id=qa_feedback")
    rows = page.get_by_test_id("result-row")
    expect(rows).to_have_count(20)
    page.get_by_test_id("poll-toggle").uncheck()
    previous = page.get_by_test_id("previous-page")
    forward = page.get_by_test_id("next-page")
    notice = page.get_by_test_id("update-notice")
    forward.click()
    expect(rows).to_have_count(5)
    saved = rows.all_text_contents()
    state = fixture.state
    student = state.get_student_password_credential(student_key=f"2026{number:04d}", course_key=pilot.COURSE)
    api = fixture.services[pilot.COURSE]
    data = fixture.source.path.read_bytes()

    def submit(assignment):
        token = accept_assignment(api, student, assignment)
        reply = api.submit_bundle(token, f"page-review-{width}-{assignment}", assignment, BytesIO(data), len(data))
        state.transition_bundle_submission(reply["submission"]["submission_id"], "queued")
        with page.expect_response(lambda res: "progress_only=1" in res.url and "assignment_id=qa_feedback" in res.url) as ping:
            page.get_by_test_id("refresh-results").click()
        assert ping.value.status == 200

    submit("qa_urgent")
    expect(page.get_by_test_id("refresh-results")).to_be_enabled()
    expect(notice).to_have_count(0)
    assert rows.all_text_contents() == saved
    previous.click()
    expect(rows).to_have_count(20)
    forward.click()
    expect(rows).to_have_count(5)
    assert rows.all_text_contents() == saved
    submit("qa_feedback")
    expect(notice).to_be_visible()
    expect(previous).to_be_disabled()
    notice.get_by_role("button", name="최신 결과 반영").click()
    expect(rows).to_have_count(20)
    expect(rows.first).to_contain_text(f"2026{number:04d}")
    expect(notice).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    return dict(width=width, other_kept_page=True, selected_required_refresh=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--next-port", required=True, type=int)
    args = parser.parse_args()
    if not __debug__ or not 1024 <= args.next_port <= 65535:
        parser.error("Enable assertions and use a non-privileged local port")
    args.output.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="ag-admin-nav-") as root, sync_playwright() as pw:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        origin = pilot.WEB_ORIGIN = pilot.API_ORIGIN = f"http://127.0.0.1:{port}"
        upstream = pw.request.new_context(base_url=f"http://127.0.0.1:{args.next_port}")
        assert upstream.get("/app/healthz", max_redirects=0).json()["service"] == "autograde-instructor-web"
        fixture = pilot.PilotFixture(Path(root))
        seed(fixture, scenario="roles")
        fixture.identities.create("pilotadmin", "시험 기관 관리자", "admin", pilot.PASSWORD)
        fixture.instructor.operations = OperationsService(fixture.instructor.assignments.paths, cache_seconds=0)
        checks, errors = [], []

        def proxy(route):
            req = route.request
            if not req.url.startswith(origin + "/") or req.method != "GET":
                errors.append((req.method, urlsplit(req.url).path))
                return route.abort()
            if urlsplit(req.url).path.startswith("/app"):
                return route.fulfill(response=upstream.get(req.url[len(origin):], max_redirects=0))
            route.continue_()

        with pilot.serving(fixture.portal, origin, port), pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            with browser.new_context(locale="ko-KR", service_workers="block", http_credentials={
                "origin": origin, "username": "pilotadmin", "password": pilot.PASSWORD,
            }) as client:
                client.route("**/*", proxy)
                page = client.new_page()
                page.set_default_timeout(8000)
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                links = page.locator(".ag-primary a")
                for width in (1920, 1366, 1101, 1100, 768, 640, 375, 320):
                    page.set_viewport_size(dict(width=width, height=920))
                    page.emulate_media(color_scheme="dark" if width < 600 else "light")
                    page.goto(origin + "/app?course_key=come2201&assignment_id=qa_feedback")
                    expect(page.get_by_test_id("result-row").first).to_be_visible()
                    selection = page.get_by_test_id("assignment-selection")
                    expect(selection).to_be_visible()
                    expect(selection).to_contain_text("과제 03 · 반복자 실습")
                    expect(selection).not_to_contain_text("qa_feedback")
                    expect(page.get_by_test_id("assignment-select")).to_have_value("qa_feedback")
                    download = page.get_by_test_id("assignment-downloads")
                    expect(download).to_be_visible()
                    measurement = page.get_by_test_id("filter-scope").evaluate("""panel => {
                      const box = key => {
                        const r = document.querySelector('[data-testid="'+key+'"]').getBoundingClientRect();
                        return {x:r.x,y:r.y,w:r.width,h:r.height};
                      };
                      return {reset:box('reset-filters'), download:box('assignment-downloads'),
                              field:box('assignment-select'), search:box('student-search'), apply:box('apply-filters')};
                    }""")
                    for a, b in (("reset", "download"), ("search", "apply")):
                        first, second = measurement[a], measurement[b]
                        assert min(first["h"], second["h"]) >= 44
                        if abs(first["y"] - second["y"]) <= 1:
                            assert abs(first["h"] - second["h"]) <= 1
                            assert second["x"] >= first["x"] + first["w"] + 7
                        else:
                            assert second["y"] >= first["y"] + first["h"] + 7
                            assert abs(first["x"] - second["x"]) <= 1
                    if width < 768:
                        assert abs(measurement["field"]["x"] - measurement["reset"]["x"]) <= 1
                    if width in (1366, 375):
                        page.get_by_test_id("filter-scope").screenshot(path=args.output / f"filters-{width}.png")
                        page.evaluate("scrollTo(0,0)")
                    for step, target in enumerate([PRIMARY[1], PRIMARY[2], PRIMARY[0], None]):
                        expect(links).to_have_count(3)
                        assert links.evaluate_all("els=>els.map(a=>a.getAttribute('href'))") == PRIMARY
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (width, step)
                        for link in links.all():
                            expect(link).to_be_visible()
                        if step == 0 and width in (1366, 375):
                            page.screenshot(path=args.output / f"admin-{width}.png", animations="disabled")
                        if target:
                            with page.expect_response(lambda r: r.url == origin + target and r.request.is_navigation_request()) as response:
                                page.locator(f'.ag-primary a[href="{target}"]').click()
                            assert response.value.status == 200, (width, target, response.value.status)
                            expect(page).to_have_url(origin + target)
                    checks.append({"width": width, "opened": PRIMARY, "controls": measurement, "ok": True})
                paging = [check_pagination(page, fixture, origin, width, student)
                          for width, student in ((1366, 2), (375, 3))]
            assert not errors, errors
            report = dict(synthetic=True, chrome=browser.version, checks=checks, paging=paging)
        upstream.dispose()
    (args.output / "check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
