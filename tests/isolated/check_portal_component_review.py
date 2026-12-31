"""Check a locally built review kit in offline Chrome.

Run with --kit DIR --evidence EMPTY_DIR. Never opens the installer archives.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from time import monotonic
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright


SCREENS = [(1440, 940, "light"), (768, 900, "light"), (320, 760, "dark"), (390, 844, "dark")]
MENU = ("review", "files", "records")
TOPICS = ("all", "missing", "version", "source", "extra")
ITEMS = "#list button[data-id]:visible"


def _file(root, name):
    path = root / name
    assert name and not Path(name).is_absolute() and ".." not in Path(name).parts, name
    assert path.resolve(strict=True) == path and path.is_file(), name
    return path


def _links(root, locator, expected):
    links = locator.evaluate_all("links => links.map(a => [a.href, a.target, a.rel])")
    targets = []
    for href, target, rel in links:
        assert target == "_blank" and {"noopener", "noreferrer"} <= set(rel.split())
        url = urlsplit(href)
        assert url.scheme == "file" and not url.netloc and not url.query, href
        targets.append(Path(unquote(url.path)).relative_to(root).as_posix())
    assert sorted(expected) == sorted(targets), targets
    for target in targets:
        _file(root, target)


def _fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.viewport_size


def _menu(page, section):
    expect(page.locator(f"a[href='#{section}'][aria-current=page]")).to_be_visible()
    expect(page.locator(f"#{section}")).to_be_visible()
    _fits(page)
    boxes = []
    for key in MENU:
        link = page.locator(f"a[href='#{key}']")
        assert (link.get_attribute("aria-current") == "page") == (key == section)
        box = link.bounding_box()
        assert box and box["width"] >= 44 and box["height"] >= 44
        boxes.append(tuple(round(box[k]) for k in ("x", "y", "width", "height")))
    assert len({(y, h) for x, y, w, h in boxes}) == 1, boxes
    assert all(a[0] + a[2] <= b[0] + 1 for a, b in zip(boxes, boxes[1:])), boxes
    return boxes


def _navigate(page, section):
    page.locator(f"a[href='#{section}']").press("Enter")
    return _menu(page, section)


def _layout(page, evidence):
    for width, height, theme in SCREENS:
        page.set_viewport_size(dict(width=width, height=height))
        page.emulate_media(color_scheme=theme, reduced_motion="reduce")
        assert page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches") == (theme == "dark")
        boxes = _menu(page, "review")
        page.evaluate("scrollTo(0, document.body.scrollHeight)")
        assert _menu(page, "review") == boxes
        for key in ("files", "records", "review"):
            assert _navigate(page, key) == boxes, (width, key, boxes)
        page.evaluate("scrollTo(0, 0)")
        if width == 1440:
            assert page.evaluate("""() => {
                const coords = selector => [...document.querySelectorAll(selector)]
                    .map(el => Math.round(el.getBoundingClientRect().x));
                const columns = coords('.head.columns > span');
                const cells = coords('#list button:first-child > span');
                return columns.length === 4 && columns.every((x, i) => Math.abs(x - cells[i]) <= 1);
            }""")
            page.screenshot(path=evidence / "desktop.png", animations="disabled")
        button = page.locator(ITEMS).first
        button.press("Enter")
        modal = page.locator("dialog#detail")
        expect(modal).to_be_visible()
        assert modal.evaluate("el => el.matches(':modal') && el.contains(document.activeElement)")
        assert modal.evaluate("el => el.scrollWidth <= el.clientWidth && el.offsetWidth <= innerWidth")
        if width == 390:
            page.screenshot(path=evidence / "mobile-dark.png", animations="disabled")
        page.keyboard.press("Escape")
        expect(modal).to_be_hidden()
        expect(button).to_be_focused()
        page.evaluate("scrollTo(0, 0)")


def _matches(page, rows):
    expected = sorted(r["id"] for r in rows)
    found = page.locator(ITEMS).evaluate_all("buttons => buttons.map(b => b.dataset.id).sort()")
    assert found == expected, (found, expected)
    count = page.locator("#count").inner_text().replace(",", "")
    assert re.search(rf"(?<!\d){len(rows)}(?!\d)", count), count
    _fits(page)


def _defaults(page, rows):
    for name in ("find", "edition", "target", "filter"):
        expect(page.locator("#" + name)).to_have_value("")
    expect(page.locator("#topics [aria-pressed=true]")).to_have_attribute("data-topic", "all")
    _matches(page, rows)


def _filters(page, rows):
    ui = page.locator
    for topic in TOPICS[1:] + ("all",):
        ui(f"#topics button[data-topic='{topic}']").click()
        expect(ui("#topics [aria-pressed=true]")).to_have_attribute("data-topic", topic)
        _matches(page, [r for r in rows if topic == "all" or r["topic"] == topic])
    ui("#find").fill("autograde-no-component-with-this-name")
    _matches(page, [])
    ui("#find").fill(rows[0]["title"])
    expect(ui(f"#list button[data-id='{rows[0]['id']}']")).to_be_visible()
    ui("#find").clear()
    for name, part, choices in (("edition", 0, ["standard", "google"]),
                                 ("target", 1, ["macos-arm64", "ubuntu-amd64", "ubuntu-arm64"])):
        for value in choices:
            ui("#" + name).select_option(value)
            _matches(page, [r for r in rows if any(t.split("/")[part] == value for t in r["targets"])])
        ui("#" + name).select_option("")
    ui("#filter").select_option("compared")
    _matches(page, [])
    ui("#reset").click()
    _defaults(page, rows)


def _open_bom(page, link, source):
    # Chrome may open file:// JSON in a new tab even with the download attribute.
    downloads, tabs = [], []
    before = page.url
    on_download, on_popup = downloads.append, tabs.append
    page.on("download", on_download)
    page.on("popup", on_popup)
    try:
        link.click()
        deadline = monotonic() + 5
        while not (downloads or tabs) and monotonic() < deadline:
            page.wait_for_timeout(25)
    finally:
        page.remove_listener("download", on_download)
        page.remove_listener("popup", on_popup)
    assert page.url == before and len(downloads) + len(tabs) == 1, source.name
    if downloads:
        item = downloads[0]
        assert item.suggested_filename == source.name
        assert item.path().read_bytes() == source.read_bytes(), source.name
        item.delete()
        return "download"
    with tabs[0] as viewer:
        viewer.wait_for_load_state("load")
        assert viewer.url == source.as_uri() and not viewer.evaluate("!!window.opener")
        assert json.loads(viewer.locator("pre").first.text_content()) == json.loads(source.read_bytes())
    return "new-tab"


def _files(page, kit, index):
    ui = page.locator
    _navigate(page, "files")
    documents = [entry["bom"] for entry in [*index["profiles"], index["update"]]]
    downloads = ui("#files a[download]")
    expect(downloads).to_have_count(7)
    _links(kit, downloads, documents)
    results = {}
    for link in downloads.all():
        source = _file(kit, link.get_attribute("href"))
        results[source.name] = _open_bom(page, link, source)
        _menu(page, "files")
    assert len(results) == 7
    for profile in index["profiles"]:
        key = profile["key"]
        edition, target = key.split("/")
        card = ui(f"#files [data-key='{key}']")
        expect(card).to_contain_text(profile["file"])
        expect(card).to_contain_text(profile["sha256"])
        card.locator("summary").click()
        _links(kit, card.locator("details a"), [f"current/{key}/{name}" for name in ("NOTICES.txt", "review.json")])
        card.locator("button").click()
        _menu(page, "review")
        expect(ui("#edition")).to_have_value(edition)
        expect(ui("#target")).to_have_value(target)
        _matches(page, [r for r in index["rows"] if key in r["targets"]])
        _navigate(page, "files")
    update = index["update"]
    card = ui("#files article").filter(has=ui(f"a[href='{update['bom']}']"))
    expect(card).to_contain_text(update["file"])
    expect(card).to_contain_text(update["sha256"])
    card.locator("button").click()
    _menu(page, "review")
    expect(ui("#edition")).to_have_value("")
    expect(ui("#target")).to_have_value("update")
    _matches(page, [r for r in index["rows"] if r["id"] in update["cases"]])
    ui("#reset").click()
    return results


def _details(page, kit, rows):
    ui = page.locator
    states = {r["id"]: "open" for r in rows}
    searched = False
    for i, row in enumerate(rows):
        button = ui(f"#list button[data-id='{row['id']}']")
        button.click()
        expect(ui("#item-title")).to_have_text(row["title"])
        expect(ui("#hash")).to_have_text(row["sha256"])
        expect(ui("#summary")).to_have_text(row["summary"])
        expect(ui("#todo")).to_have_text(row["remaining"])
        _links(kit, ui("#case-file"), [row["path"]])
        for key in ("notices", "sources"):
            _links(kit, ui(f"#{key} a"), row[key])
        if not searched and row["sources"]:
            ui("#source-title").click()
            if ui("#source-search").is_visible():
                ui("#source-search").fill("autograde-no-reference-with-this-name")
                expect(ui("#sources a")).to_have_count(0)
                ui("#source-search").clear()
                expect(ui("#sources a")).to_have_count(len(row["sources"]))
                searched = True
        expect(ui("input[name=check][value=open]")).to_be_checked()
        if i < 2:
            state = ("followup", "compared")[i]
            ui(f"input[name=check][value={state}]").check()
            states[row["id"]] = state
        ui("#close").click()
        expect(ui("#detail")).to_be_hidden()
        expect(button).to_be_focused()
        expect(button.locator("[data-state]")).to_have_attribute("data-state", states[row["id"]])
    for state in ("open", "followup", "compared"):
        ui("#filter").select_option(state)
        _matches(page, [r for r in rows if states[r["id"]] == state])
    return states


def _export(page, selector):
    with page.expect_download() as event:
        page.locator(selector).click()
    item = event.value
    assert item.suggested_filename.endswith(".json")
    record = json.loads(item.path().read_bytes())
    item.delete()
    return record


def _records(page, index, expected):
    ui = page.locator
    assert _export(page, "#save") == expected
    _navigate(page, "records")
    assert _export(page, "#download") == expected
    _navigate(page, "review")
    ui("#find").fill("not-found")
    page.reload()
    _defaults(page, index["rows"])
    _navigate(page, "records")
    empty = dict(expected, states=dict.fromkeys(expected["states"], "open"))
    assert _export(page, "#download") == empty

    def load(record):
        payload = record if isinstance(record, bytes) else json.dumps(record).encode()
        ui("#load").set_input_files(dict(name="review.json", mimeType="application/json", buffer=payload))

    load(expected)
    expect(ui("#changes")).to_contain_text("2건")
    ui("#cancel").click()
    assert _export(page, "#download") == empty
    load(expected)
    ui("#apply").click()
    _navigate(page, "records")
    assert _export(page, "#download") == expected
    states = empty["states"]
    first = next(iter(states))
    bad = {
        "invalid-json": b"{",
        "duplicate-key": b'{"schema":"duplicate",' + json.dumps(empty).encode()[1:],
        "oversized": b" " * 131072 + json.dumps(empty).encode(),
        "wrong-schema": dict(empty, schema="invalid"),
        "wrong-release": dict(empty, release="R10.49.51"),
        "wrong-index": dict(empty, index_sha256="0" * 64),
        "missing-id": dict(empty, states={k: v for k, v in states.items() if k != first}),
        "extra-id": dict(empty, states=dict(states, unknown="open")),
        "invalid-state": dict(empty, states={**states, first: "invalid"}),
    }
    expect(ui("#status")).to_have_attribute("role", "status")
    for record in bad.values():
        load(empty)
        expect(ui("#apply")).to_be_visible()
        load(record)
        expect(ui("#status.error")).to_be_visible()
        assert ui("#status").inner_text().strip()
        assert not (ui("#apply").is_visible() and ui("#apply").is_enabled())
        # Check the visible result after every error without triggering Chrome's
        # automatic-download limit. Compare the full saved map after the batch.
        assert ui("#totals b").all_text_contents() == [f"{len(states) - 2}건", "1건", "1건"]
    assert _export(page, "#download") == expected
    _navigate(page, "review")
    ui("#filter").select_option("compared")
    _matches(page, [r for r in index["rows"] if expected["states"][r["id"]] == "compared"])
    return list(bad)


def _check_kit(kit, raw, index):
    # Rebuild the inline script from the checked-out template before Chromium executes it.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    try:
        from scripts.build_portal_components import screen
    finally:
        sys.path.pop(0)
    start = _file(kit, "START.html")
    assert start.read_bytes() == screen(raw), "START.html differs from the local review template"
    for entry in [*index["profiles"], index["update"]]:
        bom = _file(kit, entry["bom"])
        assert sha256(bom.read_bytes()).hexdigest() == entry["bom_sha256"], bom.name
    for row in index["rows"]:
        assert json.loads(_file(kit, row["path"]).read_bytes())["item"] == row, row["id"]
    return start


def run(kit, evidence):
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    if evidence.is_relative_to(kit):
        raise ValueError("Use a separate evidence directory")
    raw = _file(kit, "index.json").read_bytes()
    index = json.loads(raw)
    rows = index["rows"]
    assert index["release"] in {"R10.49.52", "R10.49.53", "R10.49.54", "R10.49.55", "R10.49.56"}
    assert len(index["profiles"]) == 6
    assert len({r["id"] for r in rows}) == len(rows) >= 2
    start = _check_kit(kit, raw, index)
    evidence.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(evidence.iterdir()):
        raise ValueError("Use an empty evidence directory")
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        with browser.new_context(offline=True, locale="ko-KR", accept_downloads=True,
                                 service_workers="block") as context:
            def block(route):
                errors.append("network request")
                route.abort()

            context.route(re.compile(r"^https?:"), block)
            context.route_web_socket("**/*", lambda ws: (errors.append("socket"), ws.close()))
            page = context.new_page()
            page.set_default_timeout(5_000)
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.goto(start.as_uri())
            assert not page.evaluate("navigator.onLine")
            _defaults(page, rows)
            _layout(page, evidence)
            page.set_viewport_size(dict(width=1440, height=940))
            page.emulate_media(color_scheme="light")
            _filters(page, rows)
            documents = _files(page, kit, index)
            states = _details(page, kit, rows)
            expected = dict(schema="autograde-component-review-v1", release=index["release"],
                            index_sha256=sha256(raw).hexdigest(), states=states)
            rejected = _records(page, index, expected)
            assert context.pages == [page] and not errors, errors[:3]
        browser.close()
        result = dict(passed=True, offline=True, chrome=browser.version, release=index["release"],
                      index_sha256=sha256(raw).hexdigest(), page_sha256=sha256(start.read_bytes()).hexdigest(),
                      screens=SCREENS, profiles=len(index["profiles"]), cases=len(rows), topics=TOPICS,
                      bom_files=documents, rejected=rejected, errors=errors, production_approved=False)
    (evidence / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.kit.resolve(strict=True), args.evidence.resolve())))
