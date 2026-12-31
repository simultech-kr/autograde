"""Synthetic rehearsal of the addition task in python-faculty-session.md.

Use an independently pinned professor ZIP in offline Chrome. This tests the
software flow and role boundaries, not independent acceptance by a professor.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1]), str(HERE.parents[1] / "src")]
try:
    from autograde.assignment_admin import _read_assignment_archive, case_review
    from scripts import build_python_rehearsal as rehearsal
    from scripts import build_classroom_receiving as receiving
    from check_faculty_start import start, verify_sample
    from test_faculty_studio import _run, _save, _student, _verify_download
finally:
    del sys.path[:3]


def _tab(page, href, *, selector=None):
    with page.expect_popup() as popup:
        link = page.locator(selector or f'a[href="{href}"]').first
        expect(link).to_have_attribute("href", href)
        link.click()
    tab = popup.value
    tab.wait_for_load_state()
    assert tab.evaluate("window.opener === null")
    return tab


def _edit(editor, raw, workshop):
    lesson, = (item for item in rehearsal._lessons(raw) if item["key"] == "addition")
    title = "다음 주 실습 · 부호가 있는 정수 덧셈"
    lesson["task"] = lesson.pop("description").replace(lesson["title"], title)
    lesson.update(title=title, solution=lesson["solution"] + "# INSTRUCTOR_ONLY\n", negative_score=70)
    lesson["tests"][1].update(title="음수 부호 누락 점검", input="-537 29\n", output="-508\n")
    get = editor.locator
    get("#preset").select_option("addition")
    get("#title").fill(title)
    if workshop:
        expect(get("#align-title")).to_be_visible()
        expect(get("#download")).to_be_disabled()
        get("#align-title").click()
        expect(get("#task")).to_have_value(lesson["task"])
    else:
        get("#task").fill(lesson["task"])
    get("[data-step=keys]").click()
    get("#solution").fill(lesson["solution"])
    expect(get("#negative")).to_have_value(lesson["negative"])
    get("[data-step=grading]").click()
    expect(get("#cases details")).to_have_count(2)
    for i, weight in enumerate((70, 30)):
        row = get("#cases details").nth(i)
        if not row.evaluate("d=>d.open"):
            row.locator("summary").click()
        test = lesson["tests"][i]
        expect(row.locator("[name=scope]")).to_have_value("private" if i else "exercise")
        if i:
            for key in ("title", "input", "output"):
                row.locator(f"[name={key}]").fill(test[key].strip())
        row.locator("[name=weight]").fill(str(weight))
        test["weight"] = weight
    get("#expected").fill("70")
    expect(get("#total")).to_have_text("100점")
    expect(get("#examples")).to_have_text("1개")
    expect(get("#student-export")).to_be_disabled()
    if workshop:
        for selector in ("#approve", "#download"):
            expect(get(selector)).to_be_disabled()
        expect(get("#try-lesson")).to_be_hidden()
    _run(editor, "모의 채점 통과")
    expect(get(".trial-metrics strong")).to_have_text(["100점", "70점", "0점"])
    if workshop:
        # Dismissing the successful simulation must not count as reviewing public content.
        get("#studio-close").click()
        expect(get("#approve")).to_be_disabled()
        expect(get("#download")).to_be_disabled()
        get("#preview").click()
    else:
        get("#studio-preview").click()
    expect(get("#public")).to_contain_text(title)
    for value in ("INSTRUCTOR_ONLY", "print(x + y)", "print(abs(x + y))", "음수 부호 누락 점검", "-537 29", "-508"):
        expect(get("#public")).not_to_contain_text(value)
    get("#close").click()
    expect(get("#student-export")).to_be_disabled()
    get("#approve").check()
    if workshop:
        expect(get("#try-lesson")).to_be_visible()
        expect(get("#try-lesson")).to_be_enabled()
    private = _save(editor, "#download", rehearsal.EXAMPLE)
    _verify_download(editor, private)
    public = _save(editor, "#student-export", "student")
    # Exercise the actual portal import parser without writing a course or executing uploaded code.
    doc, sources = _read_assignment_archive(private)
    assert doc["title"] == title and doc["description"] == lesson["task"]
    assert doc["tests"] == lesson["tests"] and doc["negative_score"] == 70
    assert doc["language"] == "python" and not (case_review(doc) or {}).get("blocker")
    for role in ("solution", "negative", "starter"):
        with ZipFile(BytesIO(sources[role])) as z:
            assert z.read("main.py").decode() == lesson[role]
    with pytest.raises(ValueError, match="학생용 연습 ZIP"):
        _read_assignment_archive(public)
    for data, state in ((private, "private"), (public, "verified")):
        with editor.expect_file_chooser() as chooser:
            get("#student-verify").click()
        chooser.value.set_files(dict(name="배포할 파일.zip", mimeType="application/zip", buffer=data))
        expect(get("#student-proof")).to_have_attribute("data-status", state, timeout=20000)
    expect(get("#student-proof")).to_contain_text(title)
    if workshop:
        # Changing the public version must withdraw approval, including the file-match message.
        get("[data-step=problem]").click()
        get("#starter").fill("# 새 버전\n" + lesson["starter"])
        expect(get("#approve")).not_to_be_checked()
        expect(get("#try-lesson")).to_be_hidden()
        for selector in ("#approve", "#download", "#student-export", "#student-verify"):
            expect(get(selector)).to_be_disabled()
        expect(get("#student-proof")).not_to_have_attribute("data-status", "verified")
    print("PASS · portal parser accepts teacher ZIP only, renamed private ZIP blocked, public ZIP verified", flush=True)
    return lesson, private, public


def _practice(page, lesson, private, public):
    get = page.locator
    expect(get(".context")).to_contain_text("공식 성적에 반영되지 않습니다")
    expect(get("#rubric")).to_contain_text("120점 만점")
    bike = get("#title").inner_text()
    get("#submit").click()
    expect(get("#current")).to_have_text("60점", timeout=45000)
    get("#open").click()
    get("#file").set_input_files(dict(name="student.zip", mimeType="application/zip", buffer=public))
    expect(get("#problem")).not_to_have_text("", timeout=10000)
    expect(get("#file")).to_be_enabled()
    expect(get("#current")).to_have_text("60점")
    get("#file").set_input_files(dict(name=rehearsal.EXAMPLE, mimeType="application/zip", buffer=private))
    get("#accept").click()
    expect(get("#title")).to_have_text(lesson["title"])
    expect(get("#rubric")).to_contain_text("연습 1개 · 전체 2개 · 100점 만점")
    expect(get("#count")).to_have_text("0")
    expect(get("#current")).to_have_text("—")
    expect(get("#previous")).to_have_text("—")
    expect(get("#code")).to_have_value(lesson["starter"])
    for n, (role, mark) in enumerate((("negative", "70점"), ("solution", "100점")), 1):
        get("#samples").click()
        get("#" + role).click()
        if n == 2:
            get("#accept").click()
        expect(get("#code")).to_have_value(lesson[role])
        if n == 1:
            get("#examples").click()
            expect(get("#passed")).to_have_text("1 / 1", timeout=30000)
            expect(get("#count")).to_have_text("0")
        get("#submit").click()
        expect(get("#count")).to_have_text(str(n), timeout=45000)
        expect(get("#current")).to_have_text(mark)
        expect(get("#passed")).to_have_text(f"{n} / 2")
    expect(get("#previous")).to_have_text("70점")
    get("#history").click()
    expect(get("#graded")).to_have_text("2차 · 100점")
    expect(get("#list")).not_to_contain_text("60점")
    expect(get("#diff .minus")).to_contain_text("print(abs(x + y))")
    expect(get("#diff .plus")).to_contain_text("print(x + y)")
    get("#attempt-1").click()
    expect(get("#version")).to_contain_text("70점")
    expect(get("#breakdown-label")).to_contain_text("1 / 2")
    expect(get("#diff")).not_to_contain_text("INSTRUCTOR_ONLY")
    get("#attempt-2").click()
    expect(get("#breakdown-label")).to_contain_text("2 / 2")
    get("#clear").click()
    expect(get("#sheet")).to_contain_text("PC의 파일은 유지됩니다")
    get("#accept").click()
    expect(get("#title")).to_have_text(bike)
    expect(get("#count")).to_have_text("0")
    expect(get("#current")).to_have_text("—")
    expect(get("#code")).not_to_have_value(lesson["solution"])
    for selector in ("#diff", "#graded", "#breakdown", "#list"):
        expect(get(selector)).to_be_empty()
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    print("PASS · bicycle 60 cleared, example-only 1/1, grading 70 → 100, code comparison and reset", flush=True)


def check(archive, pin, *, workshop=False):
    if not __debug__ or archive.stat().st_size > 64 << 20:
        raise ValueError("Use an approved professor archive and run without -O.")
    data = archive.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError("The archive does not match the expected professor ZIP digest.")
    with TemporaryDirectory() as work, sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        root = Path(work).resolve()
        with ZipFile(BytesIO(data)) as z:
            assert sum(i.file_size for i in z.infolist()) < 96 << 20
            for entry in z.namelist():
                file = root / entry
                assert file.resolve() == file and file.is_relative_to(root)
                file.parent.mkdir(exist_ok=True, parents=True)
                with file.open("xb") as out:
                    out.write(z.read(entry))
        errors = []
        with browser.new_context(locale="ko-KR", offline=True, service_workers="block",
                                 viewport={"width": 1366, "height": 768}) as ctx:
            ctx.on("weberror", lambda e: errors.append(str(e.error)))
            ctx.on("request", lambda r: None if r.url.startswith((root.as_uri() + "/", "blob:"))
                   else errors.append("unexpected request"))
            home = ctx.new_page()
            home.goto((root / "START.html").as_uri())
            editor = _tab(home, "lab/MAKE-LESSON.html", selector="#own-lesson" if workshop else None)
            raw = (root / "lab/MAKE-LESSON.html").read_bytes()
            lesson, private, public = _edit(editor, raw, workshop)
            # This checker covers the built-in bicycle only. A different, valid student lesson must fail.
            tools = _tab(home, "lab/START.html")
            tools.locator("#delivery summary").first.click()
            tools.locator("#check-file").set_input_files(dict(name="Autograde-Python-Lab.zip",
                                                             mimeType="application/zip", buffer=public))
            expect(tools.locator("#result")).to_have_attribute("data-ok", "false")
            if workshop:
                expect(tools.locator("#result")).to_contain_text("직접 만든 과제")
                expect(tools.locator("#result")).to_contain_text("배포 전 파일 확인")
                expect(tools.locator("#result")).not_to_contain_text("다시 받으세요")
                # The same checker must still accept only the sealed public bicycle file.
                tools.locator("#check-file").set_input_files(root / "lab" / start.LINKS["sample-public"])
                expect(tools.locator("#result")).to_have_attribute("data-ok", "true")
                expect(tools.locator("#result")).to_contain_text("120점 자전거 예제")
                expect(tools.locator("#result")).to_contain_text("이 예제를 배포할 때만")
                tools.locator("#check-file").set_input_files(root / "lab" / start.LINKS["sample-private"])
                expect(tools.locator("#result")).to_have_attribute("data-ok", "false")
                expect(tools.locator("#result")).to_contain_text("교수자용 ZIP")
                verify_sample(ctx, root / "lab", editor="MAKE-LESSON.html")
            runtime = rehearsal.teaching.portal.block(raw, "runtime")
            del runtime["studentShell"]
            output = root / "student.html"
            assert _student(public, lesson, runtime, ctx.new_page(), output) == 1
            assert all(s.encode() not in output.read_bytes() for s in ("음수 부호 누락 점검", "-537 29", "-508"))
            print("PASS · student Python ran with just one public example, bicycle checker refused different task", flush=True)
            _practice(_tab(home, "lab/practice.html"), lesson, private, public)
            assert not errors, errors
    print("PASS · automated offline rehearsal only, independent instructor acceptance pending")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--sha256", help="Independent professor ZIP digest during release preparation."
                        " Defaults to the approved file for the selected edition.")
    parser.add_argument("--workshop", action="store_true",
                        help="Check R10.49.28.2 title alignment, grading and preview gates.")
    args = parser.parse_args()
    pin = args.sha256
    if pin is None:
        catalog = receiving.catalog(receiving.AUTHOR_RELEASE if args.workshop else receiving.RELEASE)
        pin = catalog.packages[catalog.instructor][3]
    check(args.archive, pin, workshop=args.workshop)
