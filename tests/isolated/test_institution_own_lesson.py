"""Synthetic instructor workshop → disposable HTTPS classroom → real Docker grading.

Opt in with the fresh installer flags from test_institution_bulk_class.py and
--python-presenter /path/to/Autograde-Python-Professor-R10.49.32.zip and its
--python-presenter-sha256. R10.49.30 also accepts the reviewed R10.49.29.1 Visit.
Also retains the reviewed Professor handoffs.
No real accounts, persistent deployment or independent faculty assessment.
"""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from zipfile import ZipFile

import pytest

import test_institution_bulk_class as bulk
from test_python_lesson_export import PAGE, _unpack_page

STANDARD = "fb3d7d3f53462c78cb2cab72d34cff9493a8f7af412bd05fe94ed05d4df38763"
WORKSHOP = (49267996, "b20e9076e03e0ee5a868505a979b8548352be77122c386389b74f3786c70a837")
PORTAL = {
    "standard": "467b8163acfc99372c5ae9152f207d501d84715d876ea26a1720b924582fec65",
    "google": "a983b76d961416e4647e16f1badb9e175dcd552a2d2020bd65503b35fa566f7d",
}
PROFESSOR = (49272316, "1bd03571c3ba36970d86c3e63494e3d57e5fead029ee4b02291960184b23589d")
VISIT = (56462020, "a0c1a7e18766f5aa3e3be9d44a1686f5ef7611a398ee5ee2712fc59cab89a2e9")
VISIT_PATCH = (56470901, "9d453fe64cc12976516fbdd955d663fc371568694ccf49c4dc6d4446e652b732")
FEEDBACK_VISIT = (44166037, "c544ca87d2abbc710ae798dbe74ac42f39e8b8d04c97ebfa70e8c0dce9681956")
PRACTICE_VISIT = (44348187, "e12e101c7f43156b381bdceb2b570f47f23dd7d873c911b24153f8f123de8105")
COACHING_VISIT = (44345654, "09545a978a9bb962ebba77901342f5a437ed362105bf952af9cb01b839ddfffe")
DIRECT_EDITOR = (FEEDBACK_VISIT, PRACTICE_VISIT, COACHING_VISIT)
VISIT_STUDIO = (18_513_128, "ebd36ce49a88a4e4bb1b9fe4d0ec9dee3dc074180c1dc485c7aa66aa373144ac")
VISIT_ADDITION = "91213f551653ead664f4b87fab0566171db8443e3d11c25679ad02097875c001"
VISIT_STUDENT = "3507f796a75099c0afe2b162adb2717b18b3baf6c32bd09c39e11d1fe7bab2cc"
OUTPUT_LOCATION = {
    "standard": "b5e593c91d5c6841294f98f8623cdc800d91b03b9deb4845ee97246ed63e124a",
    "google": "fc0d82aa61c91c53bd19684c5607975667d5ba76c040ef118b2a7dc105d911ae"
}
COACHING = {
    "standard": "40285f928d02b6c24572b6e6d729290734903171d36cf5c8759a3e4a9326a2ab",
    "google": "563e7ab99547f68d9a57d9320a06da6ade25074a849f60af1298ac585d29d5da",
}
PUBLIC_REVIEW = {
    "standard": "fc5d40a22b95918383ccdfe94641c8d80806c3f77d9f9146ac29210149a12766",
    "google": "942daa70257600d288cc742d84aa04450efe8d15f2ea71cc0d9ebfe483db238f",
}
EDITOR = (153761, "a10cb907ff8b36bab814df9f92e2fca3da1eeab1d23001041a037aebcaf0eb73")
STUDIO = (18_507_640, "feeab9d3a2fbc817c2d2d9c49e41ad54d173d7c0eb2c20134eee6978a7f3c768")
PRIVATE = ("INSTRUCTOR_ONLY", "print(x + y)", "print(abs(x + y))", "음수 부호 누락 점검", "-537 29", "-508")
ASSIGNMENT = bulk.Lesson("c08e43d6ecd4c525babe566ec7cf2ae82466c3cacf053222b631ecc22808c3fc",
                         total=100, partial=70, tests=2, public=1)
STUDENT = "943f8f4fb068afb2083a9f34db61412c4cfcc3b435d92b99d590e0e8eca8dfc4"
LONG = bulk.Lesson("7cf82a8e6ea05c5c04ed173a8c64162b75a17787b68d82bbb7d36afd260e781a",
                   total=100, partial=0, tests=2, public=1)
LONG_STUDENT = "1e1785a39e3f3c654c8c16e5cb5a4f5b5696422c1bada523025a256b92174315"
LONG_LINE = "가" * 420
HIDDEN = "숨은값"


def _handoff(server, presenter):
    if server in COACHING.values():
        for pin in (COACHING_VISIT, PRACTICE_VISIT):
            if presenter == pin[1]:
                return pin
    if server in PUBLIC_REVIEW.values():
        for pin in (PRACTICE_VISIT, FEEDBACK_VISIT):
            if presenter == pin[1]:
                return pin
    if server == STANDARD and presenter in (None, WORKSHOP[1]):
        return WORKSHOP
    if server in PORTAL.values():
        for pin in (PROFESSOR, VISIT, VISIT_PATCH):
            if presenter == pin[1]:
                return pin
    if server in OUTPUT_LOCATION.values():
        for pin in (VISIT_PATCH, FEEDBACK_VISIT):
            if presenter == pin[1]:
                return pin
    raise pytest.UsageError("Select a verified same-release server and instructor ZIP pair")


def _public(text):
    for marker in (*PRIVATE, HIDDEN, "짧은 문자열 검사", "print(input())", "text[:409] + 'X'"):
        assert marker not in text, "Private exercise material in the student view"


def _handout(home, private, public):
    """Prove that only the reviewed student download goes through the share control."""
    from playwright.sync_api import expect

    home.locator('nav a[href="#share"]').click()
    chooser, save = home.locator("#candidate"), home.locator("#save")
    name = "Autograde-Python-Lab.zip"
    for raw, state in ((private, "fail"), (public, "ok")):
        expect(save).to_be_disabled()
        chooser.set_input_files(dict(name=name, mimeType="application/zip", buffer=raw))
        expect(home.locator("#result")).to_have_attribute("data-state", state)
    with home.expect_download() as download:
        save.click()
    assert download.value.suggested_filename == name and download.value.path().read_bytes() == public
    expect(save).to_be_disabled()
    home.locator('a[href="#prepare"]').click()
    expect(home.locator("#tools")).to_be_hidden()
    expect(home.locator("#private")).not_to_be_checked()
    home.locator("#private").check()
    expect(home.locator("#tools")).to_be_visible()


def _direct_handout(home, private, public):
    """Downloads, not just ZIP paths, must select the intended recipient's bytes."""
    from playwright.sync_api import expect

    home.locator("#private").uncheck()
    for key, raw in (("student/Autograde-Python-Lab.zip", public),
                     ("professor/Autograde-Instructor-Python.zip", private)):
        link = home.locator(f'a[href="{key}"]')
        if key.startswith("professor/"):
            expect(link).to_have_js_property("inert", True)
            home.locator("#private").check()
        with home.expect_download() as download:
            link.click()
        assert download.value.suggested_filename == Path(key).name
        assert download.value.path().read_bytes() == raw
    home.locator("#private").check()


def _author(archive, work, pin=WORKSHOP):
    addition, _ = _workshop(archive, work, pin)
    return addition


def _workshop(archive, work, pin):
    from playwright.sync_api import sync_playwright
    import check_professor_own_lesson as own

    assert archive.is_absolute() and archive.resolve(strict=True) == archive
    assert pin in (WORKSHOP, PROFESSOR, VISIT, VISIT_PATCH, *DIRECT_EDITOR)
    assert archive.is_file() and archive.stat().st_size == pin[0]
    payload = archive.read_bytes()
    assert (len(payload), sha256(payload).hexdigest()) == pin
    sample = None
    if pin in DIRECT_EDITOR:
        editor_path = "professor/MAKE-LESSON.html"
        selector = f'a[href="{editor_path}"]'
    elif pin in (VISIT, VISIT_PATCH):
        editor_path, selector = "professor/lab/MAKE-LESSON.html", "#t3 ~ a"
    else:
        editor_path, selector = "lab/MAKE-LESSON.html", "#own-lesson"
    with ZipFile(BytesIO(payload)) as z:
        editor_bytes = z.read(editor_path)
        if pin in DIRECT_EDITOR:
            assert (len(editor_bytes), sha256(editor_bytes).hexdigest()) == VISIT_STUDIO
            teacher_zip = z.read("professor/Autograde-Instructor-Python.zip")
            student_zip = z.read("student/Autograde-Python-Lab.zip")
            assert sha256(teacher_zip).hexdigest() == LONG.digest
            assert sha256(student_zip).hexdigest() == VISIT_STUDENT
            sample = _long_materials(teacher_zip, student_zip)
        parts = {"START.html": z.read("START.html"), editor_path: editor_bytes}
        if pin == COACHING_VISIT:
            parts.update({"professor/Autograde-Instructor-Python.zip": teacher_zip,
                          "student/Autograde-Python-Lab.zip": student_zip})
        for name, content in parts.items():
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as out:
                out.write(content)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser, \
            browser.new_context(locale="ko-KR", offline=True, service_workers="block") as ctx:
        ctx.on("weberror", lambda _: errors.append("editor script"))
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        home = ctx.new_page()
        home.goto((work / "START.html").as_uri())
        if pin == COACHING_VISIT:
            _direct_handout(home, teacher_zip, student_zip)
        elif sample is not None:
            _handout(home, teacher_zip, student_zip)
        editor = own._tab(home, editor_path, selector=selector)
        assert editor.url == (work / editor_path).as_uri()
        print(f"PASS · pinned {pin[1]} · {selector} → {editor_path}", flush=True)
        lesson, private, public = own._edit(editor, editor_bytes, sample is None)
        assert not errors and not ctx.cookies()
    # Only these exact instructor and student archives are eligible for this run.
    assert sha256(private).hexdigest() == ASSIGNMENT.digest
    assert sha256(public).hexdigest() == (VISIT_ADDITION if sample is not None else STUDENT)
    with ZipFile(BytesIO(public)) as lab:
        assert lab.namelist() == [PAGE]
        html = lab.read(PAGE)
    # The offline handout is pinned in full above. The HTTPS portal uses a
    # different shell, checked separately by bulk._practice_zip for each attempt.
    _, lessons = _unpack_page(html)
    example, hidden = lesson["tests"]
    assert example["public"] and example["practice"] and not hidden["public"]
    assert lessons == [dict(id="assigned", topic="수업 과제", title=lesson["title"], task=lesson["task"],
                            starter=lesson["starter"], cases=[dict(name=example["title"], input=example["input"],
                                                                  output=example["output"])])]
    _public(html.decode())
    document, _ = own._read_assignment_archive(private)
    assert document["tests"] == lesson["tests"]
    print("PASS · workshop 100/70/0, exact private/public pair, no prior browser session", flush=True)
    return (private, document, html), sample


def _example_table(value):
    return f"\n\n| 입력 | 예상 출력 |\n| --- | --- |\n| `{value}` | `{value}` |"


def _long_lesson(page):
    """Author an echo task. An error at character 410 is outside the example excerpt."""
    from playwright.sync_api import expect
    from test_faculty_studio import _run, _save, _verify_download

    get = page.locator
    get("#preset").select_option("addition")
    get("#title").fill("문자열 한 줄을 그대로 출력하기")
    task = "# 문자열 한 줄을 그대로 출력하기\n\n입력한 한 줄을 바꾸지 않고 줄바꿈으로 끝내세요."
    get("#task").fill(task)
    get("#starter").fill("line = input()\n# 한 줄을 출력하세요.\n")
    get("[data-step=keys]").click()
    get("#solution").fill("print(input())\n# INSTRUCTOR_ONLY\n")
    get("#negative").fill("text = input()\nprint(text[:409] + 'X' + text[410:])\n")
    get("[data-step=grading]").click()
    for index, value in enumerate((LONG_LINE, HIDDEN)):
        row = get("#cases details").nth(index)
        if not row.evaluate("r => r.open"):
            row.locator("summary").click()
        for field, text in dict(title="짧은 문자열 검사" if index else "긴 문자열 검사",
                                input=value, output=value, evaluation="문자와 순서를 유지합니다.",
                                hint="길이가 다른 줄도 확인하세요." if index else "문자가 바뀐 곳을 찾으세요.").items():
            row.locator(f"[name={field}]").fill(text)
    get("#expected").fill("0")
    get("[data-step=problem]").click()
    get("#task").fill(task + _example_table(HIDDEN))
    expect(get("#bad")).to_contain_text("비공개 입력과 예상 출력이 함께")
    expect(get("#bad")).to_contain_text("항목 2")
    _public(get("#bad").text_content())
    for selector in ("#approve", "#download", "#student-export"):
        expect(get(selector)).to_be_disabled()
    get("#task").fill(task)
    expect(get("#bad")).to_be_hidden()
    _run(page, "모의 채점 통과")
    expect(get(".trial-metrics strong")).to_have_text(["100점", "0점", "0점"])
    get("#studio-preview").click()
    _public(get("#public").text_content())
    get("#close").click()
    get("#approve").check()
    private = _save(page, "#download", "Autograde-Instructor-Python.zip")
    _verify_download(page, private)
    public = _save(page, "#student-export", "student")
    return private, public


def _installed_lesson(editor, studio, work, materials):
    from playwright.sync_api import sync_playwright
    import check_professor_own_lesson as own

    assert (len(editor), sha256(editor).hexdigest()) == EDITOR
    assert (len(studio), sha256(studio).hexdigest()) == STUDIO
    target = work / "MAKE-LESSON.html"
    with target.open("xb") as out:
        out.write(studio)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser, \
            browser.new_context(locale="ko-KR", offline=True, service_workers="block") as ctx:
        ctx.on("weberror", lambda _: errors.append("script error"))
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        page = ctx.new_page()
        page.goto(target.as_uri())
        _, private, public = own._edit(page, studio, False)
        assert private == materials[0]
        with ZipFile(BytesIO(public)) as z:
            assert z.namelist() == [PAGE]
            html = z.read(PAGE)
            _public(html.decode())
            assert _unpack_page(html)[1] == _unpack_page(materials[2])[1]
        page = ctx.new_page()
        page.goto(target.as_uri())
        long_private, long_public = _long_lesson(page)
        assert not errors and not ctx.cookies()
    print("PASS · installed studio, same teacher ZIP and student lesson, private example blocked", flush=True)
    assert sha256(long_private).hexdigest() == LONG.digest
    assert sha256(long_public).hexdigest() == LONG_STUDENT
    return _long_materials(long_private, long_public)


def _long_materials(long_private, long_public):
    import check_professor_own_lesson as own

    document, _ = own._read_assignment_archive(long_private)
    with ZipFile(BytesIO(long_public)) as z:
        assert z.namelist() == [PAGE]
        html = z.read(PAGE)
    _public(html.decode())
    example, = _unpack_page(html)[1][0]["cases"]
    assert example["input"] == example["output"] == LONG_LINE + "\n"
    return long_private, document, html


def _check_downloads(teacher, folder, document, private):
    with ZipFile(BytesIO(teacher.request(folder + "/starter.zip"))) as archive:
        assert "main.py" in archive.namelist()
        for name in archive.namelist():
            _public(name)
            _public(archive.read(name).decode())
    with ZipFile(BytesIO(teacher.request(folder + "/grading.zip"))) as archive, ZipFile(BytesIO(private)) as original:
        assert json.loads(archive.read("tests.json"))["tests"] == document["tests"]
        for role in ("solution", "negative"):
            with ZipFile(BytesIO(original.read(role + ".zip"))) as expected:
                assert archive.read(role + "/main.py") == expected.read("main.py")


def _student_view(page, endpoint, folder):
    # Include hidden DOM and the decoded API response, not just the visible score.
    result = page.evaluate("""async url => {
        const r = await fetch(url, {mode:"same-origin", redirect:"error", cache:"no-store"});
        if (!r.ok) throw new Error("Student overview HTTP " + r.status);
        return (await r.json()).result;
    }""", endpoint)
    assert result["overview"]["assignments"][0]["practice_zip"]
    _public(json.dumps(result, ensure_ascii=False))
    _public(page.content())
    # Exercise the actual signed-in student context with its own cookies.
    for role in ("grading", "solution", "negative"):
        denied = page.evaluate("""async url => {
            const r = await fetch(url, {mode:"same-origin", cache:"no-store"});
            return r.redirected && new URL(r.url).pathname === "/instructor/login";
        }""", f"{folder}/{role}.zip")
        assert denied, f"Student not redirected to instructor login for {role}"


def _blocked_table(demo, teacher, admin, base, course, assignment):
    """Bypass the browser guard to check the independent server-side rejection."""
    route = f"{base}/assignments/{assignment}/document"
    original = admin.get_assignment_document(course, assignment)
    assert original["revision"] == 0
    csrf = demo["field"](teacher.request(route), "csrf")
    form = dict(csrf=csrf, confirm="yes", revision="0", change_note="입출력 예시 추가",
                content=original["content"] + _example_table(HIDDEN))
    response = teacher.request(route, expected=(400,), form=form).decode()
    alert = response.partition('<div class="notice error" role="alert">')[2].partition("</div>")[0]
    assert "비공개 테스트 입력과 예상 출력이 함께" in alert and "2번 테스트" in alert
    _public(alert)
    assert admin.get_assignment_document(course, assignment) == original
    assert HIDDEN not in teacher.request(route).decode()
    print("PASS · HTTPS rejected short private example pair and preserved the published description", flush=True)


def _long_feedback(text):
    assert "공개 예시 일부 생략 · 입력 421자 / 예상 출력 421자" in text
    for label in ("입력", "예상 출력"):
        assert f"{label}: {LONG_LINE[:400]}..." in text
    assert LONG_LINE[:401] not in text and "첫 차이 1행 410열" in text
    assert "실제 출력 421자 중 첫 차이만 표시합니다." in text
    assert text.count("첫 차이 ") == 1 and "가!" not in text
    _public(text)


def _exercise(demo, teacher, root, web, admin, work, screens, materials, *, extended=False, sample=None):
    course, base, pin = bulk._classroom(demo, teacher)
    if extended:
        editor, studio = bulk.faculty._installed_editor(teacher, root, web, base, screens, has_studio=True)
        long_materials = _installed_lesson(editor, studio, work, materials)
        if sample is not None:
            # The teacher ZIP in the Visit must be exactly the one authored by the
            # installed portal. Only the standalone practice UI differs.
            assert sample[:2] == long_materials[:2]
            bundled_shell, bundled_lesson = _unpack_page(sample[2])
            portal_shell, portal_lesson = _unpack_page(long_materials[2])
            assert bundled_shell != portal_shell and bundled_lesson == portal_lesson
            long_materials = sample
            print("PASS · Visit teacher ZIP identical to portal, enhanced student UI with same public lesson", flush=True)
    _run_class(teacher, root, web, admin, work, screens, course, base, pin, bulk.SEAT, materials, ASSIGNMENT, demo)
    if extended:
        seat = "992006"
        course, base, pin = bulk._classroom(demo, teacher, seat=seat, section="06")
        extra = screens / "long"
        extra.mkdir(mode=0o700)
        _run_class(teacher, root, web, admin, extra, extra, course, base, pin, seat, long_materials, LONG, demo)


def _run_class(teacher, root, web, admin, work, screens, course, base, pin, seat, materials, lesson, demo):
    from playwright.sync_api import expect

    private, document, editor_html = materials
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]+", origin)
    with bulk.classroom._teacher_page(teacher, root, web, base) as owner:
        assignment = bulk._publish(owner, admin, course, origin + base, private, document, screens, lesson=lesson)
        folder = f"{base}/assignments/{assignment}/downloads"
        _check_downloads(teacher, folder, document, private)
        if lesson == LONG:
            _blocked_table(demo, teacher, admin, base, course, assignment)
        bulk._grant_browser(owner, work)
        url = owner.locator("[data-handoff-url]").input_value()
        assert url == f"{origin}/app/student?course_key={course}&assignment={assignment}"
        endpoint = f"{origin}/student/api/course/{course}/assignments/{assignment}"
        attempts, errors = [], []
        if lesson == LONG:
            prefix = b"s = input()\n"
            first, second = prefix + b"print(s[:409] + '!' + s[410:])\n", prefix + b"print(s)\n"
        else:
            prefix = b"a, b = map(int, input().split())\n"
            first, second = prefix + b"print(abs(a + b))\n", prefix + b"print(a + b)\n"
        with owner.context.browser.new_context(locale="ko-KR", service_workers="block") as ctx:
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda r: r.abort())
            ctx.on("weberror", lambda _: errors.append("student script"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            page = ctx.new_page()
            if lesson == LONG and os.getenv("AUTOGRADE_TEST_DARK_REVIEW") == "1":
                page.emulate_media(color_scheme="dark")
            assert not ctx.cookies() and page.goto(url).ok
            bulk._seat_login(page, seat, pin)
            if lesson == LONG and os.getenv("AUTOGRADE_TEST_DARK_REVIEW") == "1":
                expect(page.get_by_role("button", name="밝은 테마")).to_be_visible()
            article = page.locator(f'article[data-score-assignment="{assignment}"]')
            _student_view(page, endpoint, folder)
            for number, (source, score, previous) in enumerate(((first, lesson.partial, None),
                                                                (second, lesson.total, lesson.partial)), 1):
                if number == 2:
                    article.get_by_text("과제로 돌아가기", exact=True).click()
                attempts.append(bulk._submit(page, endpoint, assignment, source, score, previous,
                                             document, editor_html, screens / f"result-{number}.png",
                                             root=root, lesson=lesson, passed=0 if lesson == LONG and number == 1 else 1))
                if lesson == LONG and number == 1:
                    _long_feedback(article.text_content())
                    article.screenshot(path=screens / "feedback.png")
                    print("PASS · public input/output 421 characters, first mismatch 1:410, no private position", flush=True)
                _student_view(page, endpoint, folder)
                print(f"PASS · no private examples or teacher code through attempt {number}", flush=True)
            assert len({record[0] for record, _ in attempts}) == len({record[2] for record, _ in attempts}) == 2
            assert not errors
        owner.bring_to_front()
        assert owner.goto(f"{origin}/app?course_key={course}&assignment_id={assignment}").ok
        row = owner.get_by_test_id("result-row").filter(has_text=seat)
        expect(row.get_by_test_id("current-score")).to_contain_text("100 / 100점")
        expect(row.get_by_test_id("previous-best")).to_contain_text(f"{lesson.partial} / 100점")
        row.locator("xpath=ancestor::table").screenshot(path=screens / "teacher.png")
    for policy in ("latest", "best"):
        bulk.installation._check_grade_files(teacher, course, policy, *attempts[-1], student_key=seat, checker=True)
    print(f"PASS · dashboard latest 100, previous {lesson.partial}, semester CSV and submitted code ZIP", flush=True)


def test_institution_own_lesson(request, isolated_image, monkeypatch, tmp_path):
    option = request.config.getoption
    archive = option("--python-presenter")
    if not archive or not option("--rehearse-institution-install") or option("--python-editor-browser") != "chrome":
        pytest.skip("Requires a pinned workshop and a dedicated fresh Chrome installation rehearsal")
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    pin = _handoff(option("--candidate-sha256"), option("--python-presenter-sha256"))
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(prefix="ag-own-lesson-") as folder:
        materials, sample = _workshop(Path(archive), Path(folder).resolve(), pin)

    def exercise(*args):
        extended = option("--candidate-sha256") in (*OUTPUT_LOCATION.values(), *PUBLIC_REVIEW.values(), *COACHING.values())
        _exercise(*args, materials, extended=extended, sample=sample)

    bulk._fresh_class(request, isolated_image, monkeypatch, tmp_path, exercise)
