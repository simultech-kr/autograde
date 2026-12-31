"""Exercise the R2 field workflow in offline Chrome with synthetic per-visit reports."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright

RELEASE = "3405e7cc80d5"
EDITIONS = ("standard", "google")
PLATFORMS = ("mac", "ubuntu")
WIDTHS = (320, 390, 640, 768, 800, 801, 1280)
THEMES = ("light", "dark")
TICKET = re.compile(r"""--ticket\s+['"]?([0-9a-f]{32})\b""")


def _compact(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def _time(minutes=0):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _report(ticket, edition, platform, scope="live"):
    live = scope == "live"
    rounds = {step: dict(health="ok", instructor="ok", student="ok") for step in ("before", "https", "after")}
    return dict(schema="autograde.inspection.v1", release=RELEASE, edition=edition, scope=scope, ticket=ticket,
                checked_at=_time(), installation="verified", packages="verified",
                target="macos-arm64" if platform == "mac" else "ubuntu-amd64",
                present=79 if edition == "standard" else 87, optional=32, notices=5, tools=1,
                portal="ok" if live else "not_checked", rounds=rounds if live else {},
                routes="passed" if live else "not_checked", internal=[] if live else None, https=[] if live else None,
                production_approved=False, ok=True)


def _ticket(page, edition, scope, previous=None):
    expect(page.locator("input[name=scope]:checked")).to_have_value(scope)
    expect(page.locator("input[name=edition]:checked")).to_have_value(edition)
    expect(page.locator("input[name=edition]:disabled")).to_have_count(2)
    command = page.locator("#command")
    if previous:
        expect(command).not_to_contain_text(previous)
    expect(command).to_contain_text("Inspect.pyz")
    text = command.text_content()
    assert "--expect " + edition in text and ("--online" in text) == (scope == "live")
    ticket, = TICKET.findall(text)
    return ticket


def _locked(page):
    expect(page.locator("#tasks input:checked, #tasks input:enabled")).to_have_count(0)
    for button in ("#beginWindow", "#saveReview"):
        expect(page.locator(button)).to_be_disabled()


def _paste(page, report, *, rejected=False):
    field = page.locator("#input")
    field.fill(report if isinstance(report, str) else _compact(report))
    _locked(page)
    page.locator("#inspect").press("Enter")
    expect(field).to_have_value("")
    error = page.locator("#error")
    if rejected:
        expect(error).not_to_be_empty()
        _locked(page)
    else:
        expect(error).to_be_empty()
        expect(page.locator("#fileStatus")).to_have_attribute("data-tone", "good")
        expected = "good" if report["packages"] == "verified" else "issue"
        expect(page.locator("#packageStatus")).to_have_attribute("data-tone", expected)


def _live(page, data, *, file=False):
    if file:
        page.locator("#reportFile").set_input_files(dict(
            name="inspection.json", mimeType="application/json", buffer=(_compact(data) + "\n").encode()))
    else:
        _paste(page, data)
    expect(page.locator("#saveReview")).to_be_enabled()
    expect(page.locator("#tasks input:checked")).to_have_count(0)
    for selector in ("#fileStatus", "#packageStatus", "#portalStatus", "#internalStatus", "#httpsStatus"):
        expect(page.locator(selector)).to_have_attribute("data-tone", "good")
    expect(page.locator("#problems")).to_be_empty()
    expect(page.locator("#error")).to_be_empty()
    expect(page.locator("#input")).to_have_value("")
    expect(page.locator("#tasks input")).to_have_count(12 if data["edition"] == "standard" else 13)


def _layouts(page, state):
    colors = set()
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size(dict(width=width, height=920))
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("""() => {
          if (document.documentElement.scrollWidth > innerWidth) return false;
          for (const el of document.querySelectorAll(
              "nav a,#deskBack,.choices label,button,#tasks label,summary,.summary div,#result,pre,#error")) {
            const r = el.getBoundingClientRect();
            if (!r.width) continue;
            if (r.left < -1 || r.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 1) return false;
            if (el.matches("button,nav a,#deskBack,#tasks label") && r.height < 44) return false;
          }
          return true;
        }"""), (state, width, theme)
        colors.add(page.evaluate("getComputedStyle(document.body).color"))
    assert len(colors) == len(THEMES)
    return len(WIDTHS) * len(THEMES)


def _print(page):
    page.emulate_media(media="print")
    for selector in ("#command", "#input", "#reportFile", "#inspect", "#reference", "#loadReview"):
        expect(page.locator(selector)).to_be_hidden()
    for selector in ("#result", "#packageStatus", "#portalStatus", "#verdict"):
        expect(page.locator(selector)).to_be_visible()
    page.emulate_media(media="screen")


def _capture(page):
    # Keep the diagnosis and its recovery advice in view, with no ticket or paste field.
    page.emulate_media(color_scheme="light")
    height = page.locator("#result").evaluate("el => Math.ceil(el.getBoundingClientRect().height) + 130")
    page.set_viewport_size(dict(width=1280, height=max(720, height)))
    page.evaluate("""() => {
      document.activeElement.blur();
      document.getElementById("result").scrollIntoView({block:"start"});
    }""")
    expect(page.locator("#command")).not_to_be_in_viewport()
    page.evaluate("() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))")
    return page.screenshot(animations="disabled")


def _exercise(page, field, edition, platform, capture):
    suffix = "?platform=" + platform + "#"
    other = "google" if edition == "standard" else "standard"
    page.goto(field + suffix + edition)
    local_ticket = _ticket(page, edition, "local")
    _locked(page)
    _paste(page, _report(local_ticket, edition, platform, "local"))
    _locked(page)
    for selector in ("#portalStatus", "#internalStatus", "#httpsStatus"):
        expect(page.locator(selector)).not_to_have_attribute("data-tone", "good")
    layouts = _layouts(page, "local")
    page.locator('input[value="live"]').check()
    ticket = _ticket(page, edition, "live", local_ticket)
    live = _report(ticket, edition, platform)
    _live(page, live, file=True)
    layouts += _layouts(page, "live")
    _print(page)
    first = page.locator("#tasks input").first
    invalid = [
        dict(live, ticket=local_ticket), dict(live, checked_at=_time(-20)), dict(live, release="e0d6c0c18db4"),
        _report(ticket, other, platform), _report(ticket, edition, platform, "local"),
        dict(live, production_approved=True), dict(live, ok=1), dict(live, extra=True),
        _compact(live).replace("{", '{"ok":false,', 1), "not-json",
    ]
    for bad in invalid:
        first.check()
        _paste(page, bad, rejected=True)
        _live(page, live)

    first.check()
    difference = dict(_report(ticket, edition, platform, "local"), scope="live", ok=False,
                      present=None, optional=None, notices=None, tools=None, packages="difference")
    _paste(page, difference)
    _locked(page)
    expect(page.locator("#portalStatus")).not_to_have_attribute("data-tone", "good")
    layouts += _layouts(page, "package-difference")
    _live(page, live)

    image = None
    for route in ("api_route", "student_portal"):
        broken = dict(_report(ticket, edition, platform), routes="failed", https=[route], ok=False)
        css = route == "student_portal"
        if css:
            broken["portal"] = "https"
            broken["rounds"]["https"]["student"] = "css_mismatch"
        first.check()
        _paste(page, broken)
        _locked(page)
        expect(page.locator("#httpsStatus")).to_have_attribute("data-tone", "issue")
        expect(page.locator("#internalStatus")).to_have_attribute("data-tone", "good")
        expect(page.locator("#portalStatus")).to_have_attribute("data-tone", "issue" if css else "good")
        expect(page.locator("#problems")).not_to_be_empty()
        layouts += _layouts(page, route)
        if css and capture:
            image = _capture(page)
        _live(page, live)

    first.check()
    page.locator("#reset").click()
    page.locator("#cancel").click()
    expect(first).to_be_checked()
    page.locator("#reset").click()
    page.locator("#agree").click()
    fresh = _ticket(page, edition, "local", ticket)
    _locked(page)
    page.locator("#refreshTicket").press("Enter")
    newest = _ticket(page, edition, "local", fresh)
    _paste(page, _report(fresh, edition, platform, "local"), rejected=True)
    page.locator('input[value="live"]').check()
    active = _ticket(page, edition, "live", newest)
    _live(page, _report(active, edition, platform))
    first.check()
    page.goto(field + suffix + other)
    _ticket(page, other, "local", active)
    _locked(page)
    expect(page.locator("#input")).to_have_value("")
    page.locator("#deskBack").click()
    expect(page.locator("input[name=edition]:checked")).to_have_value(other)
    expect(page.locator("input[name=platform]:checked")).to_have_value(platform)
    page.locator("#openSite").press("Enter")
    page.wait_for_url(field + suffix + other)
    _locked(page)
    return layouts, len(invalid) + 1, image


def check(folder: Path, screenshot: Path | None = None):
    site = folder.resolve(strict=True) / "site/START.html"
    field, start = site.as_uri(), (site.parent.parent / "START.html").as_uri()
    events, image = [], None
    layouts = rejected = 0
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        version = browser.version
        for edition, platform in product(EDITIONS, PLATFORMS):
            context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                          reduced_motion="reduce", locale="ko-KR")
            context.set_default_timeout(4000)
            context.on("request", lambda r: events.append("resource") if
                       r.url.split("#")[0].split("?")[0] not in (field, start) else None)
            context.on("weberror", lambda _: events.append("error"))
            context.on("console", lambda m: events.append("console") if m.type == "error" else None)
            page = context.new_page()
            page.on("websocket", lambda _: events.append("socket"))
            page.on("download", lambda _: events.append("download"))
            capture = screenshot and edition == "standard" and platform == "ubuntu"
            count, bad, shot = _exercise(page, field, edition, platform, capture)
            image = shot or image
            layouts += count
            rejected += bad
            for suffix in ("#invalid", ""):
                page.goto(field + suffix)
                expect(page.locator("#chooseSite")).to_be_visible()
                expect(page.locator("main")).to_be_hidden()
                expect(page.locator("#command")).to_be_empty()
            assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
                !(await indexedDB.databases()).length && !(await caches.keys()).length""")
            assert len(context.pages) == 1 and not context.cookies()
            context.close()
    assert not events, events
    if screenshot:
        assert image
        with screenshot.open("xb") as stream:
            stream.write(image)
    profiles = len(EDITIONS) * len(PLATFORMS)
    return dict(passed=True, chrome=version, release=RELEASE, profiles=profiles, synthetic=True,
                widths=WIDTHS, themes=THEMES, layouts=layouts, rejections=rejected, live_failures=profiles * 2,
                package_failures=profiles, file_imports=profiles, print_checks=profiles, scope_reset=True, ticket_refresh=True,
                edition_reset=True, external_requests=0, offline=True, client_storage_empty=True,
                screenshot_sha256=sha256(image).hexdigest() if image else None, production_approved=False)


def check_saved_result(media, folder):
    """Use only the verified CLI and a disposable empty directory. Never execute page text."""
    import subprocess
    import sys
    from tempfile import TemporaryDirectory
    from scripts import build_inspection_desk as kit

    proof = kit.build(media, folder, check=True)
    url = (folder / "site/START.html").as_uri()
    with TemporaryDirectory(prefix="ag-field-") as tmp, sync_playwright() as pw, \
            pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        base = Path(tmp).resolve()
        target = base / "준비 중"
        target.mkdir()
        page = browser.new_page(offline=True, service_workers="block", locale="ko-KR")
        page.set_default_timeout(4000)
        for edition in EDITIONS:
            page.goto(url + "?platform=mac#" + edition)
            initial = _ticket(page, edition, "local")
            page.locator("#keepFiles").check()
            ticket = _ticket(page, edition, "local", initial)
            args = ["-ISB", "./Inspect.pyz", "--expect", edition, "--ticket", ticket, "--save"]
            assert page.locator("#command").text_content() == "python3.12 " + " ".join(args)
            destination = base / edition
            proc = subprocess.run([sys.executable, *args], cwd=folder / "site", timeout=15,
                                  capture_output=True, input=f"{target}\n{destination}\n".encode())
            assert proc.returncode == 1 and str(base).encode() not in proc.stdout
            receipt = destination / "report.json"
            assert proc.stdout == receipt.read_bytes()
            page.locator("#reportFile").set_input_files(receipt)
            expect(page.locator("#fileStatus")).to_have_attribute("data-tone", "issue")
            expect(page.locator("#error")).to_be_empty()
            _locked(page)
            page.locator("#keepFiles").uncheck()
            page.locator("#cancel").click()
            expect(page.locator("#keepFiles")).to_be_checked()
            assert ticket == _ticket(page, edition, "local")
            page.locator("#keepFiles").uncheck()
            page.locator("#agree").click()
            _ticket(page, edition, "local", ticket)
            _paste(page, proc.stdout.decode().strip(), rejected=True)
            assert "--save" not in page.locator("#command").text_content()
        assert not list(target.iterdir())
    assert not base.exists()
    return dict(tool_sha256=proof["inspector_sha256"], saved_failures=2, old_results_refused=2,
                temporary_removed=True, production_approved=False)
