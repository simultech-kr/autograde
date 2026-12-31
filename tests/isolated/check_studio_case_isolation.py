"""Rehearse a stateful Python lesson in offline Chrome, including real ZIP exports.

PYTHONPATH=src python3.12 -B tests/isolated/check_studio_case_isolation.py \
    --lab /path/to/Autograde-Python-Lab.zip --output NEW_DIRECTORY

Keep the instructor ZIP private. Only the student directory is a public handout.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from autograde import python_faculty_studio as studio, python_lab_browser as lab
from autograde.assignment_admin import _assignment_export
from autograde.python_lab_export import practice_lesson
from test_faculty_studio import _save, _verify_download


TITLE = "Decimal 정밀도와 나눗셈"
TASK = ("양의 정수 n을 입력받아 Decimal로 n을 3으로 나눈 값을 한 줄로 출력하세요. "
        "n이 1이면 유효 숫자는 두 자리, 그 외에는 기본 정밀도 28자리를 사용하세요.")
SOLUTION = """from decimal import Decimal, getcontext
n = int(input())
if n == 1:
    getcontext().prec = 2
print(Decimal(n) / 3)
"""
NEGATIVE = """from decimal import Decimal, getcontext
n = int(input())
getcontext().prec = 2
print(Decimal(n) / 3)
"""
STARTER = """from decimal import Decimal, getcontext
n = int(input())
# 현재 정밀도를 확인한 뒤 아래 줄을 계산 코드로 교체하세요.
print(getcontext().prec)
"""
CASES = [
    dict(title="두 자리 정밀도", input="1\n", output="0.33\n", weight=30, public=True, practice=True),
    dict(title="기본 정밀도", input="2\n", output="0.6666666666666666666666666667\n",
         weight=30, public=True, practice=True),
    dict(title="비공개 정밀도 점검", input="4\n", output="1.333333333333333333333333333\n",
         weight=40, public=False),
]
INSTRUCTOR = "Autograde-Instructor-Python.zip"


def author(page, cases):
    get = page.locator
    get("#blank").click()
    get("#title").fill(TITLE)
    get("#task").fill(TASK)
    get("#starter").fill(STARTER)
    get("[data-step=keys]").click()
    get("#solution").fill(SOLUTION)
    get("#negative").fill(NEGATIVE)
    get("[data-step=grading]").click()
    for i, case in enumerate(cases):
        if i:
            get("#add").click()
        row = get("#cases details").nth(i)
        for key in ("title", "weight", "input", "output"):
            row.locator(f"[name={key}]").fill(str(case[key]).removesuffix("\n"))
        row.locator("[name=scope]").select_option("exercise" if case["public"] else "private")
        row.locator("[name=evaluation]").fill("조건에 맞는 정밀도로 나눗셈을 수행합니다.")
        row.locator("[name=hint]").fill("나누기 전에 정밀도 설정 조건을 확인하세요.")
    get("#expected").fill("30")
    expect(get("#bad")).to_be_hidden()


def verify_grading(page, cancel):
    get = page.locator
    get("#studio-check").click()
    if cancel:
        get("#studio-start").click()
        expect(get("#studio-message")).to_contain_text("실행 중")
        expect(get("iframe").first).to_be_attached()
        get("#studio-stop").click()
        expect(get("#studio-message")).to_contain_text("중지")
        expect(get("#studio-preview")).to_be_hidden()
        expect(get("#student-export")).to_be_disabled()
        expect(get("iframe")).to_have_count(0)
    # Record even brief progress announcements without replacing the runner.
    get("#studio-message").evaluate("""node => {
        window.progressLog = [];
        window.testProgress = new MutationObserver(() => window.progressLog.push(node.textContent));
        window.testProgress.observe(node, {childList:true, subtree:true, characterData:true});
    }""")
    get("#studio-start").click()
    expect(get("#studio-stop")).to_be_hidden(timeout=85000)
    message = get("#studio-message").inner_text()
    assert "모의 채점 통과" in message, message
    assert get(".trial-metrics strong").all_text_contents() == ["100점", "30점", "0점"]
    assert get(".trial-metrics small").all_text_contents() == ["3 / 3개 통과", "1 / 3개 통과", "0 / 3개 통과"]
    # The negative unconditionally sets precision to 2. The starter must see 28
    # on every fresh invocation, including its very first run after the negative.
    assert get("#studio-body details").count() == 3
    for panel in get("#studio-body details").all():
        assert panel.locator("h3").last.text_content() == "시작 코드 · 출력 불일치"
        assert panel.locator("pre").last.text_content() == "28\n"
    progress = page.evaluate("() => { window.testProgress.disconnect(); return window.progressLog; }")
    observed = [line for line in progress if "테스트" in line and "완료" in line]
    assert observed == [
        f"{role} 실행 중 · 코드 {number} / 3 · 테스트 {done} / 3 완료"
        for number, role in enumerate(("정답", "예시 오답", "시작 코드"), 1)
        for done in (1, 2, 3)
    ], progress
    expect(get("iframe")).to_have_count(0)
    get("#studio-preview").click()
    expect(get("#public")).not_to_contain_text(CASES[-1]["title"])
    get("#close").click()
    get("#approve").check()
    expect(get("#student-export")).to_be_enabled()
    return progress


def check_student(context, payload, expected, path):
    with ZipFile(BytesIO(payload)) as archive:
        assert archive.namelist() == [lab.PAGE]
        html = archive.read(lab.PAGE)
    data = json.loads(html.split(b'<script type="application/json" id="data">')[1].split(b"</script>")[0])
    assert data["lessons"] == [expected]
    for marker in (SOLUTION, NEGATIVE, CASES[-1]["title"], CASES[-1]["output"].strip()):
        assert marker.encode() not in html and json.dumps(marker, ensure_ascii=False).encode() not in html
    path.write_bytes(html)
    page = context.new_page()
    page.goto(path.as_uri())
    expect(page.locator("#source")).to_have_value(STARTER)
    for code, passed in ((SOLUTION, 2), (NEGATIVE, 1), (SOLUTION, 2)):
        page.locator("#source").fill(code)
        page.locator("#run").click()
        expect(page.locator("#count")).to_have_text(f"{passed} / 2 통과", timeout=30000)
        expect(page.locator("iframe")).to_have_count(0)
    page.close()


def run(source, output):
    verified = lab.read_template(source.absolute(), packaged=source.suffix.lower() == ".zip")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    errors = []
    with TemporaryDirectory(prefix="studio-isolation-") as scratch:
        root = Path(scratch).resolve()
        (root / "python-lab").mkdir()
        (root / "python-lab" / lab.PAGE).write_bytes(verified)
        raw = studio.render(SimpleNamespace(paths=SimpleNamespace(root=root)))
        assert sha256(raw).hexdigest() == studio.STUDIO_SHA256
        path = root / "MAKE-LESSON.html"
        path.write_bytes(raw)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser, browser.new_context(
            locale="ko-KR", offline=True, service_workers="block", accept_downloads=True,
        ) as ctx:
            ctx.on("weberror", lambda _: errors.append("script"))
            ctx.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
            ctx.on("request", lambda req: errors.append("network") if req.url.startswith(("http:", "https:")) else None)
            teacher = ctx.new_page()
            teacher.goto(path.as_uri())
            author(teacher, CASES)
            progress = verify_grading(teacher, cancel=True)
            teacher.locator("#studio-check").click()
            teacher.locator("#studio").screenshot(path=output / "teacher.png", animations="disabled")
            teacher.locator("#studio-close").click()
            instructor = _save(teacher, "#download", INSTRUCTOR)
            _verify_download(teacher, instructor)
            document, archives = _assignment_export(instructor)
            assert document["negative_score"] == 30 and document["title"] == TITLE
            for role, code in (("solution", SOLUTION), ("negative", NEGATIVE), ("starter", STARTER)):
                with ZipFile(BytesIO(archives[role])) as z:
                    assert z.read("main.py") == code.encode()
            for actual, case in zip(document["tests"], CASES, strict=True):
                assert all(actual[field] == value for field, value in case.items())
            (output / INSTRUCTOR).write_bytes(instructor)
            print("Instructor ZIP verified", sha256(instructor).hexdigest(), flush=True)
            handout = _save(teacher, "#student-export", "student")
            public = practice_lesson(TITLE, TASK, STARTER, [case for case in CASES if case["public"]])
            check_student(ctx, handout, public, root / "practice.html")
            (output / "student").mkdir(mode=0o700)
            (output / "student" / lab.PACKAGE).write_bytes(handout)
            course = lab._render_zip(verified, public, course=True)
            check_student(ctx, course, public, root / "course.html")
            # Reopening the actual ZIP must require a fresh run and preserve its scores.
            teacher.locator("#blank").click()
            teacher.locator("#file").set_input_files(output / INSTRUCTOR)
            expect(teacher.locator("#saved")).to_contain_text("과제를 열었습니다")
            expect(teacher.locator("#student-export")).to_be_disabled()
            verify_grading(teacher, cancel=False)
            author(teacher, list(reversed(CASES)))
            verify_grading(teacher, cancel=False)
            assert not errors, errors
            result = dict(studio_sha256=studio.STUDIO_SHA256, chrome=browser.version,
                          instructor_sha256=sha256(instructor).hexdigest(), student_sha256=sha256(handout).hexdigest(),
                          course_sha256=sha256(course).hexdigest(), offline=True, external_requests=0,
                          cases=3, public=2, scores=[100, 30, 0], reversed=True, cancelled=True,
                          reopened=True, progress=progress, student_correct_counts=[2, 1, 2])
    (output / "MAKE-LESSON.html").write_bytes(raw)
    (output / "verified.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Studio cancellation, isolation, ZIP round trip, reverse order and both student labs verified.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run the rehearsal without Python optimization.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    run(args.lab, args.output.absolute())
