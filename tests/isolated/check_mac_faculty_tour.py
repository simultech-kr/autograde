"""Check the reviewed, single-file Mac faculty tour with no live server."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


def exercise(browser, uri, width, theme, evidence):
    context = browser.new_context(viewport={"width": width, "height": 820}, color_scheme=theme,
                                  offline=True, service_workers="block")
    unexpected = []
    context.on("request", lambda request: unexpected.append(request.resource_type) if request.url != uri else None)
    page = context.new_page()
    page.on("pageerror", lambda error: unexpected.append(str(error)))
    page.on("console", lambda msg: unexpected.append(msg.text) if msg.type == "error" else None)
    page.goto(uri)
    expect(page).to_have_title("Python 수업 미리보기 · Autograde 10.48.0")
    expect(page.locator("header small")).to_contain_text("10.48.0")
    expect(page.locator(".shot img")).to_have_count(5)
    assert page.locator(".shot img").evaluate_all("images => images.every(i => i.complete && i.naturalWidth > 0)")
    for i, name in enumerate(("실습", "재제출", "점수", "비교", "정산")):
        expect(page.locator("nav [aria-current=step]")).to_contain_text(name)
        section = page.locator("section:visible")
        expect(section).to_have_count(1)
        shot = section.locator(".shot")
        shot.focus()
        page.keyboard.press("Enter")
        expect(page.locator("dialog")).to_be_visible()
        assert page.locator("#large").get_attribute("src") == shot.locator("img").get_attribute("src")
        page.keyboard.press("ArrowRight")
        expect(page.locator("#counter")).to_have_text(f"{i+1} / 5")
        page.keyboard.press("Escape")
        expect(shot).to_be_focused()
        if i == 0:
            for k, amount in enumerate(("0원", "500원", "1,000원")):
                section.locator("#minutes button").nth(k).click()
                expect(section.locator("#right")).to_have_text(amount)
        if i == 2:
            for k, (current, previous) in enumerate((("60점", "없음"), ("100점", "60점"), ("60점", "100점"))):
                section.locator("#attempt button").nth(k).click()
                expect(section.locator("#latest")).to_have_text(current)
                expect(section.locator("#before")).to_have_text(previous)
        if i == 4:
            for k, (version, score) in enumerate((("3차", "60점"), ("2차", "100점"))):
                section.locator("#basis button").nth(k).click()
                expect(section.locator("#version")).to_have_text(version)
                expect(section.locator("#policy")).to_have_text(score)
                expect(section.locator("tbody tr").last).to_contain_text("미제출")
            page.screenshot(path=evidence / f"semester-{width}-{theme}.png", full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if i % 2:
            page.keyboard.press("ArrowRight")
        else:
            page.locator("#next").click()
    expect(page.locator("#counter")).to_have_text("1 / 5")
    page.locator("nav button").last.click()
    expect(page.locator("#policy")).to_have_text("60점")
    assert not unexpected and not context.cookies()
    context.close()


def check(screens, html, evidence, approved_sha256=None):
    script = Path(__file__).resolve().parents[2] / "scripts/build_faculty_tour.py"
    build = runpy.run_path(str(script))
    payload = html.read_bytes()
    assert payload == build["render"](screens, approved_sha256, mac_class=True)
    evidence.mkdir(mode=0o700)
    with TemporaryDirectory() as directory, sync_playwright() as play:
        copy = Path(directory) / "수업 미리보기.html"
        copy.write_bytes(payload)
        with play.chromium.launch(channel="chrome") as browser:
            for width in (320, 1366):
                for theme in ("light", "dark"):
                    exercise(browser, copy.as_uri(), width, theme, evidence)
    result = dict(passed=True, synthetic=True, production_approved=False, sha256=sha256(payload).hexdigest(),
                  release=build["CLASS_VERSION"], screens_sha256=approved_sha256 or build["CLASS_REVIEWED"],
                  external_requests=0, viewports=[320, 1366], themes=["light", "dark"], steps=5)
    (evidence / "tour.json").write_text(json.dumps(result, indent=2) + "\n")
    print("Verified offline tour, keyboard navigation, semester scores and code versions.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for option in ("screens", "html", "evidence"):
        cli.add_argument(f"--{option}", required=True, type=Path)
    cli.add_argument("--approved-sha256", help="Same reviewed screenshot set as build_faculty_tour.py")
    if not __debug__:
        cli.error("Run with assertions enabled")
    args = cli.parse_args()
    check(args.screens, args.html, args.evidence, args.approved_sha256)
