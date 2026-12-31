"""Check a completed local portal test report and an interrupted one in Chrome."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def check(browser, directory, passed):
    report = json.loads((directory / "summary.json").read_bytes())
    assert report["passed"] is passed
    assert not (directory / "index.html").is_symlink()
    path = (directory / "index.html").resolve(strict=True)
    results = []
    for width in (320, 375, 680, 681, 768, 1366):
        scheme = "dark" if width in (375, 681, 1366) else "light"
        page = browser.new_page(
            viewport={"width": width, "height": 850}, color_scheme=scheme, offline=True
        )
        errors = []
        page.on("pageerror", lambda err, errors=errors: errors.append(str(err)))
        page.goto(path.as_uri())
        assert page.title() == "Autograde · 포털 검사 결과"
        assert page.locator("h1").count() == 1
        assert page.locator(".title strong").inner_text() == (
            "전체 단계 통과" if passed else "검사 미완료"
        )
        assert page.locator("li").count() == len(report["steps"])
        assert page.locator("details").count() == (4 if passed else 0)
        assert page.locator("img").count() == (8 if passed else 0)
        for target in page.locator("a").evaluate_all(
            "(links) => links.map(a => a.getAttribute('href'))"
        ):
            if target.startswith("#"):
                assert page.locator(target).count() == 1
            else:
                asset = (directory / target).resolve(strict=True)
                assert asset.is_relative_to(directory.resolve()) and asset.is_file()
        if passed:
            page.get_by_role("link", name="화면 비교", exact=True).click()
            assert page.url.endswith("#screens")
            for toggle in page.locator("summary").all():
                if not toggle.evaluate("(e) => e.parentElement.open"):
                    toggle.focus()
                    page.keyboard.press("Enter")
                assert toggle.evaluate("(e) => e.parentElement.open")
            assert page.locator("img").evaluate_all(
                "(all) => all.every(i => i.complete && i.naturalWidth > 0 && i.alt && i.offsetWidth > 0)"
            )
        overflow = page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        assert overflow == 0 and not errors
        results.append(
            {
                "width": width,
                "theme": scheme,
                "overflow": overflow,
                "links": page.locator("a").count(),
            }
        )
        page.close()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--passed", type=Path, required=True)
    parser.add_argument("--stopped", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("최적화 옵션을 끄고 시험하세요.")
    with (
        sync_playwright() as pw,
        pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser,
    ):
        data = {
            "chrome": browser.version,
            "passed": check(browser, args.passed, True),
            "stopped": check(browser, args.stopped, False),
        }
        print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
