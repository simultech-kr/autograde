"""Exercise a built Python teaching file in offline Chrome. Only synthetic answers."""
from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

LESSON = Path(__file__).resolve().parents[2] / "src/autograde/workshops/python_bicycle/instructor"


def click(page, label):
    page.get_by_role("button", name=label, exact=True).click()


def run(page, attempt, score, high=None):
    page.locator("#run").click()
    expect(page.locator("#badge")).to_have_text(f"제출 {attempt} · 최신", timeout=16000)
    expect(page.locator("#stats b")).to_have_text(f"{score} / 100점")
    if high is not None:
        expect(page.locator("#stats")).to_contain_text(f"이전 최고 {high}점")
    expect(page.locator("#history .record")).to_have_count(attempt)
    expect(page.locator("iframe")).to_have_count(0)


def check(archive, output, student_file):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    errors = []
    output.mkdir(mode=0o700)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        context = browser.new_context(locale="ko-KR", viewport={"width": 1366, "height": 940},
                                      offline=True, service_workers="block")
        context.on("request", lambda r: errors.append(r.url[:100]) if r.url.startswith(("http:", "https:")) else None)
        page = context.new_page()
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("console", lambda m: errors.append(m.text[:160]) if m.type == "error" else None)
        page.set_default_timeout(12000)
        page.goto((archive / "Autograde-Python-Teaching.html").as_uri())
        source = page.locator("#source")
        partial = (LESSON / "partial.py").read_text()
        solution = (LESSON / "solution.py").read_text()
        assert student_file.read_bytes() == (LESSON / "solution.py").read_bytes()
        assert source.input_value() == partial
        assert not page.locator("#results").is_visible()
        page.locator("#licenses").click()
        expect(page.locator("#body details")).to_have_count(14)
        page.keyboard.press("Escape")
        page.locator("#guide").click()
        expect(page.locator("#body")).to_contain_text("Python 파일 가져오기")
        page.locator("#close").click()
        run(page, 1, 60)
        expect(page.locator("#checks details[open] .hint")).to_contain_text("1 // 10")
        assert "입력 63분" not in page.locator("#checks").text_content()
        page.screenshot(path=output / "first.png")
        page.locator(".probe summary").click()
        for bad in ("", "-1", "4.1", "0", "1441", "1,440", "1e3", "35분"):
            page.locator("#minutes").fill(bad)
            page.locator("#try").click()
            expect(page.locator("#minutes")).to_have_attribute("aria-invalid", "true")
            expect(page.locator("iframe")).to_have_count(0)
        for value, result in (("40", "일치 · 예상 500 · 출력 500"), ("41", "불일치 · 예상 1000 · 출력 500")):
            page.locator("#minutes").fill(value)
            page.locator("#minutes").press("Enter")
            expect(page.locator("#response")).to_have_text(result, timeout=16000)
        expect(page.locator("#history .record")).to_have_count(1)
        for name, raw in (("notes.txt", b"text"), ("empty.py", b"   "), ("bad.py", b"\xff"),
                          ("controls.py", b"#\x00"), ("long.py", b"z" * 24001), ("same.py", partial.encode())):
            page.locator("#fileInput").set_input_files({"name": name, "mimeType": "text/plain", "buffer": raw})
            expect(page.locator("#notice")).to_be_visible()
            expect(page.locator("#dialog")).not_to_be_visible()
            assert source.input_value() == partial
        for proceed in (False, True):
            with page.expect_file_chooser() as picked:
                page.locator("#open").click()
            picked.value.set_files(student_file)
            expect(page.locator("#body pre")).to_have_text(solution)
            assert source.input_value() == partial
            expect(page.locator("iframe")).to_have_count(0)
            if proceed:
                click(page, "편집기에 적용")
            else:
                page.keyboard.press("Escape")
        assert source.input_value() == solution
        expect(page.locator("#history .record")).to_have_count(1)
        expect(page.locator("#badge")).to_contain_text("수정 전 결과")
        page.locator("#undo").click()
        assert source.input_value() == partial
        page.locator("#choose").click()
        click(page, "수정본")
        assert source.input_value() == solution
        page.locator("#undo").click()
        page.locator("#fileInput").set_input_files(student_file)
        click(page, "편집기에 적용")
        page.locator("#try").click()
        expect(page.locator("#response")).to_have_text("일치 · 예상 1000 · 출력 1000", timeout=16000)
        page.locator(".probe summary").click()
        run(page, 2, 100, 60)
        expect(page.locator("#stats")).to_contain_text("+40점")
        page.screenshot(path=output / "second.png")
        with page.expect_download() as transfer:
            page.locator("#save").click()
            click(page, "파일 저장")
        assert transfer.value.suggested_filename == "main.py"
        transfer.value.save_as(output / "main.py")
        assert (output / "main.py").read_bytes() == (LESSON / "solution.py").read_bytes()
        with page.expect_download() as delivered:
            page.locator("#public").click()
            click(page, "학생용 HTML 저장")
        delivered.value.save_as(output / "student.html")
        assert (output / "student.html").read_bytes() == (archive / "student/Autograde-Python-Lab.html").read_bytes()
        print("Offline Python 60 → 100, projected probe, exact student HTML and main.py saved", flush=True)
        page.locator("#history .record").last.locator("button").click()
        assert page.locator("#body pre").text_content() == partial
        click(page, "편집기에 불러오기")
        run(page, 3, 60, 100)
        expect(page.locator("#stats")).to_contain_text("-40점")
        for width, scheme in ((1024, "dark"), (768, "light"), (375, "dark"), (320, "light")):
            page.set_viewport_size({"width": width, "height": 920})
            page.emulate_media(color_scheme=scheme)
            page.evaluate("scrollTo(0,0)")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=output / f"layout-{width}.png", full_page=True)
        page.set_viewport_size({"width": 1366, "height": 940})
        source.fill("while True:\n    pass")
        page.locator("#run").click()
        page.locator("#stop").click()
        expect(page.locator("#notice")).to_contain_text("중단")
        expect(page.locator("#history .record")).to_have_count(3)
        page.locator("#run").click()
        expect(page.locator("#notice")).to_contain_text("12초", timeout=16000)
        expect(page.locator("iframe")).to_have_count(0)
        expect(page.locator("#history .record")).to_have_count(3)
        source.fill("print(\n")
        run(page, 4, 0, 100)
        click(page, "1행으로 이동")
        assert source.evaluate("(el)=>el.selectionStart===0 && el.selectionEnd>0")
        source.fill(solution.replace("print(rental_fee(minutes))", "print(rental_fee(minutes),end='')"))
        run(page, 5, 0, 100)
        expect(page.locator("#checks details[open]")).to_contain_text("줄바꿈")
        source.fill(partial.replace("extra_minutes // 10", "(extra_minutes + 9) // 10"))
        run(page, 6, 100, 100)
        page.locator("#reset").click()
        click(page, "초기화")
        expect(page.locator("#history .record")).to_have_count(0)
        expect(page.locator("#source")).to_have_value(partial)
        assert page.evaluate("!localStorage.length && !sessionStorage.length && !document.querySelector('iframe')")
        assert not errors, errors
        browser.close()
    print("History, score regression, interruption, timeout, syntax, output, recovery and reset verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--student-file", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    check(args.folder.resolve(strict=True), args.output, args.student_file.resolve(strict=True))
