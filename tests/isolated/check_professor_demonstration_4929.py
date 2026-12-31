"""Exercise the real R10.49.29 instructor handoff in offline Chrome."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]
from scripts import build_professor_demonstration_4929 as demo
from check_python_professor_demo import _practice


def verify_student_download(page, folder, answers):
    """Check the professor's handout through the actual release selector."""
    page.goto((folder / "lab/START.html").as_uri())
    page.locator("#delivery > summary").click()
    with page.expect_download() as job:
        page.locator(f'a[download][href="{demo.previous.notices.STUDENT}"]').click()
    data = job.value.path().read_bytes()
    assert (len(data), demo.digest(data)) == demo.receiving.PACKAGES[demo.receiving.STUDENT][2:]
    for file, expected in ((folder.parent / demo.NAME, "false"), (folder / demo.INSTRUCTOR, "false"),
                           (job.value.path(), "true")):
        page.locator("#check-file").set_input_files(file)
        expect(page.locator("#result")).to_have_attribute("data-ok", expected)
    handout = demo.previous.notices._student(data)
    for answer in answers:
        assert answer.strip().encode() not in handout
    with ZipFile(folder / demo.INSTRUCTOR) as teacher:
        tests = json.loads(teacher.read("document.json"))["tests"]
    for test in tests:
        assert test["hint"].encode() not in handout and test["evaluation"].encode() not in handout
        if not test["public"]:
            assert test["title"].encode() not in handout
    print("PASS · handout rejects both private archives and contains no walkthrough answers or private hints")


def exercise(browser, folder, answers, width, theme):
    errors, downloads = [], []
    with browser.new_context(viewport=dict(width=width, height=768), color_scheme=theme, locale="ko-KR",
                             service_workers="block", offline=True) as ctx:
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        page = ctx.new_page()
        page.set_default_timeout(4000)
        page.on("download", lambda item: downloads.append(item.suggested_filename))
        page.on("console", lambda m: errors.append("console") if m.type == "error" else None)
        # Never put an answer on the user's real clipboard.
        page.add_init_script("""window.copied = [];
            Object.defineProperty(navigator,'clipboard',{value:{writeText:async s=>{
              if (window.stall) return new Promise((resolve,reject)=>{window.rejectCopy=reject});
              if (window.locked) throw new Error();
              window.copied.push(s);
            }}})""")
        page.goto((folder / "START.html").as_uri())
        find, key = page.locator, page.keyboard.press
        expect(find("footer")).to_contain_text(demo.RELEASE)
        assert answers[1] not in page.content()
        assert not find("a[download]").count()

        def confirm(text):
            expect(find("#approval")).to_be_visible()
            expect(find("#cancel")).to_be_focused()
            expect(find("#approve")).to_have_text(text)
            assert find("#approval").evaluate("(d)=>d.scrollWidth===d.clientWidth")
            key("Tab")
            expect(find("#approve")).to_be_focused()
            key("Enter")
            expect(find("#approval")).to_be_hidden()

        def covered():
            expect(find("#approval")).to_be_hidden()
            expect(find("#cover")).to_be_visible()
            expect(find("#exports")).to_be_hidden()
            assert find("#code").text_content() == ""
            assert answers[1] not in page.content()
            assert page.evaluate("!getSelection().toString()")

        find("#instructor").press("Enter")
        key("Escape")
        expect(find("#instructor")).to_be_focused()
        assert not downloads
        with page.expect_download() as job:
            find("#instructor").click()
            confirm("교수자용 ZIP 받기")
        assert job.value.path().read_bytes() == (folder / demo.INSTRUCTOR).read_bytes()

        find("#t1").press("ArrowRight")
        expect(find("#t2")).to_be_focused()
        options = find(".attempts button")
        for index in [0, 2]:
            options.nth(index).press("Space")
            assert find("#code").text_content() == answers[index]
            find("#copy").click()
            assert page.evaluate("copied.at(-1)") == answers[index]
            with page.expect_download() as job:
                find("#save").click()
            assert job.value.suggested_filename == f"autograde-{index + 1}.py"
            assert job.value.path().read_bytes() == answers[index].encode()
        options.nth(1).press("Enter")
        expect(find("#cancel")).to_be_focused()
        assert answers[1] not in page.content()
        key("Enter")
        expect(options.nth(1)).to_be_focused()
        expect(options.nth(2)).to_have_attribute("aria-pressed", "true")
        assert find("#code").text_content() == answers[2]
        options.nth(1).click()
        confirm("정답 표시")
        expect(find("#hide")).to_be_focused()
        assert find("#code").text_content() == answers[1]
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        find("#copy").press("Enter")
        key("Escape")
        find("#save").press("Enter")
        find("#cancel").click()
        assert page.evaluate("copied.length") == 2
        assert len(downloads) == 3
        # A selected answer also requires confirmation from the Copy menu.
        assert page.evaluate("""() => {
            getSelection().selectAllChildren(document.getElementById('code'));
            return !document.dispatchEvent(new Event('copy', {cancelable:true}));
        }""")
        key("Escape")
        assert page.evaluate("copied.length") == 2
        find("#copy").click()
        confirm("정답 복사")
        assert page.evaluate("copied.slice(2)") == [answers[1]]
        with page.expect_download() as job:
            find("#save").click()
            confirm("정답 저장")
        assert job.value.suggested_filename == "autograde-2-instructor.py"
        assert job.value.path().read_bytes() == answers[1].encode()
        find("#hide").click()
        covered()
        find("#again").press("Enter")
        confirm("정답 표시")
        key("Escape")
        covered()
        find("#again").press("Enter")
        confirm("정답 표시")
        find("#t2").press("End")
        expect(find("#t3")).to_be_focused()
        find("#t3").press("ArrowLeft")
        covered()
        # Turn off Chromium's usual test-only "always focused" behavior.
        ctx.new_cdp_session(page).send("Emulation.setFocusEmulationEnabled", {"enabled": False})
        other = ctx.new_page()
        page.bring_to_front()
        for pending in [True, False]:
            find("#again").click()
            confirm("정답 표시")
            find("#copy").click()
            if not pending:
                page.evaluate("window.stall=true")
                confirm("정답 복사")
            other.bring_to_front()
            page.wait_for_function("!document.hasFocus()")
            page.bring_to_front()
            if not pending:
                page.evaluate("window.rejectCopy()")
            covered()
            expect(find("#message")).to_be_empty()
            assert page.evaluate("copied.length") == 3
        other.close()
        find("#again").click()
        confirm("정답 표시")
        page.evaluate("window.stall=false;window.locked=true")
        find("#copy").click()
        confirm("정답 복사")
        expect(find("#message")).to_contain_text("자동 복사가 차단")
        assert page.evaluate("getSelection().toString()") == answers[1].removesuffix("\n")
        page.goto((folder / "lab/START.html").as_uri())
        page.go_back()
        assert answers[1] not in page.content()
        assert page.evaluate("!getSelection().toString()")
        if width > 800:
            _practice(page, guided=True)
            verify_student_download(page, folder, answers)
        assert not errors, errors
        print(f"PASS · {width}px {theme} · offline, keyboard, cancel, downloads, masking, clipboard")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    demo.build(args.source, args.output, check=True)
    with ZipFile(args.source) as archive:
        answers = [archive.read(f"instructor-only/attempt-{i}/main.py").decode() for i in (1, 2, 3)]
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        print("Chrome", browser.version)
        for width, theme in [(1366, "light"), (360, "dark")]:
            exercise(browser, args.output / "professor", answers, width, theme)


if __name__ == "__main__":
    main()
