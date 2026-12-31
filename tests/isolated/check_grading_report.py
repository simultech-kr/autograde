"""Check synthetic grading reports in offline Chrome. No installation or saved database required."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import mkdtemp
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/unit")]
from scripts.grading_check.report import render
from test_grading_report import _one, sample

WIDTHS = (320, 360, 390, 512, 600, 800, 1024, 1366)
THEMES = ("light", "dark")
SCRATCH = ROOT / "build/grade220"
SCREENS = ROOT / "docs/testing/assets/grade220/screens"


def _examples():
    issue = _one(sandbox_execution_failed=1, blocked=1)
    issue.update(status="review", log="unavailable")
    issue["events"]["unknown"] = 1
    site = sample()
    site.update(scope="institution", log="complete", status="review")
    site["counts"].update(worker_interrupted=0, sandbox_execution_failed=10, budget_exhausted=0,
                          latest=9, repeated=0, other_failures=2)
    site["events"] = dict.fromkeys(site["events"], 1)
    return {
        "course": (sample(), "채점 중단 8건", "구분 불가"),
        "site": (site, "채점 중단 10건", "bundle_fixed_stdio_toolchain_unavailable"),
        "blocked": (issue, "채점 중단 1건 · 복구 보류 1건", "단계 미확인"),
        "graded": (_one(graded=1), "채점 완료 · 공개 대기", "결과 공개 시점"),
        "published": (_one(published=1), "결과 공개 기록 있음", "학생 화면"),
    }


_LAYOUT = r"""() => {
  const visible = el => el.getClientRects().length > 0;
  const targets = [...document.querySelectorAll('body,header,nav,a,main,section,dl,div,dt,dd,li,p,h1,h2,code,footer')];
  const overflow = targets.filter(visible).some(el => {
    const box = el.getBoundingClientRect();
    return box.left < -1 || box.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 1;
  });
  const rgb = color => color.match(/[\d.]+/g).map(Number);
  const light = color => rgb(color).slice(0,3).map(c => {
    c /= 255;
    return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
  }).reduce((sum, c, i) => sum + c * [.2126, .7152, .0722][i], 0);
  const contrast = [...document.body.querySelectorAll('*')].filter(el =>
    visible(el) && [...el.childNodes].some(n => n.nodeType === Node.TEXT_NODE && n.data.trim())
  ).map(el => {
    let parent = el;
    while (rgb(getComputedStyle(parent).backgroundColor)[3] === 0) parent = parent.parentElement;
    const a = light(getComputedStyle(el).color), b = light(getComputedStyle(parent).backgroundColor);
    return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
  });
  return {fits: !overflow && document.documentElement.scrollWidth <= innerWidth,
          contrast: Math.min(...contrast), dark: light(getComputedStyle(document.body).backgroundColor) < .3};
}"""


def _keyboard(page):
    page.keyboard.press("Tab")
    for target in ("events", "actions"):
        link = page.locator(f'nav a[href="#{target}"]')
        expect(link).to_be_focused()
        assert link.evaluate("e => e.matches(':focus-visible') && getComputedStyle(e).outlineStyle !== 'none'")
        page.keyboard.press("Enter")
        section = page.locator("#" + target)
        expect(section).to_be_focused()
        expect(section.locator("h2")).to_be_in_viewport()
        assert page.url.endswith("#" + target)
        if target == "events":
            page.keyboard.press("Shift+Tab")


def _print(page):
    page.set_viewport_size({"width": 688, "height": 1016})
    page.emulate_media(media="print", color_scheme="dark")
    expect(page.locator("nav")).to_be_hidden()
    for selector in ("h1", "#events", "#actions", "footer"):
        expect(page.locator(selector)).to_be_visible()
    layout = page.evaluate(_LAYOUT)
    assert layout["fits"] and not layout["dark"] and layout["contrast"] >= 4.5
    data = page.pdf(format="A4")
    assert data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")
    pages = len(re.findall(rb"/Type\s*/Page\b", data))
    assert 1 <= pages <= 3
    return pages


def check(capture=False):
    SCRATCH.mkdir(exist_ok=True, mode=0o700)
    assert SCRATCH.resolve(strict=True) == SCRATCH
    if capture:
        assert SCREENS.parent.resolve(strict=True) == SCREENS.parent and not os.path.lexists(SCREENS)
    scratch = Path(mkdtemp(dir=SCRATCH, prefix="report-"))
    examples = _examples()
    versions, printed, images, errors, ratios = {}, {}, {}, [], []
    for name, (row, _, _) in examples.items():
        body = render(row).encode()
        (scratch / f"{name}.html").write_bytes(body)
        versions[name] = sha256(body).hexdigest()
    allowed = {(scratch / f"{name}.html").as_uri() for name in examples}
    with patch.dict(os.environ, TMPDIR=str(scratch)), sync_playwright() as pw:
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True, downloads_path=scratch) as browser:
            chrome = browser.version
            ctx = browser.new_context(offline=True, service_workers="block", locale="ko-KR", accept_downloads=False)
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.partition("#")[0] in allowed else r.abort())
            ctx.on("request", lambda r: errors.append("request") if r.url.partition("#")[0] not in allowed else None)
            for name, (_, heading, marker) in examples.items():
                page = ctx.new_page()
                page.set_default_timeout(4000)
                page.on("pageerror", lambda _: errors.append("script"))
                page.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
                page.goto((scratch / f"{name}.html").as_uri())
                expect(page.locator("h1")).to_have_text(heading)
                expect(page.locator("main")).to_contain_text(marker)
                expect(page.locator("script,iframe,form,object,link")).to_have_count(0)
                for width, theme in product(WIDTHS, THEMES):
                    page.set_viewport_size({"width": width, "height": 900})
                    page.emulate_media(media="screen", color_scheme=theme)
                    layout = page.evaluate(_LAYOUT)
                    assert layout["fits"] and layout["dark"] == (theme == "dark"), (name, width, theme)
                    assert layout["contrast"] >= 4.5, (name, width, theme, layout["contrast"])
                    ratios.append(layout["contrast"])
                    assert page.locator("nav a").evaluate_all("links=>links.every(el=>el.clientHeight >= 44)")
                    if width >= 1024:
                        assert page.locator("code").evaluate_all(
                            "els=>els.every(el=>el.clientHeight <= parseFloat(getComputedStyle(el).lineHeight)+1)")
                    if capture and name == "course" and (width, theme) in ((1366, "light"), (390, "dark")):
                        images[theme] = page.screenshot(full_page=True)
                _keyboard(page)
                printed[name] = _print(page)
                assert printed[name] <= (2 if name == "site" else 1)
                assert page.evaluate("!localStorage.length && !sessionStorage.length")
                page.close()
            ctx.close()
            assert not errors, errors
    if capture:
        SCREENS.mkdir(mode=0o700)
        for theme, image in images.items():
            with (SCREENS / f"{theme}.png").open("xb") as stream:
                stream.write(image)
    shutil.rmtree(scratch)
    assert not os.path.lexists(scratch)
    return dict(passed=True, offline=True, synthetic=True, chrome=chrome, production_approved=False,
                external_requests=0, installations=0, temporary_removed=True, keyboard_navigation=True,
                print_layout=True, a4_pages=printed, report_sha256=versions, widths=WIDTHS, themes=THEMES,
                layouts=len(ratios), horizontal_overflow=False, minimum_contrast=round(min(ratios), 2))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--screens", action="store_true", help="Save the two reference images in a new screenshots folder.")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        cli.error("Use Python 3.12 -IB with Playwright and pytest.")
    os.umask(0o077)
    print(json.dumps(check(args.screens), sort_keys=True, indent=2))
