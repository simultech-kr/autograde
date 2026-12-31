"""Exercise the local portal-health reader in disposable, offline Chrome."""
from argparse import ArgumentParser
from datetime import datetime
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import re
import signal
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.qa_files import _cli_path, _read

WIDTHS = (320, 375, 580, 768, 1024, 1366)
THEMES = ("light", "dark")
RELEASES = ("3405e7cc80d5", "e0d6c0c18db4")
PHASES = ("before", "https", "after")
ROUTES = ("health", "instructor", "student")
MARKER = "private-fixture-193"


def report(code, changes=(), *, previous=False):
    rounds = {phase: dict.fromkeys(ROUTES, "ok") for phase in PHASES} if code == "ok" or changes else {}
    for phase, route, reason in changes:
        rounds[phase][route] = reason
    return dict(schema="autograde.portal-health.v1", checked_at="2026-12-30T10:01:05Z",
                release=RELEASES[int(previous)] if rounds else None,
                edition=("google" if previous else "standard") if rounds else None,
                production_approved=False, ok=code == "ok", code=code, rounds=rounds)


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def verified_sample(source):
    # Never load an operator-supplied file into Chrome until every byte has
    # matched a fresh, successful current-edition CLI record with no extra fields.
    try:
        raw = _read(source, 4096)
        fields = json.loads(raw)
        stamp = fields["checked_at"]
        datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp):
            for edition in ("standard", "google"):
                row = dict(report("ok"), checked_at=stamp, edition=edition)
                canonical = encode(row).encode("ascii")
                if raw in (canonical, canonical + b"\n"):
                    return row, raw
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        pass
    raise ValueError("Expected a current, successful, unmodified portal diagnosis.")


def layouts(page, state):
    palettes = set()
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size(dict(width=width, height=850))
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("""() => {
          if (document.documentElement.scrollWidth > innerWidth) return false;
          for (const e of document.querySelectorAll('button,textarea,[data-route],#error,#verdict,#advice')) {
            const r = e.getBoundingClientRect();
            if (!r.width) continue;
            if (r.left < -1 || r.right > innerWidth + 1) return false;
            if (e.matches('button,textarea') && r.height < 44) return false;
            if (!e.matches('textarea') && e.scrollWidth > e.clientWidth + 1) return false;
          }
          return true;
        }"""), (state, width, theme)
        palettes.add(page.evaluate("getComputedStyle(document.body).color"))
    assert len(palettes) == 2, state
    return len(WIDTHS) * len(THEMES)


def accepted(page, data):
    result = page.locator("#result")
    expect(result).to_be_visible()
    expect(result).to_have_attribute("data-code", data["code"])
    expect(page.locator("#input")).to_have_value("")
    expect(page.locator("#error")).not_to_be_visible()
    expect(page.locator("#verdict")).not_to_be_empty()
    expect(page.locator("#advice")).not_to_be_empty()
    expect(page.locator("#metadata")).to_contain_text(data["checked_at"][:-1].replace("T", " ") + " UTC")
    if data["release"]:
        expect(page.locator("#metadata")).to_contain_text(data["release"])
        edition = "표준판" if data["edition"] == "standard" else "Google 연동판"
        expect(page.locator("#metadata")).to_contain_text(edition)
    rows = page.locator("#steps [data-route]:visible")
    expect(rows).to_have_count(len(ROUTES) * len(data["rounds"]))
    observed = rows.evaluate_all("""els => els.map(el => [
        el.closest('[data-phase]').dataset.phase, el.dataset.route,
        el.dataset.status, el.dataset.reason, el.innerText.trim().length > 0])""")
    expected = [[phase, role, "ok" if reason == "ok" else "fail", reason, True]
                for phase, cells in data["rounds"].items() for role, reason in cells.items()]
    assert sorted(observed) == sorted(expected)


def rejected(page):
    expect(page.locator("#error")).to_be_visible()
    expect(page.locator("#error")).not_to_be_empty()
    expect(page.locator("#result")).not_to_be_visible()
    expect(page.locator("#input")).to_have_value("")
    assert MARKER not in page.locator("body").text_content()


def submit(page, data, key="Control+Enter"):
    field = page.locator("#input")
    field.fill(data if isinstance(data, str) else encode(data))
    expect(page.locator("#result")).not_to_be_visible()
    if key:
        field.press(key)
    else:
        page.locator("#analyze").press("Enter")


def edit(page):
    total = layouts(page, "empty")
    expect(page.locator("#input")).to_have_accessible_name(re.compile(r".+"))
    expect(page.locator("#error")).to_have_attribute("role", "alert")
    expect(page.locator("#copied")).to_have_attribute("role", "status")
    expect(page.locator("#command")).to_contain_text("python3.12 -ISB Portal-Check.pyz --json")
    # Exercise the keyboard without modifying the operator's clipboard.
    page.evaluate("""() => Object.defineProperty(navigator, 'clipboard', {
      value: {writeText: async text => {window.copiedCommand = text;}}
    }) && true""")
    page.locator("#command").focus()
    page.keyboard.press("Tab")
    expect(page.locator("#copy")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#copied")).not_to_be_empty()
    assert page.evaluate("window.copiedCommand") == "python3.12 -ISB Portal-Check.pyz --json"
    submit(page, "{", key=None)
    rejected(page)
    total += layouts(page, "invalid")
    cases = [
        report("ok"),
        report("https", [("https", "student", "js_http_404")], previous=True),
        report("https", [("https", "instructor", "css_mismatch"), ("https", "student", "assets_mismatch")]),
        report("internal", [(phase, "instructor", "title") for phase in PHASES]),
        report("unstable", [("after", "health", "connection"), ("after", "student", "timeout")]),
        report("installation"),
    ]
    for index, case in enumerate(cases):
        submit(page, case, ("Control+Enter", "Meta+Enter", None)[index % 3])
        accepted(page, case)
        total += layouts(page, case["code"])
    for code in ("unsupported", "changed", "timeout", "address"):
        data = report(code)
        submit(page, data)
        accepted(page, data)
    valid = report("ok")
    bad = [dict(valid, production_approved=True), dict(valid, code="https", ok=False),
           dict(valid, ok=1), dict(valid, release="unknown"), dict(valid, checked_at="2026-02-30T10:01:05Z"),
           dict(valid, address=MARKER), encode(valid).replace('"ok":true', '"ok":false,"ok":true'),
           report("https", [("https", "student", MARKER)]), "{}\n" + encode(valid)]
    for data in bad:
        submit(page, data)
        rejected(page)
    submit(page, valid)
    accepted(page, valid)
    return total, len(bad) + 1


def files(page, folder):
    data = report("https", [("https", "instructor", "js_missing")])
    good = folder / (MARKER + ".json")
    good.write_text(encode(data) + "\n", encoding="ascii")
    with page.expect_file_chooser() as selected:
        page.locator("#open").press("Enter")
    selected.value.set_files(good)
    accepted(page, data)
    assert MARKER not in page.locator("body").inner_text()
    for name, raw in (("broken.json", b"{"), ("empty.json", b""), ("large.json", b"x" * 4097)):
        page.set_input_files("#file", dict(name=name, mimeType="application/json", buffer=raw))
        rejected(page)
        page.set_input_files("#file", good)
        accepted(page, data)
    for clear in (True, False):
        # A delayed file read cannot restore an earlier session or override a new report.
        page.evaluate("""() => {
          const original = File.prototype.text;
          File.prototype.text = function() {
            File.prototype.text = original;
            return new Promise(resolve => {
              window.resumeRead = async () => { resolve(await original.call(this)); };
            });
          };
        }""")
        page.set_input_files("#file", good)
        page.wait_for_function("typeof window.resumeRead === 'function'")
        expect(page.locator("#result")).not_to_be_visible()
        if clear:
            page.locator("#clear").press("Enter")
            expect(page.locator("#input")).to_be_focused()
        else:
            submit(page, report("ok"))
        page.evaluate("""async () => {
          const resume = window.resumeRead;
          delete window.resumeRead;
          await resume();
          await new Promise(resolve => requestAnimationFrame(() => resolve()));
        }""")
        if clear:
            expect(page.locator("#result")).not_to_be_visible()
        else:
            accepted(page, report("ok"))
    stored_nothing(page)
    page.reload()
    expect(page.locator("#input")).to_have_value("")
    expect(page.locator("#result")).not_to_be_visible()
    assert page.locator("#file").evaluate("el => !el.files.length")


def stored_nothing(page):
    assert page.evaluate("""async () =>
      !localStorage.length && !sessionStorage.length &&
      !(await indexedDB.databases()).length && !(await caches.keys()).length
    """)


def check(source, sample=None):
    assert __debug__ and source.name == "START.html"
    original = _read(source, 1 << 20)
    approved_input = verified_sample(sample) if sample is not None else None
    sample_sha256 = None
    events = []
    with TemporaryDirectory(prefix="autograde-portal-health-") as temp:
        folder = Path(temp).resolve()
        copy = folder / "START.html"
        copy.write_bytes(original)
        url = copy.as_uri()
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            chrome = browser.version
            context = browser.new_context(offline=True, service_workers="block", locale="ko-KR", accept_downloads=False)
            context.set_default_timeout(4000)
            context.on("request", lambda r: events.append("resource") if r.url != url else None)
            context.on("weberror", lambda _: events.append("web_error"))
            context.on("console", lambda m: events.append("console_error") if m.type == "error" else None)
            page = context.new_page()
            page.on("websocket", lambda _: events.append("socket"))
            page.on("download", lambda _: events.append("download"))
            page.goto(url)
            total, invalid = edit(page)
            stored_nothing(page)
            files(page, folder)
            if approved_input is not None:
                row, raw = approved_input
                sample_sha256 = sha256(raw).hexdigest()
                local = folder / "report.json"
                local.write_bytes(raw)
                page.set_input_files("#file", local)
                accepted(page, row)
                page.locator("#again").press("Enter")
                expect(page.locator("#input")).to_be_focused()
                expect(page.locator("#result")).not_to_be_visible()
            stored_nothing(page)
            assert not context.cookies() and len(context.pages) == 1 and not events, events
            context.close()
    assert not folder.exists() and _read(source, 1 << 20) == original
    return dict(passed=True, chrome=chrome, page_sha256=sha256(original).hexdigest(), layouts=total,
                sample_sha256=sample_sha256,
                widths=WIDTHS, themes=THEMES, invalid_reports=invalid, invalid_files=3, stale_reads=2,
                keyboard=True, role_checks=True, offline=True, external_requests=0, client_storage_empty=True,
                temporary_removed=True,
                production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--page", type=_cli_path, required=True)
    parser.add_argument("--sample", type=_cli_path, help="Also open a successful current-release CLI record.")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Use Python with assertions enabled.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(args.page, args.sample), sort_keys=True, indent=2))
