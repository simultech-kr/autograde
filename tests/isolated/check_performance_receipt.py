"""Render the offline pre-start report with synthetic data, or inspect a completed report."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

TEMPLATE = Path(__file__).resolve().parents[2] / "scripts/performance_receipt.html"
LAYOUTS = ((1366, 890, "light"), (768, 990, "light"), (741, 990, "dark"), (375, 810, "dark"), (320, 736, "light"))


def synthetic(edition, values):
    text = TEMPLATE.read_text(encoding="utf-8")
    fields = {"EDITION": edition, "DATE": "2000-01-01 00:00", **dict(zip(
        ["ASSIGNMENTS", "RECEIPTS", "MATERIALS"], values, strict=True))}
    for key, val in fields.items():
        text = text.replace("%%" + key + "%%", f"{val:,}" if type(val) is int else val)
    assert "%%" not in text
    # Mark all mock screenshots to prevent confusion with a verified deployment.
    return text.replace("Python 수업 서버 · ", "화면 시험용 예시 · ")


def check(page, path, dest, capture):
    text = path.read_text(encoding="utf-8")
    if re.search(r"<(?:script|iframe|img|link|form|object|embed|audio|video)\b", text, re.I):
        raise ValueError("Expected a standalone static receipt")
    assert "%%" not in text
    page.goto(path.as_uri())
    expect(page.get_by_role("heading", level=1)).to_have_text("설치 버전 및 복원 연습 결과 대조")
    expect(page.locator(".stage")).to_have_text("실제 기동 전")
    expect(page.locator("footer")).to_contain_text("학번·개별 점수·백업 경로")
    expect(page.locator("ol li")).to_have_count(3)
    expect(page.locator("dd")).to_have_count(3)
    expect(page.locator("a,button,input,textarea,select,form")).to_have_count(0)
    assert page.evaluate("getComputedStyle(document.querySelector('ol')).display") == "grid"
    for width, height, scheme in LAYOUTS:
        page.set_viewport_size({"width": width, "height": height})
        page.emulate_media(media="screen", color_scheme=scheme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        assert page.evaluate("Array.from(document.querySelectorAll('li,dd,p,.byline')).every(e=>e.scrollWidth<=e.clientWidth+1)")
        assert page.evaluate("Array.from(document.querySelectorAll('dd')).every(e => e.clientHeight <= parseFloat(getComputedStyle(e).lineHeight)+1)"), width
        if capture and width in (1366, 375):
            # Use a single Chrome surface at document height. Switching from
            # print to screen may otherwise leave a stale tile below the fold.
            page.set_viewport_size({"width": width, "height": page.evaluate("document.documentElement.scrollHeight")})
            page.evaluate("new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))")
            page.screenshot(path=dest / f"receipt-{width}.png")
    # A4 at 96 CSS px/in, less @page margins. Check the content box only.
    page.set_viewport_size({"width": int(184 * 96 / 25.4), "height": int(269 * 96 / 25.4)})
    page.emulate_media(media="print", color_scheme="dark")
    height = page.evaluate("Math.ceil(document.querySelector('article').getBoundingClientRect().height)")
    assert height <= page.viewport_size["height"], height
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if capture:
        page.screenshot(path=dest / "receipt-print-css.png", full_page=True)
    return height


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--html", type=Path, help="Use a local report generated from the operator trial")
    args = parser.parse_args()
    args.dest.mkdir(exist_ok=False)
    errors = []
    reports = []
    with sync_playwright() as api, TemporaryDirectory() as tmp:
        browser = api.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            context = browser.new_context(offline=True, locale="ko-KR")
            context.on("request", lambda r: errors.append("request") if not r.url.startswith("file:") else None)
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            fixtures = [("표준판", [0, 0, 0]), ("Google 연동판", [25, 360, 72]),
                        ("표준판", [9223372036854775807] * 3)]
            for i, (edition, values) in enumerate(fixtures):
                path = Path(tmp) / f"fixture-{i}.html"
                path.write_text(synthetic(edition, values), encoding="utf-8")
                height = check(page, path, args.dest, i == 1 and not args.html)
                reports.append({"synthetic": True, "print_content_px": height})
            if args.html:
                height = check(page, args.html.resolve(), args.dest, True)
                reports.append({"html_sha256": sha256(args.html.read_bytes()).hexdigest(),
                                "print_content_px": height})
            assert not errors, errors
            result = {"chrome": browser.version, "screen_layouts": len(reports) * len(LAYOUTS),
                      "requests_outside_files": 0, "print_css_max_px": page.viewport_size["height"],
                      "fixtures": reports, "illustrative_screenshots": not args.html}
            data = json.dumps(result, indent=2)
            (args.dest / "check.json").write_text(data + "\n", encoding="utf-8")
            print(data)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
