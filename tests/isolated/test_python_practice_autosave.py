"""Opt-in autosave in the disposable, synthetic HTTPS Python classroom.

Use the same --classroom-nginx, --classroom-next, --classroom-http-server,
--isolated-grading-image and --python-editor-browser options as test_python_practice_draft.
"""
import re
import shutil
from urllib.parse import parse_qs

import pytest

from python_web_classroom import _seat_login
from test_bicycle_portal import AFTER, BEFORE, KEY, WORKSHOP, _prepare
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, _stock_lab
from test_python_practice_draft import _encode, _panel_action, _private_storage


def test_python_practice_autosave(classroom_tls, faculty, request, tmp_path):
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
    code = (WORKSHOP / "instructor/partial.py").read_text(encoding="utf-8") + "# 31분일 때 대여료 확인\n"
    corrected = code.replace(BEFORE, AFTER)
    assert corrected != code
    errors, writes = [], []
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
                errors.append("official submission requested")
            if req.url != endpoint:
                return
            fields = parse_qs(req.post_data or "", strict_parsing=True)
            if req.method != "POST" or ("source" in fields) != (fields.get("action") == ["save"]):
                errors.append("unexpected transfer")
            if fields.get("action") == ["save"]:
                if set(fields) != {"csrf", "revision", "version", "source", "action"}:
                    errors.append("only main.py should be saved")
                # Never include session credentials in assertions or diagnostic output.
                writes.append((fields.get("version"), fields.get("source")))

        def save_after(trigger, *, prior, source, conflict=False):
            count = len(writes)

            def saving(response):
                return (response.url == endpoint and
                        parse_qs(response.request.post_data or "").get("action") == ["save"])

            with page.expect_response(saving) as exchange:
                trigger()
            response = exchange.value
            assert "no-store" in response.headers["cache-control"]
            assert writes[count:] == [([prior], [_encode(source)])]
            if conflict:
                assert response.status == 409 and response.json()["error"]["code"] == "draft_changed"
                expect(status).to_contain_text("중지")
                return
            assert response.status == 200
            result = response.json()["result"]
            assert "source" not in result
            expect(panel).not_to_be_visible()
            expect(status).to_contain_text("자동 저장")
            expect(status).to_contain_text("저장됨")
            return result["practice_draft"]["version"]

        def quiet(expected_writes):
            # A negative assertion must outlast the real editor debounce (about 2 s).
            page.wait_for_timeout(3200)
            assert len(writes) == expected_writes
            assert page.evaluate("!JSON.stringify([location.href, history.state]).includes('31분일 때')")
            _private_storage(page)

        def enable_existing(source, version):
            editor.fill(source)
            snapshot = _panel_action(page, endpoint, "open")
            assert snapshot["practice_draft"]["version"] == version
            before = len(writes)
            get("practice-autosave-enable").click()
            expect(get("practice-draft-confirm")).to_be_visible()
            assert len(writes) == before
            return save_after(get("practice-draft-confirm").click, prior=version, source=source)

        page.on("request", audit)
        page.on("dialog", lambda d: d.accept() if d.type == "beforeunload" else d.dismiss())
        assert page.goto(link).ok
        _seat_login(page, KEY, pins[KEY])
        get("practice-open").click()
        expect(editor).to_have_value(starter)
        editor.fill(code)
        get("practice-editor-custom").click()
        get("practice-editor-input").fill("31")
        quiet(0)
        initial = _panel_action(page, endpoint, "open")
        assert initial["practice_draft"] is None
        expect(get("practice-autosave-enable")).to_be_enabled()
        panel.screenshot(path=tmp_path / "autosave-opt-in.png")
        first = save_after(get("practice-autosave-enable").click, prior="none", source=code)

        def burst():
            editor.fill(code + "# one\n")
            editor.fill(code + "# two\n")
            editor.fill(corrected)

        second = save_after(burst, prior=first, source=corrected)
        assert first != second
        get("practice-editor-input").fill("41")
        quiet(2)
        get("practice-editor").screenshot(path=tmp_path / "autosave-saved.png")

        # Reopening the editor never grants another upload, even in this same tab.
        get("practice-editor-close").click()
        expect(get("practice-editor")).not_to_be_visible()
        get("practice-open").click()
        expect(editor).to_have_value(corrected)
        editor.fill(corrected + "# not persisted\n")
        quiet(2)
        page.emulate_media(color_scheme="dark")
        assert page.reload().ok
        expect(get("practice-draft-available")).to_be_visible()
        expect(page.get_by_role("button", name="밝은 테마")).to_be_visible()
        get("practice-open").click()
        expect(editor).to_have_value(starter)
        assert _panel_action(page, endpoint, "open")["practice_draft"]["version"] == second
        page.set_viewport_size({"width": 375, "height": 810})
        expect(get("practice-draft-restore")).to_be_in_viewport()
        assert panel.evaluate("d => d.scrollWidth <= d.clientWidth")
        panel.screenshot(path=tmp_path / "autosave-mobile.png")
        page.set_viewport_size({"width": 1366, "height": 850})
        restored = _panel_action(page, endpoint, "restore", confirm=True)
        assert restored["source"] == _encode(corrected)
        expect(editor).to_have_value(corrected)
        get("practice-draft-close").click()
        third = enable_existing(corrected + "# approved replacement\n", second)

        get("practice-draft-open").click()
        get("practice-autosave-disable").click()
        if panel.is_visible():
            get("practice-draft-close").click()
        editor.fill(corrected + "# disabled\n")
        quiet(3)
        fourth = enable_existing(corrected + "# enabled again\n", third)
        assert fourth != third

        # Model another tab of the same student writing after the last acknowledgement.
        # Using APIRequestContext here avoids a new login or focus/seat change.
        account = page.request.get(detail).json()["result"]
        newer = corrected + "# kept on server\n"
        concurrent = page.request.post(endpoint, headers={"Origin": origin}, max_redirects=0, form={
            "csrf": account["csrf"], "action": "save", "version": fourth,
            "revision": initial["revision"], "source": _encode(newer),
        })
        assert concurrent.status == 200
        latest = concurrent.json()["result"]["practice_draft"]["version"]
        assert latest != fourth
        unsaved = code + "# 다음 확인 값은 41분\n"
        save_after(lambda: editor.fill(unsaved), prior=fourth, source=unsaved, conflict=True)
        expect(editor).to_have_value(unsaved)
        get("practice-editor").screenshot(path=tmp_path / "autosave-conflict.png")
        editor.fill(unsaved + "# conflict must not retry\n")
        quiet(5)
        assert _panel_action(page, endpoint, "open")["practice_draft"]["version"] == latest
        assert _panel_action(page, endpoint, "restore", confirm=True)["source"] == _encode(newer)
        expect(editor).to_have_value(newer)
        overview = page.request.get(detail).json()["result"]["overview"]
        assert not overview["latest"] and not overview["history"]
        assert "31분일 때" not in str(overview) and _encode(newer) not in str(overview)
        _private_storage(page)
        assert not errors, errors
        print("PASS · explicit autosave, coalesced edits, reload, restore, disable, conflict, no grades")
