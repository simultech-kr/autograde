"""Verify the offline first-start chooser and ZIP downloads in an isolated Chrome profile."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.qa_files import _cli_path, _read


WIDTHS = (375, 1366)
THEMES = ("light", "dark")
EDITIONS = ("standard", "google")
PURPOSES = ("fresh", "replacement")


def inventory(folder):
    """Cross-check the portal's own file list. Candidate authentication is separate."""
    release = json.loads(_read(folder / "release.json", 16 << 10))
    assert release["production_approved"] is False and release["trial"] is True
    assert release["modified"] is False and set(release["editions"]) == set(EDITIONS)
    entries = {"START.html": 256 << 10, "release.json": 16 << 10}
    for key, item in release["editions"].items():
        assert item["file"] == f"Autograde-Portal-{key}.zip"
        entries[item["file"]] = 34 << 20
    pins = {name: sha256(_read(folder / name, limit)).hexdigest() for name, limit in entries.items()}
    assert all(pins[row["file"]] == row["zip_sha256"] for row in release["editions"].values())
    listing = "".join(f"{pins[name]}  {name}\n" for name in sorted(entries))
    assert _read(folder / "SHA256SUMS", 4096) == listing.encode()
    return release, pins


def layout(page, width):
    assert page.evaluate("""expected => {
        const visible = selector => [...document.querySelectorAll(selector)]
            .filter(e => e.getClientRects().length);
        const controls = visible('label, a[download]').map(e => e.getBoundingClientRect());
        const focus = document.activeElement.closest('label, a');
        return window.innerWidth === expected && document.documentElement.scrollWidth <= expected + 1
            && controls.length === 5 && controls.every(b => b.height >= 44)
            && controls.every((a,i) => controls.slice(i+1).every(b =>
                a.bottom <= b.top || b.bottom <= a.top || a.right <= b.left || b.right <= a.left))
            && visible('section,code,aside,label,legend,a[download]').every(el => {
                const b = el.getBoundingClientRect();
                return b.left >= -1 && b.right <= expected + 1 && el.scrollWidth <= el.clientWidth + 1;
            })
            && focus && parseFloat(getComputedStyle(focus).outlineWidth) >= 2;
    }""", width), f"화면 너비 {width}px에서 정렬, 넘침 또는 키보드 포커스를 확인하세요."


def scenario(page, portal, release, purpose, edition, width):
    page.goto((portal / "START.html").as_uri())
    expect(page.locator("#fresh")).to_be_checked()
    expect(page.locator("#standard")).to_be_checked()
    for choices, selected in ((PURPOSES, purpose), (EDITIONS, edition)):
        page.keyboard.press("Tab")
        expect(page.locator("#" + choices[0])).to_be_focused()
        if selected != choices[0]:
            page.keyboard.press("ArrowRight")
        active = page.locator("#" + selected)
        expect(active).to_be_checked()
        expect(active).to_be_focused()
        layout(page, width)

    text = page.locator("main").inner_text()
    if purpose == "replacement":
        assert "install --for-restore" in text and "관리자 생성과 서버 시작은 건너뛰세요" in text
        assert all(term not in text for term in ("setup-status", "init-admin", "모의 수업 준비"))
    else:
        assert "setup-status" in text and "모의 수업 준비" in text
        assert "install --for-restore" not in text

    row = release["editions"][edition]
    other = release["editions"][next(k for k in EDITIONS if k != edition)]
    name = row["file"]
    assert row["zip_sha256"] in text and other["zip_sha256"] not in text and other["file"] not in text
    assert f"python3.12 -ISB {name} --prepare portal-{edition}" in text
    assert f"portal-{edition}/Autograde-Institution-Python/START-HERE.md" in text
    link = page.locator("a[download]:visible")
    expect(link).to_have_count(1)
    expect(link).to_have_attribute("href", name)
    page.keyboard.press("Tab")
    expect(link).to_be_focused()
    layout(page, width)
    with page.expect_download() as event:
        page.keyboard.press("Enter")
    download = event.value
    try:
        assert not download.failure() and download.suggested_filename == name
        assert sha256(download.path().read_bytes()).hexdigest() == row["zip_sha256"]
    finally:
        download.delete()
    expect(page).to_have_url((portal / "START.html").as_uri())


def check(browser, portal, release):
    screenshots, errors = {}, []
    allowed = {(portal / name).as_uri() for name in
               ("START.html", *(item["file"] for item in release["editions"].values()))}
    n = 0
    for width in WIDTHS:
        for theme in THEMES:
            with browser.new_context(locale="ko-KR", offline=True, service_workers="block",
                                     viewport={"width": width, "height": 900}, color_scheme=theme) as ctx:
                ctx.on("request", lambda r: errors.append("unexpected request") if r.url not in allowed else None)
                for purpose in PURPOSES:
                    for edition in EDITIONS:
                        page = ctx.new_page()
                        page.on("pageerror", lambda _: errors.append("script error"))
                        page.set_default_timeout(6000)
                        scenario(page, portal, release, purpose, edition, width)
                        if (purpose, edition, theme, width) in (("fresh", "standard", "light", 1366),
                                                                ("replacement", "google", "dark", 375)):
                            screenshots[f"landing-{width}.png"] = page.screenshot(full_page=True)
                        n += 1
                        page.close()
    assert not errors and len(screenshots) == 2
    return screenshots, dict(chrome=browser.version, widths=WIDTHS, themes=THEMES, purposes=PURPOSES,
                             editions=EDITIONS, views=n, downloads=n, keyboard=True, external_requests=0)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--portal", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    path = args.output
    if (not __debug__ or path.parent.resolve(strict=True) != path.parent
            or path.is_relative_to(args.portal) or os.path.lexists(path)):
        parser.error("Use assertions and a new output directory outside the portal, without links.")
    os.umask(0o077)
    release, pins = inventory(args.portal)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        screenshots, summary = check(browser, args.portal, release)
    assert inventory(args.portal) == (release, pins)
    summary.update(passed=True, production_approved=False, sha256=pins, source_commit=release["source_commit"])
    path.mkdir(mode=0o700)
    for name, data in screenshots.items():
        with (path / name).open("xb") as image:
            image.write(data)
    with (path / "summary.json").open("x", encoding="utf-8") as log:
        print(json.dumps(summary, sort_keys=True, indent=2), file=log)
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
