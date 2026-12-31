"""Check the extracted professor demo in offline Chrome, with synthetic data only."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "src/autograde/workshops/python_bicycle/instructor"


def integrity(root):
    with ZipFile(root.with_suffix(".zip")) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
        for name in archive.namelist():
            assert archive.read(name) == (root / name).read_bytes()
    sums = (root / "SHA256SUMS").read_text().splitlines()
    assert len(sums) == len(archive.namelist()) - 1
    for line in sums:
        digest, name = line.split("  ")
        assert sha256((root / name).read_bytes()).hexdigest() == digest
    report = json.loads((root / "notices/browser.json").read_bytes())
    assert len(report["copies"]) == 6 and len(report["assets"]) == 5
    assert len(report["notices"]) == 14 and report["license_review_complete"] is False
    for item in report["copies"] + report["notices"]:
        assert sha256((root / item["path"]).read_bytes()).hexdigest() == item["sha256"]
    for item in report["copies"]:
        assert item["embedded_notices"] + len(item["additional_notices"]) == 14
        if item["path"].startswith("faculty/"):
            assert not item["additional_notices"]


def click(page, tab):
    page.locator(f'nav a[href="#{tab}"]').press("Enter")
    expect(page.locator('nav [aria-current="page"]')).to_have_attribute("href", "#" + tab)
    expect(page.locator("#" + tab)).to_be_visible()


def fits(page):
    for frame in page.frames:
        if frame is not page.main_frame and not frame.frame_element().is_visible():
            continue
        assert frame.evaluate("document.documentElement.scrollWidth <= window.innerWidth+1"), frame.name or frame.url


def saved(page, link):
    before = page.url
    with page.expect_download() as event:
        link.press("Enter")
    file = event.value
    data = file.path().read_bytes()
    assert page.url == before and data
    file.delete()
    return file.suggested_filename, data


def downloads(page, root):
    with_results = set()
    for link in page.locator('#share a[download]').all():
        name = link.get_attribute("href")
        if name.endswith("Instructor.zip"):
            page.locator("#share details").last.locator("summary").click()
        filename, raw = saved(page, link)
        assert filename == Path(name).name and raw == (root / name).read_bytes()
        if "student/" in name:
            with ZipFile(BytesIO(raw)) as student:
                page_name, = student.namelist()
                assert page_name.endswith(".html")
                assert b"correctedDemo" not in student.read(page_name)
        with_results.add(filename)
    assert with_results == {"Autograde-Cafe.zip", "Autograde-Bicycle.zip", "Instructor.zip"}


def distribution(page, editor, title, corrected):
    editor.locator("#studio-preview").click()
    expect(editor.locator("#sample")).to_be_visible()
    editor.locator("#close").click()
    expect(editor.locator("#student-export")).to_be_disabled()
    editor.locator("#approve").check()
    name, private = saved(page, editor.locator("#download"))
    assert name.startswith("Autograde-Instructor-")
    with ZipFile(BytesIO(private)) as archive:
        assert {"solution.zip", "negative.zip", "grading.zip"} <= set(archive.namelist())
        tests = json.loads(archive.read("document.json"))["tests"]
        hidden = [case["title"] for case in tests if not case["public"]]
        assert len(hidden) == 2
    name, public = saved(page, editor.locator("#student-export"))
    assert name.startswith("Autograde-Student-")
    with ZipFile(BytesIO(public)) as archive:
        html, = archive.namelist()
        assert html.endswith(".html")
        raw = archive.read(html).decode()
    lesson, = json.loads(raw.split('id="data">', 1)[1].split('</script>', 1)[0])["lessons"]
    assert lesson["title"] == title and len(lesson["cases"]) == 3
    assert not any(key in lesson for key in ("solution", "tests", "negative"))
    assert all(key not in raw for key in hidden) and "correctedDemo" not in raw
    assert corrected.strip() not in json.dumps(lesson, ensure_ascii=False).replace("\\n", "\n")
    with TemporaryDirectory() as folder:
        copy = Path(folder) / "lesson.html"
        copy.write_text(raw)
        student = page.context.new_page()
        errors = []
        student.on("pageerror", lambda error: errors.append(str(error)[:100]))
        student.on("request", lambda request: errors.append("outside request") if
                   not request.url.startswith((copy.resolve().as_uri(), "data:", "blob:")) else None)
        student.goto(copy.resolve().as_uri())
        expect(student.locator("#source")).to_have_value(lesson["starter"])
        assert student.locator("#tip").count() == 0
        student.locator("#source").fill(corrected)
        student.locator("#run").click()
        expect(student.locator("#count")).to_have_text("3 / 3 통과", timeout=45000)
        assert not errors, errors
        student.close()


def activities(page, root, shots):
    first = (SAMPLE / "partial.py").read_text()
    corrected = (SAMPLE / "solution.py").read_text()
    lab = page.frame_locator("#practice")
    source = lab.locator("#source")
    expect(source).to_have_value(first)
    lab.locator("#run").click()
    expect(lab.locator("#count")).to_have_text("2 / 3 통과", timeout=45000)
    expect(lab.locator("#feedback")).to_contain_text("무료 30분을 빼면 1분이 남습니다")
    for name, result in (("given", "31"), ("expected", "500"), ("actual", "0")):
        expect(lab.locator("#" + name)).to_have_text(result)
    page.screenshot(path=shots / "first.png")
    lab.locator("#inline-hint").press("Enter")
    lab.get_by_role("button", name="수정 예시로 다시 실행").click()
    expect(lab.locator("#count")).to_have_text("3 / 3 통과", timeout=45000)
    expect(source).to_have_value(corrected)
    expect(lab.locator("#given")).to_have_text("31")
    expect(lab.locator("#actual")).to_have_text("500")
    page.screenshot(path=shots / "corrected.png")
    lab.locator("#export").click()
    expect(lab.locator("#modal")).to_contain_text("공용 PC")
    assert saved(page, lab.get_by_role("button", name="파일 저장", exact=True)) == ("main.py", corrected.encode())
    source.fill(first + "\n# keep my code\n")
    assert not lab.locator("#inline-hint").is_visible()
    lab.locator("#tip").click()
    assert lab.get_by_role("button", name="수정 예시로 다시 실행").count() == 0
    lab.get_by_role("button", name="직접 수정", exact=True).click()
    click(page, "results")
    for index, text in enumerate(("첫 제출 60점", "이번 점수 100점 · 이전 최고 60점", "이번 점수 60점 · 이전 최고 100점")):
        expect(page.locator("#metric")).to_have_text(text)
        assert page.locator("#capture").evaluate("async img=>{await img.decode();return img.naturalWidth>0}")
        if index < 2:
            page.locator("#advance").press("Enter")
    page.screenshot(path=shots / "results.png")
    for control in page.locator("#enlarge,[data-photo]").all():
        control.press("Enter")
        expect(page.locator("#photo")).to_be_visible()
        assert page.locator("#photo img").evaluate("async img=>{await img.decode();return img.naturalWidth>0}")
        page.locator("#zoom").press("Enter")
        expect(page.locator("#zoom")).to_have_text("화면에 맞추기")
        page.keyboard.press("Escape")
        expect(page.locator("#photo")).to_be_hidden()
        expect(control).to_be_focused()
    page.locator('[href="#steps"]').click()
    expect(page.frame_locator("#steps").locator("h1")).to_contain_text("다음 제출")
    page.locator("#return button").press("Enter")
    expect(page.locator("#metric")).to_contain_text("이전 최고 100점")
    click(page, "studio")
    editor = page.frame_locator("#studio")
    expect(editor.locator("#preset")).to_have_value("bicycle")
    expect(editor.locator("#preset option")).to_have_count(13)
    editor.locator("#title").fill("실습을 오가도 남는 과제")
    click(page, "practice")
    expect(source).to_have_value(first + "\n# keep my code\n")
    click(page, "studio")
    expect(editor.locator("#title")).to_have_value("실습을 오가도 남는 과제")
    editor.locator("#studio-check").click()
    editor.locator("#studio-start").click()
    expect(editor.locator("#studio-preview")).to_be_visible(timeout=75000)
    page.screenshot(path=shots / "studio.png")
    distribution(page, editor, "실습을 오가도 남는 과제", corrected)
    editor.locator("#title").fill("검증 후 다시 편집")
    expect(editor.locator("#student-export")).to_be_disabled()
    expect(editor.locator("#approve")).not_to_be_checked()
    editor.locator("#draft-save").click()
    password = secrets.token_urlsafe(20)
    editor.locator("#draft-password").fill(password)
    editor.locator("#draft-repeat").fill(password)
    filename, raw = saved(page, editor.locator("#draft-submit"))
    assert filename.endswith(".agdraft") and password.encode() not in raw
    click(page, "share")
    downloads(page, root)
    click(page, "operations")
    expect(page.locator("#operations")).to_contain_text("채점기 수정 후")
    expect(page.locator("#operations")).to_contain_text("재제출은 최대 15.6초")
    expect(page.locator("#operations")).to_contain_text("재제출은 최대 337.2초")
    page.locator("#operations details", has=page.locator('[href="#review"]')).locator("summary").click()
    page.screenshot(path=shots / "operations.png")
    page.locator("#notices > summary").click()
    entries = page.locator("#notices details")
    expect(entries).to_have_count(14)
    entries.last.locator("summary").press("Enter")
    expect(entries.last.locator("pre")).to_be_visible()
    for target in ("field", "review"):
        page.locator('[href="#' + target + '"]').click()
        expect(page.frame_locator("#" + target).locator("h1").first).to_be_visible()
        page.locator("#return button").click()
        expect(page.locator("#operations")).to_be_visible()
    click(page, "practice")
    expect(source).to_have_value(first + "\n# keep my code\n")
    lab.locator("#clear").click()
    lab.get_by_role("button", name="전체 초기화").press("Enter")
    expect(source).to_have_value(first)
    expect(lab.locator("#count")).to_be_empty()
    return 7


def verify(root, shots):
    integrity(root)
    home = (root / "START.html").as_uri()
    issues = []
    visits = 0
    shots.mkdir()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for theme in ("light", "dark"):
            context = browser.new_context(offline=True, color_scheme=theme,
                                          viewport={"width": 1366, "height": 860})
            page = context.new_page()
            page.set_default_timeout(8000)
            page.on("pageerror", lambda exc: issues.append(str(exc)[:160]))
            page.on("console", lambda msg: issues.append(msg.text[:160]) if msg.type == "error" else None)
            page.on("request", lambda req: issues.append("external request") if not req.url.startswith(
                (root.as_uri() + "/", "blob:", "data:")) else None)
            page.goto(home)
            if theme == "light":
                n = activities(page, root, shots)
            for w in (320, 375, 768, 1366):
                page.set_viewport_size({"width": w, "height": 820})
                for key in ("practice", "studio", "share", "results", "operations"):
                    click(page, key)
                    if key in ("practice", "studio"):
                        expect(page.frame_locator("#" + key).locator("h1").first).to_be_visible()
                    fits(page)
                    if w in (375, 1366) and key in ("practice", "share"):
                        page.screenshot(path=shots / f"{key}-{theme}-{w}.png")
                    visits += 1
            assert not issues, issues
            context.close()
        version = browser.version
        browser.close()
    print(json.dumps(dict(offline=True, chrome=version, downloads=n, visits=visits,
                          public_cases=[2, 3], switched_editors=True, studio_preview=True)))


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
