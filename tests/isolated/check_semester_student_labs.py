"""Exercise all ten verified student handouts in a disposable, offline Chrome.

PYTHONPATH=src python3.12 -B tests/isolated/check_semester_student_labs.py student --template Autograde-Python-Lab.zip
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from autograde import python_lab_browser as lab, python_semester as semester


BUILDER = Path(__file__).resolve().parents[2] / "examples/python-workshop/semester/build_semester.py"


def public_only(name, material):
    """Independently project exactly the practice examples the author made public."""
    cases = material["tests.json"]["tests"]
    public = [dict(name=c["title"], input=c["input"], output=c["output"])
              for c in cases if c["public"] is True and c.get("practice") is True]
    assert len(cases) == 5 and len(public) == 2 and sum(c["public"] for c in cases) == 2, name
    task = material["README.md"].strip()
    expected = dict(id="assigned", topic="수업 과제", title=task.splitlines()[0].removeprefix("# "),
                    task=task, starter=material["starter.py"], cases=public)
    assert semester.public_lab(name) == expected, name
    # Lessons cannot smuggle a reference answer, grader notes or a hidden case into the instructions.
    display = "\n".join([expected["title"], task, expected["starter"], *(v for c in public for v in c.values())])
    assert all(material[role].strip() not in display for role in ("negative.py", "solution.py")), name
    for case in cases:
        if not case["public"]:
            assert all(case[k] not in display for k in ("title", "hint", "evaluation", "input")), name
    return expected


def stage(student, template, work):
    """Compare all ZIP bytes before starting a browser. Only open checked, temporary copies."""
    names = {name: f"Autograde-Python-{name}.zip" for name in semester.STEPS}
    if len(names) != 10 or student.is_symlink() or {p.name for p in student.iterdir()} != set(names.values()):
        raise ValueError("Expected only the ten student practice ZIPs")
    page = lab.validate_template(runpy.run_path(str(BUILDER))["verified_page"](template))
    result = {}
    for name, filename in names.items():
        material = semester.lesson(name)
        public = public_only(name, material)
        expected = lab._render_zip(page, public)
        path = student / filename
        if path.is_symlink() or not path.is_file() or path.stat().st_size != len(expected):
            raise ValueError(f"Unexpected student ZIP: {name}")
        with path.open("rb") as stream:
            raw = stream.read(len(expected) + 1)
        if raw != expected:
            raise ValueError(f"Student ZIP differs from the reviewed lesson: {name}")
        with ZipFile(io.BytesIO(raw)) as archive:
            assert archive.namelist() == [lab.PAGE], name
            html = archive.read(lab.PAGE)
        encoded = html.split(lab._PREFIX, 1)[1].split(lab._SUFFIX, 1)[0]
        assert json.loads(encoded) == [public], name
        output = work / name / lab.PAGE
        output.parent.mkdir()
        output.write_bytes(html)
        result[name] = (output, public, material["negative.py"])
    return result


def practice(page, lesson, example, *, portal=False):
    get = page.locator
    expect(get("#title")).to_have_text(lesson["title"])
    expect(get("#lessons")).to_be_hidden()
    expect(get("#tips")).to_be_hidden()
    expect(get("#source")).to_have_value(lesson["starter"])
    expect(get("#history")).to_be_disabled()
    expect(get("#cases button")).to_have_count(2)
    get("#rules").click()
    assert get("#body article details pre").text_content() == lesson["task"]
    page.keyboard.press("Escape")
    for i, case in enumerate(lesson["cases"]):
        get("#cases button").nth(i).click()
        expect(get("#case-title")).to_have_text(case["name"])
        assert get("#given").text_content() == case["input"]
        assert get("#expected").text_content() == case["output"]
    get("#run").click()
    expect(get("#count")).to_have_text("0 / 2 통과", timeout=20_000)
    # A deliberately incomplete solution passes public tests. The UI must still direct the
    # learner to submit for grading, never represent this result as a perfect course score.
    get("#source").fill(example)
    expect(get("#count")).to_have_text("")
    get("#run").click()
    expect(get("#count")).to_have_text("2 / 2 통과", timeout=20_000)
    if portal:
        expect(get("#feedback")).to_have_text(
            "공개 예제를 모두 통과했습니다. 아직 제출되지 않았습니다. main.py를 저장하고 학생 포털에서 제출 방법을 확인하세요.")
    else:
        expect(get("#feedback")).to_contain_text("공식 제출")
    expect(get("#history")).to_be_enabled()
    for i, case in enumerate(lesson["cases"]):
        get("#cases button").nth(i).click()
        assert get("#actual").text_content() == case["output"]
    for width in (1280, 390):
        page.set_viewport_size(dict(width=width, height=850))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    get("#clear").click()
    get("#modal .solid").click()
    expect(get("#source")).to_have_value(lesson["starter"])
    expect(get("#history")).to_be_disabled()
    expect(get("#count")).to_have_text("")
    expect(get("#cases button").first).to_have_attribute("aria-label", "예제 1 · 실행 전")
    expect(get("#feedback")).to_have_text("")


def run(student, template):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    lessons = {}
    with TemporaryDirectory(prefix="ag-semester-") as directory:
        checked = stage(student, template, Path(directory).resolve())
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            version = browser.version
            try:
                for name, (path, public, example) in checked.items():
                    errors = []
                    with browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                             locale="ko-KR") as context:
                        context.set_default_timeout(8_000)
                        context.on("weberror", lambda _: errors.append("uncaught browser error"))
                        context.on("request", lambda req: errors.append("unexpected request")
                                   if req.url != path.as_uri() and not req.url.startswith(("blob:", "data:")) else None)
                        page = context.new_page()
                        page.on("websocket", lambda _: errors.append("unexpected WebSocket"))
                        page.goto(path.as_uri())
                        practice(page, public, example)
                        assert page.url == path.as_uri() and len(context.pages) == 1, name
                        assert not page.evaluate("navigator.onLine"), name
                    assert not errors, (name, errors)
                    lessons[name] = dict(title=public["title"], starter="0/2", practice="2/2", reset=True)
            finally:
                browser.close()
    return dict(ok=True, offline=True, chrome=version, verified_zips=len(lessons), unexpected_requests=0,
                widths=[1280, 390], lessons=lessons)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("student", type=Path)
    parser.add_argument("--template", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.student, args.template), ensure_ascii=False))
