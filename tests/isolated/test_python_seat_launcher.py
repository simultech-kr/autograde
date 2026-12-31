"""Two synthetic learners, same local seat, real Chrome exits without a portal logout."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import pytest

from seat_browser import certificate_flag

from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, _stock_lab


def _connect(pw, marker, proc):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline and proc.poll() is None:
        if marker.is_file():
            lines = marker.read_text().splitlines()
            if lines and lines[0].isdigit():
                port = int(lines[0])
                assert 0 < port <= 65535
                return pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}", timeout=15_000)
        time.sleep(0.1)
    pytest.fail("The disposable Chrome profile did not open its test endpoint")


def _welcome(browser, cdp, url):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        # Pump Playwright while the new profile opens and start.html refreshes.
        cdp.send("Target.getTargets")
        for ctx in browser.contexts:
            for page in ctx.pages:
                if page.url == url and page.locator("#enter").is_visible():
                    return page
        time.sleep(0.1)
    pytest.fail("No ready student welcome page in the disposable browser")


@contextmanager
def _launch(pw, launcher, monkeypatch, origin, home, chrome, proxy):
    from playwright.sync_api import Error, expect

    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin)
    slot = home / ".autograde-seat-session"
    assert not slot.exists()
    started = []

    def start(command):
        # Only this disposable, loopback-only fixture may override TLS or enable CDP.
        assert "--incognito" in command
        assert not any(opt.startswith(("--remote-debugging", "--ignore-certificate")) for opt in command)
        profile, = [Path(arg.split("=", 1)[1]) for arg in command if arg.startswith("--user-data-dir=")]
        assert profile.resolve(strict=True).is_relative_to(slot)
        welcome = (profile.parent / "start.html").as_uri()
        assert welcome in command
        proc = subprocess.Popen([command[0], "--headless=new", certificate_flag(proxy, origin),
                                 "--remote-debugging-port=0", *command[1:]],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        started.append((proc, profile / "DevToolsActivePort", welcome))
        return proc

    monkeypatch.setattr(launcher, "start", start)
    with ThreadPoolExecutor(max_workers=1) as worker:
        result = worker.submit(launcher.run, origin, home, chrome)
        try:
            until = time.monotonic() + 10
            while not started and not result.done() and time.monotonic() < until:
                time.sleep(0.05)
            if not started:
                pytest.fail(f"Chrome was not started (launcher status {result.result(timeout=1)})")
            (proc, marker, welcome), = started
            browser = _connect(pw, marker, proc)
            cdp = browser.new_browser_cdp_session()
            page = _welcome(browser, cdp, welcome)
            page.context.set_default_timeout(20_000)
            page.context.route("**/*", lambda route: route.continue_()
                               if route.request.url.startswith(origin + "/") else route.abort())
            enter = page.locator("#enter")
            expect(enter).to_have_attribute("href", origin + "/app/student")
            enter.click()
            expect(page.locator("form input[name=student_key]")).to_be_visible()
            yield page
            try:
                cdp.send("Browser.close")
            except Error:
                # Chrome can close the transport before acknowledging Browser.close.
                if browser.is_connected():
                    raise
            assert result.result(timeout=30) == 0
            assert proc.returncode == 0
            assert not slot.exists()
        finally:
            for proc, _, _ in started:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=10)


def test_student_portal_seat_turnover(classroom_tls, request, tmp_path, monkeypatch):
    if sys.version_info < (3, 12):
        pytest.skip("The optional shared-seat launcher requires Python 3.12")
    if request.config.getoption("--python-editor-browser") != "chrome":
        pytest.skip("Use --python-editor-browser=chrome for the shared-seat launcher")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import student_seat
    from playwright.sync_api import expect, sync_playwright
    from python_web_classroom import _grant_browser, _seat_login

    demo, proxy, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin)
    chrome = student_seat.chrome_path()
    home = tmp_path.resolve() / "seat"
    home.mkdir(mode=0o700)
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    assignment = demo["publish"](instructor, base, course, admin)
    api = f"{origin}/student/api/course/{course}/assignments/{assignment}"
    draft = "print('only seat A wrote this')"
    with sync_playwright() as pw:
        with pw.chromium.launch(channel="chrome", args=[certificate_flag(proxy, origin)]) as browser:
            ctx = browser.new_context(service_workers="block", locale="ko-KR")
            ctx.route("**/*", lambda route: route.continue_()
                      if route.request.url.startswith(origin + "/") else route.abort())
            name, value = instructor.cookie.split("=", 1)
            ctx.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
            teacher = ctx.new_page()
            assert teacher.goto(origin + base + "/assignments/" + assignment).ok
            _grant_browser(teacher, tmp_path)
            handoff = teacher.locator("[data-handoff-url]").input_value()
            assert handoff.startswith(origin + "/app/student")

        for key in ("990002", "990003"):
            with _launch(pw, student_seat, monkeypatch, origin, home, chrome, proxy) as page:
                assert page.goto(handoff).ok
                expect(page.locator("form input[name=student_key]")).to_be_visible()
                assert page.evaluate("async url => (await fetch(url)).status", api) == 401
                assert "990002" not in page.locator("body").inner_text()
                _seat_login(page, key, pins[key])
                practice = page.get_by_test_id("practice-open")
                expect(practice).to_be_visible()
                assert page.reload().ok
                expect(practice).to_be_visible()
                assert page.evaluate("async url => (await (await fetch(url)).json()).result.student_key", api) == key
                practice.click()
                editor = page.get_by_test_id("practice-editor-code")
                expect(editor).to_be_visible(timeout=45_000)
                if key == "990002":
                    starter = editor.input_value()
                    assert starter and draft not in starter
                    editor.fill(draft)
                    expect(editor).to_have_value(draft)
                else:
                    expect(editor).to_have_value(starter)
                    assert "990002" not in page.locator("body").inner_text()
                # No logout, cookie clearing, profile deletion or clock changes here.
