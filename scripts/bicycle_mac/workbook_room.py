"""Interactive quiz classroom and independent verification of the bundled workbook."""
from hashlib import sha256
import os
from pathlib import Path
import stat
import time
from urllib.parse import urlsplit


NAME = "Autograde-Python-count-75_streak-80_best-4-instructor.zip"
DIGEST = "da9eae00e3848ac32766549f33124277dc299f841d5b18ac5c714badc006352a"
LIMIT = 30 * 60


def _package(resources):
    """Private grading inputs live outside the server and the public exercise files."""
    folder = resources / "Faculty"
    if folder.is_symlink():
        raise ValueError
    path = folder / "Workbook-instructor.zip"
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 32768:
            raise ValueError
        data = stream.read(32769)
    if sha256(data).hexdigest() != DIGEST:
        raise ValueError
    return data


def _preview(page, base, admin, course):
    from playwright.sync_api import expect

    archive = _package(Path(__file__).resolve().parents[1])
    url = base + "/assignments/import-term"
    response = page.goto(url)
    assert response and response.ok and page.url == url
    form = page.locator("form[data-term-import]")
    form.locator("input[name=file]").set_input_files(
        dict(name=NAME, mimeType="application/zip", buffer=archive))
    with page.expect_response(lambda r: r.url == url and r.request.method == "POST") as request:
        form.locator("[data-term-preview]").click()
    assert request.value.ok
    preview = request.value.json()["preview"]
    assert preview["workbook"] is True and preview["sha256"] == DIGEST
    assert len(preview["items"]) == 3
    for row in preview["items"]:
        assert row["complete"] and not row["blocked"] and row["max_score"] == 100
        assert row["test_count"] == 5 and row["practice_count"] == row["public_count"] == 3
        assert row["negative_score"] == 60
    expect(form.locator("[data-term-entry]")).to_have_count(3)
    expect(form.locator("[data-term-count]")).to_contain_text("합계 300점")
    expect(form.locator("[name=review_sha256]")).to_have_value(DIGEST)
    expect(form.locator("[name=selection]")).to_have_value("0,1,2")
    expect(form.locator("[name=confirmed]")).not_to_be_checked()
    expect(form.locator("[type=submit]")).to_be_disabled()
    assert not admin.list_drafts(course)
    return [row["title"] for row in preview["items"]]


def _present(browser, ctx, origin, commands, progress, *, checking, finished=lambda: False):
    from live_supervisor import _command
    from playwright.sync_api import Error

    # Only the controller's context owns the session lifetime. A teacher or
    # student closing their own window must never end the other roles.
    deadline, wall = time.monotonic() + LIMIT, time.time() + LIMIT
    if _command(commands) == "finish" or not ctx.pages:
        return
    progress("READY")
    while (browser.is_connected() and ctx.pages and not finished()
           and time.monotonic() < deadline and time.time() < wall):
        event = _command(commands)
        if event == "finish":
            return
        tab = ctx.pages[0]
        try:
            if event == "show-guide":
                local = next((p for p in ctx.pages if p.url.startswith(origin + "/")), None)
                if local:
                    local.bring_to_front()
                    if checking:
                        progress("GUIDE")
            tab.wait_for_timeout(200)
        except Error:
            if not browser.is_connected() or not ctx.pages:
                return
            if not tab.is_closed() and event != "show-guide":
                raise


def _private_drafts(page, demo, session, titles):
    from playwright.sync_api import expect

    web, _, course, _, pins, admin, _ = session
    form = page.locator("form[data-term-import]")
    form.locator("[name=confirmed]").check()
    form.locator("[type=submit]").click()
    links = page.locator('[data-transfer-receipt] a[href*="/drafts/"]')
    expect(links).to_have_count(3)
    assert len(admin.list_drafts(course)) == 3
    for index, title in enumerate(titles):
        draft_id = urlsplit(links.nth(index).get_attribute("href")).path.split("/")[-1]
        draft = admin.get_draft(course, draft_id)
        assert draft["title"] == title and draft["revision"] == 1 and draft["visibility"] == "draft"
        assert not draft["published_assignment_id"] and not draft["latest_check"] and not draft["can_publish"]
    client = demo.Browser(web)
    path = "/courses/" + course
    csrf = demo.field(client.request(path), "csrf")
    choices = client.request(path + "/login", form=dict(csrf=csrf, student_key="990002", password=pins["990002"]))
    assert "지금 수령할 수 있는 과제가 없습니다.".encode() in choices
    assert not any(title.encode() in choices for title in titles)
    return page.url


def _publish(page, admin, course, index):
    from playwright.sync_api import expect

    # Published rows stay in place and link to assignments instead of drafts.
    row = page.locator("[data-transfer-receipt] .download-item").nth(index)
    row.locator('a[href*="/drafts/"]').click()
    draft = urlsplit(page.url).path.split("/")[-1]
    sources = {role: text.encode() for section in ("starter", "grading")
               for role, text in admin.python_sources(course, draft, 1, section).items()}
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    expect(page.locator("[data-student-preview-link]")).to_be_visible(timeout=120_000)
    checked = admin.get_draft(course, draft)
    assert checked["can_publish"] and not checked["published_assignment_id"]
    assert [(c["case"], c["score"], c["passed"]) for c in checked["latest_check"]["details"]["cases"]] == [
        ("solution", 100, True), ("negative", 60, True)]
    form = page.locator('form[action$="/publish"]')
    for selector in ("[name=delivery][value=browser]", "[name=confirm_practice]", "[name=confirm_web]", "[name=confirm]"):
        form.locator(selector).check()
    form.locator("button[type=submit]").click()
    expect(page.locator("#browser-setup")).to_contain_text("2/2")
    assignment = admin.get_draft(course, draft)["published_assignment_id"]
    assert assignment and assignment == urlsplit(page.url).path.split("/")[-1]
    return assignment, sources


def _check(page, demo, session, titles, checkpoint):
    """Only a non-interactive check may upload and run the pinned examples."""
    web, api, course, _, pins, admin, bundles = session
    checkpoint("CHECKDRAFT")
    receipt = _private_drafts(page, demo, session, titles)
    checkpoint("CHECKGRADE")
    tasks = []
    for index in range(len(titles)):
        if index:
            assert page.goto(receipt).ok
        tasks.append(_publish(page, admin, course, index))
    assert len({key for key, _ in tasks}) == 3
    checkpoint("CHECKRESULTS")
    for assignment, source in tasks:
        student = demo.connect(web, api, course, "990001", pins["990001"], assignment,
                               starter_source=source["starter"])
        first, partial = demo.submit(student, assignment, bundles, source["negative"])
        assert partial["score"] == 60 and not partial["previous_best"]
        assert len([r for r in partial["rubric"].values() if r["status"] == "failed" and r["hint"]]) == 2
        last, final = demo.submit(student, assignment, bundles, source["solution"])
        assert first != last and final["score"] == 100 and final["previous_best"]["score"] == 60
        student.request("/v1/sessions/current", method="DELETE", expected=(204,))


def run(live, temp, mode, commands, checkpoint, progress):
    if mode in ("--workbook", "--workbook-desk-check"):
        from quiz_room import present
        present(live, temp, commands, checkpoint, progress, _present, checking=mode == "--workbook-desk-check")
        return
    if mode != "--workbook-check":
        raise ValueError("Unknown classroom mode")
    demo, tls = live.dependencies(live.ROOT)
    from autograde.asgi_server import create_asgi_server
    from autograde.python_lab_browser import PACKAGE, PAGE, read_template
    from playwright.sync_api import sync_playwright
    from section_lesson import accounts_at, teacher_session

    users, password = accounts_at(temp / "users.sqlite3")
    paths = demo.AppPaths(temp / "data").ensure()
    lab = paths.root / "python-lab" / PAGE
    lab.parent.mkdir(mode=0o700)
    lab.write_bytes(read_template(live.ROOT / "release" / PACKAGE, packaged=True))
    proxy = live.mac_room.MacRoom(tls, temp, live.IMAGE, live.TrialError)
    with demo._serve_demo(paths, live.IMAGE, "docker", identities=users, proxy=proxy,
                          server_factory=create_asgi_server) as session:
        web, api, course, _, _, admin, _ = session
        live.mac_room.verify(web, api, live.TrialError)
        users.set_grant("teacher", course, allowed=True)
        checkpoint("BROWSER")
        with sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=True, timeout=15_000,
            args=[live.certificate_flag(proxy), "--no-proxy-server"],
            handle_sigint=False, handle_sighup=False, handle_sigterm=False,
        ) as browser:
            origin = web.public_base_url
            ctx = browser.new_context(locale="ko-KR", service_workers="block", no_viewport=True)
            ctx.add_cookies([teacher_session(web, password)])
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
            page = ctx.new_page()
            page.set_default_timeout(15_000)
            checkpoint("PREVIEW")
            titles = _preview(page, origin + f"/courses/{course}/instructor", admin, course)
            _check(page, demo, session, titles, checkpoint)
