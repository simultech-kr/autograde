"""A professor's offline entry point and recipient-specific delivery, in real Chrome."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
import build_python_course_room as room
from check_python_classroom import grade
from test_delivery_signature_browser import _file, _temporary_signatures


def open_link(page, link):
    with page.expect_popup() as popup:
        link.press("Enter")
    child = popup.value
    child.wait_for_load_state()
    assert child.evaluate("window.opener===null")
    return child


def compare_download(link, folder):
    name = Path(link.get_attribute("href")).name
    with link.page.expect_download() as event:
        link.press("Enter")
    assert event.value.suggested_filename == name
    assert event.value.path().read_bytes() == (folder / name).read_bytes()
    return name


def navigate(page, part):
    page.locator(f'nav [href="#{part}"]').press("Enter")
    expect(page.locator("main section:visible")).to_have_count(1)
    expect(page.locator("#" + part)).to_be_visible()


def layout(page, screens):
    for width, scheme in ((320, "light"), (390, "dark"), (768, "dark"), (1366, "light")):
        page.set_viewport_size(dict(width=width, height=870))
        page.emulate_media(color_scheme=scheme)
        for section in ("start", "student", "register", "install"):
            navigate(page, section)
            expect(page.locator("header")).to_be_in_viewport()
            for expanded in (False, True):
                for detail in page.locator(f"#{section} details").all():
                    if detail.evaluate("d=>d.open") != expanded:
                        detail.locator("summary").press("Enter")
                    assert detail.evaluate("d=>d.open") == expanded
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                if not expanded and width in (1366, 390):
                    page.screenshot(path=screens / f"{section}-{width}.png", full_page=True)
            for detail in page.locator(f"#{section} details").all():
                detail.locator("summary").press("Enter")
                assert not detail.evaluate("d=>d.open")
            page.evaluate("window.scrollTo(0,0)")
    page.go_back()
    expect(page.locator("#register")).to_be_visible()
    page.go_forward()
    expect(page.locator("#install")).to_be_visible()
    page.locator("footer a").press("Enter")
    expect(page.locator("#start")).to_be_visible()


def navigate_exercises(page, screens, root):
    course = page.locator('#start a[href*=".html#"]')
    expect(course).to_have_count(12)
    keys = set()
    for link in course.all():
        key = link.get_attribute("href").split("#")[1]
        child = open_link(page, link)
        expect(child.locator("#lesson")).to_have_value(key)
        expect(child.locator("#mode")).to_have_text("강의 화면")
        expect(child.locator("footer")).to_contain_text(room.RELEASE)
        expect(child.locator("#solution")).to_be_hidden()
        title = child.locator("#title").text_content()
        assert title in page.locator("#student").text_content()
        if key in ("bus", "loop"):
            grade(child, 60, "")
            task = child.locator("#code")
            initial = task.input_value()
            if key == "bus":
                corrected = initial.replace("print(seats - people)", "print(max(0, seats - people))")
                maximum = 120
                child.screenshot(path=screens / "first.png")
            else:
                corrected = initial.replace("    return best", "        else:\n            current = 0\n    return best")
                maximum = 100
            assert initial != corrected
            task.fill(corrected)
            grade(child, maximum, 60)
            if key == "bus":
                child.screenshot(path=screens / "corrected.png")
            page.bring_to_front()
            page.locator('#start a[href="#student"]').press("Enter")
            button = page.locator('#student [download]').filter(has_text=title)
            expect(button).to_have_count(1)
            compare_download(button, root / "student")
            navigate(page, "start")
            child.bring_to_front()
            expect(task).to_have_value(corrected)
            expect(child.locator("#best")).to_have_attribute("data-best", "60")
        child.close()
        keys.add(key)
    assert len(keys) == 12


def check_files(page, root, manifest):
    navigate(page, "student")
    expect(page.locator('main a[download]:visible')).to_have_count(12)
    expected = {r["name"] for r in manifest if r["audience"] == "student"}
    actual = {compare_download(link, root / "student") for link in page.locator("#student a").all()}
    assert actual == expected and len(actual) == 12
    navigate(page, "register")
    expect(page.locator("main a[download]:visible")).to_have_count(0)
    page.locator("#register summary").first.press("Enter")
    links = page.locator("#register a[download]")
    assert {compare_download(link, root / "instructor") for link in links.all()} == set(room.SAMPLES["instructor"])
    navigate(page, "install")
    guide = open_link(page, page.locator('#install a[href$="/START.html"]'))
    expect(guide.locator("body")).to_contain_text("R10.23")
    guide.close()


def verify_signatures(page, root, payload, entries):
    tool = open_link(page, page.locator('#install a[href$="VERIFY.html"]'))
    fingerprint, signatures = _temporary_signatures(payload)
    result = tool.locator("#result")

    def verify(row, role, purpose, state):
        tool.locator("#audience").select_option(role)
        tool.locator("#fingerprint").fill(fingerprint)
        tool.locator("#signature").set_input_files(_file("delivery.json.sig", signatures[purpose]))
        tool.locator("#artifact").set_input_files(root / row["audience"] / row["name"])
        expect(result).not_to_have_attribute("data-state", "success")
        tool.locator("#verify").click()
        expect(result).to_have_attribute("data-state", state, timeout=45000)

    instructor = next(x for x in entries if x["name"] == "Autograde-Instructor-Bus.zip")
    verify(instructor, "student", "evaluation", "failure")
    verify(instructor, "instructor", "practice", "failure")
    for entry in entries:
        verify(entry, entry["audience"], "evaluation", "success")
    tool.close()


def run(root, screens):
    verified = room.check(root)
    payload = (root / "verification/delivery.json").read_bytes()
    assert sha256(payload).hexdigest() == verified["manifest_sha256"]
    entries = json.loads(payload)["artifacts"]
    assert len(entries) == 21 and not verified["production_approved"]
    screens.mkdir(mode=0o700, parents=True, exist_ok=False)
    home = (root / room.HOME).as_uri()
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        context = browser.new_context(offline=True, locale="ko-KR")
        context.on("request", lambda r: errors.append(r.url[:64]) if r.url.startswith(("https:", "http:")) else None)
        context.on("weberror", lambda e: errors.append(str(e.error)))
        context.on("console", lambda e: errors.append(e.text[:200]) if e.type == "error" else None)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.goto(home)
        targets = set()
        for link in page.locator("a").all():
            location = urlsplit(link.evaluate("el=>el.href"))
            path = Path(unquote(location.path)).resolve()
            assert location.scheme == "file" and path.is_relative_to(root) and path.is_file()
            if path.name == room.HOME:
                assert page.locator("#" + location.fragment).count() == 1
            targets.add(path.relative_to(root).as_posix())
        assert {r["audience"] + "/" + r["name"] for r in entries} <= targets
        layout(page, screens)
        navigate_exercises(page, screens, root)
        check_files(page, root, entries)
        verify_signatures(page, root, payload, entries)
        assert not errors, errors
        return dict(**verified, browser=browser.version, landing_pages=4, grades=[[60,120],[60,100]],
                    exercises=12, downloaded_handouts=12, signed_by_publisher=False, test_key_only=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--screens", type=Path, required=True)
    opts = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    report = json.dumps(run(opts.folder.resolve(strict=True), opts.screens), ensure_ascii=False, indent=2)
    (opts.screens / "report.json").write_text(report + "\n", encoding="utf-8")
    print(report)
