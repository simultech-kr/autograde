"""Exercise a private, ungraded Python draft in a disposable HTTPS classroom.

Use the same --classroom-nginx, --classroom-next, --classroom-http-server,
--isolated-grading-image and --python-editor-browser options as test_bicycle_portal.
"""

import base64
import re
import shutil
from urllib.parse import parse_qs

import pytest

from python_web_classroom import _seat_login
from test_bicycle_portal import AFTER, BEFORE, KEY, TITLE, WORKSHOP, _prepare
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, _stock_lab


def _encode(code):
    return base64.urlsafe_b64encode(code.encode()).rstrip(b"=").decode()


def _panel_action(page, endpoint, action, *, confirm=False, expected=200):
    """Perform only visible UI actions. Never log the POST body or CSRF."""
    control = page.get_by_test_id
    click = control("practice-draft-" + action)
    if confirm:
        click.click()
        click = control("practice-draft-confirm")
    verb = "status" if action in {"open", "refresh"} else action

    def requested(response):
        return response.url == endpoint and parse_qs(response.request.post_data).get("action") == [verb]

    with page.expect_response(requested) as exchange:
        click.click()
    response = exchange.value
    assert response.status == expected
    assert "no-store" in response.headers["cache-control"]
    body = response.json()
    if expected == 409:
        assert body["error"]["code"] == "draft_changed"
        return
    result = body["result"]
    assert ("source" in result) == (verb == "restore")
    return result


def _private_storage(page):
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
    assert page.evaluate("!JSON.stringify([location.href, history.state]).includes('draft-sentinel')")


def test_python_practice_draft(classroom_tls, faculty, request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Provide a browser with --python-editor-browser")
    from playwright.sync_api import expect, sync_playwright

    _, _, session, _, _ = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", origin)
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    starter = (WORKSHOP / "starter/main.py").read_text(encoding="utf-8")
    saved = (WORKSHOP / "instructor/partial.py").read_text(encoding="utf-8") + "# draft-sentinel · 연습 중\n"
    local_edit = saved + "# 이 탭에서만 수정\n"
    updated = saved.replace(BEFORE, AFTER)
    assert updated != saved
    events, errors = [], []

    with sync_playwright() as pw, pw.chromium.launch(channel=channel, chromium_sandbox=True) as browser:
        def profile():
            ctx = browser.new_context(locale="ko-KR", ignore_https_errors=True, service_workers="block",
                                      viewport={"width": 1366, "height": 850})
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script"))
            ctx.on("response", lambda response: errors.append(response.status) if response.status >= 500 else None)
            ctx.set_default_timeout(15000)
            return ctx.new_page()

        teacher = profile()
        link, assignment = _prepare(teacher, origin, course, faculty[2], tmp_path, combined=True)
        detail = f"{origin}/student/api/course/{course}/assignments/{assignment}"
        endpoint = detail + "/practice-draft"

        def audit(req):
            if req.url == detail + "/submissions":
                errors.append("official receipt requested")
            if req.url == endpoint:
                fields = parse_qs(req.post_data or "", strict_parsing=True)
                action = fields.get("action", [""])[0]
                if req.method != "POST" or ("source" in fields) != (action == "save"):
                    errors.append("unrequested code transfer")
                events.append(action)

        def assignment_card(page, version):
            card = page.locator(f'article[data-assignment="{assignment}"]')
            expect(card).to_contain_text(TITLE)
            expect(card.get_by_test_id("practice-draft-available")).to_have_count(1 if version else 0)
            # Independently inspect the authenticated course projection, including
            # version metadata. Never use it to populate the editor.
            result = page.request.get(detail).json()["result"]
            overview = result["overview"]
            assert not overview["latest"] and not overview["history"]
            item, = overview["assignments"]
            assert item["practice_zip"] and item["assignment_id"] == assignment
            saved_meta = item["practice_draft"]
            if version:
                assert set(saved_meta) == {"version", "saved_at"}
                assert saved_meta["version"] == version
            else:
                assert saved_meta is None
            assert "draft-sentinel" not in str(overview) and _encode(saved) not in str(overview)
            _private_storage(page)

        def student(key, version):
            page = profile()
            page.on("request", audit)
            page.on("dialog", lambda dialog: dialog.accept() if dialog.type == "beforeunload" else dialog.dismiss())
            assert page.goto(link).ok
            _seat_login(page, key, pins[key])
            assignment_card(page, version)
            page.get_by_test_id("practice-open").click()
            expect(page.get_by_test_id("practice-editor-code")).to_have_value(starter)
            return page

        initial = student(KEY, None)
        get = initial.get_by_test_id
        get("practice-editor-code").fill(saved)
        get("practice-editor-custom").click()
        get("practice-editor-input").fill("local input only")
        assert not events
        assert _panel_action(initial, endpoint, "open")["practice_draft"] is None
        assert events == ["status"]
        version = _panel_action(initial, endpoint, "save")["practice_draft"]["version"]
        expect(get("practice-draft-status")).to_be_visible()
        get("practice-editor").screenshot(path=tmp_path / "draft-saved.png")
        _private_storage(initial)
        # Refresh discards the in-memory edit. The assignment exposes metadata
        # only and must neither fetch the saved text nor replay the write.
        assert initial.reload().ok
        assignment_card(initial, version)
        assert events == ["status", "save"]
        initial.context.close()

        peer = student("990002", None)
        assert _panel_action(peer, endpoint, "open")["practice_draft"] is None
        expect(peer.get_by_test_id("practice-draft-restore")).not_to_be_visible()
        assert "draft-sentinel" not in peer.content()
        peer.context.close()

        current = student(KEY, version)
        get = current.get_by_test_id
        editor = get("practice-editor-code")
        snapshot = _panel_action(current, endpoint, "open")
        assert snapshot["practice_draft"]["version"] == version
        get("practice-draft-restore").click()
        expect(get("practice-draft-confirm")).to_have_text("임시본으로 바꾸기")
        get("practice-editor").screenshot(path=tmp_path / "draft-restore.png")
        get("practice-draft-cancel").click()
        expect(editor).to_have_value(starter)
        assert events == ["status", "save", "status", "status"]
        restored = _panel_action(current, endpoint, "restore", confirm=True)
        assert restored["source"] == _encode(saved)
        expect(editor).to_have_value(saved)
        get("practice-draft-close").click()
        _private_storage(current)

        # Student logins replace earlier sessions. Model an overlapping write
        # from a second tab sharing the *same* authenticated browser session.
        editor.fill(local_edit)
        snapshot = _panel_action(current, endpoint, "open")
        assert snapshot["practice_draft"]["version"] == version
        account = current.request.get(detail).json()["result"]
        concurrent = current.request.post(endpoint, headers={"Origin": origin}, max_redirects=0, form={
            "csrf": account["csrf"], "action": "save", "version": version,
            "revision": snapshot["revision"], "source": _encode(updated),
        })
        assert concurrent.status == 200
        latest = concurrent.json()["result"]["practice_draft"]["version"]
        assert version != latest
        _panel_action(current, endpoint, "save", confirm=True, expected=409)
        expect(get("practice-draft-error")).to_be_visible()
        expect(editor).to_have_value(local_edit)
        get("practice-editor").screenshot(path=tmp_path / "draft-conflict.png")
        assert _panel_action(current, endpoint, "refresh")["practice_draft"]["version"] == latest
        expect(editor).to_have_value(local_edit)
        _panel_action(current, endpoint, "restore", confirm=True)
        expect(editor).to_have_value(updated)

        # The server commits the write, but the browser loses its response.
        # Only the student may reconcile the status. Replaying the write
        # could silently replace later work or consume an obsolete version.
        after_disconnect = updated + "# 응답을 받지 못해도 저장한 내용\n"
        get("practice-draft-close").click()
        editor.fill(after_disconnect)
        assert _panel_action(current, endpoint, "open")["practice_draft"]["version"] == latest
        committed = []

        def drop_ack(route):
            assert parse_qs(route.request.post_data)["action"] == ["save"]
            response = route.fetch(max_redirects=0)
            assert response.status == 200
            committed.append(response.json()["result"]["practice_draft"]["version"])
            response.dispose()
            route.abort("connectionreset")

        current.route(endpoint, drop_ack, times=1)
        get("practice-draft-save").click()
        get("practice-draft-confirm").click()
        expect(get("practice-draft-error")).to_contain_text("서버 응답을 확인하지 못했습니다")
        expect(editor).to_have_value(after_disconnect)
        expect(get("practice-draft-save")).to_have_count(0)
        refreshed = _panel_action(current, endpoint, "refresh")["practice_draft"]["version"]
        assert committed == [refreshed] and refreshed != latest
        recovered = _panel_action(current, endpoint, "restore", confirm=True)
        assert recovered["source"] == _encode(after_disconnect)
        assert _panel_action(current, endpoint, "delete", confirm=True)["practice_draft"] is None
        expect(editor).to_have_value(after_disconnect)
        _private_storage(current)
        assert current.reload().ok
        assignment_card(current, None)
        assert events == ["status", "save", "status", "status", "restore",
                          "status", "save", "status", "restore",
                          "status", "save", "status", "restore", "delete"]

        teacher.bring_to_front()
        teacher.get_by_role("link", name="이 과제의 제출·미제출 명단", exact=True).click()
        rows = teacher.get_by_test_id("result-row")
        expect(rows).to_have_count(len(pins))
        for key in pins:
            expect(rows.filter(has_text=key)).to_contain_text("미제출")
        assert not errors, errors
        print("PASS · private draft, explicit save/restore, seat handoff, conflict, lost response, delete, no submissions")
