"""Audit the local offline class-load page in Chrome without student accounts."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ubuntu_ide_report import _cli_path, _read, _require, _unique, render

WIDTHS = (320, 375, 512, 513, 768, 992, 993, 1024, 1366)
THEMES = ("light", "dark")


def audit(folder, screenshots=None, release=61):
    page_path = folder / "index.html"
    actual = _read(page_path, 1 << 20)
    _require(actual == render(folder / "capacity40", release).encode(), "Rebuild from the verified guest reports.")
    if screenshots is not None:
        screenshots.mkdir(mode=0o700)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        context = browser.new_context(offline=True, locale="ko-KR")
        context.on("request", lambda req: errors.append("external") if req.url != page_path.as_uri() else None)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append("page"))
        page.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
        page.goto(page_path.as_uri(), wait_until="load")
        for ed in ("standard", "google"):
            row = json.loads(_read(folder / f"capacity40/{ed}.json", 64000), object_pairs_hook=_unique)
            article = page.locator(f'article[aria-labelledby="{ed}"]')
            retries = row["metrics"]["retries"]
            _require(article.locator(".retries").inner_text() ==
                     f"혼잡 응답 후 재시도 {retries['web_busy']}회 · 요청 제한 후 재시도 {retries['web_429']}회",
                     "Incorrect retry counts")
            for stage, column in (("first", 2), ("final", 3)):
                values = [row["metrics"][stage + "_receipt_seconds"]["p95"],
                          *(row["waves"][stage][key + "_seconds"]["p95"] for key in (
                              "receipt_to_running", "running_to_graded", "receipt_to_publication")),
                          row["metrics"][stage + "_visible_seconds"]["p95"]]
                _require(article.locator(f"td:nth-child({column})").all_text_contents() ==
                         [f"{value:.3f}" for value in values], "Incorrect timing cells")
            delay = row["refresh"]
            _require(article.locator("dd").all_text_contents()[:2] == [
                f'{delay["publication_to_visible_seconds"]["p95"]:.3f}초',
                f'{delay["published_after_minute"]}건'], "Incorrect late count or lag")
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 960})
            colors = []
            for theme in THEMES:
                page.emulate_media(color_scheme=theme)
                result = page.evaluate("""() => {
                    const cards = Array.from(document.querySelectorAll('article'), el => el.getBoundingClientRect());
                    const charts = Array.from(document.querySelectorAll('svg[aria-label]'));
                    const elements = document.querySelectorAll('html,body,main,article,table,th,td,dt,dd,figcaption,footer');
                    return {fits: [...elements].every(el => el.scrollWidth <= el.clientWidth + 1),
                            aligned: cards.length === 2 && (window.innerWidth <= 992 ?
                              cards[0].bottom < cards[1].top : cards[0].top === cards[1].top && cards[0].right < cards[1].left),
                            plots: charts.length === 4 && charts.every(c => c.getBoundingClientRect().width >= 160 &&
                              c.querySelectorAll('path.waiting,path.grading').length === 2),
                            color: getComputedStyle(document.body).color};
                }""")
                _require(all(result[k] for k in ("fits", "aligned", "plots")), f"Layout {width} {theme} {result}")
                colors.append(result["color"])
                if screenshots and (width, theme) in ((1366, "light"), (320, "dark")):
                    page.screenshot(path=screenshots / f"report-{width}.png")
            _require(colors[0] != colors[1], "No dark theme")
        _require(not errors, "External dependency or browser error")
        context.close()
    return dict(report_sha256=sha256(actual).hexdigest(), chrome_offline=True, widths=WIDTHS, themes=THEMES,
                checked_timing_cells=20, charts=4, horizontal_overflow=False, external_requests=0,
                scope="offline-report", guest_browser_tested=False)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("folder", type=_cli_path)
    parser.add_argument("--release", type=int, choices=(61, 62), default=61)
    parser.add_argument("--screenshots", type=_cli_path)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    result = audit(args.folder, args.screenshots, args.release)
    with args.output.open("x", encoding="utf-8") as stream:
        print(json.dumps(result, indent=2, sort_keys=True), file=stream)


if __name__ == "__main__":
    main()
