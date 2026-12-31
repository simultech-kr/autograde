"""Exercise the offline R10.49.45 restore console with synthetic installation receipts."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from playwright.sync_api import expect, sync_playwright

SCREENS = ((1366, 850, "light"), (320, 800, "dark"))
RECEIPTS = ("rehearsal", "closure-only", "assignment_history_mismatch", "submission_history_mismatch")
METRICS = ("assignments", "submission_receipts", "material_objects", "reference_closures")
PRIVATE = "SYNTHETIC_DO_NOT_SHOW_447"
HISTORY = ("assignment", "submission", "seat", "identity")
LINKS = ("START.html#backup", "BACKUP.html", "BACKUP.html#step-3", "Python-Class.html")


def read_file(path, limit):
    if path.resolve(strict=True) != path or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError("Expected a bounded local file")
    return path.read_bytes()


def inspect_assets(folder):
    html = read_file(folder / "CHECK.html", 128 << 10)
    script = read_file(Path(__file__).resolve().parents[2] / "scripts/quiz_restore_handoff/check.js", 64 << 10)
    pin = b64encode(sha256(script).digest())
    assert html.count(b"<script>") == 1 and b"<script>" + script + b"</script>" in html
    assert b"script-src 'sha256-" + pin + b"'" in html and b"default-src 'none'" in html
    assert b"base-uri 'none'" in html and b"form-action 'none'" in html
    return html


def invalid_inputs(good):
    def changed(section, field, value):
        data = json.loads(good)
        target = {"outer": data, "result": data["result"], "checks": data["result"]["checks"]}[section]
        target[field] = value
        return json.dumps(data, ensure_ascii=False).encode()

    yield "empty", b""
    yield "too_large", good + b" " * 65536
    yield "partial", good[:-8]
    yield "two_records", good + good
    yield "array", b"[" + good + b"]"
    yield "duplicate_ok", b'{"ok":false,' + good.strip()[1:]
    yield "duplicate_verdict", good.replace(b'"assignment_history_compared":',
                                          b'"assignment_history_compared":false,"assignment_history_compared":')
    for field in ("restored", "services_started", "access_review_confirmed", "access_review_required"):
        yield field, changed("result", field, True)
    yield "checks_failed", changed("result", "offline_checks_passed", False)
    for name in ("external_digest_checked", "closure_history_compared", *(k + "_history_compared" for k in HISTORY)):
        yield name, changed("checks", name, False)
    for metric, value in zip(METRICS, (-1, 1.5, "1", 2**53), strict=True):
        yield metric, changed("checks", metric, value)
    yield "student", changed("outer", "student_key", PRIVATE)
    yield "source", changed("result", "source", PRIVATE)
    yield "token", changed("checks", "token", PRIVATE)
    yield "snapshot_text", changed("result", "snapshot_id", "<i>" + PRIVATE + "</i>")
    yield "student_blob", json.dumps({"student_id": PRIVATE, "score": 76}).encode()


def exercise(page, url, files, output, width, theme):
    captures = []
    page.set_default_timeout(3500)
    page.add_init_script("window.print = () => {window.printed = (window.printed || 0) + 1}")
    page.goto(url)
    source = page.locator("#file")
    report = page.locator("#report")
    checks = page.locator("#tasks input[type=checkbox]")
    expect(page.locator("h1")).to_have_text("수업 백업 점검")
    expect(source).to_be_enabled()
    expect(checks).to_have_count(4)
    expect(report).to_be_hidden()
    assert sorted(page.locator("a").evaluate_all("a => a.map(e => e.getAttribute('href'))")) == sorted(LINKS)

    def layout(label):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, label)
        assert page.evaluate("""[...document.querySelectorAll('button, label, dd, #id, pre')].every(el => {
          const box = el.getBoundingClientRect();
          return !box.width || (box.left >= -1 && box.right <= innerWidth + 1);
        })"""), (width, label)

    def capture(label, section=None):
        if section:
            section.evaluate("el => el.scrollIntoView({block:'start',behavior:'instant'})")
        layout(label)
        name = f"{label}-{width}-{theme}.png"
        page.screenshot(path=output / name, animations="disabled")
        captures.append(name)

    def progress(count=0):
        expect(page.locator("#progress")).to_have_text(f"{count} / 4 확인")
        expect(page.locator("#tasks input:checked")).to_have_count(count)

    def privacy():
        assert source.evaluate("el => !el.value && el.files.length === 0")
        assert PRIVATE not in page.content() and PRIVATE not in page.url
        assert page.evaluate("!localStorage.length && !sessionStorage.length && !window.name")
        assert page.evaluate("async () => !(await indexedDB.databases()).length")
        assert page.evaluate("async () => !('caches' in window) || !(await caches.keys()).length")

    def load(data, state, *, label="", extension=".json"):
        source.set_input_files(dict(name=PRIVATE + extension, mimeType="application/json", buffer=data))
        expect(report).to_have_attribute("data-state", state, timeout=1500)
        expect(report).to_be_visible()
        expect(report).to_be_focused()
        progress()
        if state in ("compared", "manual"):
            actual = json.loads(data)["result"]
            expect(page.locator("#metrics")).to_be_visible()
            expect(page.locator("#id")).to_have_text(actual["snapshot_id"])
            for key in METRICS:
                expect(page.locator("#" + key)).to_have_text(f"{actual['checks'][key]:,}")
        else:
            expect(page.locator("#metrics")).to_be_hidden()
            for key in (*METRICS, "id"):
                expect(page.locator("#" + key)).to_be_empty()
        privacy()
        layout(label or state)

    def clear():
        page.locator("#clear").click()
        expect(source).to_be_focused()
        expect(report).to_be_hidden()
        for key in (*METRICS, "id", "title", "action"):
            expect(page.locator("#" + key)).to_be_empty()
        progress()
        privacy()

    progress()
    capture("entry")
    page.locator("#steps summary").click()
    text = page.locator("#steps pre").inner_text()
    assert 'umask 077' in text and 'rehearse-restore' in text and '--sha256' in text
    assert all('"${' + key + '[@]}"' in text for key in ("ops", "comparison"))
    layout("instructions")
    page.locator("#steps summary").click()
    good = files["rehearsal"]
    load(good, "compared")
    expect(page.locator("#title")).to_contain_text("최신 사본과 대조 완료")
    for index in range(4):
        checks.nth(index).check()
        progress(index + 1)
    capture("verified", report)
    page.locator("#print").click()
    assert page.evaluate("window.printed") == 1
    page.emulate_media(media="print")
    expect(report).to_be_visible()
    expect(page.locator("#picker")).to_be_hidden()
    expect(page.locator("button:visible")).to_have_count(0)
    expect(page.locator("#tasks input:checked")).to_have_count(4)
    page.emulate_media(media="screen")

    load(files["closure-only"], "manual")
    expect(page.locator("#title")).to_contain_text("파기 이력만")
    capture("manual", report)
    checks.first.check()
    clear()
    for kind, hint in (("assignment", "초안"), ("submission", "채점")):
        load(files[kind + "_history_mismatch"], "failed")
        expect(page.locator("#action")).to_contain_text(hint)
        capture(kind + "-stale", report)
        load(good, "compared")
        checks.first.check()
    legacy = json.loads(good)
    del legacy["result"]["checks"]["assignment_history_compared"]
    load(json.dumps(legacy).encode(), "missing")
    expect(page.locator("#title")).to_contain_text("과제 변경 이력 확인 필요")
    capture("older-receipt", report)
    load(json.dumps({"ok": False, "error": PRIVATE, "message": "<strong>" + PRIVATE + "</strong>"}).encode(), "failed")
    load(json.dumps({"ok": False, "error": "assignment_upload_invalid", "message": PRIVATE}).encode(), "failed")
    expect(page.locator("#action")).to_contain_text("ZIP")
    load(good, "invalid", extension=".tar.gz")
    capture("invalid", report)
    invalid = []
    for name, data in invalid_inputs(good):
        checks.first.check()
        try:
            load(data, "invalid", label=name)
        except AssertionError as exc:
            raise AssertionError(f"Wrong verdict for {name} at width {width}") from exc
        invalid.append(name)

    # Delay only the selected file's read. A late reply must not replace a new decision.
    page.evaluate("""() => {
      const text = File.prototype.text;
      File.prototype.text = function () {
        File.prototype.text = text;
        return new Promise(resolve => { window.releaseRead = async () => resolve(await text.call(this)) });
      }
    }""")
    source.set_input_files(dict(name="delayed.json", mimeType="application/json", buffer=good))
    expect(report).to_be_hidden()
    load(files["submission_history_mismatch"], "failed")
    page.evaluate("""async () => {
      await window.releaseRead(); delete window.releaseRead;
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    }""")
    expect(report).to_have_attribute("data-state", "failed")
    clear()
    load(good, "compared", extension=".JSON")
    checks.first.check()
    page.reload()
    expect(report).to_be_hidden()
    expect(page.locator("#id")).to_be_empty()
    progress()
    privacy()
    return captures, invalid


def inspect_links(browser, url):
    # Only the checker's own script is needed. Verify neighbouring pages in a
    # separate no-script context, including the fallback operations path.
    with browser.new_context(offline=True, java_script_enabled=False, service_workers="block",
                             locale="ko-KR", accept_downloads=False) as context:
        page = context.new_page()
        page.set_default_timeout(3000)
        local = {url} | {url.rsplit("/", 1)[0] + "/" + link.split("#")[0] for link in LINKS}
        issues = []

        def allowed(route):
            if route.request.url.split("#", 1)[0] in local:
                route.continue_()
            else:
                issues.append("unexpected adjacent asset")
                route.abort()

        context.route("**/*", allowed)
        for link in LINKS:
            page.goto(url)
            expect(page.locator("#file")).to_be_disabled()
            expect(page.locator("noscript")).to_be_visible()
            if link.endswith("#step-3"):
                page.locator("#steps summary").click()
            page.locator(f'a[href="{link}"]').click()
            page.wait_for_url(url.rsplit("/", 1)[0] + "/" + link)
            if "#" in link:
                expect(page.locator("#" + link.split("#")[1])).to_be_visible()
            else:
                expect(page.locator("h1").first).to_be_visible()
        assert not issues and len(context.pages) == 1 and not context.cookies(), issues


def run(browser, url, files, output):
    inspect_links(browser, url)
    captures = []
    for width, height, theme in SCREENS:
        with browser.new_context(viewport={"width": width, "height": height}, color_scheme=theme,
                                 offline=True, service_workers="block", locale="ko-KR",
                                 accept_downloads=False) as context:
            issues = []
            context.on("weberror", lambda *_: issues.append("browser error"))

            def local_only(route):
                if route.request.url == url:
                    route.continue_()
                else:
                    issues.append("external resource")
                    route.abort()

            context.route("**/*", local_only)
            page = context.new_page()
            page.on("console", lambda m: issues.append("console") if m.type == "error" or PRIVATE in m.text else None)
            page.on("download", lambda *_: issues.append("download"))
            page.on("websocket", lambda *_: issues.append("socket"))
            screenshots, invalid = exercise(page, url, files, output, width, theme)
            captures.extend(screenshots)
            assert not issues and not context.cookies() and len(context.pages) == 1 and page.url == url, issues
    return dict(ok=True, chrome=browser.version, viewports=SCREENS, external_requests=0, cookies=0,
                receipt_files=list(files), links=LINKS, no_script_fallback=True, rejected_inputs=invalid, submission_and_assignment_stale=True,
                failure_then_success=True, cleared_on_change=True, cleared_on_reload=True, late_read_ignored=True,
                legacy_warning=True, browser_storage_empty=True, synthetic=True, simulated_print=True,
                screenshots=captures, production_approved=False)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--folder", type=Path, required=True, help="New installation folder containing CHECK.html")
    parser.add_argument("--reports", type=Path, required=True, help="Synthetic standard or Google receipt folder")
    parser.add_argument("--output", type=Path, required=True, help="New directory for screenshots and check.json")
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or os.path.lexists(args.output):
        parser.error("Run isolated CPython (-IB), with a fresh destination")
    folder = args.folder.resolve(strict=True)
    if folder.name == "CHECK.html" and folder.is_file():
        folder = folder.parent
    raw = inspect_assets(folder)
    reports = args.reports.resolve(strict=True)
    actual = {key: read_file(reports / (key + ".json"), 65536) for key in RECEIPTS}
    for name in RECEIPTS[2:]:
        assert not json.loads(actual[name])["ok"] and json.loads(actual[name])["error"] == name
    assert json.loads(actual["rehearsal"])["result"]["checks"]["assignment_history_compared"] is True
    with TemporaryDirectory(prefix="교실 복구 ", dir=args.output.parent) as temp:
        stage = Path(temp).resolve()
        local = stage / "CHECK.html"
        local.write_bytes(raw)
        for name in {link.split("#")[0] for link in LINKS}:
            (stage / name).write_bytes(read_file(folder / name, 2 << 20))
        captures = stage / "screens"
        captures.mkdir(mode=0o700)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            result = run(browser, local.as_uri(), actual, captures)
        result.update(sha256=sha256(raw).hexdigest(), edition=reports.name,
                      inputs={key: sha256(value).hexdigest() for key, value in actual.items()})
        (captures / "check.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        args.output.mkdir(mode=0o700)
        for path in captures.iterdir():
            path.rename(args.output / path.name)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
