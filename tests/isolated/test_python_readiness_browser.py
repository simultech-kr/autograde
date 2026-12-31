"""Exercise a real pinned grader through the admin button without a student account."""
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import threading
from types import SimpleNamespace

import pytest


def test_admin_checks_both_answers_before_first_lesson(request, tmp_path, monkeypatch, isolated_image, isolated_runtime):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import expect, sync_playwright

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from check_readiness_fixture import build_fixture, create_server, ClassroomReadiness, health_server

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    facade = build_fixture(tmp_path.resolve(), origin)
    ops = facade.instructor.operations
    ops.workers = [SimpleNamespace(healthy=True)]
    (ops.paths.root / ".operations/backup-status.json").write_text(json.dumps(
        dict(status="verified", last_success_at=datetime.now(timezone.utc).isoformat())))
    health, health_thread = health_server()
    try:
        public = f"http://127.0.0.1:{health.server_port}"
        export_cache = ops.paths.cache / "instructor-submission-downloads"
        ops.readiness = ClassroomReadiness(public_api_url=public, public_web_url=public,
                                            next_port=health.server_port, grading_runtime=isolated_runtime,
                                            export_cache=export_cache)
        worker = SimpleNamespace(healthy=True, python_enabled=True, grading_runtime=isolated_runtime,
                                 runner_image=isolated_image)
        ops.readiness.register_validation_worker(worker, runner_image=isolated_image)
        server = create_server(("127.0.0.1", port), facade, public_base_url=origin)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel=channel, headless=True)
                try:
                    page = browser.new_page(locale="ko-KR", viewport={"width": 375, "height": 820},
                                            color_scheme="dark", service_workers="block")
                    errors, posts = [], []
                    page.on("pageerror", lambda _: errors.append("script"))
                    page.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
                    page.route("**/*", lambda route: route.continue_() if
                               route.request.url.startswith(origin + "/") else route.abort())
                    assert page.goto(origin + "/student/fixture-login").ok
                    probe = page.get_by_role("checkbox", name="Python 3.12 예제 채점 포함")
                    expect(probe).not_to_be_checked()
                    panel = page.locator("[data-readiness-panel]")
                    expect(panel).to_have_attribute("data-readiness-state", "not_checked")
                    exports = panel.get_by_role("article", name="제출물 내보내기")
                    expect(exports).to_have_attribute("data-readiness-state", "unknown")
                    probe.check()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    panel.locator("[data-readiness-submit]").click()
                    expect(panel).to_have_attribute("data-readiness-state", "checking")
                    expect(exports).to_have_attribute("data-readiness-state", "checking")
                    exports.locator("summary").press("Enter")
                    expect(panel).to_have_attribute("data-readiness-state", "ready", timeout=75000)
                    expect(exports).to_have_attribute("data-readiness-state", "ok")
                    expect(exports.locator("details")).to_have_js_property("open", True)
                    expect(exports).not_to_contain_text(str(ops.paths.root))
                    card = panel.locator('[data-readiness-card="validation"]')
                    expect(card).to_contain_text("정답 100점, 오답 0점")
                    card.locator("summary").click()
                    expect(card).to_contain_text("답안별 테스트 5개")
                    expect(probe).not_to_be_checked()
                    for width, scheme in ((375, "dark"), (1366, "light")):
                        page.set_viewport_size({"width": width, "height": 820})
                        page.emulate_media(color_scheme=scheme)
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        assert panel.evaluate("(el) => el.scrollWidth <= el.clientWidth")
                        assert exports.evaluate("(el) => el.scrollWidth <= el.clientWidth")
                    assert not errors and posts == [origin + "/instructor/operations/readiness"]
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)
    finally:
        health.shutdown()
        health.server_close()
        health_thread.join(5)
