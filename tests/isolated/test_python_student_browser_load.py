"""Cold Next.js starts with synthetic classmates sharing one HTTPS client IP."""
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import re
from time import monotonic, sleep
from urllib.parse import urlsplit

import pytest

from python_class_load import _answers, _deadline, _enroll, _setup_seats, _wave
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401


def _category(url):
    path = urlsplit(url).path
    if path.startswith("/app/_next/static/"):
        return "static"
    if path.startswith("/student/api/"):
        action = path.rsplit("/", 1)[-1]
        return action if action in {"bootstrap", "home", "login", "privacy"} else "course"
    return "shell" if path == "/app/student" else "other"


async def _reject_proxy(reader, writer):
    # Never connect to a requested destination or log a request.
    try:
        await asyncio.wait_for(reader.read(4096), 3)
        writer.write(b"HTTP/1.1 403 Forbidden\r\nX-Loopback-Denied: 1\r\n"
                     b"Content-Type: text/plain\r\nContent-Length: 6\r\nConnection: close\r\n\r\ndenied")
        await writer.drain()
    except (TimeoutError, ConnectionError):
        pass
    finally:
        writer.close()


async def _simultaneous(origin, pins, channel, *, title=None):
    from playwright.async_api import async_playwright

    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin)
    counts, transport_errors = Counter(), Counter()
    async with async_playwright() as pw, await asyncio.start_server(_reject_proxy, "127.0.0.1", 0) as deny:
        # Playwright routing pauses even matching local assets for a round trip
        # through the driver, serialising hundreds of otherwise concurrent loads.
        # Let Chromium route the exact classroom origin directly. All other
        # origins get a local rejection. No test traffic is forwarded.
        port = deny.sockets[0].getsockname()[1]
        browser = await pw.chromium.launch(channel=channel, headless=True, args=[
            f"--proxy-server=http://127.0.0.1:{port}",
            f"--proxy-bypass-list=<-loopback>;{origin}",
        ])
        try:
            probe = await browser.new_page()
            try:
                blocked = await probe.goto(origin.replace("https://", "http://") + "/", timeout=5_000)
                assert blocked.status == 403 and blocked.headers.get("x-loopback-denied") == "1"
            finally:
                await probe.close()

            async def seat():
                # Each context has its own cookies and cold browser cache. Trust
                # only the disposable loopback test through this browser context.
                context = await browser.new_context(locale="ko-KR", ignore_https_errors=True,
                                                    service_workers="block")
                page = await context.new_page()

                def record(response):
                    if not response.url.startswith(origin + "/"):
                        counts[("external", 0)] += 1
                    counts[(_category(response.url), response.status)] += 1

                page.on("response", record)
                def failed(request):
                    key = _category(request.url)
                    reason = request.failure or ""
                    counts[(key, 0)] += 1
                    # No URLs or arbitrary browser diagnostics in the log.
                    code = reason if re.fullmatch(r"net::ERR_[A-Z_]{1,50}", reason) else "unknown"
                    transport_errors[(key, code)] += 1

                page.on("requestfailed", failed)
                page.on("pageerror", lambda _: counts.update([("pageerror", 0)]))
                page.set_default_timeout(30_000)
                return page

            pages = await asyncio.gather(*(seat() for _ in pins))
            async def open_form(page):
                await page.goto(origin + "/app/student", wait_until="commit")
                counts[("document", 200)] += 1
                await page.locator("form input[name=student_key]").wait_for()

            async def sign_in(page, student, pin):
                await page.locator("form input[name=student_key]").fill(student)
                await page.locator("form input[name=password]").fill(pin)
                await page.locator("form button").click()
                await page.locator("header").get_by_text(student, exact=True).wait_for()
                counts[("verified", 200)] += 1
                await page.locator("#learning-tasks-heading").wait_for()
                if title:
                    tasks = page.locator('section[aria-labelledby="learning-tasks-heading"]')
                    await tasks.get_by_text(title, exact=True).wait_for()
                else:
                    await page.get_by_text("현재 확인할 공개 실습이 없습니다.", exact=False).wait_for()
                await page.locator("#research-dialog-heading").wait_for()

            async def check_wave(name, actions):
                start = monotonic()
                results = await asyncio.gather(*actions, return_exceptions=True)
                errors = Counter(type(r).__name__ for r in results if isinstance(r, BaseException))
                print("HTTPS browser", name, len(pages) - sum(errors.values()), "/", len(pages),
                      "elapsed", round(monotonic() - start, 3), "errors", dict(errors),
                      "HTTP", dict(sorted(counts.items())), "transport", dict(transport_errors), flush=True)
                # Do not serialize browser errors with selectors, form values,
                # tokens or page contents into the acceptance log.
                if errors:
                    pytest.fail("Incomplete class during " + name, pytrace=False)
                for action in (("bootstrap", "shell") if name == "cold-start" else ("login", "privacy", "home")):
                    assert counts[(action, 200)] == len(pages)
                assert not any(status == 0 or status >= 400 for _, status in counts)
                counts.clear()

            await check_wave("cold-start", [open_form(p) for p in pages])
            await check_wave("course-login", [sign_in(p, *row) for p, row in zip(pages, pins.items(), strict=True)])
        finally:
            await browser.close()


def test_classroom_student_portal_cold_start(classroom_tls, request):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Requires --python-editor-browser and an explicit loopback classroom")
    students = request.config.getoption("--classroom-size")
    assert 20 <= students <= 60
    _, _, session, _, _ = classroom_tls
    web, _, course, _, existing, *_ = session
    pins = _enroll(web.facade.instructor.students, course, students, existing)
    asyncio.run(_simultaneous(web.public_base_url, pins, channel))


def test_next_class_arrives_during_python_grading(classroom_tls, request):
    """One group submits, then another opens the same live assignment on the same server."""
    channel = request.config.getoption("--python-editor-browser")
    if not channel or not request.config.getoption("--classroom-concurrent-login"):
        pytest.skip("Mixed browser load requires Chrome and --classroom-concurrent-login")
    size = request.config.getoption("--classroom-size")
    assert 20 <= size <= 60
    demo, _, session, teacher, base = classroom_tls
    web, api, course, _, existing, admin, _ = session
    assert admin.grading_runtime in {"docker", "podman"}
    deadline = datetime.now(timezone.utc) + timedelta(minutes=3)
    assignment = demo["publish"](teacher, base, course, admin, due_at=deadline.isoformat())
    title = admin.state.get_bundle_assignment(assignment).title
    assert title
    entries = list(_enroll(web.facade.instructor.students, course, 2 * size, existing).items())
    clients, _ = _setup_seats(demo["connect"], web, api, course, assignment, dict(entries[:size]), True)
    answers, _ = _answers(size)
    due = _deadline(admin, course, assignment, final=False)
    with ThreadPoolExecutor(max_workers=1) as pool:
        grading = pool.submit(_wave, admin, assignment, clients, answers, due, ())
        stop = monotonic() + 30
        while True:
            if grading.done():
                grading.result()
                pytest.fail("No overlap with grading")
            with admin.state._connection() as db:
                active = db.execute("SELECT count(*) FROM bundle_submission_requests "
                                    "WHERE assignment_id=? AND state='running'", (assignment,)).fetchone()[0]
            if active:
                break
            assert monotonic() < stop, "First grading job did not start"
            sleep(.1)
        print("HTTPS mixed load: grading active", active, "new arrivals", size, flush=True)
        asyncio.run(_simultaneous(web.public_base_url, dict(entries[size:]), channel, title=title))
        _, report = grading.result()
    assert report["published"] == size and report["score"] == 60
    print("HTTPS mixed load: verified results", size, "receipt", report["https_receipt_seconds"],
          "publication", report["receipt_to_publication_seconds"], flush=True)
    for client in clients:
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))


def test_delayed_login_recovers_with_read_only_status_check(classroom_tls, request):
    """A missing reply can mean either no session or a valid session cookie."""
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Requires --python-editor-browser and an explicit loopback classroom")
    from playwright.sync_api import sync_playwright

    _, _, session, _, _ = classroom_tls
    web, _, _, _, pins, *_ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1" and urlsplit(origin).scheme == "https"
    attempts = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            context = browser.new_context(locale="ko-KR", ignore_https_errors=True, service_workers="block",
                                          viewport={"width": 375, "height": 800})
            context.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            page = context.new_page()
            page.set_default_timeout(12_000)
            username = page.locator("form input[name=student_key]")
            password = page.locator("form input[name=password]")
            submit = page.locator("form button")
            check = page.get_by_role("button", name="로그인 상태 확인", exact=True)

            def lost_response(route):
                attempts.append(route.request.method)
                if len(attempts) == 1:
                    # The first request never reaches the server.
                    route.abort("connectionreset")
                    return
                # The retry really sets the cookie. Simulate a proxy losing
                # the JSON response while the browser still has that cookie.
                response = route.fetch(max_redirects=0)
                assert response.status == 200
                page.get_by_text("로그인 응답을 기다리고 있습니다.", exact=False).wait_for()
                assert username.is_disabled() and password.is_disabled() and submit.is_disabled()
                assert not password.input_value()
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                route.fulfill(response=response, status=504, content_type="text/plain", body="Timeout")

            page.route(origin + "/student/api/login", lost_response)
            # Hold the first anonymous GET before headers. The browser must
            # cancel that read and obtain a usable form from a fresh GET.
            boot = origin + "/student/api/bootstrap"
            reads = []
            page.on("request", lambda req: reads.append(req.method) if req.url == boot else None)
            held = []
            page.route(boot, held.append, times=1)
            page.goto(origin + "/app/student")
            username.fill("990003")
            assert len(held) == 1 and reads == ["GET", "GET"]
            password.fill(pins["990003"])
            submit.click()
            check.click()
            page.get_by_text("로그인이 확인되지 않았습니다.", exact=False).wait_for()
            assert attempts == ["POST"] and username.input_value() == "990003" and not password.input_value()
            password.fill(pins["990003"])
            submit.click()
            check.click()
            page.locator("header").get_by_text("990003", exact=True).wait_for()
            page.locator("#learning-tasks-heading").wait_for()
            assert attempts == ["POST", "POST"]
            assert reads == ["GET"] * 4
        finally:
            browser.close()
