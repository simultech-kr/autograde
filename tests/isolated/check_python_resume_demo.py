"""Run the offline Python demonstration with a fresh Chrome profile per viewport."""
from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import Browser, expect, sync_playwright


def check(browser: Browser, url: str, folder: Path, width: int, scheme: str) -> None:
    page = browser.new_page(offline=True, color_scheme=scheme, viewport={"width": width, "height": 880})
    errors: list[str] = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("request", lambda req: errors.append("external request") if req.url.startswith(("http:", "https:")) else None)
    page.goto(url)
    steps = page.locator("nav button")
    source, run, status = (page.locator("#" + name) for name in ("source", "run", "status"))

    def fits() -> None:
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    def grade(expected: int) -> None:
        expect(status).to_have_text(f"{expected} / 3 통과", timeout=20_000)
        expect(run).to_have_text("예제 실행")
        expect(page.locator("td[data-pass=true]")).to_have_count(expected)
        fits()

    expect(steps).to_have_count(5)
    for stage in range(5):
        steps.nth(stage).click()
        expect(steps.nth(stage)).to_have_attribute("aria-current", "step")
        assert page.is_visible("#views") == (stage == 4)
        assert page.is_visible("#toggle") == (stage in (1, 4))
        assert source.is_visible() == (stage == 2)
        fits()
        if stage == 1:
            page.click("#toggle")
            expect(page.locator("#capture-title")).to_contain_text("복원한 편집기")
            page.click("#zoom")
            expect(page.locator("#large")).to_be_visible()
            assert page.locator("#large").evaluate("image => image.naturalWidth > 0")
            page.keyboard.press("Escape")
            expect(page.locator("#image-view")).to_be_hidden()
        if stage == 4:
            for n, score in [(1, "60점"), (2, "100점"), (3, "이전 최고 100점")]:
                page.click(f"#version{n}")
                expect(page.locator("#capture-title")).to_contain_text(score)
                assert page.is_visible("#toggle") == (n == 3)
            page.screenshot(path=folder / f"compare-{width}.png", full_page=True)
            page.click("#toggle")
            expect(page.locator("#capture-title")).to_contain_text("버전 3　마지막 제출")
            page.click("#toggle")
            page.click("#next")
            expect(page.locator("#prev")).to_be_disabled()
    page.click("#credits")
    expect(page.locator("#notices details")).to_have_count(14)
    page.keyboard.press("Escape")
    steps.nth(2).click()
    initial = source.input_value()
    run.click()
    grade(2)
    expect(page.locator("#reason")).to_contain_text("초과 시간 1분")
    corrected = initial.replace("extra_minutes // 10", "(extra_minutes + 9) // 10")
    source.fill(corrected)
    source.press("Control+Enter")
    grade(3)
    page.screenshot(path=folder / f"practice-{width}.png", full_page=True)
    page.click("#next")
    page.click("#prev")
    expect(source).to_have_value(corrected)
    page.once("dialog", lambda d: d.dismiss())
    page.click("#reset")
    expect(source).to_have_value(corrected)
    source.fill("if :")
    run.click()
    grade(0)
    expect(page.locator("#results td:last-child").first).to_have_text("실행 오류")
    source.fill("while True: pass")
    run.click()
    expect(run).to_have_text("실행 중지")
    run.click()
    expect(status).to_have_text("실행 중지")
    run.click()
    steps.nth(3).click()
    steps.nth(2).click()
    expect(status).to_have_text("실행 중지")
    page.once("dialog", lambda d: d.accept())
    page.click("#reset")
    expect(source).to_have_value(initial)
    expect(status).to_have_text("실행 전")
    source.fill("# unpublished code")
    page.reload()
    steps.nth(2).click()
    expect(source).to_have_value(initial)
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
    page.close()
    assert not errors, str(errors)[:350]
    print(f"Chrome offline {width}px {scheme} · 2/3 → 3/3, syntax error, cancel, reset, "
          "reload, version review, notices and zero outgoing requests verified", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("demo", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    args.evidence.mkdir()
    with sync_playwright() as engine, engine.chromium.launch(channel="chrome") as chrome:
        for size, mode in [(1366, "light"), (320, "dark"), (390, "light"), (768, "dark")]:
            check(chrome, args.demo.resolve(strict=True).as_uri(), args.evidence, size, mode)
