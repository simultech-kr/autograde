"""Exercise the carry-forward package in a new offline Chrome profile."""
import argparse
from base64 import b64decode
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
try:
    from scripts import build_faculty_validation as packs
finally:
    sys.path.pop(0)

previous = runpy.run_path(str(HERE / "check_faculty_launch.py"))


def check_guide(tab, captures):
    for width, device, size, theme in ((1366, "pc", 1280, "light"), (375, "phone", 375, "dark"),
                                       (768, "pc", 1280, "dark"), (320, "phone", 375, "light")):
        tab.set_viewport_size({"width": width, "height": 850})
        tab.emulate_media(color_scheme=theme)
        tab.locator("#validation").press("Enter")
        for n, (key, _) in enumerate(packs.STEPS):
            expect(tab.locator("nav [aria-current]")).to_have_attribute("href", f"#step-{n+1}")
            expect(tab.locator("#" + device)).to_have_attribute("aria-pressed", "true")
            shot = tab.locator(".sample img:visible")
            expect(shot).to_have_count(1)
            assert shot.evaluate("async e => {await e.decode();return e.naturalWidth > 250}")
            assert sha256(b64decode(shot.get_attribute("src").split(",")[1])).hexdigest() == packs.SCREENS[f"{key}-{size}.png"]
            previous["fits"](tab)
            if width in (1366, 375):
                tab.screenshot(path=captures / f"review-{n+1}-{width}.png", full_page=True)
            tab.locator("#next").click()
        expect(tab.locator("#home")).to_be_visible()
    tab.locator("#validation").click()
    tab.locator("#pc").click()
    expect(tab.locator(".sample img:visible")).to_have_attribute("data-device", "pc")
    tab.locator("#phone").click()
    expect(tab.locator(".sample img:visible")).to_have_attribute("data-device", "phone")
    tab.locator("nav a").last.click()
    tab.locator("#back").click()
    expect(tab.locator("article:visible")).to_contain_text("오답의 기대 점수")
    tab.keyboard.press("Escape")
    expect(tab.locator("#validation")).to_be_focused()
    tab.locator("#validation").click()
    tab.go_back()
    expect(tab.locator("#home")).to_be_visible()


def check_observations(tab, screens):
    previous["groups"](tab)
    for choices in (["stop", None, None, None], ["help", "solo", "solo", "stop"]):
        for n, choice in enumerate(choices, 1):
            if choice:
                previous["answer"](tab, n, choice)
        previous["progress"](tab, len(list(filter(bool, choices))))
        with tab.expect_download() as job:
            tab.locator("#save").click()
        file = job.value
        rows = list(csv.reader(StringIO(file.path().read_text("utf-8-sig"))))
        assert rows == [["평가판", "관찰 항목", "결과"]] + [
            [packs.RELEASE, label, previous["ANSWERS"].get(value, "미시도")]
            for label, value in zip(previous["LABELS"], choices, strict=True)]
        file.delete()
        if choices[-1]:
            previous["layouts"](tab, screens, expanded=True)
        tab.locator("#reset").click()
        previous["progress"](tab, 0)
    previous["answer"](tab, 1, "solo")
    tab.locator("#validation").click()
    tab.locator(".return").click()
    previous["progress"](tab, 1)
    previous["no_state"](tab)
    tab.reload()
    tab.locator("#observe summary").click()
    previous["progress"](tab, 0)


def inspect(root, screens):
    start = root / "START.html"
    allowed = {f.as_uri() for f in (start, root / packs.travel.WORKSHOP, root / packs.travel.GALLERY, root / packs.travel.STUDENT)}
    faults = []
    student = root.parent / "student.zip"
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser, browser.new_context(
            offline=True, service_workers="block", accept_downloads=True, locale="ko-KR") as ctx:
        ctx.on("request", lambda r: faults.append("external") if r.url not in allowed
               and not r.url.startswith(("data:", "blob:")) else None)
        ctx.on("weberror", lambda _: faults.append("script"))
        ctx.on("console", lambda m: faults.append(m.text[:140]) if m.type == "error" else None)
        ctx.on("page", lambda p: p.on("websocket", lambda _: faults.append("websocket")))
        tab = ctx.new_page()
        tab.set_default_timeout(8000)
        tab.goto(start.as_uri())
        assert not tab.evaluate("navigator.onLine") and not faults, faults
        expect(tab.locator("#version")).to_have_text(packs.RELEASE)
        expect(tab.locator("a[download]")).to_have_count(1)
        previous["layouts"](tab, screens, expanded=False)
        check_guide(tab, screens)
        for key, name in (("practice", packs.travel.WORKSHOP), ("gallery", packs.travel.GALLERY)):
            previous["open_page"](tab, key, (root / name).as_uri())
        for key in previous["PANELS"]:
            tab.locator(f"#{key} summary").press("Enter")
        expect(tab.locator("#operations")).to_contain_text("교수자 전용")
        with tab.expect_download() as job:
            tab.locator("#student").click()
        job.value.save_as(student)
        assert previous["digest"](student) == packs.STUDENT_SHA
        check_observations(tab, screens)
        assert not faults and len(ctx.pages) == 1, faults
    lab = runpy.run_path(str(HERE / "python_bicycle_student.py"))["run"](student, root.parent / "export")
    assert lab["ok"] and lab["practice"] == [0, 2, 3] and lab["reset"]
    teacher = runpy.run_path(str(HERE / "check_feedback_workshop.py"))["check"](
        root / packs.travel.WORKSHOP, previous["PAGES"]["practice"][1], screens / "workshop")
    assert teacher["passed"] and teacher["scores"] == [60, 100, 20]
    return dict(passed=True, offline=True, release=packs.RELEASE, screenshots=6, layouts=28,
                observer_exports=2, student=lab["practice"], workshop=teacher, production_approved=False)


def check(archive, pin, screenshots):
    if not __debug__:
        raise ValueError("Use an interpreter with assertions enabled.")
    raw = packs.offline.local(packs.travel._path(archive), 32 << 20)
    if sha256(raw).hexdigest() != pin:
        raise ValueError("Archive digest mismatch")
    expected = {"START.html", "README.md", "SHA256SUMS", packs.travel.WORKSHOP,
                packs.travel.GALLERY, packs.travel.STUDENT}
    screenshots.mkdir(parents=True, mode=0o700)
    with TemporaryDirectory() as temp:
        root = Path(temp).resolve() / "교수자 시연 (복사본)"
        with ZipFile(BytesIO(raw)) as archive:
            assert sorted(archive.namelist()) == sorted(expected)
            files = {k: archive.read(k) for k in expected if k != "SHA256SUMS"}
            assert packs.checksums(files) == archive.read("SHA256SUMS")
            for key, name in (("practice", packs.travel.WORKSHOP), ("gallery", packs.travel.GALLERY)):
                assert sha256(files[name]).hexdigest() == previous["PAGES"][key][1]
            assert sha256(files[packs.travel.STUDENT]).hexdigest() == packs.STUDENT_SHA
            for name, contents in files.items():
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(contents)
        return dict(inspect(root, screenshots), sha256=pin)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(check(args.archive, args.sha256, args.screenshots), sort_keys=True))
