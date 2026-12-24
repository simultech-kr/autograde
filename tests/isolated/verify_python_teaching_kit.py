"""Mac acceptance test. Use only a trusted, locally built teacher ZIP."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import runpy
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
LESSONS = runpy.run_path(str(HERE / "verify_python_browser_lab.py"))["LESSONS"]
HANDOFF = runpy.run_path(str(HERE / "test_python_lab_handoff.py"))
WATCH = runpy.run_path(str(HERE / "test_python_offline_kit.py"))["_browser_handoffs"]
TOPICS = (("02-signal", 60), ("01-studio", 80), ("03-route", 60), ("04-votes", 40))
ROOT = "Autograde-Python-Class"


def unpack(archive, sha, student, folder):
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == sha
    with ZipFile(archive) as kit:
        assert len(set(kit.namelist())) == len(kit.infolist())
        for info in kit.infolist():
            name = PurePosixPath(info.filename)
            assert name.parts[0] == ROOT and ".." not in name.parts and str(name) == info.filename
            assert stat.S_ISREG(info.external_attr >> 16)
            path = Path(kit.extract(info, folder))
            path.chmod(stat.S_IMODE(info.external_attr >> 16))
    root = folder / ROOT
    lab = root / "student" / "Autograde-Python-Lab.html"
    assert list(lab.parent.iterdir()) == [lab]
    with ZipFile(student) as kit:
        assert kit.namelist() == [lab.name] and kit.read(lab.name) == lab.read_bytes()
    assert sorted(p.stem for p in (root / "teacher").glob("*.command")) == sorted(t for t, _ in TOPICS)
    return root, lab


def guide_check(browser, root, screenshots):
    errors = []
    with browser.new_context(offline=True, locale="ko-KR") as offline:
        offline.on("weberror", lambda _: errors.append("page"))
        offline.on("request", lambda r: errors.append("network") if not r.url.startswith("file:") else None)
        page = offline.new_page()
        page.goto((root / "START.html").as_uri())
        for width, theme in [(320, "dark"), (390, "light"), (820, "dark"), (1366, "light")]:
            page.set_viewport_size({"width": width, "height": 768})
            page.emulate_media(color_scheme=theme)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=screenshots / f"guide-{width}.png", full_page=True)
        anchors = page.locator("li a")
        expect(anchors).to_have_count(4)
        for index, (topic, _) in enumerate(TOPICS):
            entry = anchors.nth(index)
            expect(entry).to_contain_text("teacher/" + topic + ".command")
            with offline.expect_page() as popup:
                entry.click()
            lesson = popup.value
            expect(lesson.locator("#title")).to_have_text(LESSONS[index][0])
            assert lesson.url.endswith("#" + topic)
            lesson.close()
        assert not errors


def other_topic(page, start, lab, index, points, scratch):
    topic = TOPICS[index][0]
    title, before, after, wrong, right = LESSONS[index]
    page.goto(start)
    ui = page.locator
    expect(ui("#title")).to_have_text(title)
    ui('[data-next="1"]').click()
    ui("#openWork").click()
    expect(ui("#code")).to_be_visible(timeout=15_000)
    with page.context.browser.new_context(offline=True) as context:
        practice = context.new_page()
        practice.goto(lab.as_uri() + "#" + topic)
        expect(practice.locator("#title")).to_have_text(title)
        source = practice.locator("#source")
        for corrected in (False, True):
            if corrected:
                assert source.input_value().count(before) == 1
                source.fill(source.input_value().replace(before, after))
            practice.locator("#run").click()
            expect(practice.locator("#count")).to_have_text(("3" if corrected else "2")+" / 3 통과", timeout=16_000)
            expect(practice.locator("#actual")).to_have_text(right if corrected else wrong)
            practice.locator("#export").click()
            with practice.expect_download() as result:
                practice.locator("#modal .solid").click()
            answer = scratch / ("main (1).py" if corrected else "main.py")
            result.value.save_as(answer)
            with page.expect_file_chooser() as chooser:
                ui("#importCode").click()
            chooser.value.set_files(answer)
            expect(ui("#importTarget")).to_contain_text(title)
            expect(ui("#importSource")).to_have_text(source.input_value())
            ui("#applyImport").click()
            expect(ui("#code")).to_have_value(source.input_value())
            ui("#submitCode").click()
            label = (f"2회 제출 · 이번 100점 · 이전 최고 {points}점" if corrected else f"1회 제출 · 이번 {points}점")
            expect(ui("#current")).to_have_text(label, timeout=160_000)
    return {"scores": [points, 100], "previous": points}


def read_after_confirmation(page, selector):
    """Even without a clipboard, only explicit confirmation may reveal a secret."""
    page.bring_to_front()
    page.locator(selector).click()
    dialog, secret = page.locator("#fallback"), page.locator("#secret")
    expect(dialog).to_be_visible()
    assert secret.evaluate("el => el.hidden && !el.textContent")
    page.locator("#revealSecret").click()
    assert secret.is_visible()
    value = secret.text_content()
    page.locator("#clear").click()
    expect(dialog).to_be_hidden()
    assert secret.evaluate("el => el.hidden && !el.textContent")
    if not value:
        raise AssertionError("The synthetic credential did not appear after confirmation")
    return value


def portal_download(page, teacher, origin, expected, filename):
    """Prove the installed wheel serves the same lab through its standalone student route."""
    form = teacher.get_by_test_id("practice-sharing")
    state = form.locator('input[name="state"]')
    expect(state).to_have_value("on")
    form.locator('input[name="confirm"]').check()
    form.get_by_role("button").click()
    expect(state).to_have_value("off")
    page.bring_to_front()
    page.locator('[data-step="1"]').click()
    page.get_by_text("학생 웹에서 직접 수령하기", exact=True).click()
    pin = read_after_confirmation(page, '[data-copy="pin"]')
    link = page.locator('[data-link="student"]').get_attribute("href")
    assert link.startswith(origin + "/app/student?") and link == teacher.locator("[data-handoff-url]").input_value()
    with page.context.browser.new_context(service_workers="block") as student:
        student.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
        tab = student.new_page()
        tab.set_default_timeout(12_000)
        assert tab.goto(link).ok
        tab.locator("input[name=student_key]").fill("990003")
        tab.locator("input[name=password]").fill(pin)
        tab.locator("form:has(input[name=student_key]) button").first.click()
        tab.locator("[data-privacy-later]").click()
        get = tab.locator('form[action$="/practice.zip"] button')
        with tab.expect_download() as event:
            get.click()
        with ZipFile(event.value.path()) as bundle:
            assert bundle.namelist() == [filename] and bundle.read(filename) == expected
        form.get_by_role("button").click()
        expect(state).to_have_value("on")
        assert tab.goto(link).ok
        expect(get).to_have_count(0)
        expect(tab.locator('form[action$="/claims"]')).to_be_visible()


def student_lesson(page, topic, stock, destination):
    """Exercise this kit's own teacher account, without touching the Mac clipboard."""
    page.bring_to_front()
    page.locator('[data-step="0"]').click()
    secret = read_after_confirmation(page, "#panel0 [data-copy=teacher]")
    detail = page.locator('#panel0 [data-link="assignment"]').get_attribute("href")
    url = urlsplit(detail)
    assert re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/courses/[a-z0-9_-]+/instructor/assignments/[a-zA-Z0-9_-]+", detail)
    origin = "http://" + url.netloc
    with page.context.browser.new_context(service_workers="block", http_credentials=dict(
            origin=origin, username="instructor", password=secret)) as context:
        context.route("**/*", lambda route: route.continue_() if
                      route.request.url.startswith(detail) else route.abort())
        teacher = context.new_page()
        assert teacher.goto(detail).ok
        with teacher.expect_download() as event:
            teacher.get_by_test_id("practice-download").click()
        assert event.value.url == detail + "/downloads/practice.zip"
        with ZipFile(event.value.path()) as bundle:
            assert bundle.namelist() == [stock.name]
            html = bundle.read(stock.name)
        portal_download(page, teacher, origin, html, stock.name)

    # Validate the entire payload against independent, student-facing inputs.
    materials = HERE.parents[1] / "examples/python-workshop"
    lessons = runpy.run_path(str(materials / "browser/exercises.py"))["exercises"]()
    exercise = next(row for row in lessons if row["id"] == topic)
    task = (materials / "lessons" / topic / "README.md").read_text(encoding="utf-8").strip()
    expected = dict(id="assigned", topic="수업 과제", title=exercise["title"], task=task,
                    starter=exercise["starter"], cases=[{key: case[key] for key in ("name", "input", "output")}
                                                      for case in exercise["cases"][1:]])
    marker = b'<script type="application/json" id="data">{"lessons":'
    original = stock.read_bytes()
    begin = original.index(marker) + len(marker)
    end = original.index(b',"worker":', begin)
    array = json.dumps([expected], ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    assert html == original[:begin] + array.encode() + original[end:]
    # Repack only the exact verified page. Do not redistribute ZIP metadata.
    path = destination / topic / stock.name
    path.parent.mkdir(mode=0o700)
    path.write_bytes(html)
    archive = runpy.run_path(str(materials / "browser/build_lab.py"))["pack"](path)
    return hashlib.sha256(archive.read_bytes()).hexdigest()


def guide_samples(browser, root, folder):
    """Read the exact copyable examples in the shipped guide, without the OS clipboard."""
    with browser.new_context(offline=True, java_script_enabled=False, locale="ko-KR") as context:
        page = context.new_page()
        page.goto((root / "START.html").as_uri())
        guide = page.locator("#make-assignment")
        guide.locator("summary").press("Enter")
        expect(guide.locator("textarea:visible")).to_have_count(3)
        for width, scheme in ((320, "dark"), (1366, "light")):
            page.set_viewport_size({"width": width, "height": 900})
            page.emulate_media(color_scheme=scheme)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            guide.screenshot(path=folder / f"authoring-{width}.png")
        return {kind: guide.locator(f"[data-sample={kind}]").input_value()
                for kind in ("starter", "solution", "negative")}


def quick_draft(page, samples, folder):
    """Compare the actual packaged shortcut with the guide's editable code samples."""
    card = page.locator("[data-python-quick-start]")
    expect(card).to_contain_text("비공개 초안")
    for width, scheme in ((320, "dark"), (1366, "light")):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme=scheme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator(".assignment-workshop").screenshot(path=folder / f"quick-start-{width}.png")
    card.get_by_role("button", name="덧셈 초안 만들기").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    expect(page.locator("[name=trusted_code]")).not_to_be_checked()
    for group, fields in (("starter", ("starter",)), ("grading", ("solution", "negative"))):
        editor = page.locator(f"[data-python-editor={group}]")
        editor.locator("[data-open-code]").click()
        for name in fields:
            expect(editor.locator(f"[name={name}]")).to_have_value(samples[name])
    form = page.locator("form[data-form-kind=tests]")
    expect(form.locator("[data-case]:not([hidden])")).to_have_count(2)
    for field in ("public", "practice"):
        expect(form.locator(f"[name=test_0_{field}]")).to_be_checked()
        expect(form.locator(f"[name=test_1_{field}]")).not_to_be_checked()
    assert form.locator("[name=negative_score]").evaluate("e => e.valueAsNumber") == 60


def author_problem(page, samples):
    create = page.locator(".assignment-create")
    revision = page.locator("[data-draft-revision]")
    expect(create.locator("[name=language]")).to_have_value("python")
    create.locator("[name=title]").fill("부호가 있는 두 정수의 합")
    create.locator("[name=description]").fill("공백으로 구분한 정수 두 개를 입력받고 합을 한 줄에 출력하세요.")
    create.locator("[name=no_deadline]").check()
    create.locator("button[type=submit]").click()
    expect(revision).to_have_text("1")
    for number, group, fields in ((2, "starter", ("starter",)), (3, "grading", ("solution", "negative"))):
        form = page.locator(f"[data-python-editor={group}]")
        form.locator("[data-open-code]").click()
        for name in fields:
            form.locator(f"[name={name}]").fill(samples[name])
        if group == "starter":
            form.locator("[name=starter_confirm]").check()
        form.locator("button[type=submit]").click()
        expect(revision).to_have_text(str(number))
    form = page.locator("form[data-form-kind=tests]")
    batch = form.locator("[data-case-batch]")
    batch.locator("summary").click()
    batch.locator("[data-batch-example]").click()
    expect(batch.locator("[data-batch-status]")).to_contain_text("합계 100점")
    batch.locator("[data-batch-apply]").click()
    rows = form.locator("[data-case]:not([hidden])")
    expect(rows).to_have_count(2)
    expect(rows.locator("input[type=checkbox]:checked")).to_have_count(0)
    if not rows.first.evaluate("row => row.open"):
        rows.first.locator("summary").click()
    rows.first.locator("[name=test_0_public]").check()
    rows.first.locator("[name=test_0_practice]").check()
    form.locator("[name=negative_score]").fill("60")
    form.locator("button[type=submit]").click()
    expect(revision).to_have_text("4")


def verify_and_publish(page, *, feedback_image=None):
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    preview = page.locator("[data-student-preview-link]")
    expect(preview).to_be_visible(timeout=130_000)
    with page.context.expect_page() as opened:
        preview.click()
    student = opened.value
    expect(student.locator("[data-preview-before]")).to_contain_text("기본 덧셈")
    expect(student.locator("[data-preview-result]")).to_contain_text("합이 음수인 경우의 부호")
    for private in ("부호 확인", "-10 1", "print(abs(x + y))", "print(x + y)"):
        assert private not in student.content()
    if feedback_image:
        student.set_viewport_size({"width": 900, "height": 920})
        student.locator("[data-preview-result]").screenshot(path=feedback_image)
        readiness = student.locator("[data-browser-readiness]")
        if readiness.count():
            expect(readiness).to_contain_text("브라우저 실습 사전 점검 3/3")
            readiness.screenshot(path=feedback_image.with_name("readiness.png"))
            print("Faculty portal · browser readiness 3/3 confirmed before publication", flush=True)
    student.close()
    publish = page.locator('form[action$="/publish"]')
    publish.locator("[name=confirm]").check()
    publish.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")


def try_authoring(page, start, samples, *, quick_folder=None):
    page.goto(start)
    ui = page.locator
    expect(ui("#title")).to_have_text(LESSONS[0][0], timeout=20_000)
    ui('[data-step="0"]').click()
    password = read_after_confirmation(page, "#panel0 [data-copy=teacher]")
    address = ui("#panel0 [data-link=new]").get_attribute("href")
    assert re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/courses/[a-z0-9_-]+/instructor/assignments/new", address)
    origin = "http://" + urlsplit(address).netloc
    credentials = dict(origin=origin, username="instructor", password=password)
    with page.context.browser.new_context(service_workers="block", http_credentials=credentials) as context:
        context.route("**/*", lambda route: route.continue_() if
                      route.request.url.startswith(origin + "/") else route.abort())
        teacher = context.new_page()
        assert teacher.goto(address).ok
        if quick_folder is None:
            author_problem(teacher, samples)
        else:
            quick_draft(teacher, samples, quick_folder)
        verify_and_publish(teacher)
    page.bring_to_front()
    choice = ui("#lesson option").filter(has_text="부호가 있는 두 정수의 합")
    expect(choice).to_have_count(1, timeout=25_000)
    ui("#lesson").select_option(choice.get_attribute("value"))
    expect(ui("#title")).to_have_text("부호가 있는 두 정수의 합")
    ui('[data-next="1"]').click()
    ui("#openWork").click()
    expect(ui("#code")).to_have_value(samples["starter"], timeout=20_000)
    expect(ui("#brief")).to_contain_text("기본 덧셈")
    expect(ui("#brief")).not_to_contain_text("-10 1")
    ui("#code").fill(samples["negative"])
    ui("#submitCode").click()
    expect(ui("#score")).to_have_text("이번 제출 60점", timeout=120_000)
    expect(ui("#checks")).to_contain_text("합이 음수인 경우의 부호")
    expect(ui("#checks")).not_to_contain_text("부호 확인")
    ui('[data-step="1"]').click()
    ui("#code").fill(samples["solution"])
    ui("#submitCode").click()
    expect(ui("#score")).to_have_text("이번 제출 100점 · 이전 최고 60점", timeout=120_000)
    expect(ui("#checks")).not_to_contain_text("합이 음수인 경우의 부호")
    return dict(scores=[60, 100], previous=60, guide=True, table=quick_folder is None,
                quick_start=quick_folder is not None, preview=True)


def launch(browser, root, lab, folder, index, lessons, *, samples=None, quick=False):
    topic, points = TOPICS[index]
    command = root / "teacher" / (topic + ".command")
    proxy = "http://127.0.0.1:1"
    env = dict(os.environ, BROWSER="/bin/echo %s", HTTP_PROXY=proxy, HTTPS_PROXY=proxy,
               ALL_PROXY=proxy, NO_PROXY="localhost,127.0.0.1", PIP_INDEX_URL=proxy)
    with subprocess.Popen([command], cwd=root.parent, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True) as child:
        try:
            start = WATCH(child).get(timeout=210)
            if not start:
                raise RuntimeError(f"{topic} 실행 중단")
            with browser.new_context(locale="ko-KR", viewport={"width": 1280, "height": 900}) as context:
                errors = []
                context.on("weberror", lambda _: errors.append("script error"))
                origin = start.partition("#")[0]
                context.route("**/*", lambda route: route.continue_() if
                              route.request.url.startswith(origin) else route.abort())
                page = context.new_page()
                if lessons or samples:
                    page.add_init_script('Object.defineProperty(navigator, "clipboard", {value: undefined})')
                page.set_default_timeout(12_000)
                if samples:
                    result = try_authoring(page, start, samples, quick_folder=folder if quick else None)
                elif index == 0:
                    result = HANDOFF["exercise_signal"](page, start, lab, folder)
                else:
                    result = other_topic(page, start, lab, index, points, folder)
                if lessons:
                    result["practice_zip_sha256"] = student_lesson(page, topic, lab, lessons)
                page.locator("#end").click()
                page.locator("#confirm").click()
                expect(page.locator("#message")).to_contain_text("종료")
                assert not errors and child.wait(timeout=45) == 0
                print(topic, "OK", flush=True)
                return result
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=45)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--student-zip", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    parser.add_argument("--student-lessons", type=Path, help="Check and save one practice ZIP per topic in a new folder")
    parser.add_argument("--table-authoring", action="store_true",
                        help="Also launch a fresh class to reproduce the R10.9 table guide and resubmit")
    parser.add_argument("--quick-start", action="store_true",
                        help="Also launch a fresh class using the editable R10.12 addition draft")
    args = parser.parse_args()
    if not __debug__ or sys.platform != "darwin" or platform.machine() != "arm64":
        parser.error("Use an Apple Silicon Mac and enable Python assertions.")
    args.screenshots.mkdir(parents=True, exist_ok=True)
    if args.student_lessons:
        args.student_lessons.mkdir(mode=0o700, parents=True)
    with tempfile.TemporaryDirectory(prefix="Python 교수자 시연 ") as work:
        scratch = Path(work).resolve()
        root, lab = unpack(args.archive, args.sha256, args.student_zip, scratch)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
            guide_check(browser, root, args.screenshots)
            results = {}
            for index, (topic, _) in enumerate(TOPICS):
                results[topic] = launch(browser, root, lab, scratch, index, args.student_lessons)
            if args.table_authoring or args.quick_start:
                samples = guide_samples(browser, root, scratch)
            if args.table_authoring:
                results["authoring"] = launch(browser, root, lab, scratch, 0, None, samples=samples)
            if args.quick_start:
                results["quick_start"] = launch(browser, root, lab, scratch, 0, None, samples=samples, quick=True)
            for image in scratch.glob("*.png"):
                (args.screenshots / image.name).write_bytes(image.read_bytes())
            print(json.dumps({"sha256": args.sha256, "chrome": browser.version, "results": results}))


if __name__ == "__main__":
    main()
