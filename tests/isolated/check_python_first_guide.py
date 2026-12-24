"""Verify the offline teacher controls and actual downloads in Chrome with the network off."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
try:
    import build_python_first_class as pack
finally:
    sys.path.pop(0)


def checked_files(root, bundle):
    files = {}
    notes = []
    for key, topic in pack.TOPICS.items():
        doc, _, _, code = pack.material(key)
        notes.append(dict(key=key, title=doc["title"], topic=topic, partial=code["negative"],
                          solution=code["solution"], tests=doc["tests"]))
    files["START.html"] = pack.instructor_page(notes)
    for name in (pack.TERM, pack.ROOM, *[f"student/Autograde-{k}.zip" for k in pack.TOPICS],
                 *[f"instructor/Cafe-{k}-Instructor-Only.zip" for k in pack.TOPICS]):
        files[name] = (root / name).read_bytes()
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    with ZipFile(bundle) as z:
        assert sorted(z.namelist()) == ["Campus-Cafe/" + n for n in sorted(files)]
        for name, data in files.items():
            assert (root / name).resolve() == root / name
            assert data == (root / name).read_bytes() == z.read("Campus-Cafe/" + name)
    return notes


def download(page, selector, file, expected):
    with page.expect_download() as dl:
        page.locator(selector).click()
    assert dl.value.suggested_filename == file
    assert not dl.value.failure() and dl.value.path().read_bytes() == expected


def fit(page, selector="html"):
    assert page.locator(selector).evaluate("(e) => e.scrollWidth <= e.clientWidth + 1"), selector


def concealed(page, lesson):
    expect(page.locator("#answers")).to_be_hidden()
    assert not any(page.locator("#answers pre").all_text_contents())
    text = page.locator("body").inner_text()
    assert all(t["hint"] not in text for t in lesson["tests"][2:])
    assert not page.locator("#answers a[href]").count()


def verify(page, lesson, root, evidence):
    key = lesson["key"]
    loc = page.locator
    expect(loc("#presetAction")).to_have_text(key[:2]+" 초안 만들기")
    expect(loc("#selected")).to_have_text(lesson["title"].split(" · ")[1])
    expect(loc("#choices button[aria-pressed=true]")).to_contain_text(lesson["topic"])
    concealed(page, lesson)
    for index, selector in enumerate(("#first", "#second")):
        loc(selector).click()
        t = lesson["tests"][index]
        assert t["public"] and loc("#input").text_content() == t["input"].strip()
        expect(loc("#output")).to_be_hidden()
        loc("#guess").click()
        expect(loc("#output")).to_be_visible()
        assert loc("#output").text_content() == t["output"].strip()
        loc("#guess").click()
        expect(loc("#output")).to_be_empty()
    for selector, name in (("#handout", f"student/Autograde-{key}.zip"),
                           ("#privateFile", f"instructor/Cafe-{key}-Instructor-Only.zip")):
        download(page, selector, Path(name).name, (root / name).read_bytes())
    with page.context.expect_page() as popup:
        loc("#openLab").click()
    student = popup.value
    expect(student.locator("#title")).to_have_text(lesson["title"])
    assert student.url == (root / pack.ROOM).as_uri() + "#" + key
    assert student.evaluate("window.opener == null && !document.referrer")
    student.close()
    loc("#compare").click()
    expect(loc("#notice")).to_be_visible()
    concealed(page, lesson)
    loc("#reveal").click()
    expect(loc("#answerTitle")).to_have_text(lesson["title"])
    for role in ("partial", "solution"):
        assert loc("#" + role).text_content() == lesson[role]
        assert loc("#" + role + " mark").count() == (4 if role == "solution" and key == "03-receipt" else 1)
        download(page, "#save" + role.title(), "main.py", lesson[role].encode())
    for i, t in enumerate(lesson["tests"]):
        loc("#casePick").select_option(str(i))
        assert loc("#caseIn").text_content() == t["input"].strip()
        assert loc("#caseOut").text_content() == t["output"].strip()
        expect(loc("#result")).to_contain_text(t["evaluation"])
        expect(loc("#feedback")).to_contain_text(t["hint"])
        expect(loc("#casePick option:checked")).to_contain_text("비공개" if not t["public"] else "· 공개")
    fit(page, "#private")
    for width in (320, 768, 1366):
        page.set_viewport_size(dict(width=width, height=840))
        fit(page)
        fit(page, "#private")
        if key == "02-validation":
            loc("#private").evaluate("el => el.scrollTop = 0")
            page.screenshot(path=evidence / f"private-{width}.png")
    page.keyboard.press("Escape")
    expect(loc("#private")).to_be_hidden()
    concealed(page, lesson)
    loc("#compare").click()
    concealed(page, lesson)
    loc("#close").click()
    expect(loc("#compare")).to_be_focused()
    print("Verified public examples, isolated student link, all downloads and hidden review", key, flush=True)


def check(root, bundle, evidence):
    if not __debug__:
        raise RuntimeError("Test assertions must be enabled")
    lessons = checked_files(root, bundle)
    evidence.mkdir(mode=0o700)
    problems = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        with browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                 accept_downloads=True, reduced_motion="reduce") as context:
            context.set_default_timeout(7_000)
            context.on("request", lambda r: problems.append("network") if not r.url.startswith(
                (root.as_uri() + "/", "blob:", "data:")) else None)
            context.on("weberror", lambda _: problems.append("script"))
            context.on("console", lambda m: problems.append("console") if m.type == "error" else None)
            page = context.new_page()
            page.goto((root / "START.html").as_uri() + "#not-a-topic")
            for width in (320, 375, 768, 1024, 1366):
                page.set_viewport_size(dict(width=width, height=840))
                page.emulate_media(color_scheme="light" if width >= 768 else "dark")
                fit(page)
                # Capture in one viewport. Some Chrome builds repeat the first
                # viewport in place of the final tile of a full-page capture.
                height = page.evaluate("document.documentElement.scrollHeight")
                page.set_viewport_size(dict(width=width, height=height))
                page.screenshot(path=evidence / f"guide-{width}.png")
            page.set_viewport_size(dict(width=1366, height=840))
            for i, lesson in enumerate(lessons):
                page.locator("#choices button").nth(i).click()
                verify(page, lesson, root, evidence)
            page.go_back()
            expect(page.locator("#selected")).to_have_text("주문 수량 검증")
            page.locator("#batch summary").click()
            download(page, "#allFile", Path(pack.TERM).name, (root / pack.TERM).read_bytes())
            assert not context.cookies() and not problems, problems
            assert page.evaluate("!localStorage.length && !sessionStorage.length && !navigator.onLine")
        browser.close()
    (evidence / "guide.json").write_text(json.dumps(dict(
        passed=True, external_requests=0, downloads=13, grading_items=15, examples=6,
        archive_sha256=sha256(bundle.read_bytes()).hexdigest()
    ), indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for flag in ("delivery", "bundle", "evidence"):
        parser.add_argument("--" + flag, type=Path, required=True)
    args = parser.parse_args()
    check(args.delivery.resolve(), args.bundle.resolve(), args.evidence.absolute())
