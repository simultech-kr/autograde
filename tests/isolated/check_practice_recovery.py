"""Check recovery in the professor's packaged offline Python exercise."""
from argparse import ArgumentParser
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def verify(home):
    practice = home.resolve(strict=True) / "practice.html"
    if not practice.is_file() or practice.is_symlink():
        raise ValueError("압축을 푼 시연 폴더의 practice.html을 확인하세요.")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        ctx = browser.new_context(offline=True, viewport={"width": 1366, "height": 768})
        errors = []
        ctx.on("weberror", lambda error: errors.append(str(error.error)))
        page = ctx.new_page()
        page.goto(practice.as_uri())
        report = page.locator("#check-result")
        editor = page.locator("#source")
        starter = editor.input_value()
        check = page.locator("#probe-run")
        editor.fill("print('untouched')")

        # Stop in the very same event turn, before the disposable worker
        # starts. A fast CPU must not turn this into a completed-check test.
        def interrupt(action):
            check.evaluate("""node => {
                node.click();
                if (document.querySelector('#check-result').dataset.state !== 'waiting' ||
                    !document.querySelector('iframe')) throw Error('probe did not start');
                document.querySelector('#clear').click();
            }""")
            page.get_by_role("button", name=action, exact=True).click()
            expect(page.locator("iframe")).to_have_count(0)
            expect(check).to_be_enabled()
            expect(editor).to_be_editable()

        interrupt("취소")
        expect(report).to_have_attribute("data-state", "stopped")
        expect(report).to_contain_text("점검을 중지")
        expect(editor).to_have_value("print('untouched')")
        interrupt("전체 초기화")
        expect(report).to_be_hidden()
        expect(report).to_have_text("")
        expect(editor).to_have_value(starter)
        expect(page.locator("#status")).to_contain_text("초기화했습니다")
        check.click()
        expect(report).to_have_attribute("data-state", "ready", timeout=17000)
        expect(report).to_contain_text("6 × 7 = 42")
        page.locator("#clear").click()
        page.get_by_role("button", name="전체 초기화").click()
        expect(report).to_be_hidden()
        print("PASS · interrupted Python check, exit cancellation, reset and successful retry")

        page.set_viewport_size({"width": 375, "height": 800})
        page.emulate_media(color_scheme="dark")
        modal = page.locator("dialog")
        rows = modal.locator("#fee-comparison tbody tr")
        status = modal.get_by_role("status")

        def compare(code, first, second, diagnosis):
            editor.fill(code)
            page.locator("#compare-fees").press("Enter")
            expect(rows.first).to_have_text(first, timeout=17000)
            expect(rows.last).to_have_text(second, timeout=17000)
            expect(status).to_contain_text(diagnosis)
            expect(rows.last).not_to_contain_text("대기")
            expect(page.locator("iframe")).to_have_count(0)
            assert modal.evaluate("node => node.scrollWidth <= node.clientWidth")
            modal.get_by_role("button", name="코드로 돌아가기").click()
            expect(editor).to_have_value(code)
            expect(editor).to_be_editable()
            expect(page.locator("#history")).to_be_disabled()

        compare("print(", "40분500—중단", "41분1000—실행 안 함", "괄호")
        compare("print(500 if input() == '40' else unknown)",
                "40분500500일치", "41분1000—중단", "41분 · main.py 1행")
        correct = "print(500 if input() == '40' else 1000"
        compare(correct + ", end='')", "40분500500다름", "41분10001000다름", "마지막 줄바꿈")
        compare(correct + ")", "40분500500일치", "41분10001000일치", "두 입력 모두 맞았습니다")
        assert not errors, errors
        browser.close()
        print("PASS · syntax, second-input exception, missing newline and successful retry at 375px")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled.")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    verify(parser.parse_args().home)
