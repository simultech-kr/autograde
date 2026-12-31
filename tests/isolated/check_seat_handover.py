"""Check the offline handover form in Chrome. This does not certify any physical classroom."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read

GUIDE = ROOT / "docs/guide/seat-handover.html"
WIDTHS = (320, 390, 768, 1366)
THEMES = ("light", "dark")
RADIO = 'input[type="radio"]'
VERDICTS = {"pending": "확인 중", "fail": "사용 보류", "pass": "현장 점검 완료"}

# Keep browser print dialogs off the host and detect storage use even if the page later clears it.
PROBES = """(() => {
  window.printCalls = 0;
  window.print = () => { window.printCalls++; };
  window.storageReads = [];
  for (const name of ['localStorage', 'sessionStorage', 'indexedDB', 'caches']) {
    const prop = Object.getOwnPropertyDescriptor(window, name);
    if (prop?.get && prop.configurable)
      Object.defineProperty(window, name, {...prop, get() {
        window.storageReads.push(name);
        return prop.get.call(window);
      }});
  }
})()"""


def check_answers(page, results):
    status = "fail" if "fail" in results else "pending" if "pending" in results else "pass"
    expect(page.locator("#verdict")).to_contain_text(VERDICTS[status])
    assert page.locator("fieldset").evaluate_all(
        "sets => sets.map(group => group.querySelector('input:checked')?.value)") == results
    assert page.locator("#bar").evaluate("bar => bar.value") == 12 - results.count("pending")
    return status


def check_export(page, status, results, identities):
    assert check_answers(page, results) == status
    with page.expect_download() as event:
        page.locator("#save").click()
    download = event.value
    try:
        assert download.suggested_filename.endswith(".json") and download.failure() is None
        path = download.path()
        assert 0 < path.stat().st_size <= 8192
        raw = path.read_bytes()
        report = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        assert raw == (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode()
    finally:
        download.delete()
    ids = [item["id"] for item in report["checks"]]
    assert len(set(ids)) == len(ids) == 12 and all(i and i in pool for i, pool in zip(ids, identities))
    assert report["manual"] is True and report["production_approved"] is False
    assert report == {"schema": "autograde-seat-check-v1", "manual": True, "production_approved": False,
                      "status": status, "checks": [{"id": i, "result": r} for i, r in zip(ids, results)]}
    return raw


def choose(group, result):
    radio = group.locator(f'{RADIO}[value="{result}"]')
    label = group.locator(f'label:has({RADIO}[value="{result}"])')
    if label.count():
        label.click()
    else:
        radio.check()
    expect(radio).to_be_checked()


def next_target(page, index):
    page.locator("#next").click()
    page.wait_for_function("""index => {
        const entry = document.querySelectorAll('fieldset')[index];
        const focus = document.activeElement;
        const rect = focus.getBoundingClientRect();
        return (entry === focus || (entry.contains(focus) && focus.matches('input[type=radio]'))) &&
            rect.bottom > 0 && rect.top < innerHeight;
    }""", arg=index)


def malformed_files(raw):
    """Change one property of the actual download, keeping other fields and spacing intact."""
    report = json.loads(raw)
    checks = report["checks"]
    first, *others = checks

    def alter(**changes):
        return (json.dumps({**report, **changes}, ensure_ascii=False, indent=2) + "\n").encode()

    duplicate = raw.replace(b'"manual": true,', b'"manual": true,\n  "manual": true,', 1)
    assert duplicate != raw and json.loads(duplicate) == report
    return {
        "empty": b"",
        "broken_json": raw[:20],
        "invalid_utf8": b"\xff" + raw,
        "bom": b"\xef\xbb\xbf" + raw,
        "missing_lf": raw[:-1],
        "compact": json.dumps(report).encode() + b"\n",
        "duplicate_key": duplicate,
        "nested_duplicate_key": raw.replace(b'"result": "pass"', b'"result": "pass",\n      "result": "pass"', 1),
        "bad_schema": alter(schema="autograde-seat-check-v2"),
        "fake_approval": alter(production_approved=True),
        "not_manual": alter(manual=False),
        "wrong_total": alter(status="pass"),
        "foreign_field": alter(note="not-a-saved-field"),
        "extra_check_field": alter(checks=[dict(first, note="not-a-saved-field"), *others]),
        "missing_check": alter(checks=others),
        "repeated_check": alter(checks=[first, first, *others[1:]]),
        "wrong_order": alter(checks=list(reversed(checks))),
        "unknown_id": alter(checks=[dict(first, id="other"), *others]),
        "unknown_verdict": alter(checks=[dict(first, result="unknown"), *others]),
        "over_8k": raw.ljust(8193, b" "),
        "wrong_extension": raw,
    }


def select_file(page, data, filename="seat.json"):
    with page.expect_file_chooser() as choice:
        page.locator("#load").click()
    chooser = choice.value
    assert chooser.element.get_attribute("id") == "file" and not chooser.is_multiple()
    # The file picker resets its previous feedback before validating a new choice.
    expect(page.locator("#fileStatus")).to_be_empty()
    chooser.set_files({"name": filename, "mimeType": "application/json", "buffer": data})


def load_valid(page, data, before, *, cancel=False):
    select_file(page, data)
    dialog = page.locator("#loadDialog")
    expect(dialog).to_be_visible()
    results = [item["result"] for item in json.loads(data)["checks"]]
    expect(dialog.locator("#preview")).to_have_text(
        f"정상 {results.count('pass')}건 · 문제 {results.count('fail')}건 · 미확인 {results.count('pending')}건")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    # Selecting the file must never apply its answers without approval.
    check_answers(page, before)
    dialog.locator("#cancelLoad" if cancel else "#confirmLoad").click()
    expect(dialog).to_be_hidden()
    if cancel:
        check_answers(page, before)
    else:
        expect(page.locator("#fileStatus")).to_contain_text("불러왔습니다")
        expect(page.locator("#fileStatus")).to_be_visible()
        check_answers(page, results)


def check_imports(page, pending_file, mixed_file, pass_file, identities):
    pending, passed = ["pending"] * 12, ["pass"] * 12
    expect(page.locator('input#file[type="file"]')).to_be_hidden()
    load_valid(page, pending_file, passed, cancel=True)
    load_valid(page, pending_file, passed)
    choose(page.locator("fieldset").nth(3), "pass")
    current = pending.copy()
    current[3] = "pass"
    invalid = malformed_files(mixed_file)
    for name, data in invalid.items():
        select_file(page, data, "seat.txt" if name == "wrong_extension" else "seat.json")
        page.wait_for_function("() => document.querySelector('#fileStatus').textContent || document.querySelector('#loadDialog').open")
        assert not page.locator("#loadDialog").is_visible(), name
        status = page.locator("#fileStatus")
        expect(status).to_contain_text("불러올 수 없습니다")
        expect(status).to_be_visible()
        assert "not-a-saved-field" not in page.locator("body").inner_text()
        check_answers(page, current)
    load_valid(page, mixed_file, current)
    mixed = [item["result"] for item in json.loads(mixed_file)["checks"]]
    next_target(page, 5)
    assert check_export(page, "fail", mixed, identities) == mixed_file
    choose(page.locator("fieldset").nth(5), "pass")
    mixed[5] = "pass"
    next_target(page, 11)
    load_valid(page, pass_file, mixed)
    expect(page.locator("#next")).to_be_disabled()
    return len(invalid)


def check_view(page, url, theme, width, output):
    # A fragment-only navigation to the same file may keep the prior document.
    page.goto("about:blank")
    page.emulate_media(media="screen", color_scheme=theme)
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(url)
    expect(page.locator("section:visible")).to_have_count(4)
    expect(page.locator("section fieldset:visible")).to_have_count(12)
    groups = page.locator("fieldset")
    identities = groups.evaluate_all("""groups => groups.map(g => [
        g.id, g.dataset.id, g.dataset.check, g.querySelector('input[type=radio]').name
    ])""")
    assert groups.evaluate_all("""groups => groups.length === 12 && groups.every(g =>
        Array.from(g.querySelectorAll('input[type=radio]'), r => r.value).sort().join() === 'fail,pass,pending'
        && g.querySelectorAll('input:checked').length === 1 && g.querySelector('input:checked').value === 'pending')""")
    assert page.evaluate("""() => {
        const rects = Array.from(document.querySelectorAll('section'), node => node.getBoundingClientRect());
        return rects.every((r,i) => i === 0 || rects[i-1].bottom <= r.top + 1)
            && document.documentElement.scrollWidth <= innerWidth;
    }""")
    if (theme, width) in (("light", 1366), ("dark", 390)):
        page.screenshot(path=output / f"{theme}-{width}.png")
    links = page.locator("nav a")
    hrefs = links.evaluate_all("items => items.map(a => a.getAttribute('href'))")
    assert len(hrefs) == len(set(hrefs)) == 4
    for index, href in enumerate(hrefs):
        assert href.startswith("#") and len(href) > 1
        links.nth(index).press("Enter")
        page.wait_for_url(url + href)
        expect(page.locator(href)).to_be_in_viewport()
    pending = ["pending"] * 12
    pending_file = check_export(page, "pending", pending, identities)
    choose(groups.nth(0), "pass")
    next_target(page, 1)
    choose(groups.nth(11), "fail")
    choose(groups.nth(5), "fail")
    next_target(page, 5)
    page.locator("#reset").click()
    page.locator("#cancelReset").click()
    mixed = pending.copy()
    mixed[0], mixed[5], mixed[11] = "pass", "fail", "fail"
    mixed_file = check_export(page, "fail", mixed, identities)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for i in range(1, 12):
        choose(groups.nth(i), "pass")
    expect(page.locator("#next")).to_be_disabled()
    pass_file = check_export(page, "pass", ["pass"] * 12, identities)
    rejected = check_imports(page, pending_file, mixed_file, pass_file, identities)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#print").click()
    page.wait_for_function("() => window.printCalls === 1")
    page.emulate_media(media="print")
    assert not page.locator("nav:visible,button:visible").count()
    assert page.locator("fieldset:visible").count() == 12
    page.emulate_media(media="screen")
    page.locator("#reset").click()
    page.locator("#confirmReset").click()
    expect(page.locator("#verdict")).to_contain_text(VERDICTS["pending"])
    assert page.locator("fieldset input[value=pending]:checked").count() == 12
    expect(page.locator("#next")).to_be_enabled()
    assert page.evaluate("window.storageReads") == []
    return rejected


def run(output):
    url = GUIDE.as_uri()
    source = _read(GUIDE, 256 << 10)
    assert output.is_absolute() and output.parent.resolve(strict=True) == output.parent
    output.mkdir(mode=0o700)
    errors = []
    rejected = []

    def local(target):
        return target.partition("#")[0] == url or target.startswith(("blob:", "data:")) or target == "about:blank"

    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        context = browser.new_context(offline=True, accept_downloads=True, service_workers="block",
                                      reduced_motion="reduce", locale="ko-KR")
        context.add_init_script(PROBES)
        context.route("**/*", lambda route: route.continue_() if local(route.request.url) else route.abort())
        context.on("request", lambda r: errors.append("network") if not local(r.url) else None)
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        page.on("console", lambda m: errors.append(m.type) if m.type == "error" else None)
        page.on("websocket", lambda _: errors.append("websocket"))
        page.set_default_timeout(6000)
        for theme in THEMES:
            for width in WIDTHS:
                rejected.append(check_view(page, url, theme, width, output))
                assert not errors and not context.cookies() and len(context.pages) == 1
        version = browser.version
        context.close()
    assert not errors and _read(GUIDE, 256 << 10) == source
    assert {p.name for p in output.iterdir()} == {"light-1366.png", "dark-390.png"}
    count = len(THEMES) * len(WIDTHS)
    assert len(rejected) == count and len(set(rejected)) == 1
    result = dict(passed=True, production_approved=False, manual=False, chrome=version, views=count,
                  themes=THEMES, widths=WIDTHS, height=800, keyboard_links=4 * count,
                  checks_per_view=12, downloads=4 * count, print_views=count, offline=True,
                  imports_confirmed=3 * count, imports_cancelled=count, round_trips=count,
                  invalid_cases=rejected[0], imports_rejected=sum(rejected),
                  external_requests=0, storage_reads=0, errors=errors, guide_sha256=sha256(source).hexdigest())
    with (output / "summary.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or not sys.flags.dont_write_bytecode:
        parser.error("Python -IB로 실행하세요.")
    os.umask(0o077)
    run(args.output)
