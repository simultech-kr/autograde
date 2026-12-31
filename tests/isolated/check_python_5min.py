"""Check one reviewed, complete five-minute ZIP offline, including its links.

python3.12 -B tests/isolated/check_python_5min.py DEMO.zip --sha256 DIGEST --evidence NEW_FOLDER
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

MEMBERS = ("START.html", "practice.html", "scores.html")
EDITOR = "MAKE-LESSON.html"
EXAMPLE = "Autograde-Instructor-Python.zip"


def unpack(archive, digest, root, instructor):
    if archive.is_symlink() or not archive.is_file() or archive.stat().st_size > (24 if instructor else 12) << 20:
        raise ValueError("시연 ZIP 파일을 확인하세요.")
    data = archive.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("검토한 시연 ZIP과 다릅니다.")
    with ZipFile(BytesIO(data)) as z:
        members = MEMBERS + ((EDITOR, EXAMPLE) if instructor else ())
        if tuple(z.namelist()) != members or sum(item.file_size for item in z.infolist()) > (45 if instructor else 24) << 20:
            raise ValueError("시연 ZIP 구성과 교수자 전용 여부를 확인하세요.")
        for name in members:
            (root / name).write_bytes(z.read(name))


def check_practice(page):
    page.click("#next")
    page.click("#next")
    source, status = page.locator("#source"), page.locator("#status")
    initial = source.input_value()
    assert "extra_minutes // 10" in initial
    page.click("#run")
    expect(status).to_have_text("2 / 3 통과", timeout=20000)
    source.fill(initial.replace("extra_minutes // 10", "(extra_minutes + 9) // 10"))
    source.press("Control+Enter")
    expect(status).to_have_text("3 / 3 통과", timeout=20000)
    source.fill("import builtins\nassert not hasattr(builtins, 'prior_case')\nbuiltins.prior_case = True\n" + source.input_value())
    page.click("#run")
    expect(status).to_have_text("3 / 3 통과", timeout=20000)
    expect(page.locator("iframe")).to_have_count(0)
    page.click("#next")
    expect(page.locator("#copy")).to_contain_text("두 번째")
    page.click("#next")
    expect(page.locator("#capture-title")).to_contain_text("버전 3")
    page.click("#credits")
    expect(page.locator("#notices details")).to_have_count(14)
    page.keyboard.press("Escape")
    page.reload()
    page.locator("nav button").nth(2).click()
    expect(source).to_have_value(initial)


def check_scores(page, evidence, width):
    page.set_default_timeout(6500)
    for name, score, version, figure in (("공개 최고점", 100, 2, "#best"), ("최신 제출", 60, 3, "#latest")):
        button = page.get_by_role("button", name=name, exact=True)
        button.press("Enter")
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(page.locator("output")).to_have_text(f"{score}점 · 버전 {version} 코드")
        selected = page.locator("figure:visible")
        expect(selected).to_have_attribute("id", figure[1:])
        code = selected.locator("code").inner_text()
        assert "extra_minutes // 10" in code and ("blocks += 1" in code) == (score == 100)
        expect(selected.locator("strong")).to_contain_text("→ 500원" if score == 100 else "→ 0원")
        expect(selected.locator("img")).to_have_attribute("alt", (
            "두 번째 제출 100점, 이전 최고점 60점, 직전 대비 40점 상승" if score == 100 else
            "세 번째 제출 60점, 이전 최고점 100점, 직전 대비 40점 하락"))
        page.screenshot(path=evidence / f"points-{width}-{version}.png", full_page=True)
        selected.locator("button").click()
        assert page.locator("dialog img").evaluate("img => img.naturalWidth > 0")
        page.keyboard.press("Escape")
        expect(page.locator("dialog")).to_be_hidden()
    page.click("#next")
    expect(page.locator("section:visible")).to_contain_text("마지막에 제출한 60점")
    page.click("#next")
    toggle = page.get_by_role("button", name="과제별 채점 기준 차이 확인", exact=True)
    toggle.click()
    expect(page.locator("#before")).to_be_hidden()
    expect(page.locator("#after")).to_be_visible()
    page.locator("#difference").press("Enter")
    expect(page.locator("#before")).to_be_visible()
    page.click("#next")
    expect(page.locator("section:visible")).to_contain_text("전체 학생 점수 CSV")
    assert page.evaluate("Array.from(document.images).filter(img => img.id !== 'large').every(img => img.naturalWidth > 0)")
    page.click("#next")
    expect(page.locator("#latest")).to_be_visible()


def check_studio(page, root):
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="ZIP 열기", exact=True).click()
    chooser.value.set_files(root / EXAMPLE)
    expect(page.locator("#saved")).to_contain_text("과제를 열었습니다")
    expect(page.locator("#student-export")).to_be_disabled()
    page.get_by_role("button", name="모의 채점 열기").click()
    page.get_by_role("button", name="세 코드 실행").click()
    expect(page.locator("#studio-message")).to_contain_text("모의 채점 통과", timeout=85000)
    expect(page.locator(".trial-metrics strong")).to_have_text(["100점", "30점", "0점"])
    page.locator("#studio-preview").click()
    expect(page.locator("#public")).not_to_contain_text("비공개 정밀도 점검")
    page.locator("#close").click()
    page.locator("#approve").check()
    with page.expect_download() as file:
        page.get_by_role("button", name="학생용 연습 ZIP 받기").click()
    name = "Autograde-Student-Decimal-정밀도와-나눗셈-75ef3a2295.zip"
    assert normalize("NFC", file.value.suggested_filename) == name
    expect(page.locator("#student-saved")).to_contain_text(name)
    assert sha256(file.value.path().read_bytes()).hexdigest() == (
        "75ef3a22956715cfe16fb3bd998c21cb52dc078ccd7259d9f31ff234bf031498")


def run(browser, root, out, width, theme, instructor=False):
    errors = []
    with browser.new_context(offline=True, viewport=dict(width=width, height=880), locale="ko-KR",
                             color_scheme=theme, service_workers="block") as context:
        context.on("request", lambda req: errors.append("external") if req.url.startswith(("http:", "https:")) else None)
        context.on("weberror", lambda event: errors.append(str(event.error)))
        page = context.new_page()
        page.goto((root / "START.html").as_uri())
        page.screenshot(path=out / f"start-{width}.png", full_page=True)
        links = MEMBERS[1:] + ((EDITOR,) if instructor else ())
        expect(page.locator("a")).to_have_count(len(links))
        if instructor:
            expect(page.locator("main")).to_contain_text("학생에게 전달하지 마세요")
        for i, name in enumerate(links):
            with page.expect_popup(timeout=6000) as link:
                page.locator("a").nth(i).press("Enter")
            tab = link.value
            tab.wait_for_load_state("load")
            assert tab.url == (root / name).as_uri() and not tab.evaluate("!!window.opener")
            if name == "practice.html":
                check_practice(tab)
            elif name == EDITOR:
                check_studio(tab, root)
            else:
                check_scores(tab, out, width)
            assert tab.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            tab.close()
        assert not context.cookies() and not errors, errors[:2]
    with browser.new_context(offline=True, java_script_enabled=False, viewport=dict(width=width, height=880)) as context:
        page = context.new_page()
        page.goto((root / "START.html").as_uri())
        for summary in page.locator("summary").all():
            summary.press("Enter")
        expect(page.locator("details[open]")).to_have_count(2)
        expect(page.locator("details").first).to_contain_text("(extra_minutes + 9) // 10")
        expect(page.locator("details").last).to_contain_text("practice.html, scores.html")
        expect(page.locator("details").last).to_contain_text("JavaScript가 꺼져")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return dict(width=width, theme=theme, examples_passed=[2, 3], versions=[2, 3], isolated_interpreters=True,
                instructor_scores=[100, 30, 0] if instructor else None, student_export_verified=instructor,
                changed_criteria=True, no_script_fallback=True, offline=True, external_requests=0)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--instructor", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        unpack(args.archive, args.sha256, root, args.instructor)
        args.evidence.mkdir(mode=0o700, parents=True, exist_ok=False)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", headless=True) as browser:
            cases = [run(browser, root, args.evidence, width, theme, args.instructor)
                     for width, theme in ((1366, "light"), (360, "dark"), (320, "light"))]
            report = dict(sha256=args.sha256, synthetic=True, browser=browser.version, cases=cases)
    (args.evidence / "verified.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {len(cases)} offline flows with code, scoring, role examples and JavaScript fallback.")


if __name__ == "__main__":
    main()
