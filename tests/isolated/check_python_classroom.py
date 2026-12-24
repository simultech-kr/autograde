"""Drive the portable lecturer trial and the ten ZIPs it actually hands to students in offline Chrome."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from autograde import python_semester as course, python_lab_browser as lab
from check_semester_student_labs import practice, public_only

SOURCE = Path(__file__).resolve().parents[2] / "examples/python-workshop/semester"
sys.path.insert(0, str(SOURCE))
import build_classroom as build
from browser_notices import verify_runtime

SIGNAL = "02-signal"


def extract(folder, template, work):
    # Rebuild from a trusted template, not from a digest shipped with the file.
    html = build.render(template)
    with ZipFile(folder / (build.NAME + ".zip")) as archive:
        assert archive.namelist() == [build.FACULTY]
        assert archive.getinfo(build.FACULTY).file_size == len(html)
        assert archive.read(build.FACULTY) == html == (folder / build.FACULTY).read_bytes()
    file = work / build.FACULTY
    file.write_bytes(html)
    return file.as_uri()


def theater(page, tests):
    get = page.locator
    expect(get("#mode")).to_have_text("강의 화면")
    for selector in ("#solution", "#load"):
        expect(get(selector)).to_be_hidden()
        expect(get(selector)).to_be_disabled()
    expect(get("#results .public")).to_have_count(2)
    expect(get("#results details[data-case]")).to_have_count(0)
    text = get("#results").text_content()
    assert all(t[k] not in text for t in tests if not t["public"]
               for k in ("title", "hint", "evaluation", "input"))
    assert get("#data").count() == 0
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")


def grade(page, points, previous):
    get = page.locator
    get("#run").click()
    expect(get("#score")).to_have_attribute("data-score", str(points), timeout=20000)
    expect(get("#best")).to_have_attribute("data-best", str(previous))
    expect(get("#run")).to_be_enabled()
    expect(get("iframe")).to_have_count(0)


def handout(page, key, trusted, work):
    with page.expect_download() as result:
        page.locator("#download").click()
    name = build.student_filename(key)
    assert result.value.suggested_filename == name
    raw = result.value.path().read_bytes()
    with ZipFile(BytesIO(raw)) as archive:
        assert archive.namelist() == [lab.PAGE]
        source = archive.read(lab.PAGE)
    public = public_only(key, course.lesson(key))
    expected = lab._render_zip(trusted, public)
    with ZipFile(BytesIO(expected)) as original:
        old = original.read(lab.PAGE)
    tag = b'<script type="application/json" id="data">'
    def split(html):
        head, body = html.split(tag)
        data, tail = body.split(b"</script>", 1)
        return head, json.loads(data), tail
    before, payload, after = split(source)
    head, checked, tail = split(old)
    verify_runtime(payload)
    assert len(payload["notices"]) == 14
    assert before == head and after == tail
    # Only the notice supplement differs from our independent, public-only rendering.
    assert dict(payload, notices=payload["notices"][:9]) == checked
    path = work / name
    path.write_bytes(raw)
    (work / key).mkdir()
    (work / key / lab.PAGE).write_bytes(source)
    return public


def student(context, key, work, public):
    page = context.new_page()
    page.goto((work / key / lab.PAGE).as_uri())
    material = course.lesson(key)
    get = page.locator
    get("#guide").click()
    expect(get("#body details h3")).to_have_count(14)
    page.keyboard.press("Escape")
    practice(page, public, material["negative.py"])
    if key == SIGNAL:
        synthetic = "# local rehearsal only\n" + material["negative.py"]
        get("#source").fill(synthetic)
        get("#export").click()
        with page.expect_download() as saved:
            get("#modal .solid").click()
        assert saved.value.suggested_filename == "main.py"
        saved.value.save_as(work / "main.py")
        assert (work / "main.py").read_bytes() == synthetic.encode()
    page.close()


def inspect_modes(page, key):
    get = page.locator
    material = course.lesson(key)
    tests = material["tests.json"]["tests"]
    grade(page, material["tests.json"]["negative_score"], "")
    theater(page, tests)
    get("#switch").click()
    expect(get("#stay")).to_be_focused()
    get("#stay").press("Enter")
    theater(page, tests)
    get("#switch").click()
    get("#enter").click()
    expect(get("#mode")).to_have_text("검토 중")
    expect(get("#results details[data-case]")).to_have_count(5)
    assert any(not t["public"] and t["hint"] in get("#results").text_content() for t in tests)
    get("#solution").click()
    expect(get("#code")).to_have_value(material["solution.py"])
    grade(page, 100, material["tests.json"]["negative_score"])
    expect(get("#results .change")).to_contain_text("직전 대비 +")
    page.keyboard.press("Escape")
    theater(page, tests)
    expect(get("#code")).to_have_value(material["negative.py"])
    expect(get("#score")).to_have_attribute("data-score", str(material["tests.json"]["negative_score"]))
    expect(get("#best")).to_have_attribute("data-best", "")


def screenshot(page, screens, label):
    for width, theme in ((1366, "light"), (768, "dark"), (390, "dark"), (320, "light")):
        page.set_viewport_size({"width": width, "height": 890})
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.evaluate("document.querySelector('#lines').clientHeight===document.querySelector('#code').clientHeight")
        page.screenshot(path=screens / f"{label}-{width}.png", full_page=True)
    page.set_viewport_size({"width": 1366, "height": 890})
    page.emulate_media(color_scheme="light")


def verify_import(page, work, screens):
    get = page.locator
    material = course.lesson(SIGNAL)
    initial = material["negative.py"]
    tests = material["tests.json"]["tests"]
    screenshot(page, screens, "projector")
    get("#switch").click()
    get("#enter").click()
    get("#load").click()
    for name, content in [("empty.py", b""), ("wrong.txt", b"x"), ("invalid.py", b"\xff"), ("huge.py", b"a"*96001),
                          ("control.py", b"print(1)\0"), ("long.py", b"1"*24001)]:
        get("#source-file").set_input_files({"name":name,"mimeType":"text/plain","buffer":content})
        expect(get("#file-status")).to_contain_text("확인한 뒤" if name in ("invalid.py","control.py","long.py") else "선택하세요")
        expect(get("#apply")).to_be_disabled()
        expect(get("#sample")).to_be_hidden()
    get("#source-file").set_input_files(work / "main.py")
    content = (work / "main.py").read_text()
    expect(get("#sample")).to_have_text(content)
    expect(get("#code")).to_have_value(initial)
    get("#apply").click()
    expect(get("#code")).to_have_value(content)
    expect(get("iframe")).to_have_count(0)
    expect(get("#score")).to_have_attribute("data-score", "")
    get("#undo").click()
    expect(get("#code")).to_have_value(initial)
    get("#load").click()
    get("#source-file").set_input_files(work / "main.py")
    expect(get("#apply")).to_be_enabled()
    get("#apply").click()
    grade(page, 60, 60)
    assert len(get(".failed[open]").all()) == 1
    page.emulate_media(media="print")
    expect(get("main")).to_be_hidden()
    page.emulate_media(media="screen")
    get("#switch").click()
    expect(get("#code")).to_have_value(initial)
    get("#code").press("ControlOrMeta+z")
    expect(get("#code")).to_have_value(initial)
    assert "local rehearsal only" not in get("body").text_content()
    assert get("#source-file").input_value() == ""
    theater(page, tests)

    # Correct the missing reset without opening the instructor's solution.
    corrected = initial.replace("    return best","        else:\n            current = 0\n    return best")
    assert corrected != initial
    get("#code").fill(corrected)
    grade(page, 100, 60)
    screenshot(page, screens, "corrected")
    with page.expect_download() as result:
        get("#download").click()
    assert result.value.path().read_bytes() == (work / build.student_filename(SIGNAL)).read_bytes()
    theater(page, tests)
    page.set_viewport_size({"width": 390, "height": 820})
    get("#code").fill(initial)
    grade(page, 60, 100)
    expect(get("#review")).to_be_in_viewport()
    get("#return-code").click()
    expect(get("#code")).to_be_in_viewport()
    get("#switch").click()
    get("#enter").click()
    get("#code").fill("while True: pass")
    get("#run").click()
    expect(get("#stop")).to_be_visible()
    get("#switch").click()
    expect(get("iframe")).to_have_count(0)
    theater(page, tests)
    expect(get("#code")).to_have_value(initial)
    expect(get("#best")).to_have_text("100점")
    page.once("dialog", lambda dialog: dialog.accept())
    get("#clear-all").click()
    expect(get("#score")).to_have_attribute("data-score", "")
    expect(get("#best")).to_have_attribute("data-best", "")
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def verify_delivery(context, folder, work):
    sys.path.insert(0, str(SOURCE.parents[2] / "scripts"))
    import package_python_classroom as package
    from test_delivery_signature_browser import _file, _temporary_signatures

    assert package.check(folder)["artifacts"] == 13
    raw = (folder / "verification" / "delivery.json").read_bytes()
    rows = json.loads(raw)["artifacts"]
    fingerprint, signatures = _temporary_signatures(raw)
    page = context.new_page()
    page.goto((folder / "verification" / "VERIFY.html").as_uri())
    get = page.locator
    def verify(row, role, namespace, expected):
        path = folder / row["audience"] / row["name"]
        if row["audience"] == "student":
            assert path.read_bytes() == (work / row["name"]).read_bytes()
        get("#audience").select_option(role)
        get("#fingerprint").fill(fingerprint)
        get("#signature").set_input_files(_file("delivery.json.sig",signatures[namespace]))
        get("#artifact").set_input_files(path)
        get("#verify").click()
        expect(get("#result")).to_have_attribute("data-state", expected, timeout=15000)

    verify(rows[0], "student", "evaluation", "failure")
    verify(rows[2], "student", "practice", "failure")
    for row in rows:
        verify(row, row["audience"], "evaluation", "success")
    page.close()
    print("13 artifacts · 10 matching student downloads · temporary signatures only")


def run(folder, template, screens, delivery=None):
    screens.mkdir(mode=0o700)
    errors = []
    with TemporaryDirectory() as tmp, sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        work = Path(tmp)
        uri = extract(folder, template, work)
        trusted = lab.read_template(template, packaged=True)
        context = browser.new_context(locale="ko-KR", offline=True, viewport={"width":1366,"height":890})
        context.set_default_timeout(6500)
        context.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        context.on("weberror", lambda event: errors.append(str(event.error)))
        page = context.new_page()
        page.goto(uri+"#unknown")
        expect(page.locator("#banner")).to_contain_text("찾지 못해")
        expect(page.locator("#lesson")).to_have_value(SIGNAL)
        page.goto(uri+"?demo#10-summary")
        expect(page.locator("#lesson")).to_have_value("10-summary")
        expect(page.locator("#credits h3")).to_have_count(14)
        for key in (SIGNAL, *(k for k in course.STEPS if k != SIGNAL)):
            page.locator("#lesson").select_option(key)
            theater(page, course.lesson(key)["tests.json"]["tests"])
            public = handout(page, key, trusted, work)
            inspect_modes(page, key)
            student(context, key, work, public)
            assert not errors, errors
            print(key, "public, private, handout, practice OK",flush=True)
        page.locator("#lesson").select_option(SIGNAL)
        verify_import(page, work, screens)
        page.reload()
        expect(page.locator("#mode")).to_have_text("강의 화면")
        expect(page.locator("#score")).to_have_attribute("data-score", "")
        if delivery:
            verify_delivery(context,delivery.absolute(),work)
        assert not errors, errors
        print(json.dumps(dict(browser=browser.version, verified_zips=10, scoring=[60,100,60], previous=[None,60,100],
                              public_cases=20, private_cases=30, external_requests=0, demo_import=True,
                              sha256=sha256((folder/(build.NAME+".zip")).read_bytes()).hexdigest())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--template", required=True, type=Path)
    parser.add_argument("--screens", required=True, type=Path)
    parser.add_argument("--delivery", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    run(args.folder, args.template, args.screens, args.delivery)
