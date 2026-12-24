"""Exercise a pinned Mac supplement in offline Chrome, including downloads."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.mac_trial_followup_page import CATALOG, REVIEW, SBOM
    from scripts.check_mac_trial_sbom import integrated_pins
finally:
    sys.path.pop(0)


def exercise(tab, docs, evidence, release):
    sbom_name, review_name = (name.replace("10.41.14", release) for name in (SBOM, REVIEW))
    catalog, review = json.loads(docs[CATALOG]), json.loads(docs[review_name])
    rows = catalog["components"]
    current = release in integrated_pins()
    assert catalog["release"] == review["release"] == release
    pending = 9 if current else 19
    assert len(rows) == 446 and len(review["items"]) == pending
    assert len(json.loads(docs[sbom_name])["components"]) == 428
    buttons = tab.locator("#list button")
    assert buttons.count() == len(rows)
    assert all(f"{pending}건" in tab.inner_text(k) for k in ("#issues", "#nextActions"))
    width = tab.viewport_size["width"]

    def fits():
        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"overflow at {width}px"

    def jump(key, expected, count):
        button = tab.locator("#jump-" + key)
        assert f"{count}건" in button.inner_text()
        button.click()
        assert tab.input_value("#basis") == key and tab.input_value("#query") == tab.input_value("#group") == ""
        assert button.get_attribute("aria-current") == "true" and buttons.first.evaluate("b=>b===document.activeElement")
        actual = buttons.evaluate_all("buttons=>buttons.map(b=>Number(b.value)+1)")
        assert actual == expected and len(actual) == count, (key, actual)
        fits()

    def trace(name, version, proof, *, copied=False):
        tab.fill("#query", name)
        shown = "hash.js" if name == "hash.js/sha256" else name
        assert buttons.count() == 1 and tab.inner_text("#name") == shown and tab.inner_text("#version") == version
        tab.locator("#traceDetails summary").click()
        text = tab.inner_text("#traceText")
        record = proof["modules"][name]
        assert record["spec"] in text and all(k in text and v in text for k, v in record["files"].items())
        assert (proof["plugin"]["sha256"] in text) != copied
        row = rows[int(buttons.first.get_attribute("value"))]
        assert row["version_proof"]["receipt_sha256"] in text
        fits()

    supplement = catalog["supplement"]
    graph = catalog["web_evidence"]["graph"] if current else supplement
    new = [pos for pos, row in enumerate(rows, 1)
           if row.get("version_proof", {}).get("receipt_sha256") == graph["receipt_sha256"]]
    unknown = [i["catalog_row"] for i in review["items"] if "version_unknown" in i["reasons"]]
    notices = [i["catalog_row"] for i in review["items"] if {"declaration_only", "notice_missing"} & set(i["reasons"])]
    fits()
    tab.fill("#query", "no such package")
    tab.select_option("#group", "lab")
    tab.click("#review")
    assert not buttons.count()
    if current:
        additional = [pos for pos, row in enumerate(rows, 1)
                      if row.get("version_proof", {}).get("receipt_sha256") in supplement["receipts"]]
        jump("rebuilt", additional, 10)
        for index, pos in enumerate(additional):
            buttons.nth(index).click()
            tab.locator("#traceDetails summary").click()
            text = tab.inner_text("#traceText")
            row = rows[pos-1]
            assert tab.inner_text("#version") == row["version"]
            proof = row["version_proof"]
            pin = proof["receipt_sha256"]
            module = supplement["receipts"][pin]["modules"][proof["directory"]]
            assert pin in text and all(k in text and v in text for k, v in module["files"].items())
            if "patch_commit" in proof:
                assert proof["patch_commit"] in text and proof["patch_sha256"] in text
                assert proof["upstream_version"] in tab.inner_text("#basisNote")
            if row["name"] == "ci-info":
                assert proof["input_revision"] in text and proof["source_sha256"] in text
            if row["name"] == "lru-cache":
                assert "직접 지정" in tab.inner_text("#basisNote")
            if row["name"] == "@next/font":
                assert "TypeScript 6.0.2" in text and "47개" in tab.inner_text("#basisNote")
            fits()
        tab.evaluate("window.scrollTo(0,0)")
        tab.screenshot(path=evidence / f"added-{width}.png", full_page=True)
        tab.click("#reset")
        tab.select_option("#basis", "reproduced")
        buttons.first.focus()
        assert len(new) == 54
    else:
        jump("rebuilt", new, 54)
    tab.keyboard.press("End")
    assert buttons.last.get_attribute("aria-current") == "true"
    tab.keyboard.press("Home")
    tab.evaluate("window.scrollTo(0,0)")
    tab.screenshot(path=evidence / f"{width}.png", full_page=True)
    trace("punycode", "2.1.1", graph["reproduction"])
    warning = tab.locator("#runtimeWarning")
    assert warning.is_visible() and all(v in warning.inner_text() for v in ("2.1.1", "2.1.0"))
    tab.locator("#traceDetails summary").click()
    tab.screenshot(path=evidence / f"punycode-{width}.png", full_page=True)
    trace("@vercel/og/satori", "0.29.0", graph["reproduction"], copied=True)
    assert warning.is_hidden() and "타입 선언" in tab.inner_text("#basisNote")
    trace("hash.js/sha256", "1.1.7", graph["reproduction"])
    assert "Next.js가 따로 제공한 LICENSE" in tab.inner_text("#basisNote")
    trace("stacktrace-parser", "0.1.10", graph["reproduction"])
    proof = graph["reproduction"]
    patch = proof["packages"][proof["modules"]["stacktrace-parser"]["spec"]]["patch"]
    assert all(value in tab.inner_text("#traceText") for value in (patch["path"], patch["sha256"]))
    tab.fill("#query", "no-such-module" if current else "unistore")
    assert not buttons.count()
    jump("unknown", unknown, pending - 5)
    assert tab.inner_text("#version") == "버전 미확인"
    jump("notice", notices, 5)
    tab.click("#review")
    assert buttons.count() == 3 and tab.is_visible("#missing")
    tab.click("#partial")
    assert buttons.count() == 2
    trace("unistore", "3.4.1", catalog["web_evidence"]["reproduction"])
    assert "선언" in tab.inner_text("#scope") and graph["receipt_sha256"] not in tab.inner_text("#traceText")
    if current:
        assert "동적 고지 생성기" in tab.inner_text("#note")
        tab.fill("#query", "fontkit")
        assert buttons.count() == 1 and "추가 검토" in tab.inner_text("#note")

    # Exports must still cover the entire supplement when only one result is visible.
    for action, name in (("export", CATALOG), ("sbom", sbom_name), ("issues", review_name)):
        with tab.expect_download() as info:
            tab.click("#" + action)
        download = info.value
        assert download.suggested_filename == name and download.path().read_bytes() == docs[name], name
    tab.click("#reset")
    assert buttons.count() == len(rows)
    tab.select_option("#basis", "reproduced")
    assert buttons.count() == 54 + 60 + 6 + (10 if current else 0)
    tab.fill("#query", "react-experimental-builtin")
    assert buttons.count() == 1 and tab.inner_text("#version").startswith("0.0.0-experimental-")
    assert not tab.is_visible("#runtimeWarning")
    fits()


def check(folder, evidence):
    release = json.loads((folder / CATALOG).read_bytes())["release"]
    assert release == "10.41.14" or release in integrated_pins()
    names = [name.replace("10.41.14", release) for name in (CATALOG, SBOM, REVIEW)]
    docs = {name: (folder / name).read_bytes() for name in names}
    url = (folder / "START.html").resolve(strict=True).as_uri()
    evidence.mkdir(mode=0o700)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        for width, color in ((1280, "light"), (320, "dark")):
            ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=True,
                                      color_scheme=color, viewport={"width": width, "height": 920})
            tab = ctx.new_page()
            tab.set_default_timeout(6000)
            faults = []
            tab.on("pageerror", lambda err: faults.append(str(err)))
            tab.on("console", lambda msg: faults.append(msg.text) if msg.type == "error" else None)
            ctx.on("request", lambda req: faults.append(req.url) if req.url.startswith("http") else None)
            tab.on("websocket", lambda ws: faults.append(ws.url))
            tab.goto(url)
            assert not faults and not tab.evaluate("navigator.onLine"), faults
            exercise(tab, docs, evidence, release)
            ctx.close()
            assert not faults, faults
            print("OK", width, color)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    args = parser.parse_args()
    check(args.folder, args.evidence)
