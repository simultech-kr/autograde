"""Run the real standalone editor and its public downloads. No installed server or account is used."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import runpy
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
WITH_DRAFTS = ("R10.35.2", "R10.38", "R10.39")
PORTABLE_RELEASES = ("R10.35.1", *WITH_DRAFTS, "R10.40")
WITH_LEARNER_SAVE = ("R10.49.30", "R10.49.33")


def _verified_studio(path):
    """Read a release ZIP once and authenticate the entire bundle before extracting the page."""
    delivery = runpy.run_path(str(ROOT / "scripts/build_portal_delivery.py"))
    pins = {release: delivery["RELEASES"][release]["instructor"]
            for release in PORTABLE_RELEASES if release in delivery["RELEASES"]}
    raw = delivery["_read"](Path(path).absolute(), max(size for _, size, _ in pins.values()))
    digest = sha256(raw).hexdigest()
    for release, (_, size, expected) in pins.items():
        if len(raw) == size and digest == expected:
            delivery["_entry"]("instructor", raw, release)
            with ZipFile(BytesIO(raw)) as archive:
                return archive.read("MAKE-LESSON.html"), delivery["_SERVER_SERIES"].get(release, release)
    raise ValueError("Expected a verified instructor studio bundle")


def _studio_page(uri):
    current = os.getenv("AUTOGRADE_INSTALLED_STUDIO")
    if current:
        from autograde.python_faculty_studio import STUDIO_SHA256
        path = Path(current)
        assert path.is_file() and not path.is_symlink() and path.stat().st_size == 18_487_100
        raw = path.read_bytes()
        assert sha256(raw).hexdigest() == STUDIO_SHA256 == "7857b49867c79997d98f31cd9243e4b71efe4522801243b9834d2ecddf8873f0"
        with uri.open("xb") as out:
            out.write(raw)
        return dict(sha256=STUDIO_SHA256, bytes=len(raw), instructor_only=True, release="R10.49.33")
    bundle = os.getenv("AUTOGRADE_FACULTY_BUNDLE")
    if bundle:
        raw, release = _verified_studio(bundle)
        with uri.open("xb") as out:
            out.write(raw)
        return dict(sha256=sha256(raw).hexdigest(), bytes=len(raw), instructor_only=True, release=release)
    original = os.getenv("AUTOGRADE_FACULTY_ORIGINAL")
    if not original:
        pytest.skip("Requires a verified faculty bundle or original R10.35 professor ZIP and local Chrome")
    builder = runpy.run_path(str(ROOT / "scripts/build_faculty_studio.py"))
    return builder["build"](Path(original), uri)


def _verify_download(page, raw):
    """A download event alone must not discard an instructor's unsaved edits."""
    from playwright.sync_api import expect
    state = page.locator("#draft-state")
    expect(state).to_have_attribute("data-status", "pending")
    with page.expect_file_chooser() as event:
        page.locator("#draft-verify").click()
    assert event.value.element.get_attribute("id") == "draft-proof-file"
    event.value.set_files(dict(name="Autograde-Instructor-Python.zip", mimeType="application/zip", buffer=raw))
    expect(state).to_have_attribute("data-status", "verified")


def _student(blob, lesson, runtime, student, output):
    from playwright.sync_api import expect
    with ZipFile(BytesIO(blob)) as archive:
        assert archive.namelist() == ["Autograde-Python-Lab.html"]
        raw = archive.read(archive.namelist()[0])
    head, tail = raw.split(b'<script type="application/json" id="data">')
    js, shell = tail.split(b'</script>', 1)
    payload = json.loads(js)
    public = [dict(name=t["title"], input=t["input"], output=t["output"])
              for t in lesson["tests"] if t.get("public") and t.get("practice")]
    assert payload.pop("lessons") == [dict(id="assigned", topic="수업 과제", title=lesson["title"],
                                            task=lesson["task"], starter=lesson["starter"], cases=public)]
    assert payload == runtime
    for marker in ("INSTRUCTOR_ONLY", lesson["solution"].strip(), lesson["negative"].strip()):
        assert marker.encode() not in raw
    assert b"studio-start" not in head + shell
    output.write_bytes(raw)
    student.goto(output.as_uri())
    expect(student.locator("#source")).to_have_value(lesson["starter"])
    student.locator("#source").fill(lesson["solution"])
    student.locator("#run").click()
    expect(student.locator("#count")).to_have_text(f"{len(public)} / {len(public)} 통과", timeout=20000)
    assert "공개 예제를 모두 통과했습니다." in student.locator("body").inner_text()
    assert student.evaluate("!localStorage.length && !sessionStorage.length")
    return len(public)


def _run(page, expected):
    from playwright.sync_api import expect
    page.locator("#studio-check").click()
    page.locator("#studio-start").click()
    expect(page.locator("#studio-stop")).to_be_hidden(timeout=85000)
    expect(page.locator("#studio-message")).to_contain_text(expected)
    assert page.locator("iframe").count() == 0


def _save(page, selector, name):
    with page.expect_download(timeout=20000) as event:
        page.locator(selector).click()
    raw = event.value.path().read_bytes()
    actual = event.value.suggested_filename
    if name == "student":
        assert actual.startswith("Autograde-Student-") and actual.endswith("-"+sha256(raw).hexdigest()[:10]+".zip")
        assert not set('<>:"/\\|?*').intersection(actual)
    else:
        assert actual == name
    return raw


def test_offline_faculty_rehearsal(tmp_path):
    uri = tmp_path.resolve() / "MAKE-LESSON.html"
    report = _studio_page(uri)
    from playwright.sync_api import expect, sync_playwright
    raw = uri.read_bytes()
    runtime = json.loads(raw.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
    del runtime["studentShell"]
    lessons = json.loads(raw.split(b"const lessons=")[1].split(b";\nconst el=")[0])
    assert len(lessons) == 12
    checks, errors = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as chrome, chrome.new_context(
        offline=True, service_workers="block", locale="ko-KR", accept_downloads=True
    ) as context:
        context.on("weberror", lambda err: errors.append(str(err.error)[:120]))
        context.on("request", lambda r: errors.append(r.url[:20]) if not (
            r.url.startswith(tmp_path.resolve().as_uri()+"/") or
            (r.resource_type == "script" and re.fullmatch("blob:null/[0-9a-f-]{36}", r.url))) else None)
        context.on("console", lambda c: errors.append(c.text[:150]) if c.type == "error" else None)
        faculty = context.new_page()
        student = context.new_page()
        faculty.goto(uri.as_uri())
        get = faculty.locator
        for index, lesson in enumerate(lessons):
            key = lesson["key"]
            get("#preset").select_option(key)
            expect(get("#student-export")).to_be_disabled()
            _run(faculty, "모의 채점 통과")
            assert get(".trial-metrics strong").all_text_contents()[:2] == ["100점", f"{int(lesson['negative_score'])}점"]
            if not index:
                for width, theme in ((320, "dark"), (768, "light"), (1366, "light")):
                    faculty.set_viewport_size({"width": width, "height": 880})
                    faculty.emulate_media(color_scheme=theme)
                    assert faculty.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    assert get("#studio").evaluate("n=>n.scrollWidth<=n.clientWidth")
                    faculty.screenshot(path=tmp_path / f"studio-{width}.png")
            get("#studio-preview").click()
            expect(get("#sample")).to_be_visible()
            get("#close").click()
            expect(get("#student-export")).to_be_disabled()
            get("#approve").check()
            package = _save(faculty, "#download", "Autograde-Instructor-Python.zip")
            if report.get("release") in (*WITH_DRAFTS, *WITH_LEARNER_SAVE):
                _verify_download(faculty, package)
            with ZipFile(BytesIO(package)) as archive:
                doc = json.loads(archive.read("document.json"))
                assert doc["title"] == lesson["title"] and doc["negative_score"] == lesson["negative_score"]
                assert [t["input"] for t in doc["tests"]] == [t["input"] for t in lesson["tests"]]
            blob = _save(faculty, "#student-export", "student")
            n = _student(blob, lesson, runtime, student, tmp_path.resolve() / "public.html")
            if report.get("release") in WITH_LEARNER_SAVE:
                expect(student.locator("#ackDownload")).to_be_hidden()
                expect(student.locator("#export")).to_have_attribute("aria-keyshortcuts", "Control+S Meta+S")
                if key == "bicycle":
                    (tmp_path / "Student.zip").write_bytes(blob)
                    (tmp_path / "Instructor.zip").write_bytes(package)
            assert not errors, errors
            checks.append(dict(key=key, cases=len(lesson["tests"]), public=n, solution=100,
                               negative=doc["negative_score"], student_sha256=sha256(blob).hexdigest()))
            print("Verified private and public ZIPs in offline Chrome", key, n, flush=True)

        get("#preset").select_option("addition")
        get("[data-step=grading]").click()
        get("#expected").fill("55")
        _run(faculty, "오답 예상 55점")
        get("#studio-apply").click()
        expect(get("#expected")).to_have_value("60")
        expect(get("#student-export")).to_be_disabled()
        get("#studio-close").click()
        get("[data-step=keys]").click()
        get("#solution").fill("print(5, end='')")
        _run(faculty, "정답이 1번")
        expect(get("#studio-body details[open]")).to_contain_text("마지막 줄바꿈 없음")
        get("#studio-repair").click()
        get("#solution").fill("while True: pass")
        get("#studio-check").click()
        get("#studio-start").click()
        get("#studio-stop").click()
        expect(get("#studio-message")).to_contain_text("중지")
        assert not faculty.frames[1:]
        get("#studio-close").click()
        get("#solution").fill(lessons[0]["solution"]+"\n# INSTRUCTOR_ONLY")
        get("[data-step=problem]").click()
        title = "교수자 작성 </script><img src=x onerror=alert(1)>"
        get("#title").fill(title)
        _run(faculty, "모의 채점 통과")
        get("#studio-preview").click()
        expect(get("#public h3").first).to_have_text(title)
        assert not get("#public img").count()
        get("#close").click()
        get("#approve").check()
        blob = _save(faculty, "#student-export", "student")
        _student(blob, dict(lessons[0], title=title), runtime, student, tmp_path.resolve()/"custom.html")
        get("#title").fill("바뀐 내용")
        expect(get("#student-export")).to_be_disabled()
        expect(get("#approve")).not_to_be_checked()
        assert not get("#studio-summary").text_content()
        assert not errors, errors
        assert faculty.evaluate("!localStorage.length && !sessionStorage.length")
        report.update(chrome=chrome.version, lessons=checks, custom=True, cancelled=True, stale_export_blocked=True,
                      expected_score_mismatch=True, trailing_lf=True, offline=True, production_approved=False)
        (tmp_path/"studio.json").write_text(json.dumps(report, indent=2))


def test_offline_studio_reopens_changed_rubric_and_uses_second_batch(tmp_path):
    """Check the last private case of a 33-case exercise, beyond one runtime batch."""
    uri = tmp_path.resolve() / "MAKE-LESSON.html"
    report = _studio_page(uri)
    from playwright.sync_api import expect, sync_playwright
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        page = browser.new_page(offline=True, locale="ko-KR", service_workers="block")
        get = page.locator
        page.goto(uri.as_uri())
        get("#title").fill("덧셈 · 변경한 채점 기준")
        get("[data-step=grading]").click()
        # Exercise the real plus controls, including the trailing-LF checkboxes.
        for i in range(31):
            get("#add").click()
            row = get("#cases details").last
            row.locator("[name=title]").fill(f"추가 비공개 {i+1}")
            row.locator("[name=input]").fill(f"{i} 10")
            row.locator("[name=output]").fill(str(i+10) if i!=30 else "404")
            row.locator("[name=weight]").fill("1")
        get("#expected").fill("91")
        _run(page, "정답이 33번")
        expect(get("#student-export")).to_be_disabled()
        get("#studio-close").click()
        get("#cases details").last.locator("[name=output]").fill("40")
        get("#approve").check()
        exported = _save(page, "#download", "Autograde-Instructor-Python.zip")
        if report.get("release") in (*WITH_DRAFTS, *WITH_LEARNER_SAVE):
            _verify_download(page, exported)
        get("#blank").click()
        expect(get("#title")).to_have_value("")
        get("#file").set_input_files(dict(name="exercise.zip", mimeType="application/zip", buffer=exported))
        expect(get("#saved")).to_contain_text("과제를 열었습니다")
        expect(get("#title")).to_have_value("덧셈 · 변경한 채점 기준")
        expect(get("#approve")).not_to_be_checked()
        expect(get("#student-export")).to_be_disabled()
        _run(page, "모의 채점 통과")
        assert get(".trial-metrics strong").all_text_contents()[:2] == ["131점", "91점"]
        get("#studio-preview").click()
        expect(get("#public")).not_to_contain_text("추가 비공개")
        get("#close").click()
        get("#approve").check()
        public = _save(page, "#student-export", "student")
        with ZipFile(BytesIO(public)) as z:
            data = z.read("Autograde-Python-Lab.html")
            assert "추가 비공개".encode() not in data
            fields = json.loads(data.split(b'id="data">')[1].split(b"</script>")[0])
            assert len(fields["lessons"][0]["cases"]) == 1
