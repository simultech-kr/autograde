"""Read a disposable installed class's real practice ZIP through the Next.js student UI.

Call before attaching HTTP seats to the selected synthetic accounts. A normal
student login invalidates that student's previous web session.
"""
import asyncio
from collections import Counter
from hashlib import sha256
import re
from time import monotonic_ns


PREFIX = 16_384


def exercise(origin, task, pins, practice):
    """Use only the private HTTPS fixture and synthetic institution_capacity._roster accounts."""
    if (not __debug__ or not re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", origin)
            or int(origin.rsplit(":", 1)[1]) > 65535
            or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,95}", task.course)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", task.assignment)
            or not 2 <= len(pins) <= 20
            or not all(re.fullmatch(r"998[0-9]{3}", student) and re.fullmatch(r"[0-9a-f]{24}", pin)
                       for student, pin in pins.items())
            or not (PREFIX < len(practice) < 16 << 20 and practice.startswith(b"PK\x03\x04")
                    and practice[-22:-18] == b"PK\x05\x06")):
        raise ValueError("Expected a synthetic HTTPS class, its private roster and the teacher practice ZIP")
    progress = ["start"]
    try:
        return asyncio.run(_exercise(origin, task, pins, practice, progress))
    except Exception as error:
        # Playwright exceptions can contain selector text, form data and URLs.
        raise RuntimeError(f"Practice UI failed at {progress[0]} ({type(error).__name__})") from None


async def _exercise(origin, task, pins, practice, progress):
    from playwright.async_api import async_playwright, expect

    link = f"{origin}/app/student?course_key={task.course}&assignment={task.assignment}"
    scope = f"{origin}/student/api/course/{task.course}/assignments/{task.assignment}"
    zip_url = scope + "/practice.zip"
    expected = sha256(practice).hexdigest()
    faults = Counter()

    async def seat(student, pin):
        context = await browser.new_context(locale="ko-KR", ignore_https_errors=True,
                                            accept_downloads=True, service_workers="block")
        context.set_default_timeout(25_000)

        async def outside(route):
            faults["external"] += 1
            await route.abort()

        await context.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), outside)
        page = await context.new_page()
        page.on("pageerror", lambda _: faults.update(["script"]))
        page.on("response", lambda r: faults.update(["server"]) if r.status >= 500 else None)
        page.on("request", lambda r: faults.update(["unexpected_write"])
                if r.method == "POST" and r.url.endswith(("/submissions", "/claims")) else None)
        assert (await page.goto(link)).ok
        form = page.locator("form:has(input[name=student_key])")
        await form.locator("input[name=student_key]").fill(student)
        await form.locator("input[name=password]").fill(pin)
        async with page.expect_response(origin + "/student/api/login") as login:
            await form.get_by_role("button", name="로그인", exact=True).click()
        assert (await login.value).status == 200
        await page.get_by_role("button", name="나중에 선택하고 닫기", exact=True).click()
        await page.locator("header").get_by_text(student, exact=True).wait_for()
        card = page.locator(f'article[data-assignment="{task.assignment}"]')
        await expect(card.locator("h3")).to_have_text(re.compile(r"\S"))
        await expect(card.get_by_test_id("practice-download")).to_be_enabled()
        assert await page.evaluate("document.hasFocus() && document.visibilityState === 'visible'")
        return page, card

    async def download(page, card, *, short=False):
        requests, responses, files = [], [], []
        listeners = (("request", requests.append), ("response", responses.append), ("download", files.append))
        for event, listener in listeners:
            page.on(event, listener)
        if short:
            # Inject only the first, short body. The second request must reach
            # the installed service with the browser's own current credentials.
            async def truncate(route):
                await route.fulfill(status=200, body=practice[:PREFIX], headers={
                    "Content-Type": "application/zip", "Content-Length": str(len(practice)),
                    "Cache-Control": "no-store", "X-Practice-Fixture": "short"})
            await page.route(zip_url, truncate, times=1)
        async with page.expect_download(timeout=35_000) as saved:
            await card.get_by_test_id("practice-download").click()
        file = await saved.value
        try:
            assert file.suggested_filename.endswith("-연습.zip") and await file.failure() is None
            path = await file.path()
            assert path.stat().st_size == len(practice) and sha256(path.read_bytes()).hexdigest() == expected
        finally:
            await file.delete()
        await card.get_by_role("status").filter(has_text="브라우저 다운로드 목록을 확인하세요").wait_for()
        for event, listener in listeners:
            page.remove_listener(event, listener)
        calls = [r for r in requests if r.url == zip_url]
        replies = [r for r in responses if r.url == zip_url]
        assert len(files) == 1 and len(calls) == len(replies) and all(r.method == "POST" for r in calls)
        assert len(calls) in ((2,) if short else (1, 2))
        assert all(r.status == 200 and r.headers["content-type"] == "application/zip" for r in replies)
        assert ["x-practice-fixture" in r.headers for r in replies] == ([True, False] if short else [False] * len(calls))
        assert "no-store" in replies[-1].headers["cache-control"]
        return len(calls)

    async def two_short_responses(page, card):
        sent, saved = [], []
        first, last = "a" * 32, "b" * 32

        async def interrupt(route):
            token = last if sent else first
            sent.append(token)
            await route.fulfill(status=200, body=practice[:PREFIX], headers={
                "Content-Type": "application/zip", "Content-Length": str(len(practice)),
                "Cache-Control": "no-store", "X-Request-ID": token})

        page.on("download", saved.append)
        await page.route(zip_url, interrupt, times=2)
        await card.get_by_test_id("practice-download").click()
        notice = card.get_by_role("alert").filter(has_text=last)
        await notice.wait_for()
        assert sent == [first, last] and not saved and first not in await notice.inner_text()
        assert "요청 ID" in await notice.inner_text()

    async def sign_out(page, card):
        async with page.expect_response(origin + "/student/api/logout") as logout:
            await page.get_by_role("button", name="로그아웃", exact=True).click()
            confirm = page.get_by_test_id("confirm-logout")
            await confirm.or_(page.locator("form input[name=student_key]")).first.wait_for()
            if await confirm.is_visible():
                await confirm.click()
        assert (await logout.value).status == 200
        await page.locator("form input[name=student_key]").wait_for()
        assert not await card.count()
        await page.context.close()

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome", headless=True)
        try:
            progress[0] = "synthetic login and assignment"
            ready = await asyncio.gather(*(seat(student, pin) for student, pin in pins.items()))
            progress[0] = "parallel ZIP downloads"
            start = monotonic_ns()
            calls = await asyncio.gather(*(download(*entry) for entry in ready))
            elapsed = (monotonic_ns() - start + 999_999) // 1_000_000
            progress[0] = "two interrupted responses"
            await two_short_responses(*ready[0])
            progress[0] = "short body then real ZIP"
            repeated = await download(*ready[0], short=True)
            assert not await ready[0][1].get_by_role("alert").filter(has_text="b" * 32).count()
            progress[0] = "logout"
            await asyncio.gather(*(sign_out(*entry) for entry in ready))
            progress[0] = "browser checks"
            assert not faults
            return dict(chrome=browser.version, contexts=len(ready), downloads=len(calls),
                        initial_requests=sum(calls), automatic_retries=sum(calls) - len(calls),
                        parallel_elapsed_ms=elapsed, zip_bytes=len(practice), zip_sha256=expected,
                        short_fixture_bytes=PREFIX, recovery_requests=repeated, recovery_downloads=1,
                        twice_interrupted_requests=2, partial_downloads=0, last_id_only=True, notice_cleared=True,
                        signed_out=len(ready), external_requests=0, submissions=0, claims=0, passed=True)
        finally:
            await browser.close()
