"""Run both reviewed course pages in sandboxed, network-disabled Chrome.

Set AUTOGRADE_PRACTICE_INPUTS to a directory with the original, uncompressed
student.html (bicycle) and long.html (420 Hangul) synthetic handouts.
"""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
from runpy import run_path

import pytest

PATCH = run_path(str(Path(__file__).resolve().parents[2] / "scripts/python_practice_feedback.py"))
EXPECTED = {
    "student": "f46e5870ca88f4e522bb1734d1b0da4352bec123ce5d30a53ffe933e794221d8",
    "long": "43369e4d82885501b99a6bbf068586641469b0803ccfab8083dff8a807890bbd",
}


def _page(folder, exercise):
    path = folder / (exercise + ".html")
    assert not path.is_symlink() and path.is_file() and path.stat().st_size < 24 << 20
    original = path.read_bytes()
    result = PATCH["enhance"](original)
    assert sha256(result).hexdigest() == EXPECTED[exercise]
    marker = PATCH["DATA"]
    head, rest = original.split(marker)
    data, tail = rest.split(b"</script>", 1)
    new_head, new_tail = PATCH["enhance_shell"](head, tail)
    assert new_head + marker + data + b"</script>" + new_tail == result
    block = json.loads(data)
    assert set(block) == {"lessons", "worker", "bridge", "assets", "notices", "version", "pyodide"}
    lesson, = block["lessons"]
    assert set(lesson) == {"id", "topic", "title", "starter", "task", "cases"}
    assert all(set(t) == {"name", "input", "output"} for t in lesson["cases"])
    assert len(lesson["cases"]) == (1 if exercise == "long" else 3)
    script = new_tail.split(b"<script>")[1].split(b"</script>")[0]
    pin = base64.b64encode(sha256(script).digest())
    assert b"script-src 'sha256-" + pin + b"'" in new_head
    css = new_head.split(b"<style>")[1].split(b"</style>")[0]
    css_pin = base64.b64encode(sha256(css).digest())
    assert b"style-src 'sha256-" + css_pin + b"'" in new_head
    policy = new_head.split(b'Content-Security-Policy" content="')[1].split(b'"')[0]
    assert b"default-src 'none'" in policy and b"connect-src 'none'" in policy
    assert b"'unsafe-inline'" not in policy and b"'unsafe-eval'" not in policy
    assert b"script-src" in policy and b"worker-src blob:" in policy and b"form-action 'none'" in policy
    assert b"data.studentShell" not in result and b'id="solution"' not in result
    # A forged copy with an identical executable shell must still be rejected.
    with pytest.raises(ValueError):
        PATCH["enhance"](original.replace(b'"lessons":', b'"secrets":', 1))
    return result, lesson


@pytest.mark.parametrize("exercise", ["long", "student"])
def test_python_feedback_offline(tmp_path, exercise):
    if not os.environ.get("AUTOGRADE_PRACTICE_INPUTS"):
        pytest.skip("Requires the two approved synthetic student handouts and Chrome")
    from playwright.sync_api import expect, sync_playwright

    raw, lesson = _page(Path(os.environ["AUTOGRADE_PRACTICE_INPUTS"]), exercise)
    path = tmp_path / "Autograde-Python-Lab.html"
    path.write_bytes(raw)
    errors = []
    with sync_playwright() as p, p.chromium.launch(channel="chrome", chromium_sandbox=True) as browser, \
            browser.new_context(locale="ko-KR", service_workers="block", offline=True,
                                viewport={"width": 1366, "height": 768}) as ctx:
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        page = ctx.new_page()
        page.on("console", lambda msg: errors.append("CSP") if "Content Security Policy" in msg.text else None)
        page.goto(path.as_uri())
        source = page.locator("#source")
        feedback = page.locator("#feedback")
        expect(source).to_have_value(lesson["starter"])
        assert feedback.get_attribute("role") == "status"

        def capture(name):
            if os.getenv("AUTOGRADE_PRACTICE_CAPTURES"):
                output = Path(os.environ["AUTOGRADE_PRACTICE_CAPTURES"]) / ("feedback-" + str(name) + ".png")
                with output.open("xb") as out:
                    out.write(page.locator(".examples").screenshot())

        def run(code, expected_count, hint):
            source.fill(code)
            expect(feedback).to_be_empty()
            source.focus()
            page.evaluate("window.scrollTo(0,0)")
            page.keyboard.press("Control+Enter")
            expect(page.locator("#count")).to_have_text(expected_count + " 통과", timeout=45000)
            expect(feedback).to_contain_text(hint)
            assert page.locator("iframe").count() == 0
            expect(source).to_be_focused()
            assert page.evaluate("window.scrollY") == 0
            assert feedback.bounding_box()["y"] < page.locator("#given").bounding_box()["y"]

        if exercise == "long":
            run("s = input()\nprint(s[:409] + '!' + s[410:])\n", "0 / 1", "첫 차이 1행 410열 · 예상 글자 / 실제 기호")
            assert "!" not in feedback.inner_text()
            assert page.locator("#actual").text_content()[409] == "!"
            for color, width in (("light", 1366), ("dark", 320)):
                page.emulate_media(color_scheme=color)
                page.set_viewport_size({"width": width, "height": 768})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                for output, symbol in (("expected", "가"), ("actual", "!")):
                    locator = page.locator("#" + output)
                    expect(locator.locator("mark")).to_have_text(symbol)
                    # Changing the viewport completes before Chrome dispatches
                    # resize. Wait for the actual pane to reveal the marker.
                    page.wait_for_function("""id=>{
                        const el = document.getElementById(id);
                        const a = el.getBoundingClientRect(), b = el.querySelector('mark').getBoundingClientRect();
                        return el.scrollTop>0 && a.top<=b.top && a.bottom>=b.bottom;
                    }""", arg=output, timeout=3000)
                capture(width)
            run("s = input()\nprint(s, end='')\n", "0 / 1", "마지막 줄바꿈 수가 다릅니다.")
            expect(feedback).to_contain_text("첫 차이 1행 421열")
            expect(page.locator("#expected mark")).to_have_attribute("data-note", "줄바꿈")
            expect(page.locator("#actual mark")).to_have_attribute("data-note", "끝")
            assert page.locator("#actual").text_content() == "가" * 420
            capture("newline")
            run("print(input())\n", "1 / 1", "아직 제출되지 않았습니다.")
        else:
            run("print('0 ')\n", "0 / 3", "공백 또는 탭이 다릅니다.")
            expect(feedback).to_contain_text("첫 차이 1행 2열")
            expect(page.locator("#actual mark")).to_have_attribute("data-note", "공백")
            assert page.locator("#actual").text_content() == "0 " + chr(10)
            capture("space")
            page.locator("#cases button").nth(1).click()
            expect(feedback).to_contain_text("첫 차이 1행 1열")
            run("print('0')\n", "1 / 3", "정수 값이 다릅니다.")
            page.locator("#cases button").first.click()
            expect(feedback).not_to_contain_text("첫 차이")
            run("print(missing)\n", "0 / 3", "변수의 철자")
            expect(feedback).not_to_contain_text("첫 차이")
            run("m = int(input())\nprint(min(3000, 500 * ((max(0, m-30)+9)//10)))\n",
                "3 / 3", "아직 제출되지 않았습니다.")
        expect(feedback).not_to_contain_text("첫 차이")
        assert not page.locator(".io mark").count()
        assert "이전 최고" in page.locator("#status").inner_text()
        assert page.evaluate("!localStorage.length && !sessionStorage.length")
        assert not errors
