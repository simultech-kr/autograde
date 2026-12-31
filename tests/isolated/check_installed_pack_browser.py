"""Exercise the standalone installed-package review page in disposable, offline Chrome."""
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

WIDTHS = (320, 375, 640, 641, 768, 961, 1100, 1101, 1366, 1440)
THEMES = ("light", "dark")
TARGETS = {"macos-arm64": "macOS · Apple Silicon", "ubuntu-arm64": "Ubuntu · ARM64", "ubuntu-amd64": "Ubuntu · AMD64"}
EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
PROBLEMS = ("missing", "mismatch", "unexpected", "foreign")
MARKER = "fixture-194-private"
COMMAND = "(set -C && python3.12 -ISB Installed-Pack.pyz > review.json)"
LIMIT = 128 << 10
CATALOGUE = json.loads(_read(Path(__file__).resolve().parents[2] / "scripts/installed_pack/catalogue.json", 96 << 10))


def component(name, kind, status="present", version="1.2.3", notice=True):
    return dict(name=name, ecosystem=kind, status=status, version=version, direct_notice=notice)


def report(edition="standard", target="macos-arm64", *, changed=False):
    profile = CATALOGUE["profiles"][edition + "-" + target]
    packages = [component(name, "python", version=ver, notice=notice)
                for name, (ver, notice) in profile["python"].items()]
    packages.append(component("pip", "python", "tool", notice=None))
    for key in CATALOGUE["foreign"]:
        name, version = key.rsplit("@", 1)
        if key in profile["npm"]:
            _, notice = profile["npm"][key]
            absent = name in ("@img/sharp-wasm32", "@emnapi/runtime")
            packages.append(component(name, "npm", "optional_absent" if absent else "present", version, notice))
        else:
            packages.append(component(name, "npm", "optional_absent", version, None))
    if changed:
        packages[2].update(status="missing")
        packages[3].update(status="mismatch")
        next(p for p in packages if p["ecosystem"] == "npm" and p["direct_notice"] is None)["status"] = "foreign"
        packages.append(component("unexpected-npm-1", "npm", "unexpected", "", None))
    return dict(schema="autograde.installed-pack.v1", checked_at="2026-12-30T10:33:57Z", release="3405e7cc80d5",
                edition=edition, target=target, code="difference" if changed else "ok", components=packages,
                production_approved=False)


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n"


def sample(source):
    """Only use compact diagnostic output from the current release, never arbitrary input."""
    raw = _read(source, LIMIT)
    data = json.loads(raw)
    assert raw == encode(data) and set(data) == set(report())
    assert data["code"] == "ok" and data["production_approved"] is False
    assert data["release"] == "3405e7cc80d5" and data["schema"] == "autograde.installed-pack.v1"
    assert data["edition"] in EDITIONS and data["target"] in TARGETS
    datetime.strptime(data["checked_at"], "%Y-%m-%dT%H:%M:%SZ")
    assert 111 <= len(data["components"]) <= 120
    for item in data["components"]:
        assert set(item) == set(component("name", "python"))
        assert item["ecosystem"] in ("python", "npm") and item["status"] in ("present", "tool", "optional_absent")
        assert re.fullmatch(r"(?:@[a-z0-9.-]+/)?[a-z0-9._-]+", item["name"])
        assert re.fullmatch(r"[0-9][0-9a-zA-Z.!+_-]{0,63}", item["version"])
        assert item["direct_notice"] is None or type(item["direct_notice"]) is bool
    return data, raw


def load(page, data, name="review.json"):
    raw = data if isinstance(data, bytes) else encode(data)
    page.set_input_files("#file", dict(name=name, mimeType="application/json", buffer=raw))


def layouts(page, state):
    colors = set()
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size(dict(width=width, height=860))
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("""() => {
          if (document.documentElement.scrollWidth > innerWidth) return false;
          for (const el of document.querySelectorAll("button,input,select,td,tbody th,#error,#advice,#verdict,.stats div")) {
            const r = el.getBoundingClientRect();
            if (!r.width) continue;
            if (r.left < -1 || r.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 1) return false;
            if (el.matches("input,select,button") && r.height < 44) return false;
          }
          return true;
        }"""), (state, width, theme)
        colors.add(page.evaluate("getComputedStyle(document.body).color"))
    assert len(colors) == 2
    return len(WIDTHS) * len(THEMES)


def accepted(page, data):
    rows = data["components"]
    expect(page.locator("#result")).to_be_visible()
    expect(page.locator("#result")).to_have_attribute("data-code", data["code"])
    expect(page.locator("#error")).not_to_be_visible()
    expect(page.locator("#verdict")).to_be_focused()
    for token in (TARGETS[data["target"]], EDITIONS[data["edition"]], data["checked_at"][:-1].replace("T", " ") + " UTC"):
        expect(page.locator("#metadata")).to_contain_text(token)
    for key, status in (("tools", "tool"), ("present", "present"), ("absent", "optional_absent")):
        expect(page.locator("#" + key)).to_have_text(str(sum(i["status"] == status for i in rows)))
    count = sum(i["status"] in PROBLEMS for i in rows)
    expect(page.locator("#different")).to_have_text(str(count))
    expect(page.locator("#notice")).to_contain_text(str(sum(i["direct_notice"] is False for i in rows)) + "개")
    expect(page.locator("#filter")).to_have_value("difference" if count else "all")
    expect(page.locator("#rows tr")).to_have_count(min(10, count or len(rows)))
    expect(page.locator("#follow")).not_to_be_empty()
    assert page.locator("#file").evaluate("el => !el.files.length")


def rejected(page):
    expect(page.locator("#error")).not_to_be_empty()
    expect(page.locator("#open")).to_be_focused()
    expect(page.locator("#result")).not_to_be_visible()
    expect(page.locator("#rows tr")).to_have_count(0)
    assert MARKER not in page.locator("body").text_content()


def controls(page, folder):
    total = layouts(page, "initial")
    expect(page.locator("#error")).to_have_attribute("role", "alert")
    expect(page.locator("#copied")).to_have_attribute("role", "status")
    expect(page.locator("#open")).to_have_accessible_name("점검 결과 열기")
    page.evaluate("""() => Object.defineProperty(navigator, "clipboard", {
      value: {writeText: async text => {window.lastCommand = text;}}
    }) && true""")
    page.locator("#command").focus()
    page.keyboard.press("Tab")
    expect(page.locator("#copy")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#copied")).not_to_be_empty()
    assert page.evaluate("window.lastCommand") == COMMAND
    page.evaluate("() => { navigator.clipboard.writeText = () => Promise.reject(Error()); }")
    page.locator("#copy").press("Enter")
    expect(page.locator("#command")).to_be_focused()
    expect(page.locator("#copied")).to_contain_text("Ctrl+C")
    assert page.evaluate("window.getSelection().toString()") == COMMAND

    data = report("google", "ubuntu-amd64", changed=True)
    fixture = folder / (MARKER + ".json")
    fixture.write_bytes(encode(data))
    with page.expect_file_chooser() as chooser:
        page.locator("#open").press("Enter")
    chooser.value.set_files(fixture)
    accepted(page, data)
    assert MARKER not in page.locator("body").text_content()
    for text in ("정보 불일치", "필요 항목 누락", "다른 기종용 설치", "목록 외 항목"):
        expect(page.locator("#advice")).to_contain_text(text + " 1개")
        expect(page.locator("#rows")).to_contain_text(text)
    total += layouts(page, "differences")
    page.locator("#reset").press("Enter")
    expect(page.locator("#filter")).to_be_focused()
    expect(page.locator("#rows tr[data-status=fail]")).to_have_count(4)
    assert page.locator("#rows tr").evaluate_all("rows => rows.slice(0,4).every(r => r.dataset.status==='fail')")
    total += layouts(page, "all")
    page.locator("#filter").select_option("notice")
    expect(page.locator("#rows tr")).to_have_count(5)
    expect(page.locator("nav")).not_to_be_visible()
    total += layouts(page, "notices")
    page.locator("#filter").select_option("python")
    expect(page.locator("#count")).to_contain_text("22개")
    page.locator("#next").press("Enter")
    expect(page.locator("#packages")).to_be_focused()
    expect(page.locator("#count")).to_contain_text("11–20")
    page.locator("#next").press("Enter")
    expect(page.locator("#next")).to_be_disabled()
    expect(page.locator("#rows tr")).to_have_count(2)
    page.locator("#prev").press("Enter")
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    expect(page.locator("#rows tr")).to_have_count(22)
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    expect(page.locator("#rows tr")).to_have_count(10)
    expect(page.locator("#count")).to_contain_text("11–20")
    page.locator("#search").fill("SCHOOL-AUTOGRADE")
    expect(page.locator("#rows tr")).to_have_count(1)
    expect(page.locator("#rows")).to_contain_text("school-autograde")
    page.locator("#filter").select_option("npm")
    expect(page.locator("table")).not_to_be_visible()
    expect(page.locator("#count")).to_contain_text("해당 항목이 없습니다")
    total += layouts(page, "no-match")
    page.locator("#search").fill("undici-types")
    expect(page.locator("#rows tr")).to_have_count(2)
    page.locator("#search").fill("8.12.3")
    expect(page.locator("#rows")).to_contain_text("undici-types")
    with page.expect_file_chooser() as replacement:
        page.locator("#again").press("Enter")
    replacement.value.set_files([])
    expect(page.locator("#result")).not_to_be_visible()
    expect(page.locator("#search")).to_have_value("")
    for edition, target in product(EDITIONS, TARGETS):
        item = report(edition, target)
        load(page, item)
        accepted(page, item)
    optional = report()
    optional["components"] = [i for i in optional["components"] if i["status"] != "tool"]
    for item in optional["components"]:
        if item["name"] in ("@img/sharp-wasm32", "@emnapi/runtime"):
            item.update(status="present")
    load(page, optional)
    accepted(page, optional)
    total += layouts(page, "ok")
    return total


def invalid(page):
    valid = report()
    bad = [dict(valid, production_approved=True), dict(valid, checked_at="2026-02-30T10:10:10Z"),
           dict(valid, code="difference"), dict(valid, release="e0d6c0c18db4"), dict(valid, address=MARKER),
           dict(valid, target="other"), dict(valid, edition="google"), dict(valid, components=[]),
           dict(valid, target="ubuntu-arm64"), dict(valid, components=valid["components"][:-1]),
           dict(valid, components=valid["components"] + [valid["components"][1]]),
           dict(report(changed=True), code="ok"), dict(bomFormat="CycloneDX", specVersion="1.6"),
           encode(valid).replace(b'"code":"ok"', b'"code":"difference","code":"ok"')]
    for fields in (dict(name="<b>" + MARKER + "</b>"), dict(status="unsupported"),
                   dict(ecosystem="local"), dict(version=""), dict(direct_notice="false"), dict(extra=True),
                   dict(name="other-package"), dict(version="0.0.9999"), dict(direct_notice=False),
                   dict(status="optional_absent")):
        current = report()
        current["components"][2].update(fields)
        bad.append(current)
    for status, notice in (("present", None), ("optional_absent", False)):
        current = report()
        foreign = next(i for i in current["components"] if i["ecosystem"] == "npm" and i["direct_notice"] is None)
        foreign.update(status=status, direct_notice=notice)
        bad.append(current)
    for data in bad:
        load(page, data)
        rejected(page)
    cases = [("missing.json", b""), ("invalid.json", b"{"), ("huge.json", b"x" * (LIMIT + 1)),
             ("different.txt", encode(valid))]
    for name, raw in cases:
        load(page, raw, name)
        rejected(page)
        load(page, valid)
        accepted(page, valid)
    return len(bad), len(cases), layouts(page, "recovered")


def stale(page):
    for clear in (True, False):
        page.evaluate("""() => {
          const original = File.prototype.text;
          File.prototype.text = function() {
            File.prototype.text = original;
            return new Promise(resolve => {
              window.resumeRead = async () => { resolve(await original.call(this)); };
            });
          };
        }""")
        load(page, report(changed=True))
        page.wait_for_function("typeof window.resumeRead === 'function'")
        expect(page.locator("#result")).not_to_be_visible()
        if clear:
            page.locator("#clear").press("Enter")
            expect(page.locator("#open")).to_be_focused()
        else:
            load(page, report())
            accepted(page, report())
        page.evaluate("""async () => {
          const resume = window.resumeRead;
          delete window.resumeRead;
          await resume();
          await new Promise(resolve => requestAnimationFrame(() => resolve()));
        }""")
        if clear:
            expect(page.locator("#result")).not_to_be_visible()
        else:
            accepted(page, report())
    page.reload()
    expect(page.locator("#result")).not_to_be_visible()
    expect(page.locator("#search")).to_have_value("")
    assert page.locator("#file").evaluate("el => !el.files.length")


def check(source, samples=()):
    assert __debug__ and source.name == "START.html"
    original = _read(source, 1 << 20)
    approved = [sample(path) for path in samples]
    events = []
    with TemporaryDirectory(prefix="autograde-installed-pack-") as temp:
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
            total = controls(page, folder)
            bad, files, additional = invalid(page)
            total += additional
            stale(page)
            for data, raw in approved:
                load(page, raw)
                accepted(page, data)
                total += layouts(page, data["edition"])
            assert page.evaluate("""async () =>
              !localStorage.length && !sessionStorage.length &&
              !(await indexedDB.databases()).length && !(await caches.keys()).length
            """)
            assert not context.cookies() and len(context.pages) == 1 and not events, events
            context.close()
    assert not folder.exists() and _read(source, 1 << 20) == original
    return dict(passed=True, chrome=chrome, page_sha256=sha256(original).hexdigest(), layouts=total,
                sample_sha256=[sha256(body).hexdigest() for _, body in approved],
                widths=WIDTHS, themes=THEMES, invalid_reports=bad, invalid_files=files, stale_reads=2,
                keyboard=True, filters=True, pagination=True, print_rows_checked=True, offline=True,
                external_requests=0, client_storage_empty=True, temporary_removed=True, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--page", type=_cli_path, required=True)
    parser.add_argument("--sample", type=_cli_path, action="append", default=[])
    args = parser.parse_args()
    if not __debug__:
        parser.error("Use Python with assertions enabled.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(args.page, args.sample), sort_keys=True, indent=2))
