"""Offline bicycle workshop → disposable loopback course → real isolated grading.

Use --python-editor-browser chrome and --isolated-grading-image with a preloaded
runner. Set AUTOGRADE_BICYCLE_EDITOR to a standalone MAKE-LESSON.html. A revised
editor also needs AUTOGRADE_BICYCLE_EDITOR_SHA256. Both ZIPs stay pinned.
"""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import tarfile
from zipfile import ZipFile

import pytest

from autograde.python_faculty import _examples
from test_faculty_studio import _run, _save, _student, _verify_download


ROOT = Path(__file__).resolve().parents[2]
EDITOR = "ebd36ce49a88a4e4bb1b9fe4d0ec9dee3dc074180c1dc485c7aa66aa373144ac"
TEACHER = "211f544b7e2a2de00d3a7c271a6d00dda5e5e9e5d7a7eae0e6eca9fb41866d31"
STUDENT = "8976b7a831e89db7c24a2b433fe5fe3c7db11f125cda2b2aed7d08d0d5fe531a"
ARCHIVE = "Autograde-Instructor-Python.zip"
TITLE = "캠퍼스 자전거 대여료 계산하기"
RENAMED = "1주차 실습 · " + TITLE
GUIDED = "914acb4fe6a72f940c12c329e31e2cda2d9b4125cc5fe6d1c92142fb915f5958"


def _attempts(page):
    """Submit only the two main.py files actually downloaded from the learner's lab."""
    from playwright.sync_api import expect

    partial = (ROOT / "src/autograde/workshops/python_bicycle/instructor/partial.py").read_text(encoding="utf-8")
    corrected = partial.replace("extra_minutes // 10", "(extra_minutes + 9) // 10")
    downloads = []
    for source, passed in ((partial, 2), (corrected, 3)):
        page.locator("#source").fill(source)
        expect(page.locator("#count")).to_be_empty()
        page.locator("#run").click()
        expect(page.locator("#count")).to_have_text(f"{passed} / 3 통과", timeout=20_000)
        page.locator("#export").click()
        with page.expect_download() as event:
            page.locator("#modal .solid").click()
        assert event.value.suggested_filename == "main.py"
        downloads.append(event.value.path().read_bytes())
        assert downloads[-1] == source.encode()
    return downloads


def _export(browser, editor, work, lesson):
    from playwright.sync_api import expect

    raw = editor.read_bytes()
    expected = os.getenv("AUTOGRADE_BICYCLE_EDITOR_SHA256")
    assert sha256(raw).hexdigest() in ({expected} if expected else {EDITOR, GUIDED})
    runtime = json.loads(raw.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
    del runtime["studentShell"]
    errors = []
    with browser.new_context(offline=True, locale="ko-KR", service_workers="block") as ctx:
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        page = ctx.new_page()
        page.goto(editor.as_uri())
        get = page.locator
        guided = get("#teach-enter").count()
        if guided:
            get("#teach-safe").check()
            get("#teach-enter").click()
            expect(get("#preset")).to_have_value("bicycle")
            expect(get("#download")).to_be_disabled()
        else:
            get("#preset").select_option("bicycle")
        expect(get("#title")).to_have_value(TITLE)
        _run(page, "모의 채점 통과")
        expect(get(".trial-metrics strong")).to_have_text(["100점", "0점", "0점"])
        get("#studio-preview").click()
        expect(get("#public")).to_contain_text(TITLE)
        get("#close").click()
        expect(get("#student-export")).to_be_disabled()
        if guided:
            expect(get("#download")).to_be_disabled()
        get("#approve").check()
        private = _save(page, "#download", ARCHIVE)
        assert sha256(private).hexdigest() == TEACHER
        _verify_download(page, private)
        public = _save(page, "#student-export", "student")
        assert sha256(public).hexdigest() == STUDENT
        # _student verifies a single HTML member, exact public lesson and runtime, and no answer code.
        lab = work / "practice.html"
        practice = ctx.new_page()
        assert _student(public, lesson, runtime, practice, lab) == 3
        html = lab.read_bytes()
        for case in lesson["tests"]:
            if not case["public"]:
                assert all(case[field].encode() not in html for field in ("title", "evaluation", "hint"))
        attempts = _attempts(practice)
        assert not errors and not ctx.cookies()
    print(f"PASS · Chrome {browser.version} offline 100/0/0, practice 2/3 → 3/3 · teacher {TEACHER} · student {STUDENT}")
    return private, public, attempts


def _import(page, base, course, admin, private, public, lesson):
    from playwright.sync_api import expect

    assert page.goto(base + "/assignments/import").ok
    form = page.locator('form[action$="/assignments/import"]')
    form.locator("[name=no_deadline]").check()
    picker = form.locator("[name=file]")
    preview = form.locator("[data-import-preview]")
    save = form.get_by_role("button", name="비공개 초안으로 가져오기")
    # Misnaming a practice ZIP must not make it importable, even outside the browser.
    picker.set_input_files(dict(name=ARCHIVE, mimeType="application/zip", buffer=public))
    preview.click()
    expect(form.locator("[data-import-status]")).to_contain_text("학생용 연습 ZIP")
    expect(save).to_be_disabled()
    with pytest.raises(ValueError, match="학생용 연습 ZIP"):
        admin.import_assignment_archive(course, public, creation_key="wrong-bicycle-archive")

    picker.set_input_files(dict(name=ARCHIVE, mimeType="application/zip", buffer=private))
    preview.click()
    for label in (TITLE, "채점 테스트 5개", "공개 3개 · 비공개 2개", "공개 예제 3개", "100점 만점 · 오답 기대 0점"):
        expect(form.locator("[data-import-summary]")).to_contain_text(label)
    expect(form.locator("[name=review_sha256]")).to_have_value(TEACHER)
    assert not admin.list_drafts(course)
    save.click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    expect(page.locator("[data-draft-title]")).to_have_text(TITLE)
    draft, = admin.list_drafts(course)
    assert draft["visibility"] == "draft" and not draft["latest_check"] and not draft["can_publish"]
    assert draft["description"] == lesson["task"] and draft["tests"] == lesson["tests"]
    assert (draft["max_score"], draft["negative_score"], draft["language"]) == (100, 0, "python")
    assert draft["opens_at"] is draft["due_at"] is draft["published_assignment_id"] is None

    problem = page.locator("#draft-problem")
    problem.locator("[name=title]").fill(RENAMED)
    problem.locator("button[type=submit]").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("2")
    expect(problem.locator("[name=description]")).to_have_value("# " + RENAMED + "\n" + lesson["task"].split("\n", 1)[1])
    assert page.reload().ok
    expect(page.locator("[data-draft-title]")).to_have_text(RENAMED)
    expect(page.locator(".draft-summary")).to_contain_text("5개 서버 등록됨")
    return draft["draft_id"]


def _publish(page, course, admin, key):
    from playwright.sync_api import expect

    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    expect(page.locator("[data-student-preview-link]")).to_be_visible(timeout=130_000)
    draft = admin.get_draft(course, key)
    assert draft["can_publish"] and draft["title"] == RENAMED
    cases = draft["latest_check"]["details"]["cases"]
    assert {c["case"]: c["score"] for c in cases if c["passed"]} == {"solution": 100, "negative": 0}
    form = page.locator('form[action$="/publish"]')
    form.locator("[name=confirm]").check()
    form.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    assignment = admin.get_draft(course, key)["published_assignment_id"]
    assert assignment
    print("PASS · student ZIP rejected, 3 public + 2 private, renamed, isolated grading 100/0 and published")
    return assignment


def test_bicycle_authoring(request, isolated_image, isolated_runtime, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    editor = os.getenv("AUTOGRADE_BICYCLE_EDITOR")
    if not channel or not editor:
        pytest.skip("Requires --python-editor-browser chrome and AUTOGRADE_BICYCLE_EDITOR")
    from playwright.sync_api import sync_playwright

    lesson = next(item for item in _examples() if item["key"] == "bicycle")
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with sync_playwright() as pw, pw.chromium.launch(channel=channel, chromium_sandbox=True) as browser:
        private, public, attempts = _export(browser, Path(editor).resolve(strict=True), tmp_path.resolve(), lesson)
        with demo["classroom"](isolated_image, isolated_runtime) as session:
            web, api, course, token, pins, admin, bundles = session
            origin = web.public_base_url
            base = f"/courses/{course}/instructor"
            auth = "Basic " + b64encode(("instructor:" + token).encode()).decode()
            page = browser.new_page(locale="ko-KR", service_workers="block")
            page.context.route("**/*", lambda r: r.continue_(headers={**r.request.headers, "Authorization": auth})
                               if r.request.url.startswith(origin + "/") else r.abort())
            key = _import(page, origin + base, course, admin, private, public, lesson)
            assignment = _publish(page, course, admin, key)
            first = demo["connect"](web, api, course, "990001", pins["990001"], assignment,
                                    starter_source=lesson["starter"].encode())
            accepted, = first.request("/v1/accepted-assignments")["assignments"]
            assert accepted["title"] == RENAMED and accepted["max_score"] == 100
            bundle = first.request(f"/v1/assignments/{assignment}/starter")
            with tarfile.open(fileobj=BytesIO(bundle), mode="r:gz") as tgz:
                text = tgz.extractfile("README.md").read().decode()
                assert text.splitlines()[0] == "# " + RENAMED
                assert "# " + TITLE not in text.splitlines()
            assert accepted["practice_examples"] == [
                {k: case[k] for k in ("title", "input", "output")} for case in lesson["tests"] if case["public"]
            ]
            demo["_check_cohort"](web, api, course, pins, bundles, demo["Browser"](web, auth), base,
                                  assignment, first, *attempts, 60, starter=lesson["starter"].encode())

def _choose(page, button, file_id, raw, name=ARCHIVE):
    with page.expect_file_chooser() as event:
        page.locator(button).click()
    assert event.value.element.get_attribute("id") == file_id
    event.value.set_files(dict(name=name, mimeType="application/octet-stream", buffer=raw))


def _guarded(page):
    from playwright.sync_api import expect

    get = page.locator
    expect(get("#teach-title")).to_be_visible()
    expect(get("#teach-edit")).to_be_hidden()
    expect(get("#teach-safe")).not_to_be_checked()
    expect(get("#teach-enter")).to_be_disabled()
    assert get(".teach-coach").get_attribute("href") is None
    assert not page.locator("dialog[open]").count()


def _layout(page):
    for theme, width in (("dark", 320), ("light", 768), ("light", 1366)):
        page.emulate_media(color_scheme=theme)
        page.set_viewport_size(dict(width=width, height=820))
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (theme, width)


def _guided_work(page, tmp_path, original):
    from playwright.sync_api import expect

    get = page.locator
    assert page.evaluate("Array.from(document.querySelectorAll('[id]')).length === new Set([...document.querySelectorAll('[id]')].map(n=>n.id)).size")
    _guarded(page)
    _layout(page)
    get("#teach-safe").check()
    expect(get("#teach-enter")).to_be_enabled()
    with page.context.expect_page() as event:
        get(".teach-run").click()
    exercise = event.value
    exercise.wait_for_load_state()
    assert exercise.url.endswith("/TRY-BICYCLE.html")
    assert exercise.evaluate("!opener")
    exercise.close()
    _guarded(page)
    get("#teach-safe").check()
    expect(get(".teach-coach")).to_have_attribute("href", "professor/Coaching.html")
    get("#teach-enter").click()
    expect(get("#teach-heading")).to_be_focused()
    expect(get("#approve")).to_be_disabled()
    _layout(page)
    expect(get("#teach-step")).to_have_text("배포 준비 1 / 4")
    lesson = next(d for d in _examples() if d["key"] == "bicycle")
    lesson["title"] = RENAMED
    lesson["task"] = "# " + RENAMED + "\n" + lesson["task"].split("\n", 1)[1]
    get("#title").fill(RENAMED)
    expect(get("#task")).to_have_value(lesson["task"])
    get("#teach-home").click()
    _guarded(page)
    get("#teach-safe").check()
    get("#teach-enter").click()
    expect(get("#task")).to_have_value(lesson["task"])
    page.emulate_media(media="print")
    expect(get("#teach-edit")).to_be_hidden()
    expect(get(".bike-private")).to_be_hidden()
    page.emulate_media(media="screen")
    get("#teach-jump").click()
    expect(get("#studio-check")).to_be_focused()
    _run(page, "모의 채점 통과")
    expect(get("#teach-step")).to_have_text("배포 준비 2 / 4")
    get("#studio-preview").click()
    expect(get("#public")).to_contain_text(RENAMED)
    get("#teach-done").click()
    expect(get("#approve")).to_be_focused()
    expect(get("#teach-step")).to_have_text("배포 준비 3 / 4")
    get("#approve").check()
    expect(get("#teach-step")).to_have_text("배포 준비 4 / 4")
    private = _save(page, "#download", ARCHIVE)
    with ZipFile(BytesIO(private)) as z:
        doc = json.loads(z.read("document.json"))
        assert doc["title"] == RENAMED and doc["description"] == lesson["task"]
    _choose(page, "#teach-file-check", "draft-proof-file", private[:-1] + b"X")
    expect(get("#teach-file-status")).to_contain_text("일치하지 않습니다")
    _choose(page, "#teach-file-check", "draft-proof-file", private)
    expect(get("#teach-file-status")).to_contain_text("저장 파일 확인 완료")
    expect(get("#teach-file-check")).to_be_hidden()
    student = _save(page, "#student-export", "student")
    for blob, status in [(private, "private"), (student[:-1], "mismatch"), (student, "verified")]:
        _choose(page, "#student-verify", "student-proof-file", blob, "student.zip")
        expect(get("#student-proof")).to_have_attribute("data-status", status)
    expect(get("#student-proof")).to_contain_text(RENAMED)
    runtime = json.loads(original.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
    del runtime["studentShell"]
    practice = page.context.new_page()
    assert _student(student, lesson, runtime, practice, tmp_path / "student.html") == 3
    practice.close()

    get("#draft-save").click()
    for field in ("draft-password", "draft-repeat"):
        get("#" + field).fill("bicycle-workshop-fixture")
    with page.expect_download() as event:
        get("#draft-submit").click()
    draft = event.value.path().read_bytes()
    assert event.value.suggested_filename.endswith(".agdraft") and RENAMED.encode() not in draft
    _choose(page, "#draft-verify", "draft-proof-file", draft, "course.agdraft")
    expect(get("#draft-state")).to_have_attribute("data-status", "verified")
    expect(get("#teach-file-status")).to_be_empty()
    get("#teach-home").click()
    _guarded(page)
    get("#teach-safe").check()
    get("#teach-enter").click()
    for item in ("#approve", "#download", "#student-export", "#student-verify"):
        expect(get(item)).to_be_disabled()
    expect(get("#student-proof")).to_be_empty()
    custom = "# 별도로 적은 안내\n\n문제 설명"
    get("#task").fill(custom)
    get("#title").fill("변경한 제목")
    expect(get("#task")).to_have_value(custom)
    expect(get("#teach-pair")).to_contain_text("따로 쓴 첫 제목")
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def test_bicycle_guided(request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    editor = os.getenv("AUTOGRADE_BICYCLE_EDITOR")
    if not channel or not editor:
        pytest.skip("Requires --python-editor-browser chrome and the guided AUTOGRADE_BICYCLE_EDITOR")
    from playwright.sync_api import sync_playwright

    path = Path(editor).resolve(strict=True)
    original = path.read_bytes()
    if sha256(original).hexdigest() == EDITOR:
        pytest.skip("The unmodified R10.49.32 editor has no guided cover")
    assert sha256(original).hexdigest() == os.getenv("AUTOGRADE_BICYCLE_EDITOR_SHA256", GUIDED)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel, chromium_sandbox=True) as browser, \
            browser.new_context(offline=True, locale="ko-KR", service_workers="block") as ctx:
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        page = ctx.new_page()
        page.set_default_timeout(8000)
        page.goto(path.as_uri())
        _guided_work(page, tmp_path, original)
        assert not errors and not ctx.cookies()
        print("PASS · cover, print, re-entry, renamed downloads, approval reset, draft and ZIP checks")

