"""Check the two offline institution pages against paired Ubuntu Installed-Pack outputs."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_disclosure_page as disclosure
import check_installed_pack_browser as review

CAPTURE = "standard-ubuntu-arm64"


@contextmanager
def _screen(browser, path, raw, events):
    path.write_bytes(raw)
    url = path.as_uri()
    context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                  reduced_motion="reduce", locale="ko-KR", color_scheme="light",
                                  viewport=dict(width=1280, height=910))
    try:
        context.set_default_timeout(4000)
        context.on("request", lambda r: events.append("resource") if r.url != url else None)
        context.on("weberror", lambda _: events.append("error"))
        context.on("console", lambda m: events.append("console") if m.type == "error" else None)
        page = context.new_page()
        page.on("websocket", lambda _: events.append("socket"))
        page.on("download", lambda _: events.append("download"))
        page.goto(url)
        yield page
        assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
            !(await indexedDB.databases()).length && !(await caches.keys()).length""")
        assert page.url == url and len(context.pages) == 1 and not context.cookies()
        assert path.read_bytes() == raw
    finally:
        context.close()


def _summary(page, key, case):
    data = json.loads(case["summary"])
    assert data["schema"] == "autograde.installed-pack.v1" and data["code"] == "ok"
    assert data["edition"] + "-" + data["target"] == key and data["production_approved"] is False
    assert data["release"] == "3405e7cc80d5"
    review.load(page, case["summary"])
    review.accepted(page, data)
    expect(page.locator("#verdict")).to_have_text("설치 목록과 일치합니다")
    expect(page.locator("#different")).to_have_text("0")
    layouts = review.layouts(page, (key, "ok"))
    review.load(page, case["installed"], "installed.cdx.json")
    review.rejected(page)
    layouts += review.layouts(page, (key, "wrong-file"))
    review.load(page, case["summary"])
    review.accepted(page, data)
    present = sum(item["status"] == "present" for item in data["components"])
    tools = sum(item["status"] == "tool" for item in data["components"])
    assert len(json.loads(case["installed"])["components"]) + 1 == present + tools
    return present, layouts


def _capture(page):
    page.emulate_media(color_scheme="light")
    page.evaluate("() => {document.activeElement.blur(); window.scrollTo(0,0)}")
    height = page.evaluate("document.documentElement.scrollHeight")
    assert 910 <= height < 2600
    page.set_viewport_size(dict(width=1280, height=height))
    page.evaluate("() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))")
    assert page.evaluate("window.scrollY === 0 && document.documentElement.scrollHeight <= innerHeight")
    return page.screenshot(animations="disabled")


def check(pages, cases, start_html, screenshot=None):
    allowed = {e + "-" + t for e in review.EDITIONS for t in ("ubuntu-arm64", "ubuntu-amd64")}
    assert len(cases) in (2, 4) and cases.keys() == pages.keys() and cases.keys() <= allowed
    events, counts, pins = [], {}, {}
    image = None
    layouts = wrong_edition = wrong_cpu = recoveries = 0
    with TemporaryDirectory(prefix="ubuntu package review ") as work:
        folder = Path(work).resolve(strict=True)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            for key, case in sorted(cases.items()):
                edition, target = key.split("-", 1)
                pins[key] = {k: sha256(case[k]).hexdigest() for k in ("summary", "installed")}
                pins[key]["page"] = sha256(pages[key]).hexdigest()
                with _screen(browser, folder / (key + "-START.html"), start_html, events) as page:
                    counts[key], checked = _summary(page, key, case)
                    layouts += checked
                    recoveries += 1
                with _screen(browser, folder / (key + "-components.html"), pages[key], events) as page:
                    label = f"{disclosure.EDITIONS[edition]} · {disclosure.TARGETS[target][0]}"
                    expect(page.locator("#profile")).to_have_text(label)
                    valid = case["installed"]
                    matched = disclosure._load(page, valid, "matched")
                    assert f"서버 프로그램 포함 {counts[key]}개 항목" in matched
                    layouts += disclosure._layouts(page, key, "matched")
                    page.locator("#installed").set_input_files(dict(
                        name="review.json", mimeType="application/json", buffer=case["summary"]))
                    result = page.locator("#result")
                    expect(result).to_have_attribute("data-state", "invalid")
                    expect(result).not_to_contain_text("설치 명세가 일치합니다")
                    layouts += disclosure._layouts(page, key, "wrong-file")
                    assert disclosure._load(page, valid, "matched") == matched
                    recoveries += 1
                    # Change only one dimension at a time to distinguish the recovery instructions.
                    for other, source in sorted(cases.items()):
                        ed, cpu = other.split("-", 1)
                        if (ed == edition) == (cpu == target):
                            continue
                        reason = "서버 기종" if ed == edition else "설치판"
                        text = disclosure._load(page, source["installed"], "different")
                        assert reason + " 정보가 다릅니다" in text and "설치 명세가 일치합니다" not in text
                        wrong_cpu += ed == edition
                        wrong_edition += ed != edition
                        layouts += disclosure._layouts(page, key, reason)
                        assert disclosure._load(page, valid, "matched") == matched
                        recoveries += 1
                    expect(page.locator("#profile")).to_have_text(label)
                    if screenshot and key == CAPTURE:
                        image = _capture(page)
    rejected = len(cases) * 2 + wrong_cpu + wrong_edition
    assert not events and recoveries == rejected and not folder.exists(), events
    if screenshot:
        assert image
        with screenshot.open("xb") as stream:
            stream.write(image)
    return dict(passed=True, chrome=version, profiles=len(cases), matched_counts=counts,
                layouts=layouts, themes=disclosure.THEMES, review_widths=review.WIDTHS,
                disclosure_widths=disclosure.WIDTHS, wrong_file=len(cases) * 2, wrong_edition=wrong_edition,
                wrong_cpu=wrong_cpu, rejections=rejected, recoveries=recoveries, sha256=pins,
                start_sha256=sha256(start_html).hexdigest(), screenshot_sha256=sha256(image).hexdigest() if image else None,
                external_requests=0, offline=True, temporary_removed=True, client_storage_empty=True, production_approved=False)
