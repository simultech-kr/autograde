"""Exercise a pinned R10.19 or R10.20 instructor launcher and its student downloads offline."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_semester_handoff
from instructor_release_report import read_checked
from semester_delivery import LOCAL, NEXT, PREVIEW, STUDENTS, regular, instructor_pins


RELEASES = (NEXT, LOCAL)
SLUGS = tuple(Path(name).stem.removeprefix("Autograde-Python-") for name in STUDENTS)
PROFILES = (("desktop", 1366, 900, "light"), ("mobile", 320, 800, "light"), ("dark", 390, 844, "dark"))


def stage(launcher, pin, work, portable, *, release=NEXT):
    """Expose only authenticated, release-specific contents to Chrome."""
    with regular(launcher) as (stream, size):
        if not 0 < size <= 2 << 20:
            raise ValueError("Unexpected presenter size")
        html = stream.read(size)
    if not re.fullmatch("[0-9a-f]{64}", pin) or sha256(html).hexdigest() != pin:
        raise ValueError("Presenter SHA-256 mismatch")
    delivery = launcher.parent / "delivery"
    assert release in RELEASES
    check_semester_handoff.check(delivery, release=release)
    tools = check_semester_handoff.PINS19 if release == NEXT else check_semester_handoff.PINS20
    source = read_checked(delivery / "verification/delivery.json", tools["delivery.json"], 1 << 20)
    archive = delivery / "institution" / f"Autograde-Class-Mac-Review-{release}.zip"
    verified, = [row["sha256"] for row in json.loads(source)["artifacts"]
                 if row["audience"] == "institution" and row["name"] == archive.name]
    with ZipFile(BytesIO(read_checked(archive, verified, 8 << 20))) as review:
        report = json.loads(review.read(f"{archive.stem}/report.json"))
    assert report["release"] == release and report["production_approved"] is False
    scores = report["scores"]
    assert [r["filename"] for r in scores] == list(STUDENTS)
    pins = {a["name"]: a["sha256"] for a in report["artifacts"] if a["audience"] == "student"}
    member_pins = {"시연-시작.html": pin}
    member_pins.update({"delivery/student/" + name: pins[name] for name in STUDENTS})
    member_pins.update({"delivery/instructor/" + name: instructor_pins(release)[name]
                        for name in (PREVIEW, "START.html")})
    if portable:
        prefix = f"Autograde-Python-Faculty-Only-{release}/"
        with regular(portable) as (stream, size):
            assert 0 < size <= 100 << 20
            with ZipFile(stream) as z:
                assert len(z.infolist()) == len(member_pins)
                assert set(z.namelist()) == {prefix + n for n in member_pins}
                for name, digest in member_pins.items():
                    item = z.getinfo(prefix + name)
                    assert item.external_attr >> 16 == 0o100600 and 0 < item.file_size <= 20 << 20
                    raw = z.read(item)
                    assert sha256(raw).hexdigest() == digest
                    target = work / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(raw)
        return work / "시연-시작.html", scores
    for name, digest in member_pins.items():
        if name.startswith("delivery/"):
            target = work / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(read_checked(launcher.parent / name, digest, 20 << 20))
    page = work / "시연-시작.html"
    page.write_bytes(html)
    return page, scores


def teacher_links(page, faculty, release):
    for slug in (SLUGS if release == LOCAL else ("02-signal",)):
        page.select_option("#lesson", slug)
        title = page.locator("#title").inner_text()
        with page.context.expect_page() as opening:
            page.locator("#faculty").click()
        teacher = opening.value
        teacher.wait_for_load_state()
        assert teacher.url.partition("#")[0] == faculty.as_uri()
        # Do not choose a lesson inside the new tab. Its initial value is the test.
        expect(teacher.locator("#lesson")).to_have_value(slug)
        expect(teacher.locator("#title")).to_have_text(title)
        expect(teacher.locator("#code")).to_have_value(re.compile(r"\S"))
        if slug == "02-signal":
            for button, value, previous in (("#negative", "60", ""), ("#solution", "100", "60")):
                teacher.locator(button).click()
                teacher.locator("#run").click()
                expect(teacher.locator("#score")).to_have_attribute("data-score", value, timeout=25000)
                expect(teacher.locator("#best")).to_have_attribute("data-best", previous)
        teacher.close()
    with page.context.expect_page() as opening:
        page.locator("#guide").click()
    guide = opening.value
    guide.wait_for_load_state()
    assert guide.url == (faculty.parent / "START.html").as_uri()
    expect(guide.locator("h1")).to_be_visible()
    guide.close()


def file_checks(page, folder, faculty, scratch):
    status = page.locator("#status")
    picker = page.locator("input[type=file]#file")
    expect(status).to_have_attribute("data-state", "idle")
    correct = folder / STUDENTS[1]
    tampered = scratch / correct.name
    raw = bytearray(correct.read_bytes())
    raw[-1] ^= 1
    tampered.write_bytes(raw)
    # Start each negative test from a known positive state, never a stale error.
    for wrong in (folder / STUDENTS[0], faculty, tampered):
        picker.set_input_files(correct)
        expect(status).to_have_attribute("data-state", "ok")
        picker.set_input_files(wrong)
        expect(status).to_have_attribute("data-state", "error")
        fits(page)
    page.select_option("#lesson", "01-studio")
    expect(status).to_have_attribute("data-state", "idle")
    picker.set_input_files(folder / STUDENTS[0])
    expect(status).to_have_attribute("data-state", "ok")
    page.select_option("#lesson", "02-signal")
    expect(status).to_have_attribute("data-state", "idle")


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal overflow"


def exercise(page, launcher, scores, faculty, label, scheme, screens, release):
    page.goto(launcher.as_uri())
    assert page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches") == (scheme == "dark")
    lesson = page.locator("select#lesson")
    practice = page.locator("a#practice")
    folder = launcher.parent / "delivery/student"
    expect(page.locator("header")).to_contain_text(release)
    assert lesson.locator("option").evaluate_all("opts => opts.map(o => o.value)") == list(SLUGS)
    expect(lesson).to_have_value("02-signal")
    for selector in ("#lesson", "#title", "#first", "#practice", "#faculty", "#guide"):
        expect(page.locator(selector)).to_be_visible()
    expect(page.locator("#faculty")).to_have_attribute("target", "_blank")
    expect(page.locator("a#guide")).to_have_attribute("href", "delivery/instructor/START.html")

    def selected(slug, row):
        href = f"delivery/instructor/{PREVIEW}"
        if release == LOCAL:
            href += "#" + slug
            expect(page.locator("#instruction")).to_contain_text(row["title"])
            expect(page.locator("#instruction")).to_contain_text("바로 시작")
        expect(page.locator("a#faculty")).to_have_attribute("href", href)
        expect(page.locator("#title")).to_contain_text(row["title"])
        expect(page.locator("#first")).to_contain_text(re.compile(rf"(?<!\d){row['first']}(?!\d)"))
        expect(practice).to_have_attribute("href", "delivery/student/" + row["filename"])
        assert practice.get_attribute("download") is not None
        fits(page)

    selected("02-signal", scores[1])
    if screens:
        page.screenshot(path=screens / f"{label}.png", full_page=True)
    if label == "desktop":
        file_checks(page, folder, faculty, launcher.parent)
    for slug, row in zip(SLUGS, scores, strict=True):
        lesson.select_option(slug)
        selected(slug, row)
        if label == "desktop":
            name = row["filename"]
            with page.expect_download() as started:
                practice.click()
            download = started.value
            assert download.suggested_filename == name, name
            saved = launcher.parent / "download.zip"
            download.save_as(saved)
            assert saved.read_bytes() == (folder / name).read_bytes(), name
            saved.unlink()
            download.delete()
    assert page.url == launcher.as_uri() and len(page.context.pages) == 1


def run(launcher, pin, screens=None, portable=None, *, release=NEXT):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    with TemporaryDirectory(prefix="semester-presenter-") as temp:
        work = Path(temp).resolve()
        staged, scores = stage(launcher, pin, work, portable, release=release)
        faculty = work / "delivery/instructor" / PREVIEW
        allowed = {staged.as_uri()} | {(work / "delivery/student" / name).as_uri() for name in STUDENTS}
        if portable or release == LOCAL:
            allowed.update((faculty.as_uri(), (faculty.parent / "START.html").as_uri()))
        if release == LOCAL:
            allowed.update(faculty.as_uri() + "#" + slug for slug in SLUGS)
        if screens:
            if screens.resolve().is_relative_to((launcher.parent / "delivery").resolve()):
                raise ValueError("Save screenshots outside the checked delivery folder")
            screens.mkdir(mode=0o700)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            version = browser.version
            for label, width, height, scheme in PROFILES:
                errors = []
                with browser.new_context(offline=True, service_workers="block", accept_downloads=True,
                                         locale="ko-KR", color_scheme=scheme,
                                         viewport={"width": width, "height": height}) as context:
                    context.set_default_timeout(8000)
                    context.on("request", lambda req: errors.append("unexpected request")
                               if req.url not in allowed and not req.url.startswith(("data:", "blob:")) else None)
                    context.on("console", lambda msg: errors.append("console error") if msg.type == "error" else None)
                    context.on("weberror", lambda _: errors.append("browser error"))
                    context.on("page", lambda p: p.on("websocket", lambda _: errors.append("unexpected socket")))
                    page = context.new_page()
                    exercise(page, staged, scores, faculty, label, scheme, screens, release)
                    if (portable or release == LOCAL) and label == "desktop":
                        teacher_links(page, faculty, release)
                assert not errors, (label, errors)
            browser.close()
    return dict(ok=True, release=release, production_approved=False, presenter_sha256=pin, chrome=version,
                profiles=PROFILES, lessons=len(scores), downloads=len(scores), offline=True, unexpected_requests=0,
                console_errors=0, file_checks=["matching", "wrong_lesson", "faculty", "tampered", "reset"],
                portable=bool(portable), scores=[60, 100] if (portable or release == LOCAL) else [],
                direct_lessons=list(SLUGS) if release == LOCAL else [])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--release", choices=RELEASES, default=NEXT)
    parser.add_argument("--sha256", required=True, type=str.lower)
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--portable", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.launcher.absolute(), args.sha256, args.screens, args.portable, release=args.release),
                     ensure_ascii=False))
