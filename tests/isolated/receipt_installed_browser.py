"""Exercise recovery of a real dropped 202 on the disposable .62 installation.

Only the rehearsal's third answer travels through Chrome. The server, grader,
browser application, IDE API, backup and rollback checks are left untouched.
"""
from base64 import urlsafe_b64encode
from contextlib import contextmanager
import re
import runpy
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode

import check_operations_release as operations
import recovered_python_class as recovery


def _admin(owner, expected):
    """One accepted answer must add exactly one receipt, even if the client retries a read."""
    limit = monotonic() + 25
    while True:
        overview = owner.request(operations.BOARD)["overview"]
        assert len(overview["listeners"]) == 2
        if overview["metrics"][4] == ["24시간 접수", f"{expected}건"]:
            break
        assert monotonic() < limit, "The administrative receipt total did not converge"
        sleep(.5)
    panel = owner.request(operations.PANEL).decode()
    breakdown = overview.get("submission_requests", [])
    if breakdown:
        assert [label for label, _ in breakdown] == [
            "대기한 요청", "그중 대기 시간 초과", "대기열이 가득 차 거절", "처리 중 503 응답"]
        assert all(re.fullmatch(r"[0-9,]+건", value) for _, value in breakdown)
    assert ('<div data-ops-submissions hidden>' if not breakdown else '<div data-ops-submissions>') in panel
    assert 'data-ops-group="submission_requests"' in panel
    return bool(breakdown)


def _exercise(portal, owner, student, state, source, report):
    from playwright.sync_api import expect

    course, assignment = state.course, state.assignment
    path = f"/student/api/course/{course}/assignments/{assignment}"
    view = portal.request(path)["result"]
    item, = view["overview"]["assignments"]
    assert view["student_key"] == "990001" and item["web_submission_revision"]
    _admin(owner, 2)
    receipt = {}
    lookup = {}
    posts = []
    lost = delay = None
    destination = portal.server.public_base_url + path + "/submissions"

    def intercept(route):
        nonlocal lost, delay
        request = route.request
        assert request.method == "POST" and request.url == destination
        fields = parse_qs(request.post_data or "", keep_blank_values=True, strict_parsing=True)
        posts.append(set(fields))
        if len(posts) == 1:
            # Never forward a second answer, or anything other than the expected synthetic file.
            assert posts[0] == {"csrf", "revision", "source", "request_id"}
            assert fields["csrf"] == [view["csrf"]] and fields["revision"] == [item["web_submission_revision"]]
            assert fields["source"] == [urlsafe_b64encode(source).decode().rstrip("=")]
            assert len(fields["request_id"]) == 1 and re.fullmatch("[0-9a-f]{32}", fields["request_id"][0])
            lookup.update(action=["lookup"], csrf=fields["csrf"], request_id=fields["request_id"])
            response = route.fetch(max_redirects=0)
            try:
                assert response.status == 202
                receipt.update(response.json()["result"])
                assert not receipt["replayed"] and receipt["assignment_id"] == assignment
                assert receipt["submission_id"] not in (state.first, state.final)
            finally:
                response.dispose()
            lost = monotonic()
            route.abort("connectionreset")
            return
        if len(posts) != 2 or fields != lookup or lost is None:
            route.abort()
            raise AssertionError("Unexpected submission or extra receipt lookup")
        delay = monotonic() - lost
        response = route.fetch(max_redirects=0)
        try:
            assert response.status == 200 and response.json()["result"] == dict(receipt, replayed=True)
            route.fulfill(response=response)
        finally:
            response.dispose()

    # page_for permits only local HTTPS, serves the installed Next build and
    # uses a disposable Chrome context. Only the exact submission URL above
    # gets a page-level handler ahead of its normal allowlist.
    with operations.page_for(portal) as page:
        page.set_viewport_size(dict(width=375, height=850))
        page.emulate_media(color_scheme="dark", reduced_motion="reduce")
        page.route(destination, intercept)
        dismiss = page.get_by_role("button", name="나중에 선택하고 닫기")
        page.add_locator_handler(dismiss, lambda: dismiss.click())
        query = urlencode(dict(course_key=course, assignment=assignment))
        assert page.goto("/app/student?" + query).ok
        card = page.locator(f'article[data-assignment="{assignment}"]')
        card.get_by_test_id("web-submission-open").click()
        get = page.get_by_test_id
        get("web-submission-file").set_input_files({"name":"main.py", "mimeType":"text/x-python", "buffer":source})
        expect(get("web-submission-preview")).to_have_text(source.decode())
        expect(get("web-submission-send")).to_be_disabled()
        get("web-submission-confirm").check()
        get("web-submission-send").click()
        expect(get("web-receipt-issue")).to_contain_text("자동으로 조회")
        assert len(posts) == 1 and lost is not None
        sid = receipt["submission_id"]
        progress = get("web-submission-receipt")
        expect(progress).to_have_attribute("data-submission-id", sid)
        expect(progress).to_contain_text("기존 접수번호")
        expect(progress.get_by_role("status")).to_contain_text("60 / 100점", timeout=90_000)
        expect(get("web-receipt-issue")).to_have_count(0)
        scores = page.locator(f'article[data-score-assignment="{assignment}"] dl dd')
        expect(scores).to_have_text(["60 / 100점", "100 / 100점"])
        page.wait_for_timeout(3500)  # Observe a second lookup window without user action.
        assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        assert len(posts) == 2 and delay >= 2
        chrome = page.context.browser.version
    result = student.request(f"/v1/submissions/{sid}/result")["result"]
    assert result["submission_id"] == sid and result["score"] == 60
    assert result["previous_best"]["submission_id"] == state.final and result["previous_best"]["score"] == 100
    visible = _admin(owner, 3)
    report.update(chrome=chrome, width=375, theme="dark", dropped_response=202, source_posts=1, lookup_posts=1,
                  lookup_ms=round(delay*1000), same_receipt=True, current=60, previous_best=100,
                  local_storage_empty=True, ide_result_verified=True, admin_receipts=[2, 3],
                  admin_diagnostics_checked=True, submission_breakdown_visible=visible)
    return sid, result


@contextmanager
def submit_via_browser(state, web, report):
    """Select Chrome in this run of the pinned recovery test, keeping all its assertions."""
    operations.accounts._origin(web)
    assert not report and isinstance(state, recovery.TrialClass)
    clients = []

    def scenario(path):
        assert path == str(recovery.ROOT / "scripts/demo_python_class.py")
        demo = runpy.run_path(path)

        def browser(server):
            assert server is web and len(clients) < 2
            client = demo["Browser"](server)
            clients.append(client)
            return client

        def submit(student, assignment, bundles, source):
            owner, portal = clients
            assert not report and assignment == state.assignment
            sample = recovery.ROOT / "src/autograde/workshops/python_bicycle/instructor/partial.py"
            assert source == sample.read_bytes() + b"\n# after recovery\n"
            return _exercise(portal, owner, student, state, source, report)

        return dict(demo, Browser=browser, submit=submit)

    # The frozen recovery driver is also issued as an independent QA package.
    # Replace its *local* script loader, never the process-global runpy API.
    with patch.object(recovery, "runpy", SimpleNamespace(run_path=scenario)):
        yield
    assert report.get("same_receipt") and report["admin_receipts"] == [2, 3]
