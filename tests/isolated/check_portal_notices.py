"""Open the self-contained supplier view offline and verify its actual downloads."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import export_portal_notices as supplier
from scripts.portal_components import supplemental_sources


def _save(page, element, name):
    # Space individual operator actions. Bursting eleven downloads in 200 ms
    # triggers Chrome's automatic-download throttle even for offline Blob links.
    page.wait_for_timeout(180)
    with page.expect_download() as download:
        element.press("Enter")
    item = download.value
    assert item.suggested_filename == name
    data = item.path().read_bytes()
    item.delete()
    return data


def _originals(raw, originals):
    chunks = re.split(rb"(?m)^----- SHA-256 ([a-f0-9]{64}) -----\n", raw)
    listed, segments = chunks[0], iter(chunks[1:])
    seen = set()
    for index, (sha, segment) in enumerate(zip(segments, segments, strict=True), 1):
        pin = sha.decode()
        assert pin not in seen and segment.endswith(b"\n") and sha in listed
        # One newline terminates the last text, a blank separator precedes each following heading.
        separator = b"\n" if 2 * index == len(chunks) - 1 else b"\n\n"
        assert segment == originals[pin] + separator
        assert sha256(segment[:-len(separator)]).hexdigest() == pin
        seen.add(pin)
    return seen


def _selection(page, key, inv, refs, texts, directory, profile):
    rule = inv["profiles"][key]
    page.locator("#target").select_option("")
    page.locator("#edition").select_option(rule["edition"])
    expect(page.locator("#txt")).to_be_disabled()
    expect(page.locator("#cdx")).to_be_disabled()
    expect(page.locator("#result")).to_be_hidden()
    expect(page.locator(".issue")).to_have_count(0)
    page.locator("#target").select_option(rule["target"])
    issues = page.locator(".issue")
    expect(issues).to_have_count(5)
    expect(page.locator("#choice")).to_have_text(inv["editions"][rule["edition"]] + " · " +
                                                 inv["targets"][rule["target"]])
    names = page.locator(".issue strong").all_text_contents()
    assert names[0] == "client-only" and set(names) == {inv["packages"][p]["name"] for p in rule["missing_direct_notice"]}
    cdx = _save(page, page.locator("#cdx"), key + ".cdx.json")
    assert cdx == (directory / rule["bom"]).read_bytes()
    assert sha256(cdx).hexdigest() == rule["bom_sha256"] == profile["bom_sha256"]
    txt = _save(page, page.locator("#txt"), key + ".txt")
    assert sha256(txt).hexdigest() == profile["report_sha256"]
    assert rule["installer_sha256"].encode() in txt and rule["bundle_sha256"].encode() in txt
    assert b"client-only 0.0.1" in txt and "배포 승인 전".encode() in txt
    assert txt.count("\n패키지 SHA-256  ".encode()) == len(rule["dependencies"])
    expected = {r["text_sha256"] for r in inv["lab"]["notices"]} | {inv["vendor"]["files_sha256"]["LICENSE"]}
    for pin, row in inv["packages"].items():
        present = pin in rule["dependencies"]
        assert (("패키지 SHA-256  " + pin).encode() in txt) == present
        if present:
            expected.update(n["sha256"] for n in row["notices"])
            expected.update(n["sha256"] for n in refs.get(pin, {}).get("sources", ()))
    assert _originals(txt, texts) == expected and len(expected) == profile["text_count"]
    request = _save(page, issues.first.locator("button"), "request-client-only.txt")
    by_name = {inv["packages"][p]["name"]: p for p in rule["missing_direct_notice"]}
    assert by_name["client-only"].encode() in request and b"Next.js 16.4.6" in request
    count = 3
    for i, name in enumerate(names[1:], 1):
        issue = issues.nth(i)
        issue.locator("summary").first.press("Enter")
        originals = refs[by_name[name]]["sources"]
        expect(issue.locator("details")).to_have_count(len(originals))
        for pos, item in enumerate(originals):
            src = issue.locator("details").nth(pos)
            src.locator("summary").press("Enter")
            assert src.locator("code").inner_text() == item["url"]
            body = _save(page, src.locator("button"), item["sha256"] + ".txt")
            assert body == texts[item["sha256"]]
            count += 1
    for width, theme in product((320, 375, 768, 781, 1024, 1366), ("light", "dark")):
        page.set_viewport_size({"width": width, "height": 880})
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (key, width)
        assert page.locator("button, select").evaluate_all(
            "nodes => nodes.every(n => n.getBoundingClientRect().height >= 44)")
    return count, expected


def check(source, media, receipt):
    assert __debug__ and receipt["verified"] and not receipt["production_approved"]
    assert sha256(source.read_bytes()).hexdigest() == receipt["sha256"]
    directory = media / supplier.base.FOLDER
    inv = json.loads((directory / "inventory.json").read_bytes())
    refs, texts = supplemental_sources.collect(media, inv)
    for f in (directory / "notices").glob("*.txt"):
        assert texts.setdefault(f.stem, f.read_bytes()) == f.read_bytes()
    issues, seen, count = [], set(), 0
    url = source.as_uri()
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as br:
        page = br.new_page(offline=True, service_workers="block", locale="ko-KR", accept_downloads=True)
        page.set_default_timeout(4500)
        page.on("request", lambda r: issues.append("network") if r.url != url else None)
        page.on("pageerror", lambda e: issues.append(str(e)[:80]))
        page.on("console", lambda m: issues.append(m.type) if m.type == "error" else None)
        page.goto(url)
        for key in sorted(inv["profiles"]):
            verified, pins = _selection(page, key, inv, refs, texts, directory, receipt["profiles"][key])
            count += verified
            seen.update(pins)
        assert page.url == url and not issues and page.evaluate("!localStorage.length && !sessionStorage.length"), issues
        assert seen == texts.keys() and len(seen) == receipt["unique_texts"]
        return dict(chrome=br.version, profiles=len(inv["profiles"]), sha256=receipt["sha256"], offline=True,
                    layouts=12 * len(inv["profiles"]), verified_downloads=count,
                    original_texts=len(seen), production_approved=False, passed=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    for name in ("source", "media", "receipt"):
        parser.add_argument(name, type=Path)
    options = parser.parse_args()
    print(json.dumps(check(options.source.resolve(strict=True), options.media.resolve(strict=True),
                           json.loads(options.receipt.read_bytes())), indent=2, sort_keys=True))
