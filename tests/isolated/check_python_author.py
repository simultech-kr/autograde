"""Offline professor authoring, handout separation and real student Python execution in Chrome."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from autograde.assignment_admin import _read_assignment_archive
from autograde import python_lab_browser as lab, python_semester as course
from check_python_classroom import SIGNAL, build, extract, grade, verify_runtime
from check_semester_student_labs import practice

TITLE = "반복문 보충 실습 · 연속 기록"
HIDDEN = "단일 측정값 처리"
FEEDBACK = "기록이 한 개라면 반복문이 그 값을 읽는지 확인하세요."


def download(page, button, path, prefix):
    with page.expect_download() as saved:
        page.locator(button).click()
    assert saved.value.suggested_filename.startswith(prefix)
    saved.value.save_as(path)
    return path.read_bytes()


def open_editor(page):
    get = page.locator
    get("#open-author").click()
    expect(get("#confirm-review")).to_be_visible()
    expect(get("#author")).to_be_hidden()
    get("#enter").click()
    expect(get("#author")).to_be_visible()


def width_check(page, out, name):
    for width, scheme in [(320, "light"), (390, "dark"), (1366, "light")]:
        page.set_viewport_size({"width": width, "height": 875})
        page.emulate_media(color_scheme=scheme)
        for sel in ["#author", "#author-scroll", "#author nav", ".author-head", ".author-footer"]:
            assert page.locator(sel).evaluate("n=>n.scrollWidth<=n.clientWidth+1"), (width, name, sel)
        if width != 320:
            page.screenshot(path=out / f"{name}-{width}.png")


def save_restore(page, out):
    get = page.locator
    open_editor(page)
    get("#draft-title").fill(TITLE)
    get("#draft-task").fill("신호를 차례로 읽고 연속 구간의 길이를 셉니다.\n\n" + get("#draft-task").input_value())
    width_check(page, out, "01-author")
    get("#author-next").click()
    cases = get(".case-card")
    expect(cases).to_have_count(5)
    cases.nth(2).locator('[name="title"]').fill(HIDDEN)
    cases.nth(2).locator('[name="hint"]').fill(FEEDBACK)
    get("#add-case").click()
    expect(cases).to_have_count(6)
    get("#author-next").click()
    expect(get("#author-feedback")).to_contain_text("항목 6")
    cases.last.locator("button").click()
    expect(cases).to_have_count(5)
    width_check(page, out, "02-criteria")
    draft = out / "draft.json"
    doc = json.loads(download(page, "#draft-save", draft, "Autograde-Instructor"))
    assert doc["assignment"]["title"] == TITLE
    get("#author-back").click()
    get("#draft-new").click()
    get("#author-next").click()
    expect(get("#author-feedback")).to_contain_text("과제명")
    get("#draft-file").set_input_files(draft)
    expect(get("#draft-title")).to_have_value(TITLE)
    get("#draft-file").set_input_files({"name": "bad.zip", "mimeType": "application/zip", "buffer": b"broken"})
    expect(get("#author-feedback")).to_contain_text("ZIP")
    expect(get("#draft-title")).to_have_value(TITLE)
    expect(get("iframe")).to_have_count(0)
    get("#author-next").click()
    first = cases.first.locator('[name="output"]')
    value = first.input_value()
    first.fill("0000\n")
    get("#author-next").click()
    get("#run-check").click()
    expect(get("#check-result")).to_contain_text("정답이 모든 평가 항목", timeout=25000)
    expect(get("#distribution")).to_be_hidden()
    get("#check-result").get_by_text("채점 기준 수정").click()
    first.fill(value)
    get("#author-next").click()
    get("#run-check").click()
    get("#stop-check").click()
    expect(get("#author-feedback")).to_contain_text("중지")
    expect(get("iframe")).to_have_count(0)
    expect(get("#distribution")).to_be_hidden()


def author(page, out):
    get = page.locator
    save_restore(page, out)
    get("#public-preview summary").click()
    expect(get("#public-preview")).to_contain_text(FEEDBACK)
    assert HIDDEN not in get("#public-preview").text_content()
    get("#public-preview summary").click()
    get("#run-check").click()
    expect(get("#distribution")).to_be_visible(timeout=45000)
    expect(get("#check-result")).to_contain_text("예시 오답 · 60 / 100점")
    expect(get("#teach")).to_be_disabled()
    width_check(page, out, "03-distribute")
    archive = download(page, "#server-download", out / "instructor.zip", "Autograde-Instructor")
    doc, files = _read_assignment_archive(archive)
    assert doc["title"] == TITLE and doc["negative_score"] == 60
    assert doc["tests"][2]["title"] == HIDDEN and doc["tests"][2]["hint"] == FEEDBACK
    assert not doc["opens_at"] and not doc["due_at"] and doc["result_policy"] == "immediate"
    with ZipFile(BytesIO(files["starter"])) as z:
        assert z.read("main.py").decode() == course.lesson(SIGNAL)["starter.py"]
        readme = z.read("README.md").decode()
        assert HIDDEN not in readme and FEEDBACK not in readme
    get("#public-approval").check()
    get("#teach").click()
    expect(get("#author")).to_be_hidden(timeout=20000)
    expect(get("#mode")).to_have_text("강의 화면")
    expect(get("#lesson")).to_have_value("custom")
    expect(get("#title")).to_have_text(TITLE)
    expect(get("#negative")).to_be_hidden()
    expect(get("#solution")).to_be_hidden()
    expect(get("#code")).to_have_value(course.lesson(SIGNAL)["starter.py"])
    expect(get("#score")).to_have_attribute("data-score", "")
    grade(page, 0, "")
    assert HIDDEN not in get("body").inner_text() and FEEDBACK not in get("body").inner_text()
    page.screenshot(path=out / "04-projector.png")
    return doc


def student(page, doc, out, template):
    raw = download(page, "#download", out / "student.zip", "Autograde-Student-")
    with ZipFile(BytesIO(raw)) as z:
        assert z.namelist() == [lab.PAGE]
        source = z.read(lab.PAGE)
    expected = dict(id="assigned", topic="수업 과제", title=TITLE, task=doc["description"],
                    starter=course.lesson(SIGNAL)["starter.py"], cases=[
                        dict(name=t["title"], input=t["input"], output=t["output"])
                        for t in doc["tests"] if t["public"] and t.get("practice")])
    reference = build.verified_page(template)
    tag = b'<script type="application/json" id="data">'

    def split(html):
        head, rest = html.split(tag)
        payload, tail = rest.split(b"</script>", 1)
        return head, json.loads(payload), tail

    head, data, tail = split(source)
    begin, trusted, end = split(reference)
    assert head == begin and tail == end
    verify_runtime(data)
    assert len(data["notices"]) == 14
    assert dict(data, notices=data["notices"][:9]) == dict(trusted, lessons=[expected])
    with TemporaryDirectory() as root:
        path = Path(root) / lab.PAGE
        path.write_bytes(source)
        child = page.context.new_page()
        child.goto(path.as_uri())
        practice(child, expected, course.lesson(SIGNAL)["negative.py"])
        child.close()


def reopen(page, out):
    get = page.locator
    open_editor(page)
    get('[data-step="0"]').click()
    get("#draft-title").fill("검증을 무효화하는 변경")
    get('[data-step="2"]').click()
    expect(get("#distribution")).to_be_hidden()
    get('[data-step="0"]').click()
    get("#draft-file").set_input_files(out / "instructor.zip")
    expect(get("#draft-origin")).to_have_text("등록 ZIP 복사본")
    expect(get("#draft-title")).to_have_value(TITLE)
    expect(get("iframe")).to_have_count(0)
    get("#author-next").click()
    expect(get('.case-card [name="hint"]').nth(2)).to_have_value(FEEDBACK)
    get("#author-next").click()
    expect(get("#distribution")).to_be_hidden()
    page.keyboard.press("Escape")
    expect(get("#author")).to_be_hidden()
    expect(get("#mode")).to_have_text("강의 화면")
    get("#clear-all").click()
    expect(get("#lesson")).to_have_value(SIGNAL)
    expect(get('#lesson [value="custom"]')).to_have_count(0)
    open_editor(page)
    assert get("#draft-title").input_value() != TITLE


def new_exercise(page, out):
    """Start from nothing. Exercise the three visibility levels and a 120-point scale."""
    from workshop_examples import bus

    criteria = bus()["tests"]
    get = page.locator
    get("#draft-new").click()
    title = "통학 버스의 남은 좌석"
    line = "seats, people = map(int, input().split())\n"
    sources = dict(starter=line + "# TODO 남은 좌석 수를 출력하세요.\nprint(-1)\n",
                   solution=line + "print(max(0, seats - people))\n",
                   negative=line + "print(seats - people)\n")
    for key, value in dict(title=title, task="좌석 수와 탑승 희망자 수가 공백으로 구분되어 주어집니다.\n"
                           "남는 좌석 수를 한 줄에 출력하세요. 자리가 없으면 0을 출력합니다.", **sources).items():
        get("#draft-" + key).fill(value)
    get("#author-next").click()
    cases = [("남는 좌석", "12 5", "7", "practice", 20), ("빈 버스", "7 0", "7", "practice", 20),
             ("만석", "5 5", "0", "public", 20), ("초과 인원", "5 9", "0", "private", 60)]
    for i, (name, given, expected, access, points) in enumerate(cases):
        if i:
            get("#add-case").click()
        card = get(".case-card").nth(i)
        for key, text in dict(title=name, input=given, output=expected, weight=str(points)).items():
            card.locator(f'[name="{key}"]').fill(text)
        for key in ["입력", "예상 출력"]:
            card.get_by_label(key + " 마지막 줄바꿈").check()
        card.locator('[name="access"]').select_option(access)
        card.locator('[name="evaluation"]').fill(criteria[i]["evaluation"])
        if i != 3:
            card.locator('[name="hint"]').fill(criteria[i]["hint"])
    get("#author-next").click()
    expect(get("#review-metrics")).to_contain_text("120점 만점")
    expect(get("#feedback-audit")).to_contain_text("4번 힌트")
    get("#complete-feedback").click()
    hint = get('.case-card [name="hint"]').nth(3)
    expect(hint).to_be_focused()
    hint.fill(criteria[3]["hint"])
    get("#author-next").click()
    expect(get("#feedback-audit")).to_be_hidden()
    get("#public-preview summary").click()
    expect(get("#public-preview")).to_contain_text("만석")
    assert "5 9" not in get("#public-preview").text_content()
    get("#public-preview summary").click()
    get("#run-check").click()
    expect(get("#distribution")).to_be_visible(timeout=45000)
    expect(get("#check-result")).to_contain_text("예시 오답 · 60 / 120점")
    raw = download(page, "#server-download", out / "bus.zip", "Autograde-Instructor")
    doc, files = _read_assignment_archive(raw)
    assert doc["negative_score"] == 60 and len(doc["tests"]) == 4
    assert doc["tests"] == criteria
    for key, value in sources.items():
        with ZipFile(BytesIO(files[key])) as z:
            assert z.read("main.py").decode() == value
    for test, (name, given, expected, access, points) in zip(doc["tests"], cases, strict=True):
        assert (test["title"], test["input"], test["output"]) == (name, given + "\n", expected + "\n")
        assert (test["public"], test["practice"], test["weight"]) == (access != "private", access == "practice", points)
    get("#public-approval").check()
    get("#teach").click()
    expect(get("#trial")).to_contain_text("120점 만점", timeout=20000)
    get("#code").fill(sources["negative"])
    grade(page, 60, "")
    assert "만석" not in get("#results").text_content()
    assert "초과 인원" not in get("#results").text_content()
    page.screenshot(path=out / "05-bus-60.png")
    get("#code").fill(sources["solution"])
    grade(page, 120, 60)
    page.screenshot(path=out / "06-bus-120.png")
    data = download(page, "#download", out / "bus-student.zip", "Autograde-Student-")
    with ZipFile(BytesIO(data)) as z:
        html = z.read(lab.PAGE)
    payload = json.loads(html.split(b'<script type="application/json" id="data">')[1].split(b"</script>")[0])
    assert payload["lessons"][0]["cases"] == [
        dict(name=name, input=x + "\n", output=y + "\n") for name, x, y, _, _ in cases[:2]]
    return sha256(raw).hexdigest()


def all_private(page, out):
    # Only the second worker batch should fail. A truncated run would show a perfect score.
    cases = [dict(title=f"항목 {i}", input=f"{i}\n", output=f"{i*2}\n", public=False,
                  practice=False, hint="", evaluation="", weight="2") for i in range(50)]
    assignment = dict(title="합성 평가 50개", task="입력된 정수의 두 배를 출력합니다.", starter="print(-1)\n",
                      solution="print(2*int(input()))\n", tests=cases,
                      negative="n=int(input())\nprint(2*n if n<32 else -1)\n")
    blob = json.dumps(dict(schema="autograde/python-author/1", assignment=assignment)).encode()
    get = page.locator
    open_editor(page)
    get('[data-step="0"]').click()
    get("#draft-file").set_input_files(dict(name="fifty.json", mimeType="application/json", buffer=blob))
    expect(get("#draft-title")).to_have_value(assignment["title"])
    get('[data-step="2"]').click()
    expect(get("#feedback-audit")).to_contain_text("1번 평가 요소와 힌트")
    get("#run-check").click()
    expect(get("#distribution")).to_be_visible(timeout=80000)
    expect(get("#check-result")).to_contain_text("예시 오답 · 64 / 100점")
    raw = download(page, "#server-download", out / "fifty.zip", "Autograde-Instructor")
    doc, _ = _read_assignment_archive(raw)
    assert len(doc["tests"]) == 50 and doc["negative_score"] == 64
    get("#public-approval").check()
    get("#teach").click()
    expect(get("#title")).to_have_text(assignment["title"])
    expect(get("#download")).to_be_hidden()
    expect(get("#results .public")).to_have_count(0)
    get("#code").fill(assignment["negative"])
    grade(page, 64, "")
    page.screenshot(path=out / "07-private-only.png")


def package_examples(page, path, out):
    """The distribution must match actual UI downloads, including authored feedback."""
    from workshop_examples import sample_name

    dest = out / "samples"
    for role in ("instructor", "student"):
        (dest / role).mkdir(mode=0o700, parents=True)
    for key, created, maximum in (("bus", "bus.zip", 120), ("loop", "instructor.zip", 100)):
        page.goto("about:blank")
        page.goto(path + "#" + key)
        get = page.locator
        expect(get("#lesson")).to_have_value(key)
        expect(get("#trial")).to_contain_text(f"{maximum}점 만점")
        grade(page, 60, "")
        student_zip = dest / "student" / sample_name(key, "student")
        student_file = download(page, "#download", student_zip, student_zip.name)
        other = "bus-student.zip" if key == "bus" else "student.zip"
        with ZipFile(BytesIO(student_file)) as archive, ZipFile(out / other) as authored:
            assert archive.read(lab.PAGE) == authored.read(lab.PAGE)
        open_editor(page)
        get('[data-step="2"]').click()
        expect(get("#feedback-audit")).to_be_hidden()
        get("#run-check").click()
        expect(get("#distribution")).to_be_visible(timeout=45000)
        teacher_zip = dest / "instructor" / sample_name(key, "instructor")
        data = download(page, "#server-download", teacher_zip, "Autograde-Instructor")
        assert data == (out / created).read_bytes()
        get("#author-close").click()
        expect(get("#mode")).to_have_text("강의 화면")


def run(folder, template, out):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    with TemporaryDirectory() as root, sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        context = browser.new_context(offline=True, viewport=dict(width=1366, height=875))
        errors = []
        context.on("weberror", lambda e: errors.append(str(e.error)))
        context.on("request", lambda r: errors.append(r.url[:80]) if r.url.startswith(("http:", "https:")) else None)
        page = context.new_page()
        page.on("dialog", lambda dialog: dialog.accept())
        path = extract(folder, template, Path(root))
        page.goto(path)
        doc = author(page, out)
        student(page, doc, out, template)
        reopen(page, out)
        bus_hash = new_exercise(page, out)
        all_private(page, out)
        package_examples(page, path, out)
        assert not errors, errors
        return dict(ok=True, chrome=browser.version, assignment_sha256=sha256((out / "instructor.zip").read_bytes()).hexdigest(),
                    scores=[100, 60, 0], delivered_examples=2, offline=True, restored=True,
                    new_problem_sha256=bus_hash, new_problem_scores=[60, 120], private_only=50)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = json.dumps(run(args.folder, args.template, args.out), ensure_ascii=False, indent=2)
    (args.out / "report.json").write_text(result + "\n", encoding="utf-8")
    print(result)
