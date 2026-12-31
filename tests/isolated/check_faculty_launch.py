"""Verify the local R10.49.17 presenter with the actual release files in offline Chrome."""
import argparse
import codecs
import csv
from hashlib import file_digest, sha256
import io
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


RELEASE = "R10.49.17"
CLASS = f"Autograde-Python-Classroom-{RELEASE}"
REVIEW = f"Autograde-Python-{RELEASE}-review-v2"
VERIFY = f"Autograde-Python-Verify-{RELEASE}"
PAGES = {
    "practice": (f"{CLASS}/faculty/workshop.html", "46bc9cfef775ab5e262d3d0626608701c8064b6092633969f8712f1c56d92195"),
    "gallery": (f"{CLASS}/faculty/feedback.html", "469edcdb5965f902c100ec8121ac1c375a60654326b736a2c6d0587ab3b7a774"),
    "files": (f"{CLASS}/check-files.html", "1393589736dc37187590e4be080c0e6f2c627af4888330f4d292415e08bea8cb"),
    "inventory": (f"{REVIEW}/START.html", "f50c409a1e2493ef5e5e6a807658061c939b953729f0be2e44b5be09f88b04ad"),
    "receipt": (f"{VERIFY}/VERIFY.html", "90a6bba35bb1e8c2490a4aa54a66d69472b799cd526394cd0afac7e7d5417f96"),
    "evidence": (f"{REVIEW}/evidence.html", "e912712b097787048f463a5f0bffafd2748ccc0c921631dfa4d9a81f22282f99"),
}
ARCHIVES = {
    "student": (f"{CLASS}/faculty/student/Autograde-Student-Bicycle.zip",
                "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693"),
    "demo": (f"{CLASS}/Autograde-Python-Demo-{RELEASE}-Instructor-Only.zip",
             "cde7890060757219b7fb5e05b6bc49763d1c8ebe753b0c85d2973a8760ed021e"),
}
LABELS = ("오답 원인 찾기", "힌트 공개 범위", "입력 비교와 재제출", "변화와 대기 확인")
ANSWERS = {"solo": "혼자 완료", "help": "도움 필요", "stop": "중단"}
PANELS = ("guide", "observe", "operations")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def fits(tab):
    assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth"), tab.viewport_size


def layouts(tab, screens, *, expanded):
    colors = set()
    for theme in ("light", "dark"):
        tab.emulate_media(color_scheme=theme)
        colors.add(tab.evaluate("getComputedStyle(document.body).backgroundColor"))
        for width, height in ((320, 760), (375, 812), (768, 880), (1366, 768)):
            tab.set_viewport_size({"width": width, "height": height})
            fits(tab)
            if (theme, width) in (("light", 1366), ("dark", 375)):
                if expanded:
                    tab.locator("#observe").evaluate("e => e.scrollIntoView()")
                else:
                    tab.evaluate("window.scrollTo(0, 0)")
                label = "observe" if expanded else "start"
                # Capture the stable colors rather than a frame of the theme transition.
                tab.screenshot(path=screens / f"{label}-{theme}-{width}.png", animations="disabled")
    assert len(colors) == 2
    tab.emulate_media(color_scheme="light")


def progress(tab, count):
    expect(tab.locator("#summary")).to_have_text(f"{count} / 4")
    expect(tab.locator("#observe input:checked")).to_have_count(count)
    assert tab.locator("#save").is_enabled() == bool(count)
    assert tab.locator("#reset").is_enabled() == bool(count)


def no_state(tab):
    assert tab.evaluate("!localStorage.length && !sessionStorage.length")
    assert tab.evaluate("async () => !(await indexedDB.databases()).length")
    assert not tab.context.cookies()


def groups(tab):
    assert tab.locator("#observe fieldset legend strong").all_text_contents() == list(LABELS)
    for n in range(1, 5):
        radios = tab.locator(f'#observe input[type="radio"][name="step{n}"]')
        assert sorted(radios.evaluate_all("items => items.map(r => r.value)")) == sorted(ANSWERS)
    expect(tab.locator("#observe input")).to_have_count(12)
    progress(tab, 0)


def answer(tab, n, choice):
    field = tab.locator(f'#observe input[name="step{n}"][value="{choice}"]')
    field.locator("xpath=ancestor::label[1]").click()
    expect(field).to_be_checked()


def check_csv(tab, choices):
    with tab.expect_download() as pending:
        tab.locator("#save").click()
    download = pending.value
    assert download.suggested_filename.endswith(".csv")
    raw = download.path().read_bytes()
    assert raw.startswith(codecs.BOM_UTF8)
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True))
    assert rows == [["평가판", "관찰 항목", "결과"]] + [
        [RELEASE, label, ANSWERS[value] if value else "미시도"] for label, value in zip(LABELS, choices, strict=True)
    ], rows
    download.delete()
    progress(tab, sum(bool(choice) for choice in choices))


def check_answers(tab, screens):
    groups(tab)
    answer(tab, 1, "stop")
    expect(tab.locator("#notice")).to_contain_text("3개 항목은 ‘미시도’")
    check_csv(tab, ["stop", None, None, None])
    tab.locator("#reset").click()
    progress(tab, 0)
    answer(tab, 3, "help")
    answer(tab, 1, "solo")
    check_csv(tab, ["solo", None, "help", None])
    tab.locator("#reset").click()
    progress(tab, 0)
    choices = ["solo", "help", "stop", "solo"]
    for n, choice in enumerate(choices, 1):
        answer(tab, n, choice)
        progress(tab, n)
    layouts(tab, screens, expanded=True)
    check_csv(tab, choices)
    # Verify an edited observation replaces the old one in the next export.
    answer(tab, 3, "solo")
    choices[2] = "solo"
    check_csv(tab, choices)
    no_state(tab)
    tab.locator("#reset").click()
    progress(tab, 0)
    answer(tab, 4, "stop")
    progress(tab, 1)
    no_state(tab)
    tab.reload()
    tab.locator("#observe > summary").click()
    groups(tab)
    no_state(tab)


def open_page(tab, key, url):
    link = tab.locator("#" + key)
    assert link.evaluate("a => a.href") == url
    expect(link).to_have_attribute("target", "_blank")
    assert "noopener" in link.get_attribute("rel").split()
    with tab.context.expect_page() as pending:
        link.click()
    child = pending.value
    child.wait_for_url(url, wait_until="load")
    assert child.evaluate("window.opener === null && !navigator.onLine")
    if key == "practice":
        expect(child.locator("#teach")).to_be_visible(timeout=60_000)
        expect(child.locator("#test-3")).to_have_attribute("aria-pressed", "true")
    elif key == "gallery":
        expect(child.locator("section img")).to_have_count(9)
        expect(child.locator("section img").first).to_be_visible()
    else:
        control = {"files": "#pick", "inventory": "#target", "evidence": "#search", "receipt": "#verify"}
        expect(child.locator(control[key])).to_be_enabled()
        if key == "receipt":
            expect(child.locator(".version")).to_contain_text(RELEASE)
    child.close()


def run(page, screenshots, *, student_copy=None):
    page = page.absolute()
    if not __debug__ or not page.is_file() or page.resolve(strict=True) != page:
        raise ValueError("Run without -O and provide the local presenter file without links.")
    builder = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_faculty_launch.py"))
    portable = student_copy is not None
    if page.name != ("START.html" if portable else builder["PAGE"]) or page.read_bytes() != builder["render"](portable=portable):
        raise ValueError("Presenter HTML must match the current local template.")
    root = page.parent
    paths = {}
    pages = ("practice", "gallery") if portable else tuple(PAGES)
    archives = ("student",) if portable else tuple(ARCHIVES)
    for key in (*pages, *archives):
        relative, pin = (PAGES if key in pages else ARCHIVES)[key]
        if portable:
            relative = relative.removeprefix(CLASS + "/")
        path = root / relative
        if path.resolve(strict=True) != path or not path.is_file() or digest(path) != pin:
            raise ValueError(f"Expected the reviewed file at {relative}")
        paths[key] = path
    screens = screenshots.absolute()
    if screens.resolve() != screens or screens.is_relative_to(root):
        raise ValueError("Write screenshots to a new folder outside the supplied release directory.")
    screens.mkdir(mode=0o700, parents=True)
    allowed = {f.as_uri() for f in (page, *paths.values())}
    faults = []
    with TemporaryDirectory(dir=screens) as temp, sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", chromium_sandbox=True, downloads_path=temp) as browser, browser.new_context(
            offline=True, service_workers="block", accept_downloads=True, locale="ko-KR") as ctx:
        ctx.on("request", lambda r: faults.append("external request") if r.url not in allowed
               and not r.url.startswith(("data:", "blob:")) else None)
        ctx.on("weberror", lambda _: faults.append("script"))
        ctx.on("console", lambda m: faults.append("console") if m.type == "error" else None)
        ctx.on("page", lambda p: p.on("websocket", lambda _: faults.append("websocket")))
        tab = ctx.new_page()
        tab.set_default_timeout(8000)
        downloaded = []
        tab.on("download", lambda item: downloaded.append(item.suggested_filename))
        tab.goto(page.as_uri())
        assert not faults, faults
        assert not tab.evaluate("navigator.onLine")
        expect(tab.locator("#version")).to_have_text(RELEASE)
        expect(tab.locator("a[href]")).to_have_count(len(paths))
        expect(tab.locator("#guide li")).to_have_count(3)
        expect(tab.locator("details[open]")).to_have_count(0)
        for key in ("practice", "gallery"):
            expect(tab.locator("#" + key)).to_be_visible()
        for key in paths.keys() - {"practice", "gallery"}:
            expect(tab.locator("#operations #" + key)).to_be_hidden()
        layouts(tab, screens, expanded=False)
        for panel in PANELS:
            tab.locator(f"details#{panel} > summary").press("Enter")
            expect(tab.locator(f"#{panel}[open]")).to_have_count(1)
        expect(tab.locator("details[open]")).to_have_count(3)
        if portable:
            expect(tab.locator("#operations")).to_contain_text("교수자 전용")
            expect(tab.locator("#operations")).to_contain_text("비공개 테스트")
        for key in pages:
            open_page(tab, key, paths[key].as_uri())
        for key in archives:
            pin = ARCHIVES[key][1]
            link = tab.locator(f"a#{key}[download]")
            assert link.evaluate("a => a.href") == paths[key].as_uri()
            with tab.expect_download() as pending:
                link.click()
            download = pending.value
            assert download.suggested_filename == paths[key].name and digest(download.path()) == pin
            if portable:
                download.save_as(student_copy)
            download.delete()
        check_answers(tab, screens)
        assert len(downloaded) == len(archives) + 4 and len(ctx.pages) == 1 and not faults, faults
        return dict(passed=True, release=RELEASE, offline=True, chrome=browser.version,
                    presenter_sha256=digest(page), layouts=16, verified_pages=list(pages),
                    verified_downloads=list(archives), csv_exports=4, partial_exports=2, observed_steps=4,
                    reset=True, reload_cleared=True, production_approved=False)


def travel(archive, pin, screenshots):
    """Copy only the pinned ZIP to an unrelated directory, then act as both recipients."""
    if not __debug__ or not pin or archive.resolve(strict=True) != archive.absolute():
        raise ValueError("Supply an independent ZIP fingerprint and a regular path.")
    if not archive.is_file() or not 0 < archive.stat().st_size <= 32 << 20:
        raise ValueError("Check the portable archive.")
    raw = archive.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError("Portable archive fingerprint mismatch")
    student = "faculty/student/Autograde-Student-Bicycle.zip"
    expected = {"START.html", "README.md", "SHA256SUMS", student, "faculty/workshop.html", "faculty/feedback.html"}
    here = Path(__file__).resolve().parent
    with TemporaryDirectory(prefix="faculty-move-") as temp:
        scratch = Path(temp).resolve()
        root = scratch / "수업 자료 (복사본)"
        with ZipFile(io.BytesIO(raw)) as z:
            assert sorted(z.namelist()) == sorted(expected)
            lines = z.read("SHA256SUMS").decode("ascii").splitlines()
            assert sorted(lines) == sorted(f"{sha256(z.read(name)).hexdigest()}  {name}" for name in expected - {"SHA256SUMS"})
            for name in expected:
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(name))
        saved = scratch / "student.zip"
        result = run(root / "START.html", screenshots, student_copy=saved)
        assert digest(saved) == ARCHIVES["student"][1]
        lab = runpy.run_path(str(here / "python_bicycle_student.py"))
        # Checks all public examples and absence of the private solutions, test
        # descriptions, evaluation criteria and hints before running anything.
        pupil = lab["run"](saved, scratch / "export")
        assert pupil["ok"] and pupil["practice"] == [0, 2, 3] and pupil["reset"]
        workshop = runpy.run_path(str(here / "check_feedback_workshop.py"))
        teacher = workshop["check"](root / "faculty/workshop.html", PAGES["practice"][1], screenshots / "workshop")
        assert teacher["passed"] and teacher["scores"] == [60, 100, 20]
        return dict(result, archive_sha256=pin, private_files_not_shared=True,
                    practice=pupil["practice"], student_reset=pupil["reset"], workshop=teacher)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--page", type=Path)
    group.add_argument("--travel-zip", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--screenshots", required=True, type=Path)
    args = parser.parse_args()
    if bool(args.travel_zip) != bool(args.sha256):
        parser.error("--travel-zip and --sha256 must be supplied together")
    result = (travel(args.travel_zip, args.sha256, args.screenshots) if args.travel_zip
              else run(args.page, args.screenshots))
    print(json.dumps(result, sort_keys=True))
