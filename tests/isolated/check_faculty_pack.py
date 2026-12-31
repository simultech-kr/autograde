"""Check an independently pinned faculty ZIP in offline desktop Chrome, including custom authoring."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
try:
    from check_faculty_start import feedback, scores
    from test_faculty_studio import _run, _save, _student, _verify_download
    from scripts import build_python_rehearsal as rehearsal
finally:
    del sys.path[:2]


NAME = "Autograde-Python-Faculty-R10.49.25.zip"
POINTS_NAME = "Autograde-Python-Faculty-R10.49.27.zip"
PRIVATE = "bicycle-120/instructor-only/Autograde-Instructor-Python.zip"
PUBLIC = "bicycle-120/student/Autograde-Python-Lab.zip"
DOWNLOADS = {PRIVATE, PUBLIC, "Browser-Notices.zip"}
SCREENS = {"practice.html", "MAKE-LESSON.html", "scores.html", "feedback.html", "opening.html", "walkthrough.html"}
FILES = SCREENS | DOWNLOADS | {"START.html", "00-START-HERE.txt", "SHA256SUMS"}


def unpack(path, expected, root):
    """Read once, verify before ZIP parsing, and materialize only regular files from the allowlist."""
    path = path.absolute()
    if (not re.fullmatch("[a-f0-9]{64}", expected) or path.name not in (NAME, POINTS_NAME) or path.resolve() != path
            or not path.is_file() or not 0 < path.stat().st_size <= 40 << 20):
        raise ValueError("Use the original faculty ZIP and an independent SHA-256")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Faculty ZIP does not match its supplied SHA-256")
    with ZipFile(BytesIO(raw)) as archive:
        if (sorted(archive.namelist()) != sorted(FILES)
                or sum(i.file_size for i in archive.infolist()) > 72 << 20
                or any(i.filename != i.orig_filename or stat.S_IFMT(i.external_attr >> 16) not in (0, stat.S_IFREG)
                       or not 0 < i.file_size <= 21 << 20 for i in archive.infolist())):
            raise ValueError("Unexpected files, types or lengths in faculty ZIP")
        files = {key: archive.read(key) for key in FILES}
    sums = "".join(f"{sha256(files[key]).hexdigest()}  {key}\n" for key in sorted(FILES - {"SHA256SUMS"}))
    if sums.encode() != files["SHA256SUMS"]:
        raise ValueError("Faculty package member digests differ")
    with ZipFile(BytesIO(files["Browser-Notices.zip"])) as credits, ZipFile(BytesIO(files[PUBLIC])) as student:
        inventory = json.loads(credits.read("inventory.json"))
        assert inventory["distribution"] == path.name
        assert inventory["release"] == ("R10.49.27" if path.name == POINTS_NAME else "R10.49.25")
        if path.name == POINTS_NAME:
            assert sha256(files["MAKE-LESSON.html"]).hexdigest() == "705e8b818d8541c2a4399636d81049d145a91584a41c62839cece5e60eb5691d"
        assert len(inventory["notices"]) == 14 and len(inventory["components"]) == 5
        assert not inventory["publisher_verified"] and not inventory["production_approved"]
        for item in inventory["notices"]:
            assert sha256(credits.read(item["path"])).hexdigest() == item["sha256"]
        assert student.namelist() == ["Autograde-Python-Lab.html"]
        screen, = student.infolist()
        assert 0 < screen.file_size < 20 << 20
        assert {r["location"]: r["page_sha256"] for r in inventory["pages"]} == {
            "practice.html": sha256(files["practice.html"]).hexdigest(),
            "MAKE-LESSON.html": sha256(files["MAKE-LESSON.html"]).hexdigest(),
            f"{PUBLIC}!/{screen.filename}": sha256(student.read(screen)).hexdigest()}
    for name, data in files.items():
        dest = root / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        with dest.open("xb") as output:
            output.write(data)


def dimensions(page):
    for width in (320, 768, 1366):
        page.set_viewport_size(dict(width=width, height=860))
        page.emulate_media(color_scheme="dark" if width == 320 else "light")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (page.url, width)


def check_handoff(page, root, archive):
    choose = page.locator("#check-file")
    status = page.locator("#result")
    if not choose.is_visible():
        page.locator("#delivery > summary").click()
    expect(choose).to_be_visible()
    public = (root / PUBLIC).read_bytes()
    modified = public[:-1] + bytes([public[-1] ^ 1])
    good = dict(name="실습 파일 복사본.zip", mimeType="application/zip", buffer=public)
    choose.set_input_files(good)
    expect(status).to_have_attribute("data-ok", "true")
    expect(status).to_be_visible()
    expect(status).to_contain_text("공개 예제 3개")
    choose.set_input_files(dict(name=Path(PUBLIC).name, mimeType="application/zip", buffer=modified))
    expect(status).to_have_attribute("data-ok", "false")
    expect(status).to_contain_text("원본과 다릅니다")
    choose.set_input_files(root / PRIVATE)
    expect(status).to_have_attribute("data-ok", "false")
    expect(status).to_contain_text("교수자용 ZIP")
    choose.set_input_files(archive)
    expect(status).to_have_attribute("data-ok", "false")
    expect(status).to_contain_text("원본과 다릅니다")
    choose.set_input_files(good)
    expect(status).to_have_attribute("data-ok", "true")
    choose.dispatch_event("cancel")
    assert status.get_attribute("data-ok") is None and not choose.input_value()
    # A previously chosen valid archive must not supersede a later rejected choice.
    page.evaluate("""() => {
      const read = File.prototype.arrayBuffer;
      File.prototype.arrayBuffer = async function () {
        File.prototype.arrayBuffer = read;
        await new Promise(resolve => { window.releaseRead = resolve; });
        return read.call(this);
      };
      const hash = crypto.subtle.digest.bind(crypto.subtle);
      window.completed = new Promise(resolve => {
        crypto.subtle.digest = async (...args) => {
          const digest = await hash(...args);
          setTimeout(resolve, 0);
          return digest;
        };
      });
    }""")
    choose.set_input_files(good)
    assert page.evaluate("typeof window.releaseRead === 'function'")
    choose.set_input_files(archive)
    expect(status).to_have_attribute("data-ok", "false")
    page.evaluate("window.releaseRead()")
    page.wait_for_function("() => window.completed.then(() => true)", timeout=8000)
    expect(status).to_have_attribute("data-ok", "false")
    page.reload()
    assert status.get_attribute("data-ok") is None and not choose.input_value()
    print("PASS · renamed student copy, mutation, private/outer ZIP, cancel and stale read", flush=True)


def navigation(ctx, root, archive):
    page = ctx.new_page()
    page.goto((root / "START.html").as_uri())
    expect(page.locator("body")).to_contain_text("교수자")
    check_handoff(page, root, archive)
    dimensions(page)
    opened, downloads, scenes = set(), set(), set()
    for item in page.locator("details").all():
        if not item.evaluate("d => d.open"):
            item.locator(":scope > summary").click()
    dimensions(page)
    links = page.locator("a").all()
    for link in links:
        href = link.get_attribute("href")
        parts = urlsplit(href)
        assert not (parts.scheme or parts.netloc or parts.query)
        path, anchor = unquote(parts.path), unquote(parts.fragment)
        if not path and anchor:
            link.click()
            expect(page.locator(f'[id="{anchor}"]')).to_be_visible()
            continue
        if link.get_attribute("download") is not None:
            assert path in DOWNLOADS and not anchor
            with page.expect_download() as saving:
                link.click()
            assert saving.value.path().read_bytes() == (root / path).read_bytes()
            downloads.add(path)
            continue
        assert path in SCREENS and link.get_attribute("target") == "_blank", href
        assert "noopener" in link.get_attribute("rel").split()
        with ctx.expect_page() as opening:
            link.click()
        tab = opening.value
        tab.wait_for_load_state()
        dest = urlsplit(tab.url)
        assert dest.scheme == "file" and unquote(dest.fragment) == anchor
        assert tab.url.split("#")[0] == (root / path).as_uri()
        assert tab.evaluate("window.opener === null")
        expect(tab.locator("body")).not_to_be_empty()
        if path in ("opening.html", "walkthrough.html"):
            if anchor:
                expect(tab.locator(f'[id="{anchor}"]')).to_be_visible()
            expect(tab.locator("section")).to_have_count(17 if path == "walkthrough.html" else 13)
            assert tab.evaluate("Array.from(document.images).every(i => i.complete && i.naturalWidth>0)")
        if path not in opened:
            if path == "scores.html":
                scores(tab)
            elif path == "feedback.html":
                feedback(tab)
            elif path in ("practice.html", "MAKE-LESSON.html"):
                dimensions(tab)
            elif path == "walkthrough.html":
                expect(tab.locator('a[href="practice.html#standard"]')).to_have_count(1)
        if path == "practice.html":
            expect(tab.locator("#rubric")).to_contain_text("100점 만점" if anchor == "standard" else "120점 만점")
            expect(tab.locator('a[href="START.html"]')).to_be_visible()
            tab.locator("#tools").click()
            expect(tab.locator('#sheet a[href="MAKE-LESSON.html"]')).to_be_visible()
            expect(tab.locator('#sheet a[href="scores.html"]')).to_be_visible()
            tab.locator("#close").click()
        opened.add(path)
        scenes.add((path, anchor))
        tab.close()
    assert opened == SCREENS and downloads == DOWNLOADS, (opened, downloads)
    page.close()
    standard = ctx.new_page()
    standard.goto((root / "practice.html").as_uri() + "#standard")
    expect(standard.locator("#rubric")).to_contain_text("100점 만점")
    expect(standard.locator("#cases details")).to_have_count(5)
    standard.close()
    print(f"PASS · {len(links)} links, {len(scenes)} destinations and {len(downloads)} exact downloads", flush=True)


def author(ctx, root):
    """Create a different subject and grading scale so a cached bicycle grade cannot pass."""
    raw = (root / "MAKE-LESSON.html").read_bytes()
    runtime = rehearsal.teaching.portal.block(raw, "runtime")
    del runtime["studentShell"]
    lesson, = (entry for entry in rehearsal._lessons(raw) if entry["key"] == "addition")
    title = "실습 01 · 정수 덧셈"
    lesson["task"] = lesson.pop("description").replace(lesson["title"], title)
    lesson["title"] = title
    editor = ctx.new_page()
    editor.goto((root / "MAKE-LESSON.html").as_uri())
    get = editor.locator
    get("#preset").select_option("addition")
    get("#title").fill(title)
    get("#task").fill(lesson["task"])
    get("[data-step=grading]").click()
    expect(get("#bulk-open")).to_be_visible()
    expect(get("#cases details")).to_have_count(2)
    for i, weight in enumerate((70, 30)):
        row = get("#cases details").nth(i)
        if not row.evaluate("d=>d.open"):
            row.locator("summary").click()
        row.locator("[name=weight]").fill(str(weight))
        lesson["tests"][i]["weight"] = weight
    get("#expected").fill("70")
    expect(get("#student-export")).to_be_disabled()
    _run(editor, "모의 채점 통과")
    expect(get(".trial-metrics strong")).to_have_text(["100점", "70점", "0점"])
    get("#studio-preview").click()
    expect(get("#public")).to_contain_text(title)
    get("#close").click()
    get("#approve").check()
    private = _save(editor, "#download", rehearsal.EXAMPLE)
    _verify_download(editor, private)
    public = _save(editor, "#student-export", "student")
    for data, state in ((private, "private"), (public, "verified")):
        with editor.expect_file_chooser() as chooser:
            get("#student-verify").click()
        chooser.value.set_files(dict(name="review.zip", mimeType="application/zip", buffer=data))
        expect(get("#student-proof")).to_have_attribute("data-status", state, timeout=20000)
    editor.close()
    assert private != (root / PRIVATE).read_bytes() and public != (root / PUBLIC).read_bytes()
    student = ctx.new_page()
    assert _student(public, lesson, runtime, student, root.parent / "student.html") == 1
    student.close()
    print("PASS · authored addition 70/30, teacher handoff and exercise-only Python ZIP", flush=True)
    return lesson, private, public


def rehearse(ctx, root, lesson, private, public):
    page = ctx.new_page()
    page.goto((root / "practice.html").as_uri())
    get = page.locator
    expect(get("#cases details")).to_have_count(7)
    get("#submit").click()
    expect(get("#count")).to_have_text("1", timeout=45000)
    expect(get("#current")).to_have_text("60점")
    get("#open").click()
    get("#file").set_input_files(dict(name="student.zip", mimeType="application/zip", buffer=public))
    expect(get("#problem")).not_to_have_text("", timeout=8000)
    expect(get("#file")).to_be_enabled()
    expect(get("#problem")).not_to_contain_text("확인하고 있습니다")
    expect(get("#current")).to_have_text("60점")
    get("#file").set_input_files(dict(name=rehearsal.EXAMPLE, mimeType="application/zip", buffer=private))
    get("#accept").click()
    expect(get("#title")).to_have_text(lesson["title"])
    expect(get("#rubric")).to_contain_text("연습 1개 · 전체 2개 · 100점 만점")
    expect(get("#count")).to_have_text("0")
    expect(get("#cases details")).to_have_count(2)
    expect(get("#code")).to_have_value(lesson["starter"])
    expect(get("#previous")).to_have_text("—")
    expect(get("#current")).to_have_text("—")
    for n, (role, mark) in enumerate((("negative", "70점"), ("solution", "100점")), 1):
        get("#samples").click()
        get("#" + role).click()
        if role == "solution":
            get("#accept").click()
        expect(get("#code")).to_have_value(lesson[role])
        expect(get("#current")).to_have_text("—")
        get("#submit").click()
        expect(get("#count")).to_have_text(str(n), timeout=30000)
        expect(get("#current")).to_have_text(mark)
    expect(get("#previous")).to_have_text("70점")
    get("#history").click()
    expect(get("#graded")).to_contain_text("100점")
    expect(get("#list")).not_to_contain_text("60점")
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    page.reload()
    expect(get("#rubric")).to_contain_text("연습 3개 · 전체 7개 · 120점 만점")
    expect(get("#count")).to_have_text("0")
    expect(get("#current")).to_have_text("—")
    expect(get("#code")).not_to_have_value(lesson["solution"])
    page.close()
    print("PASS · student ZIP refused, 60 cleared on lesson change, 70 → 100, reload cleared session", flush=True)


def check(archive, digest):
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    with TemporaryDirectory(prefix="교수자 수업 ") as folder:
        root = Path(folder).resolve() / "Autograde"
        root.mkdir()
        unpack(archive, digest, root)
        errors = []
        with sync_playwright() as pw, pw.chromium.launch(
                channel="chrome", headless=True, chromium_sandbox=True) as browser, browser.new_context(
                offline=True, service_workers="block", locale="ko-KR", accept_downloads=True) as ctx:
            ctx.set_default_timeout(10000)
            ctx.on("weberror", lambda error: errors.append(str(error.error)))
            ctx.on("request", lambda req: errors.append(req.url) if req.url.startswith(("http:", "https:")) else None)
            ctx.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            navigation(ctx, root, archive.absolute())
            rehearse(ctx, root, *author(ctx, root))
            assert not errors, errors
        print("PASS · extracted offline pack, no web requests, console errors or browser exceptions")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--sha256", required=True, help="SHA-256 independently recorded during assembly")
    args = parser.parse_args()
    check(args.archive, args.sha256)
