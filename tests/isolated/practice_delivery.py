"""Exercise the student download from authenticated local classroom clients and actual Chrome."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import http.client
import re
from threading import Barrier
import time
from urllib.parse import urlencode, urlsplit

import check_practice_build as release
import institution_web_capacity as web
import practice_student_browser
import python_class_load as load


def verified_release(media, edition):
    record = release._saved("final/package.json", release.PACKAGE)
    _, built = release.inputs(media)
    revision = record["source_commit"]
    assert built["candidate_sha256"] == record["candidate_sha256"] and built["chrome_sources"] == 5
    folder = media / ("Autograde-Portal-Review-" + revision[:12]) / "candidate/portal"
    return folder / f"Autograde-Portal-{edition}.zip", record["installers"][edition], revision


def parallel(web_server, endpoint, clients, practice):
    """Do not silently retry or count a busy status as a complete file."""
    origin = urlsplit(web_server.public_base_url)
    assert origin.scheme == "https" and origin.hostname == "127.0.0.1" and origin.port
    assert len(clients) == 40 and len({portal.cookie for portal, _ in clients}) == 40
    barrier = Barrier(40, timeout=20)
    expected = sha256(practice).digest()

    def one(client):
        portal, csrf = client
        assert portal.server is web_server and csrf and portal.cookie
        data = urlencode(dict(csrf=csrf)).encode()
        headers = {"Cookie": portal.cookie, "Content-Type": "application/x-www-form-urlencoded",
                   "Origin": web_server.public_base_url, "Accept": "application/zip"}
        with closing(http.client.HTTPSConnection(origin.hostname, origin.port, timeout=20,
                                                context=web_server.demo_tls_context)) as conn:
            barrier.wait()
            start = time.monotonic()
            conn.request("POST", endpoint, data, headers)
            with conn.getresponse() as response:
                assert response.status == 200, response.status
                assert response.getheader("Content-Type") == "application/zip"
                assert response.getheader("Content-Length") == str(len(practice))
                assert response.getheader("Cache-Control") == "no-store"
                token = response.getheader("X-Request-ID")
                assert re.fullmatch("[a-f0-9]{32}", token or "")
                received, digest = 0, sha256()
                while chunk := response.read(64 * 1024):
                    received += len(chunk)
                    digest.update(chunk)
                assert received == len(practice) and digest.digest() == expected, received
                return token, time.monotonic() - start

    with ThreadPoolExecutor(max_workers=40) as pool:
        readings = list(pool.map(one, clients))
    assert len({token for token, _ in readings}) == 40
    return dict(complete=40, request_ids=40, seconds=load._seconds([s for _, s in readings]))


BOARD = "/instructor/operations"


def _totals(manager):
    view = manager.request(BOARD + "/status")["overview"]
    rows = view["attachment_transfers"]
    assert [row[0] for row in rows] == ["서버 쓰기 완료", "전송 중단", "그중 시간 초과"]
    counts = [int(text.removesuffix("건").replace(",", "")) for _, text in rows]
    assert f"웹 첨부파일 · 서버 쓰기 완료 {counts[0]:,}건" in view["support_text"]
    return counts


def _panel(app, manager, send):
    """Observe one live wave in the same open page. Capture just the anonymous transfer section."""
    from playwright.sync_api import sync_playwright, expect
    origin = app.web.public_base_url
    before = _totals(manager)
    assert before[1:] == [0, 0]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            context = browser.new_context(locale="ko-KR", service_workers="block", ignore_https_errors=True,
                                          viewport=dict(width=1366, height=940))
            context.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda r: r.abort())
            name, value = manager.cookie.split("=", 1)
            context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
            page = context.new_page()
            page.set_default_timeout(25_000)
            assert page.goto(origin + BOARD).ok
            section = page.locator("[data-ops-attachments]")
            rows = section.locator("dd")
            expect(rows).to_have_text([f"{n:,}건" for n in before])
            section.locator("summary").click()
            stats = send()
            # Use the site's regular polling interval, with no test clock or page reload.
            after = [before[0] + 40, 0, 0]
            expect(rows).to_have_text([f"{n:,}건" for n in after], timeout=32_000)
            assert _totals(manager) == after and section.locator("details").get_attribute("open") is not None
            assert "http_attachment_interrupted" in section.inner_text()
            snapshots = {}
            for width in (1366, 390):
                page.set_viewport_size(dict(width=width, height=940))
                assert section.evaluate("(s) => s.scrollWidth <= s.clientWidth + 1")
                image = section.screenshot(animations="disabled")
                with (app.stage.parent.parent / f"panel-{width}.png").open("xb") as target:
                    target.write(image)
                snapshots[str(width)] = sha256(image).hexdigest()
            return stats, dict(before=before, after=after, screen_sha256=snapshots, polling=True)
        finally:
            browser.close()


def downloads(app, demo, task, pins, seats, practice, manager, teacher):
    from gradebook_class_load import _guard
    _guard(app)
    assert len(pins) == len(seats) == 40 and all(isinstance(s, web.WebSeat) for s in seats[20:])
    prefix = f"/student/api/course/{task.course}/assignments/{task.assignment}"
    clients = []
    for key, s in zip(pins, seats, strict=True):
        _, csrf, _ = web._overview(s.portal, prefix, task.course, key, task.assignment)
        clients.append((s.portal, csrf))
    teacher.request(BOARD + "/status", expected=(403,))
    first, panel = _panel(app, manager, lambda: parallel(app.web, prefix + "/practice.zip", clients, practice))
    print("Administrator live panel verified at desktop and phone widths", flush=True)
    waves = [first]
    for _ in range(2):
        waves.append(parallel(app.web, prefix + "/practice.zip", clients, practice))
        print("Verified 40 simultaneous HTTPS downloads", waves[-1]["seconds"], flush=True)
    # A new web login replaces the prior student's browser session. Reconnect
    # the same four synthetic web users after logout, leaving all IDE users intact.
    group = dict(list(pins.items())[-4:])
    try:
        browser = practice_student_browser.exercise(app.web.public_base_url, task, group, practice)
    except RuntimeError as exc:
        if re.fullmatch(r"Practice UI failed at [A-Za-z ]+ \([A-Za-z]+\)", str(exc)):
            print(str(exc), flush=True)
        raise
    for index, (student, pin) in enumerate(group.items(), 36):
        seats[index] = web._connect(demo, app.web, app.api, task.course, student, pin, task.assignment)
    assert browser["recovery_downloads"] == 1 and browser["passed"]
    print("Verified real student downloads, simulated short response and logout", flush=True)
    totals = _totals(manager)
    assert totals == [panel["before"][0] + 120 + browser["initial_requests"] + 1, 0, 0]
    return dict(browser=browser, waves=waves, bytes_per_zip=len(practice), verified_downloads=120,
                panel=panel, totals=totals, faculty_denied=True)
