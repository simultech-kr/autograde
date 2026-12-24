"""Offline browser acceptance for one instructor-authored Python lesson."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


HERE = Path(__file__).resolve().parents[2] / "examples/python-workshop/browser"
BUILD = runpy.run_path(str(HERE / "build_lab.py"))
MARKER = '</script><b id="untrusted">표시만</b>'
STARTER = "# 제공된 문자열을 그대로 출력하세요.\nprint(input())\n"
SOLUTION = "import sys\nprint(sys.stdin.read(), end='')\n"


def exercise(page, count, screenshots):
    get = page.locator
    source = get("#source")
    expect(get("#lessons")).to_be_hidden()
    expect(get("#cases button")).to_have_count(count)
    expect(get("#tips")).to_be_hidden()
    expect(get("#plot")).to_be_hidden()
    expect(get("#trace")).to_be_hidden()
    expect(get("#title")).to_have_text("문자열 실습 " + MARKER)
    expect(get("#case-title")).to_have_text(MARKER)
    expect(get("#untrusted")).to_have_count(0)
    expect(get("#count")).to_have_text("")
    expect(get("iframe")).to_have_count(0)
    expect(source).to_have_value(STARTER)
    get("#rules").click()
    expect(get("#body")).to_contain_text(MARKER)
    expect(get("#untrusted")).to_have_count(0)
    page.keyboard.press("Escape")
    get("#run").click()
    expect(get("#count")).to_have_text(f"0 / {count} 통과", timeout=16_000)
    expect(get("#feedback")).to_contain_text("마지막 줄바꿈 수")
    expect(get("#expected-end")).to_contain_text("0회")
    expect(get("#actual-end")).to_contain_text("1회")
    if count == 1:
        return
    get("#cases button").nth(1).click()
    expect(get("#given")).to_have_text("(입력 없음)")
    expect(get("#expected")).to_have_text("(출력 없음)")
    expect(get("#issue")).to_contain_text("EOFError")
    get("#cases button").nth(2).click()
    expect(get("#expected-end")).to_contain_text("2회")
    source.fill("import sys\nprint(sys.stdin.read().replace(' ', ''), end='')\n")
    get("#run").click()
    expect(get("#feedback")).to_contain_text("공백", timeout=16_000)

    get("#replace").click()
    expect(get("#body")).not_to_contain_text("오류 고치기")
    get("#codeFile").set_input_files(dict(name="main.py", mimeType="text/plain", buffer=SOLUTION.encode()))
    get("#applyImport").click()
    expect(get("iframe")).to_have_count(0)
    expect(source).to_have_value(SOLUTION)
    get("#run").click()
    expect(get("#count")).to_have_text(f"{count} / {count} 통과", timeout=16_000)
    expect(get("#feedback")).to_contain_text("공식 제출")
    expect(get("#status")).to_contain_text("이전 최고")
    expect(get("#untrusted")).to_have_count(0)
    for width in (1366, 360):
        page.set_viewport_size({"width": width, "height": 768})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if screenshots:
            screenshots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=screenshots / f"assigned-{width}.png", full_page=True)
    get("#export").click()
    with page.expect_download() as saved:
        get("#modal .solid").click()
    assert saved.value.suggested_filename == "main.py"
    assert saved.value.path().read_bytes() == SOLUTION.encode()
    saved.value.delete()
    get("#replace").click()
    page.get_by_role("button", name="과제 시작 코드로 되돌리기").click()
    get("#modal .solid").click()
    expect(source).to_have_value(STARTER)
    expect(get("#history")).to_be_enabled()
    get("#clear").click()
    get("#modal .solid").click()
    expect(source).to_have_value(STARTER)
    expect(get("#history")).to_be_disabled()
    expect(get("#count")).to_have_text("")


def run(cache, screenshots=None):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    runtime = runpy.run_path(str(HERE / "runtime.py"))["runtime_payload"](cache)
    errors = []
    cases = [dict(name=MARKER, input=text, output=text)
             for text in (MARKER, "", "가\n\n", "한 줄 \t", "값\n7\n😊")]
    with TemporaryDirectory() as work, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for count in (1, 5):
            lesson = dict(id="assigned", topic="수업 과제", title="문자열 실습 " + MARKER,
                          task="## 과제 설명\n문자열을 입력받고 그대로 출력하세요.\n" + MARKER,
                          starter=STARTER, cases=cases[:count])
            file = Path(work).resolve() / f"수업 과제 {count}.html"
            file.write_bytes(BUILD["render"](runtime, [lesson]))
            with browser.new_context(offline=True, service_workers="block") as context:
                context.set_default_timeout(5_000)
                context.on("weberror", lambda error: errors.append(str(error.error)[:300]))
                context.on("request", lambda req: errors.append(req.url[:120])
                           if req.url != file.as_uri() and not req.url.startswith(("blob:", "data:")) else None)
                page = context.new_page()
                page.goto(file.as_uri())
                exercise(page, count, screenshots)
                assert page.url == file.as_uri() and len(context.pages) == 1
        browser.close()
    assert not errors, errors
    return dict(ok=True, offline=True, case_counts=[1, 5], exact_output=True, saved=True, reset=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=BUILD["OUTPUT"] / "runtime")
    parser.add_argument("--screenshots", type=Path)
    options = parser.parse_args()
    print(json.dumps(run(options.cache, options.screenshots)))
