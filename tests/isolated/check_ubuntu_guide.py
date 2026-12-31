"""Review the exact Ubuntu guide and exported guest reports offline in a private Chrome context."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE.parents[1])]
import check_operator
from scripts import build_operator_rehearsal as maker
from scripts.qa_files import _cli_path, _read


WIDTHS = (320, 390, 768, 1120, 1440)


def review(directory, media, records, output):
    # Only open already-verified local HTML. No live portal or student browser profile.
    maker.verify(directory, media)
    checker = directory / maker.CHECKER
    check_operator.verify(media, checker, records)
    page_path = directory / "START.html"
    pin = sha256(_read(page_path, 64 << 10)).hexdigest()
    if output.parent.resolve(strict=True) != output.parent or any(
            output.is_relative_to(src.resolve()) for src in (directory, media, records)):
        raise ValueError("Use a new physical directory outside the kit, release and reports")
    output.mkdir(mode=0o700)
    layouts = reports = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-background-networking", "--disable-sync"])
        ctx = browser.new_context(offline=True, locale="ko-KR", timezone_id="Asia/Seoul")
        errors = []
        page = ctx.new_page()
        page.on("request", lambda req: errors.append("network") if not req.url.startswith("file://") else None)
        page.on("pageerror", lambda error: errors.append("page"))
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 930})
            for ed in ("standard", "google"):
                page.goto((records / ed / "RESULT.html").as_uri())
                assert page.get_by_role("heading", level=1).count() == 1
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert "80 / 80건" in page.locator("body").inner_text()
                if width == 1120:
                    assert len(re.findall(rb"/Type /Page\b", page.pdf(format="A4"))) == 1
                    if ed == "standard":
                        page.screenshot(path=output / "report-1120.png", full_page=True)
                reports += 1
            page.goto(page_path.as_uri())
            assert page.locator("input:checked").count() == 2
            links = page.locator("nav a")
            assert links.all_text_contents() == ["장비 준비", "설치판 선택", "시험 실행", "결과 확인"]
            for anchor in links.all():
                selector = anchor.get_attribute("href")
                assert page.locator(selector).count() == 1
                assert anchor.bounding_box()["height"] >= 44
                anchor.click()
                assert page.url.endswith(selector)
            for ed, selector in (("standard", "#std"), ("google", "#gg")):
                for mode in ("reuse", "register"):
                    page.locator(selector).check()
                    page.locator("#" + mode).check()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    visible = page.locator("code:visible")
                    base = f"python3.12 -ISB Autograde-Check.pyz --archive Autograde-Portal-{ed}.zip "
                    add = " --install-grader" if mode == "register" else ""
                    assert visible.all_text_contents() == [
                        "sha256sum Autograde-Check.pyz", maker.PIN, base + "--verify-only",
                        base + "--check", base + "--run --output result-" + ed + add,
                        base + "--verify-report result-" + ed,
                    ]
                    assert visible.evaluate_all("items => items.every(i => i.scrollWidth <= i.clientWidth+1)")
                    if width in (390, 1120) and ed == "standard" and mode == "reuse":
                        page.screenshot(path=output / f"guide-{width}.png", full_page=True)
                    layouts += 1
        assert not errors
        result = dict(guide_layouts=layouts, report_layouts=reports, browser=browser.version, passed=True,
                      production_approved=False, widths=WIDTHS, offline=True, a4_pages_per_report=1,
                      guide_sha256=pin, kit_sha256=maker.PIN)
        ctx.close()
        browser.close()
    assert sha256(_read(page_path, 64 << 10)).hexdigest() == pin
    check_operator.verify(media, checker, records)
    with (output / "ui.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(json.dumps(result))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for name in ("directory", "media", "records", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    if not __debug__ or os.getuid() == 0:
        parser.error("Use a regular account with assertions enabled")
    os.umask(0o077)
    review(**vars(parser.parse_args()))
