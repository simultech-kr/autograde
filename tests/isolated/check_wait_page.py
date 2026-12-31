"""Check the self-contained classroom wait report in an offline, disposable Chrome profile."""
from argparse import ArgumentParser
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving.receive import _publish, _write
from scripts.qa_files import _cli_path, _read

EDITIONS = ("standard", "google")
WORKERS = ("4", "2")
WAVES = ("first", "second")
ROUTES = ("all", "web", "ide")
PHASES = ("receipt", "published", "visible")
WIDTHS = (320, 390, 464, 465, 752, 753, 944, 945, 1024, 1366)
THEMES = ("light", "dark")
BAD = ("0", "0.000", "-1", "1e2", "1.0001", "1000000", "abc", "3,2")
MIN = Decimal("0.001")


def _data(body, name):
    # Compare the displayed cells against the shipped numbers, not the page's formatter.
    matches = list(re.finditer(rf"\bconst\s+{name}\s*=\s*", body))
    assert len(matches) == 1
    data, _ = json.JSONDecoder(parse_float=Decimal, parse_int=Decimal, object_pairs_hook=_unique).raw_decode(
        body, matches[0].end())
    assert set(data) == set(EDITIONS)
    for entry in data.values():
        assert set(entry) == set(WAVES)
        for wave in entry.values():
            assert set(wave) == set(ROUTES)
            for route in wave.values():
                assert set(route) == set(PHASES)
                for metric in route.values():
                    assert set(metric) == {"p95", "max"}
                    assert all(type(n) is Decimal and n == n.quantize(MIN) for n in metric.values())
                    assert 0 <= metric["p95"] <= metric["max"]
            for phase in PHASES:
                assert wave["all"][phase]["max"] == max(wave[r][phase]["max"] for r in ("web", "ide"))
    return data


def _measurements(page, entry):
    rows = page.locator("#measurements [data-wave][data-route]")
    assert rows.count() == len(WAVES) * len(ROUTES)
    cells = rows.evaluate_all("""rows => rows.flatMap(row =>
      [...row.querySelectorAll('[data-phase] [data-stat]')].map(cell => [
        row.dataset.wave, row.dataset.route, cell.closest('[data-phase]').dataset.phase,
        cell.dataset.stat, cell.innerText, cell.getClientRects().length > 0,
        cell.closest('[data-phase]').getAttribute('aria-label')]))""")
    expected = set(product(WAVES, ROUTES, PHASES, ("p95", "max")))
    for wave, route, phase, stat, text, visible, label in cells:
        key = (wave, route, phase, stat)
        assert visible and key in expected, key
        expected.remove(key)
        metric = entry[wave][route][phase]
        assert text.strip() == format(metric[stat], ".3f"), (key, text, metric[stat])
        assert f"P95 {metric['p95']:.3f}초, 최장 {metric['max']:.3f}초" in label, key
    assert not expected, expected


def _targets(entry):
    limits = [max(entry[w]["all"][p]["max"] for w in WAVES) for p in ("receipt", "visible")]
    assert all(MIN < n <= Decimal("999999.999") for n in limits)
    return tuple(format(n, ".3f") for n in limits)


def _outcome(page, expected):
    result = page.locator("#outcome")
    assert result.is_visible() and result.inner_text().strip()
    assert result.get_attribute("data-state") == expected, (expected, result.get_attribute("data-state"))


def _comparison(page, data, edition, workers, state=None, *, limits=None):
    """Derive each row's verdict from both waves, independent of the selected installation."""
    assert (state in ("empty", "partial", "invalid") and limits is None) or (
        state is None and limits is not None)
    rows = page.locator("#comparison [data-edition][data-workers]").evaluate_all("""rows => rows.map(n => [
      n.dataset.edition, n.dataset.workers, n.dataset.state, n.getAttribute('aria-current') === 'true',
      n.getClientRects().length > 0, [...n.querySelectorAll('[data-goal]')].map(cell =>
        [cell.dataset.goal, cell.innerText.trim(), cell.getClientRects().length > 0])])""")
    remaining = set(product(EDITIONS, WORKERS))
    for ed, count, verdict, selected, visible, cells in rows:
        key = ed, count
        assert key in remaining and visible, key
        remaining.remove(key)
        assert selected == (key == (edition, workers)), key
        targets = _targets(data[count][ed])
        assert len(cells) == 2 and all(shown for _, _, shown in cells)
        assert {goal: text for goal, text, _ in cells} == dict(zip(("receipt", "visible"), targets)), key
        expected = state
        if limits is not None:
            over = any(Decimal(value) > Decimal(limit) for value, limit in zip(targets, limits, strict=True))
            expected = "over" if over else "within"
        assert verdict == expected, (key, verdict, expected)
        if selected:
            _outcome(page, expected)
    assert not remaining, remaining


def _private(page):
    assert not page.context.cookies() and len(page.context.pages) == 1
    assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length && !window.name &&
      !(await indexedDB.databases()).length && (!globalThis.caches || !(await caches.keys()).length)""")


def _layout(page, width):
    page.set_viewport_size(dict(width=width, height=900))
    report = page.evaluate("""async () => {
      await document.fonts.ready;
      const root = document.documentElement;
      const nodes = [root, ...document.querySelectorAll(
        'main,section,h1,h2,#outcome,#issues li,#measurements,[data-wave][data-route],button,select,input,' +
        '#comparison,[data-workers][data-edition],[data-goal]')];
      const overflow = nodes.filter(n => {
        const r = n.getBoundingClientRect();
        if (!n.getClientRects().length) return false;
        return r.left < -1 || r.right > root.clientWidth + 1 ||
          (n.clientWidth && n.scrollWidth > n.clientWidth + 1);
      }).map(n => n.id || n.tagName);
      return {overflow, colors:[root, document.body, document.querySelector('main')].map(n => {
        const style = getComputedStyle(n);
        return [style.color, style.backgroundColor];
      })};
    }""")
    assert not report["overflow"], (width, report["overflow"])
    return report["colors"]


def _fields(page):
    assert page.locator("#incomplete").is_hidden()
    assert page.locator("html").get_attribute("lang").startswith("ko")
    assert page.get_by_role("heading", level=1).count() == 1
    assert page.get_by_role("main").count() == 1
    assert page.locator("#outcome").evaluate("""n => !!n.closest(
      '[role=status],[aria-live=polite],[aria-live=assertive]')""")
    for field in ("edition", "workers", "receipt-target", "visible-target", "reset", "print"):
        item = page.locator("#" + field)
        assert item.is_visible() and item.is_enabled()
        assert item.evaluate("""n => n.tabIndex >= 0 && !!(
          n.getAttribute('aria-label')?.trim() ||
          document.getElementById(n.getAttribute('aria-labelledby'))?.innerText.trim() ||
          [...(n.labels || [])].some(l => l.innerText.trim()) ||
          (n.tagName === 'BUTTON' && n.innerText.trim()))"""), field
        if field.endswith("-target"):
            assert item.get_attribute("inputmode") == "decimal"
            assert item.evaluate("n => n.type") == "text"


def _exercise(page, data, edition, workers, capture):
    entry = data[workers][edition]
    q = page.locator
    receipt, visible = q("#receipt-target"), q("#visible-target")
    q("#edition").select_option(edition)
    q("#workers").select_option(workers)
    _comparison(page, data, edition, workers, "empty")
    _measurements(page, entry)
    a, b = _targets(entry)
    assert q("#receipt-max").inner_text() == a and q("#visible-max").inner_text() == b
    title = q("#edition option:checked").text_content()
    context = f"{title} · 작업자 {workers}개"
    assert q("#edition-title").inner_text() == title
    assert q("#workers-title").inner_text() == f"작업자 {workers}개"
    assert context in q("#scope").inner_text()
    assert q("#print-context").is_hidden()
    assert q("#measurements th[scope=row]").count() == 6 and q("#measurements th[scope=col]").count() == 4
    receipt.fill(a)
    _comparison(page, data, edition, workers, "partial")
    visible.fill(b)
    _comparison(page, data, edition, workers, limits=(a, b))
    # Dispatch and inspect within a single browser task to rule out a blur-only handler.
    for box, limit in ((receipt, a), (visible, b)):
        for value, state in ((format(Decimal(limit) - MIN, ".3f"), "over"), (limit, "within")):
            assert box.evaluate("""(n, value) => {
              n.value = value;
              n.dispatchEvent(new Event('input', {bubbles:true}));
              return document.querySelector('#outcome').dataset.state;
            }""", value) == state
            _outcome(page, state)
            _comparison(page, data, edition, workers, limits=(receipt.input_value(), visible.input_value()))
    _private(page)
    for box, other in ((receipt, visible), (visible, receipt)):
        other.fill("")
        _outcome(page, "partial")
        for value in BAD:
            box.fill(value)
            _outcome(page, "invalid")
            assert box.get_attribute("aria-invalid") == "true"
            error_id = box.get_attribute("id").replace("-target", "-error")
            assert error_id in box.get_attribute("aria-describedby").split()
            assert q("#" + error_id).is_visible() and q("#" + error_id).inner_text().strip()
        box.fill("999999.999")
        _outcome(page, "partial")
        assert box.get_attribute("aria-invalid") != "true"
        other.fill("0.001")
        _outcome(page, "over")
    receipt.fill("0.001")
    visible.fill("0.001")
    _outcome(page, "over")
    issues = q("#issues li:visible").all_inner_texts()
    assert len(issues) == 4 and q("#measurements td.excess").count() == 12
    for wave, route in product(WAVES, ("web", "ide")):
        title = ("첫 제출" if wave == "first" else "재제출") + " · " + ("학생 웹" if route == "web" else "IDE API")
        line, = [item for item in issues if title in item]
        for phase in ("receipt", "visible"):
            assert format(entry[wave][route][phase]["max"], ".3f") in line
    _layout(page, 320)
    receipt.fill("-1")
    _comparison(page, data, edition, workers, "invalid")
    assert q("#issues li:visible").count() == 4
    receipt.fill(a)
    visible.fill(b)
    _outcome(page, "within")
    assert q("#issues li:visible, #measurements td.excess").count() == 0

    page.set_viewport_size(dict(width=1024, height=900))
    calls = page.evaluate("window.printCalls")
    q("#print").press("Enter")
    assert page.evaluate("window.printCalls") == calls + 1
    page.emulate_media(media="print")
    assert q("button:visible, input:visible, select:visible").count() == 0
    assert q(".record:visible tbody tr").count() == 4
    assert q("#print-context").is_visible() and context in q("#print-context").inner_text()
    assert a in q("#receipt-print").inner_text() and b in q("#visible-print").inner_text()
    _outcome(page, "within")
    _measurements(page, entry)
    _comparison(page, data, edition, workers, limits=(a, b))
    page.emulate_media(media="screen")

    colors = {}
    for theme in THEMES:
        page.emulate_media(media="screen", color_scheme=theme)
        for width in WIDTHS:
            colors[theme] = _layout(page, width)
            if (edition, workers, theme, width) in (("standard", "4", "light", 1366),
                                                     ("google", "2", "dark", 390)):
                page.evaluate("scrollTo(0, 0)")
                capture[theme] = page.screenshot(full_page=True, animations="disabled")
        visible.fill("0")
        _outcome(page, "invalid")
        _layout(page, 320)
        visible.fill(b)
        _outcome(page, "within")
    assert colors["light"] != colors["dark"]
    _private(page)
    q("#reset").press("Enter")
    _comparison(page, data, edition, workers, "empty")
    assert q("#edition").input_value() == edition and q("#workers").input_value() == workers
    assert page.evaluate("document.activeElement.id") == "receipt-target"
    assert receipt.input_value() == visible.input_value() == ""
    assert q("#issues li:visible").count() == 0


def _retain_goals(page, data):
    """One threshold pair must survive either selector and be applied to the newly shown rows."""
    q = page.locator
    q("#edition").focus()
    for control in ("workers", "print", "receipt-target", "visible-target", "reset"):
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.id") == control
    limits = _targets(data["4"]["standard"])
    q("#receipt-target").fill(limits[0])
    q("#visible-target").fill(limits[1])
    assert q("#workers").input_value() == "2" and q("#edition").input_value() == "google"
    for selector, edition, workers in (("workers", "google", "4"), ("edition", "standard", "4"),
                                       ("workers", "standard", "2"), ("edition", "google", "2")):
        q("#" + selector).select_option(edition if selector == "edition" else workers)
        assert q("#edition").input_value() == edition and q("#workers").input_value() == workers
        assert (q("#receipt-target").input_value(), q("#visible-target").input_value()) == limits
        _comparison(page, data, edition, workers, limits=limits)
        entry = data[workers][edition]
        _measurements(page, entry)
        assert (q("#receipt-max").inner_text(), q("#visible-max").inner_text()) == _targets(entry)


def run(html, output):
    assert output.parent.resolve(strict=True) == output.parent and not os.path.lexists(output)
    body = _read(html, 1 << 20)
    text = body.decode("utf-8")
    data = {"4": _data(text, "DEFAULT_DATA"), "2": _data(text, "DATA")}
    capture, requests, errors = {}, [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            chrome = browser.version
            context = browser.new_context(offline=True, locale="ko-KR", service_workers="block")
            context.add_init_script("window.printCalls = 0; window.print = () => { window.printCalls++; };")
            context.on("request", lambda request: requests.append(request.url))
            page = context.new_page()
            page.set_default_timeout(4000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda item: errors.append(item.text) if item.type == "error" else None)
            page.on("websocket", lambda socket: errors.append("websocket"))
            page.goto(html.as_uri())
            _fields(page)
            q = page.locator
            assert q("#edition").input_value() == "standard" and q("#workers").input_value() == "4"
            _comparison(page, data, "standard", "4", "empty")
            for workers, edition in product(WORKERS, EDITIONS):
                _exercise(page, data, edition, workers, capture)
            assert page.evaluate("window.printCalls") == 4
            _retain_goals(page, data)
            _private(page)
            page.reload()
            _comparison(page, data, "standard", "4", "empty")
            assert q("#edition").input_value() == "standard" and q("#workers").input_value() == "4"
            assert q("#receipt-target").input_value() == q("#visible-target").input_value() == ""
            _private(page)
            assert not errors and requests == [html.as_uri()] * 2, (len(errors), len(requests))
        finally:
            browser.close()
    assert _read(html, 1 << 20) == body and set(capture) == set(THEMES)
    summary = dict(html_sha256=sha256(body).hexdigest(), chrome=chrome, widths=WIDTHS,
                   themes=THEMES, editions=EDITIONS, workers=[int(n) for n in WORKERS],
                   layouts=len(WIDTHS)*len(THEMES)*len(EDITIONS)*len(WORKERS),
                   measurement_values=144, comparison_rows=4, goals_retained=True,
                   keyboard=True, print=True, external_requests=0,
                   storage_empty=True, boundary=True, invalid=True, reset=True,
                   passed=True, production_approved=False)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "screens"
        stage.mkdir(mode=0o700)
        for key, payload in capture.items():
            _write(stage / (key + ".png"), payload)
        _write(stage / "summary.json", (json.dumps(summary, sort_keys=True) + "\n").encode())
        _publish(stage, output)
    return summary


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--html", required=True, type=_cli_path)
    cli.add_argument("--output", required=True, type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode):
        cli.error("Use Python -IB with assertions enabled.")
    os.umask(0o077)
    print(json.dumps(run(args.html, args.output), sort_keys=True))
