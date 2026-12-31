"""Opt-in browser test for rate-limited saves on a disposable HTTPS class.

Run with the same five options as test_python_practice_autosave.py. The local
Nginx limiter is actually exhausted. There is no mocked browser response, clock,
account, CSRF check, version check or store. This tests recovery, not capacity.
"""
import json
import re
import secrets
import shutil
from urllib.parse import parse_qs

import pytest

import classroom_https
from python_web_classroom import _seat_login
from test_bicycle_portal import KEY, WORKSHOP, _prepare
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, _stock_lab
from test_python_practice_draft import _encode, _panel_action, _private_storage

LIMIT_HEADER = "X-Autograde-Test-Draft"


@pytest.fixture(autouse=True)
def _private_limit(monkeypatch):
    """Change just the key and capacity in this test's private Nginx instance.

    Give each scenario an isolated one-request bucket. A real status POST
    consumes its allowance. Removing the test header ends the overload.
    """
    render = classroom_https.render_installation

    def throttled(*args, **kwargs):
        files = render(*args, **kwargs)
        config, zones = re.subn(
            r"limit_req_zone \$binary_remote_addr (zone=portal_drafts:\w+) rate=\d+r/s;",
            r"limit_req_zone $http_x_autograde_test_draft \1 rate=1r/m;", files["config/nginx.conf"])
        config, limits = re.subn(
            r"limit_req zone=portal_drafts [^;]+;", "limit_req zone=portal_drafts;", config)
        assert zones == limits == 1
        return {**files, "config/nginx.conf": config}

    monkeypatch.setattr(classroom_https, "render_installation", throttled)


def test_python_practice_autosave_limits(classroom_tls, faculty, request, tmp_path):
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
    sentinel = "무료 시간에서 1분이 지났을 때"
    base = starter + f"# {sentinel}\n"
    errors, events, retry_delays = [], [], []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel, chromium_sandbox=True) as browser:
        def profile():
            ctx = browser.new_context(locale="ko-KR", ignore_https_errors=True, service_workers="block",
                                      viewport={"width": 1366, "height": 850})
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            ctx.set_default_timeout(15000)
            return ctx.new_page()

        teacher = profile()
        link, assignment = _prepare(teacher, origin, course, faculty[2], tmp_path, combined=True)
        detail = f"{origin}/student/api/course/{course}/assignments/{assignment}"
        endpoint = detail + "/practice-draft"
        page = profile()
        get = page.get_by_test_id
        editor = get("practice-editor-code")
        status = get("practice-autosave-status")
        panel = get("practice-draft-panel")

        def audit(req):
            if req.url == detail + "/submissions":
                errors.append("unexpected official submission")
            if req.url == endpoint:
                fields = parse_qs(req.post_data or "", strict_parsing=True)
                verb = fields["action"][0]
                if req.method != "POST" or ("source" in fields) != (verb == "save"):
                    errors.append("unexpected draft transfer")
                # Never record the source, cookies or CSRF credentials.
                events.append(verb)

        page.on("request", audit)
        page.on("dialog", lambda d: d.accept() if d.type == "beforeunload" else d.dismiss())
        # The portal takes the system preference at mount, then uses its own toggle.
        page.emulate_media(color_scheme="dark")
        assert page.goto(link).ok
        _seat_login(page, KEY, pins[KEY])
        expect(page.get_by_role("button", name="밝은 테마")).to_be_visible()
        get("practice-open").click()
        expect(editor).to_have_value(starter)
        editor.fill(base)
        initial = _panel_action(page, endpoint, "open")
        assert initial["practice_draft"] is None
        account = page.request.get(detail).json()["result"]

        def direct(action, *, headers=None, **form):
            # A second connection in the same session. No synthetic success response.
            result = page.request.post(endpoint, max_redirects=0, headers={"Origin": origin, **(headers or {})},
                                       form=dict(action=action, csrf=account["csrf"],
                                                 revision=initial["revision"], **form))
            assert result.status == 200
            return result.json()["result"]

        def block():
            headers = {LIMIT_HEADER: secrets.token_hex(12)}
            direct("status", headers=headers)
            page.set_extra_http_headers(headers)

        def unblock():
            page.set_extra_http_headers({})

        def exchange(trigger, expected, *, action="save", prior=None, source=None):
            count = len(events)
            with page.expect_response(endpoint) as pending:
                trigger()
            response = pending.value
            assert response.status == expected and events[count:] == [action]
            assert "no-store" in response.headers["cache-control"]
            fields = parse_qs(response.request.post_data, strict_parsing=True)
            if source is not None:
                assert fields.get("source") == [_encode(source)]
            if prior is not None:
                assert fields.get("version") == [prior]
            if expected == 429:
                assert response.headers["retry-after"] == "2"
                assert response.json()["error"]["code"] == "rate_limited"
            elif expected == 409:
                assert response.json()["error"]["code"] == "draft_changed"
            return response

        def opt_in(source, version):
            if version:
                editor.fill(source)
                snapshot = _panel_action(page, endpoint, "open")
                assert snapshot["practice_draft"]["version"] == version
                get("practice-autosave-enable").click()
            button = "practice-draft-confirm" if version else "practice-autosave-enable"
            ack = exchange(get(button).click, 200, prior=version or "none", source=source)
            expect(status).to_contain_text("저장됨")
            return ack.json()["result"]["practice_draft"]["version"]

        def delayed(version, source):
            block()
            denial = exchange(lambda: editor.fill(source), 429, prior=version, source=source)
            expect(status).to_contain_text("자동 저장 대기")
            expect(status).to_contain_text("다시 시도")
            expect(editor).to_have_value(source)
            return denial

        def retry(denial, outcome, version, source):
            response = exchange(lambda: None, outcome, prior=version, source=source)
            elapsed = response.request.timing["startTime"] - denial.request.timing["startTime"]
            # Compare real browser request start times, not delivery to the Python test.
            assert 1990 <= elapsed < 10000
            retry_delays.append(round(elapsed))
            return response

        def quiet():
            count = len(events)
            page.wait_for_timeout(3300)  # Exceeds the two-second Retry-After plus jitter.
            assert len(events) == count
            _private_storage(page)
            assert sentinel not in page.evaluate("JSON.stringify([location.href, history.state])")

        # A newer edit during the cooldown must replace the pending payload.
        first = opt_in(base, None)
        denial = delayed(first, base + "# 대여 시간 31분\n")
        newer = base + "# 대여 시간 31분이면 요금은 500원\n"
        editor.fill(newer)
        unblock()
        get("practice-editor").screenshot(path=tmp_path / "autosave-wait.png")
        second = retry(denial, 200, first, newer).json()["result"]["practice_draft"]["version"]
        expect(status).to_contain_text("저장됨")
        assert second != first and direct("restore", version=second)["source"] == _encode(newer)

        # A second rejection ends the retry chain without destroying the buffer.
        held = newer + "# 이 창에서만 편집\n"
        denial = delayed(second, held)
        retry(denial, 429, second, held)
        unblock()
        expect(status).to_contain_text("자동 저장 중지")
        expect(status).to_contain_text("요청이 많아")
        expect(editor).to_have_value(held)
        get("practice-editor").screenshot(path=tmp_path / "autosave-paused.png")
        quiet()
        assert direct("status")["practice_draft"]["version"] == second

        # Explicit status is a POST. It must not auto-repeat when overloaded.
        block()
        exchange(get("practice-draft-open").click, 429, action="status")
        unblock()
        expect(get("practice-draft-error")).to_contain_text("요청이 많아")
        expect(get("practice-draft-refresh")).to_be_disabled()
        before_reopen = len(events)
        get("practice-draft-close").click()
        get("practice-draft-open").click()
        expect(get("practice-draft-refresh")).to_be_disabled()
        expect(get("practice-draft-refresh").get_by_role("timer")).to_be_visible()
        panel.screenshot(path=tmp_path / "autosave-manual.png")
        quiet()
        assert len(events) == before_reopen
        expect(get("practice-draft-refresh")).to_be_enabled()
        assert _panel_action(page, endpoint, "refresh")["practice_draft"]["version"] == second

        # A manual decision never inherits the background autosave retry.
        # Check the actual version after each cooldown and explicit refresh.
        page.set_viewport_size({"width": 375, "height": 810})
        expect(page.locator('[data-theme="dark"]').filter(has=panel)).to_be_visible()
        manual = {"enable": "save", "save": "save", "restore": "restore", "delete": "delete"}
        for intent, verb in manual.items():
            block()
            control = "practice-autosave-enable" if intent == "enable" else "practice-draft-" + intent
            get(control).click()
            exchange(get("practice-draft-confirm").click, 429, action=verb, prior=second,
                     source=held if verb == "save" else None)
            unblock()
            expect(get("practice-draft-error")).to_contain_text("요청이 많아")
            expect(get("practice-draft-refresh")).to_be_disabled()
            expect(get("practice-draft-refresh")).to_be_in_viewport()
            assert panel.evaluate("d => d.scrollWidth <= d.clientWidth")
            if intent == "delete":
                panel.screenshot(path=tmp_path / "autosave-mobile-limit.png")
            quiet()
            expect(editor).to_have_value(held)
            assert _panel_action(page, endpoint, "refresh")["practice_draft"]["version"] == second
            expect(get("practice-autosave-enable")).to_be_visible()
        assert direct("restore", version=second)["source"] == _encode(newer)
        get("practice-draft-close").click()
        page.set_viewport_size({"width": 1366, "height": 850})
        expect(editor).to_have_value(held)

        # Simulate a concurrent edit during an overload. The conditional retry
        # uses the OLD version and cannot replace the other tab's winning code.
        third = opt_in(held, second)
        local = held + "# 동시 수정\n"
        winner = newer + "# 다른 탭의 저장본\n"
        denial = delayed(third, local)
        unblock()
        latest = direct("save", version=third, source=_encode(winner))["practice_draft"]["version"]
        retry(denial, 409, third, local)
        expect(status).to_contain_text("자동 저장 중지")
        expect(editor).to_have_value(local)
        quiet()
        assert latest != third and direct("restore", version=latest)["source"] == _encode(winner)

        # Trigger the same blur/focus events as the portal's seat privacy test.
        # Revalidation retains this student's text, never permission to retry.
        fourth = opt_in(local, latest)
        pending = local + "# 자리 비움\n"
        delayed(fourth, pending)
        count = len(events)
        page.evaluate("window.dispatchEvent(new Event('blur'))")
        unblock()
        expect(get("practice-editor")).to_be_hidden()
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(editor).to_have_value(pending)
        expect(status).to_contain_text("자동 저장 꺼짐")
        quiet()
        assert len(events) == count and direct("status")["practice_draft"]["version"] == fourth

        # Real logout and next login in the very same page and cookie jar.
        fifth = opt_in(pending, fourth)
        delayed(fifth, pending + "# 미저장 상태로 로그아웃\n")
        count = len(events)
        unblock()
        get("practice-editor-close").click()
        get("practice-editor").get_by_role("button", name="그대로 닫기").click()
        expect(get("practice-editor")).to_be_hidden()
        page.get_by_role("button", name="로그아웃", exact=True).click()
        get("confirm-logout").click()
        expect(page.locator("form input[name=student_key]")).to_be_visible()
        assert page.request.get(detail).status == 401
        assert page.goto(link).ok
        _seat_login(page, "990002", pins["990002"])
        get("practice-open").click()
        expect(editor).to_have_value(starter)
        expect(status).to_contain_text("자동 저장 꺼짐")
        quiet()
        assert len(events) == count and sentinel not in page.content()
        assert _panel_action(page, endpoint, "open")["practice_draft"] is None
        overview = page.request.get(detail).json()["result"]["overview"]
        assert not overview["latest"] and not overview["history"]
        assert not errors, errors
        report = dict(retry_delays_ms=retry_delays, retry_after_seconds=2, recovery_latest_edit=True,
                      repeated_limit_stopped=True, explicit_status_required=True, concurrent_write_preserved=True,
                      rejected_manual_actions_without_replay=list(manual), mobile_width=375, theme="dark",
                      blur_cancelled=True, seat_handover_verified=True, official_requests=0,
                      synthetic=True, limited_by="private-nginx", browser=browser.version)
        (tmp_path / "autosave-limits.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print("PASS", json.dumps(report), flush=True)
