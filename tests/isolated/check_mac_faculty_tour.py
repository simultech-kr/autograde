"""Check the reviewed, single-file Mac faculty tour with no live server."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


def exercise_minutes(page):
    instructor = Path(__file__).resolve().parents[2] / "src/autograde/workshops/python_bicycle/instructor"
    partial = runpy.run_path(str(instructor / "partial.py"))["rental_fee"]
    correct = runpy.run_path(str(instructor / "solution.py"))["rental_fee"]
    fees = page.evaluate("""() => Array.from({length:1440}, (_,i)=>{
        const {partial,correct}=bicycleFees(i+1);
        return [partial,correct];
    })""")
    assert fees == [[partial(i), correct(i)] for i in range(1, 1441)]
    duration = page.locator("#duration")
    for k, minutes in enumerate((30, 31, 40, 41, 50)):
        page.locator("#minutes button").nth(k).click()
        expect(duration).to_have_value(str(minutes))
        expect(page.locator("#bug")).to_have_text(f"{partial(minutes):,}원")
        expect(page.locator("#right")).to_have_text(f"{correct(minutes):,}원")
    for invalid in ("", "0", "-1", "30.5", "1441", "1e2", "41분"):
        duration.fill(invalid)
        expect(duration).to_have_attribute("aria-invalid", "true")
        expect(page.locator("#bug")).to_have_text("—")
        expect(page.locator("#right")).to_have_text("—")
        expect(page.locator("#minutes [aria-pressed=true]")).to_have_count(0)
    for minutes in (1, 40, 41, 89, 91, 1440):
        duration.fill(str(minutes))
        expect(duration).to_have_attribute("aria-invalid", "false")
        expect(page.locator("#bug")).to_have_text(f"{partial(minutes):,}원")
        expect(page.locator("#right")).to_have_text(f"{correct(minutes):,}원")
        expect(page.locator("#minutes [aria-pressed=true]")).to_have_count(int(minutes in (40, 41)))
    expect(page.locator("#why")).to_contain_text("최대 요금")
    duration.press("ArrowRight")
    expect(page.locator("#counter")).to_have_text("1 / 5")


def exercise_feedback(page):
    for k, (minutes, older, newer) in enumerate((
        ("30분", "0원", "0원"), ("50분", "1,000원", "1,000원"), ("31분", "500원", "0원"),
        ("41분", "1,000원", "500원"), ("100분", "3,000원", "3,000원"),
    )):
        button = page.locator("#cases button").nth(k)
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#cases [aria-pressed=true]")).to_have_count(1)
        feedback = page.locator("#case-feedback > div:visible")
        expect(feedback).to_have_count(1)
        expect(feedback).to_contain_text(f"테스트 {k+1} · " + ("공개" if k < 3 else "비공개"))
        expect(feedback.locator(".tip")).to_have_count(int(older != newer))
        if k == 3:
            expect(feedback).to_contain_text("40분과 41분")
        rows = page.locator("#practice tbody tr")
        expect(rows).to_have_count(2)
        assert rows.last.locator("td").all_text_contents() == [minutes, older, newer]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def exercise(browser, uri, width, theme, evidence, version):
    context = browser.new_context(viewport={"width": width, "height": 820}, color_scheme=theme,
                                  offline=True, service_workers="block")
    unexpected = []
    context.on("request", lambda request: unexpected.append(request.resource_type) if request.url != uri else None)
    page = context.new_page()
    page.on("pageerror", lambda error: unexpected.append(str(error)))
    page.on("console", lambda msg: unexpected.append(msg.text) if msg.type == "error" else None)
    page.goto(uri)
    expect(page).to_have_title(f"Python 수업 미리보기 · Autograde {version}")
    expect(page.locator("header small")).to_contain_text(version)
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
            exercise_minutes(page)
        if i == 2:
            for k, (current, previous) in enumerate((("60점", "없음"), ("100점", "60점"), ("60점", "100점"))):
                section.locator("#attempt button").nth(k).click()
                expect(section.locator("#latest")).to_have_text(current)
                expect(section.locator("#before")).to_have_text(previous)
        if i == 3:
            exercise_feedback(page)
            page.locator("#cases button").nth(3).click()
            page.screenshot(path=evidence / f"feedback-{width}-{theme}.png", full_page=True)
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
    expect(page.locator("#duration")).to_have_value("31")
    page.locator("nav button").nth(3).click()
    expect(page.locator("#case-feedback > div:visible")).to_contain_text("테스트 3")
    page.locator("nav button").last.click()
    expect(page.locator("#policy")).to_have_text("60점")
    assert not unexpected and not context.cookies()
    context.close()


def check(screens, html, evidence, approved_sha256=None):
    script = Path(__file__).resolve().parents[2] / "scripts/build_faculty_tour.py"
    build = runpy.run_path(str(script))
    payload = html.read_bytes()
    expected, fingerprint, version = build["reviewed_tour"](screens, approved_sha256, mac_class=True)
    assert payload == expected
    evidence.mkdir(mode=0o700)
    with TemporaryDirectory() as directory, sync_playwright() as play:
        copy = Path(directory) / "수업 미리보기.html"
        copy.write_bytes(payload)
        with play.chromium.launch(channel="chrome") as browser:
            for width in (320, 1366):
                for theme in ("light", "dark"):
                    exercise(browser, copy.as_uri(), width, theme, evidence, version)
    result = dict(passed=True, synthetic=True, production_approved=False, sha256=sha256(payload).hexdigest(),
                  release=version, screens_sha256=fingerprint,
                  external_requests=0, viewports=[320, 1366], themes=["light", "dark"], steps=5)
    (evidence / "tour.json").write_text(json.dumps(result, indent=2) + "\n")
    print("Verified offline tour, 1,440 fee calculations, rubric feedback, navigation and settlement.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for option in ("screens", "html", "evidence"):
        cli.add_argument(f"--{option}", required=True, type=Path)
    cli.add_argument("--approved-sha256", help="Same reviewed screenshot set as build_faculty_tour.py")
    if not __debug__:
        cli.error("Run with assertions enabled")
    args = cli.parse_args()
    check(args.screens, args.html, args.evidence, args.approved_sha256)
