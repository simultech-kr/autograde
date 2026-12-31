"""Validate the exact public bicycle handout, practise offline, and export a synthetic main.py."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


LESSON = Path(__file__).resolve().parents[2] / "src/autograde/workshops/python_bicycle"
PAGE = "Autograde-Python-Lab.html"
HTML_SHA256 = "2912379ce3bba6a04cd9d5a811639d3aea78a45630e1fc1adc80ba11c59b506f"
ZIP_SHA256 = "b6a5767fc743a2de0afdf4012c780e472197bf9d246d57718300b5520b5c979f"
PORTAL_ZIP = "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693"
PORTAL_PAGE = "f781f2a26b0c8a48dbad190289ee06e03ab9d4ed60843c77917cbc4d9107a8b0"


def _checked(lab: Path) -> tuple[bytes, dict]:
    """Inspect a known archive or page before opening a copy in the browser."""
    if lab.is_symlink() or not lab.is_file() or lab.stat().st_size > 24 << 20:
        raise ValueError("Expected a regular student handout")
    content = lab.read_bytes()
    digest = sha256(content).hexdigest()
    if digest in (ZIP_SHA256, PORTAL_ZIP):
        with ZipFile(BytesIO(content)) as z:
            assert z.namelist() == [PAGE]
            content = z.read(PAGE)
    expected = PORTAL_PAGE if digest in (PORTAL_ZIP, PORTAL_PAGE) else HTML_SHA256
    if sha256(content).hexdigest() != expected:
        raise ValueError("Expected the reviewed bicycle student lab")
    data = json.loads(content.split(b'<script type="application/json" id="data">', 1)[1].split(b"</script>", 1)[0])
    assert set(data) == {"lessons", "worker", "bridge", "assets", "notices", "version", "pyodide"}
    assert len(data["notices"]) == 14
    task = (LESSON / "starter/README.md").read_text(encoding="utf-8").strip()
    starter = (LESSON / "starter/main.py").read_text(encoding="utf-8")
    tests = json.loads((LESSON / "instructor/tests.json").read_text(encoding="utf-8"))["tests"]
    public = [{"name": c["title"], "input": c["input"], "output": c["output"]}
              for c in tests if c["public"] is True and c.get("practice") is True]
    assert len(tests) == 5 and len(public) == 3
    lesson = dict(id="assigned", topic="수업 과제", title=task.splitlines()[0].removeprefix("# "),
                  task=task, starter=starter, cases=public)
    assert data["lessons"] == [lesson]
    for case in tests:
        assert case["hint"].encode() not in content and case["evaluation"].encode() not in content
        if not case["public"]:
            assert case["title"].encode() not in content
    for filename in ("partial.py", "solution.py", "negative.py"):
        assert (LESSON / "instructor" / filename).read_bytes().strip() not in content
    return content, lesson


def _exercise(page, lesson: dict, output: Path, *, portal=False):
    get = page.locator
    expect(get("#title")).to_have_text(lesson["title"])
    expect(get("#source")).to_have_value(lesson["starter"])
    expect(get("#cases button")).to_have_count(3)
    expect(get("#history")).to_be_disabled()
    expect(get("#lessons")).to_be_hidden()
    get("#rules").click()
    assert get("#body article details pre").text_content() == lesson["task"]
    page.keyboard.press("Escape")
    solution = (LESSON / "instructor/solution.py").read_bytes()
    partial = (LESSON / "instructor/partial.py").read_text(encoding="utf-8")
    for stage, code, expected, results in (
        ("starter", None, 0, ["-1\n"] * 3),
        ("partial", partial, 2, ["0\n", "1000\n", "0\n"]),
        ("corrected", solution.decode(), 3, ["0\n", "1000\n", "500\n"]),
    ):
        if code is not None:
            get("#source").fill(code)
        expect(get("#count")).to_have_text("")
        get("#run").click()
        expect(get("#count")).to_have_text(f"{expected} / 3 통과", timeout=20_000)
        for index, case in enumerate(lesson["cases"]):
            get("#cases button").nth(index).click()
            expect(get("#case-title")).to_have_text(case["name"])
            assert get("#given").text_content() == case["input"]
            assert get("#expected").text_content() == case["output"]
            assert get("#actual").text_content() == results[index]
        if stage != "starter":
            page.screenshot(path=output / f"{stage}.png", full_page=True)
    if portal:
        expect(get("#feedback")).to_have_text(
            "공개 예제를 모두 통과했습니다. 아직 제출되지 않았습니다. main.py를 저장하고 수업의 제출 안내를 확인하세요.")
    else:
        expect(get("#feedback")).to_contain_text("공식 제출")
    expect(get("#status")).to_contain_text("이전 최고 2 / 3")
    get("#export").click()
    expect(get("#body")).to_contain_text("공용 PC")
    with page.expect_download() as event:
        get("#modal .solid").click()
    assert event.value.suggested_filename == "main.py"
    event.value.save_as(output / "main.py")
    assert (output / "main.py").read_bytes() == solution
    get("#clear").click()
    get("#modal .solid").click()
    expect(get("#source")).to_have_value(lesson["starter"])
    expect(get("#count")).to_have_text("")
    expect(get("#history")).to_be_disabled()
    expect(get("#feedback")).to_have_text("")


def run(lab: Path, output: Path) -> dict:
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    content, lesson = _checked(lab)
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    errors = []
    with TemporaryDirectory(prefix="ag-public-lab-") as scratch, sync_playwright() as pw:
        path = Path(scratch).resolve() / PAGE
        path.write_bytes(content)
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            with browser.new_context(offline=True, service_workers="block", accept_downloads=True,
                                     locale="ko-KR", viewport={"width": 1366, "height": 920}) as context:
                context.set_default_timeout(5000)
                context.on("request", lambda req: errors.append("outbound request")
                           if req.url != path.as_uri() and not req.url.startswith(("blob:", "data:")) else None)
                context.on("weberror", lambda _: errors.append("page error"))
                page = context.new_page()
                page.on("websocket", lambda _: errors.append("WebSocket"))
                page.goto(path.as_uri())
                assert not page.evaluate("navigator.onLine")
                _exercise(page, lesson, output, portal=sha256(content).hexdigest() == PORTAL_PAGE)
                assert page.url == path.as_uri() and len(context.pages) == 1
            assert not errors, errors
            return dict(ok=True, chrome=browser.version, lab_sha256=sha256(content).hexdigest(), practice=[0, 2, 3],
                        solution_sha256=sha256((output / "main.py").read_bytes()).hexdigest(),
                        reset=True, unexpected_requests=0)
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New directory for test screenshots and main.py")
    args = parser.parse_args()
    print(json.dumps(run(args.lab, args.output), ensure_ascii=False))
