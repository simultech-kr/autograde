"""One published lesson from the instructor's web UI through offline practice to real grading."""
import base64
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import shutil
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
PAGE = "Autograde-Python-Lab.html"
PRESET = "python-02-signal"
NOTE = "교수자 설명 변경 이력 식별 문구"
PREVIOUS_COURSE_SHELL = bytes.fromhex("560c076de7dad22c810c649193175e8ae9eee8f521db68dbd55c9094868f8b3c")
COURSE_SHELL = bytes.fromhex("ef796a6d58bcf6bc40a44512e74ebee8bb02bfd03b798c244560e31794295270")
LEGACY_SHELL = bytes.fromhex("a580d57ac9ba0d1cec7513d0fe4a0b7b40d2b7494f510e0620ddac09ee5372e7")


def _expected_course_shell(provider):
    """Match exactly one reviewed shell to the source of the installed release, including rollbacks."""
    if b"_EDITOR_PENDING" in provider:
        return COURSE_SHELL
    if b"_LEARNER_SAVE" in provider:
        return bytes.fromhex("b8ced914b07efc8f7672533703ab2596c6dbc6c4380f0822bf3fd9cb5ae6c2e0")
    if b"_DRAFT_SAFEGUARDS" in provider:
        return bytes.fromhex("604cec930bd1f655054854e5257c59e5aa322160353200713f845f1bb7c006ef")
    if b"_INDEPENDENT_EXAMPLES" in provider:
        return bytes.fromhex("4f9f70e9b2f552100b1aa7a7216110a61dcbe95cebb84a00f8ccb5f5a6c6fb26")
    return PREVIOUS_COURSE_SHELL


def _stock_lab(tmp_path):
    path = os.getenv("AUTOGRADE_PYTHON_LAB_HTML")
    if path:
        return Path(path)
    builder = runpy.run_path(str(ROOT / "examples/python-workshop/browser/build_lab.py"))
    cache = builder["OUTPUT"] / "runtime"
    if not cache.is_dir():
        pytest.skip("Run browser/build_lab.py --download or set AUTOGRADE_PYTHON_LAB_HTML")
    return builder["build"](tmp_path / "stock", cache)


def _expected_lesson(workshop):
    doc = workshop["document"]
    with ZipFile(io.BytesIO(workshop["starter"])) as starter:
        code = starter.read("main.py").decode()
    extra = '\n\n수정 안내 · 70 ≤ 값 ≤ 100\n이 문자열을 출력하지 마세요. </script><b id="not-markup">예시</b>'
    return dict(id="assigned", topic="수업 과제", title=doc["title"], task=doc["description"] + extra,
                starter=code, cases=[dict(name=test["title"], input=test["input"], output=test["output"])
                                     for test in doc["tests"] if test["public"] and test.get("practice")])


def _unpack_page(html):
    # Account for every byte outside the single public lesson, including CSP, worker and licenses.
    marker = b'<script type="application/json" id="data">{"lessons":'
    start = html.index(marker) + len(marker)
    end = html.index(b',"worker":', start)
    digest = sha256(memoryview(html)[:start])
    digest.update(memoryview(html)[end:])
    return digest.digest(), json.loads(html[start:end])


def _take_download(page, detail, stock, installed, lesson, tmp_path):
    from playwright.sync_api import expect

    url = detail + "/downloads/practice.zip"
    link = page.get_by_test_id("practice-download")
    assert page.goto(detail).ok
    expect(link).to_have_count(0)
    assert page.request.get(url).status == 503
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(stock, installed)
    page.get_by_role("link", name="설명 수정·이력", exact=True).click()
    page.locator("#content").fill(lesson["task"])
    page.locator("input[name=change_note]").fill(NOTE)
    page.locator("input[name=confirm]").check()
    page.get_by_role("button", name="설명 새 버전 저장").click()
    expect(page.get_by_text("설명 버전 1 저장 완료")).to_be_visible()
    page.get_by_role("link", name="과제 운영 화면으로").click()
    expect(link).to_be_visible()
    assert link.evaluate("a=>a.href") == url
    for width, scheme in [(375, "dark"), (1280, "light")]:
        page.set_viewport_size({"width": width, "height": 920})
        page.emulate_media(color_scheme=scheme)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        panel = page.locator("#offline-practice")
        assert panel.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        panel.screenshot(path=tmp_path / f"practice-download-{width}.png")
    with page.expect_download() as event:
        link.click()
    # Chromium hands an <a download> directly to its download manager. Verify
    # the transport headers and repeatability separately using the same session.
    response = page.request.get(url)
    assert response.ok and sha256(response.body()).digest() == sha256(event.value.path().read_bytes()).digest()
    headers = response.headers
    response.dispose()
    assert headers["content-type"] == "application/zip" and headers["content-disposition"].startswith("attachment;")
    assert headers["cache-control"] == "no-store" and headers["x-content-type-options"] == "nosniff"
    assert event.value.url == url and lesson["title"] in event.value.suggested_filename
    assert event.value.suggested_filename.endswith(".zip")
    with ZipFile(event.value.path()) as archive:
        assert archive.namelist() == [PAGE]
        html = archive.read(PAGE)
    assert NOTE.encode() not in html
    assert b'<b id="not-markup">' not in html
    shell, lessons = _unpack_page(html)
    assert _unpack_page(stock.read_bytes())[0] == LEGACY_SHELL and shell == COURSE_SHELL
    assert lessons == [lesson]
    target = tmp_path / PAGE
    target.write_bytes(html)
    return target


def _practice(browser, path, lesson):
    from playwright.sync_api import expect

    url = path.resolve().as_uri()
    errors = []
    with browser.new_context(offline=True, locale="ko-KR", service_workers="block") as context:
        context.on("request", lambda r: errors.append("unexpected network request")
                   if r.url != url and not r.url.startswith("blob:") else None)
        context.on("weberror", lambda _: errors.append("script error"))
        page = context.new_page()
        page.goto(url)
        ui = page.locator
        assert not page.evaluate("navigator.onLine")
        expect(ui("#title")).to_have_text(lesson["title"])
        ui("#guide").click()
        page.get_by_text("실행 환경과 오픈소스 고지", exact=True).click()
        credits = ui("#body details")
        expect(credits.locator("h3")).to_have_count(14)
        expect(credits.locator("pre")).to_have_count(14)
        titles = credits.locator("h3").all_text_contents()
        assert len(set(titles)) == 14
        assert [t.partition(" ")[0] for t in titles[-5:]] == ["bzip2", "HACL*", "KaRaMeL", "CPython", "BLAKE2"]
        expect(credits.locator("pre").last).to_be_visible()
        page.keyboard.press("Escape")
        expect(ui("#task")).to_contain_text("실습용 수신기")
        expect(ui("#task strong")).to_have_text("70 이상")
        expect(ui("#task")).not_to_contain_text(lesson["title"])
        ui("#rules").click()
        expect(ui("#body .problem h3").first).to_have_text("입력")
        expect(ui("#body .problem li").first).to_contain_text("기록의 개수")
        ui("#body .problem summary").click()
        assert ui("#body .problem details pre").text_content() == lesson["task"]
        expect(ui("#not-markup")).to_have_count(0)
        page.keyboard.press("Escape")
        expect(ui("#source")).to_have_value(lesson["starter"])
        expect(ui("#cases button")).to_have_count(2)
        expect(ui("#count")).to_be_empty()
        ui("#run").click()
        expect(ui("#count")).to_have_text("0 / 2 통과", timeout=20_000)
        answer = ("n = int(input())\n"
                  "longest = streak = 0\n"
                  "for value in map(int, input().split()):\n"
                  "    if value >= 70:\n"
                  "        streak += 1\n"
                  "        longest = max(longest, streak)\n"
                  "    else:\n"
                  "        streak = 0\n"
                  "print(longest)\n")
        ui("#source").fill(answer)
        ui("#run").click()
        expect(ui("#count")).to_have_text("2 / 2 통과", timeout=20_000)
        page.screenshot(path=path.parent / "student-offline-practice.png", full_page=True)
        for index, case in enumerate(lesson["cases"]):
            ui("#cases button").nth(index).click()
            expect(ui("#case-title")).to_have_text(case["name"])
            assert ui("#given").text_content() == case["input"]
            assert ui("#expected").text_content() == ui("#actual").text_content() == case["output"]
        ui("#export").click()
        with page.expect_download() as event:
            ui("#modal .solid").click()
        assert event.value.suggested_filename == "main.py"
        saved = event.value.path().read_bytes()
        assert saved == answer.encode() and not errors
        return saved


def test_python_lesson_export(request, isolated_image, isolated_runtime, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import expect, sync_playwright

    stock = _stock_lab(tmp_path)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    lesson = _expected_lesson(demo["build_workshop"](PRESET))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        web, api, key, password, pins, admin, bundles = session
        auth = "Basic " + base64.b64encode(("instructor:" + password).encode()).decode()
        base = f"/courses/{key}/instructor"
        assignment = demo["publish"](demo["Browser"](web, auth), base, key, admin, preset=PRESET)
        origin = web.public_base_url
        detail = origin + base + "/assignments/" + assignment
        url = detail + "/downloads/practice.zip"
        installed = admin.paths.root / "python-lab" / PAGE
        with pw.chromium.launch(channel=channel) as browser:
            page = browser.new_page(locale="ko-KR", service_workers="block",
                                    http_credentials=dict(origin=origin, username="instructor", password=password))
            target = _take_download(page, detail, stock, installed, lesson, tmp_path)
            with browser.new_context() as anonymous:
                assert anonymous.request.get(url).status == 401
            # Replacing a previously cached runtime must invalidate the download immediately.
            with installed.open("r+b") as stream:
                stream.write(b"!")
            assert page.request.get(url).status == 503
            shutil.copyfile(stock, installed)
            saved = _practice(browser, target, lesson)
            client = demo["connect"](web, api, key, "990003", pins["990003"], assignment,
                                     starter_source=lesson["starter"].encode())
            try:
                _, result = demo["submit"](client, assignment, bundles, saved)
                assert result["score"] == result["max_score"] == 100
            finally:
                client.request("/v1/sessions/current", method="DELETE", expected=(204,))
            admin.archive_release(key, assignment)
            assert page.reload().ok
            expect(page.get_by_test_id("practice-download")).to_have_count(0)
            assert page.request.get(url).status == 404
