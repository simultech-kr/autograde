"""Exercise only the verified teaching folder, with networking disabled."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_python_faculty_rehearsal as rehearsal


def check(folder, *, facilitated=False, visit_source=None, delivery=False):
    if not __debug__:
        raise RuntimeError("검증에는 최적화 옵션 없이 Python을 실행하세요.")
    # Verify every byte before opening any of the local interactive pages.
    rehearsal.build(visit_source or folder, rehearsal.PANELS, folder, check=True, facilitated=facilitated,
                    visit=visit_source is not None, delivery=delivery)
    pair = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        for width, height, theme in ((1366, 920, "light"), (1024, 740, "dark"), (768, 1024, "light"),
                                     (390, 844, "dark"), (320, 720, "light")):
            context = chrome.new_context(viewport={"width": width, "height": height}, locale="ko-KR",
                                         offline=True, color_scheme=theme, service_workers="block")
            try:
                _exercise(context, folder, width, facilitated=facilitated or visit_source is not None,
                          visit=visit_source is not None, pair=pair if delivery else None)
                release = rehearsal.faculty_delivery.RELEASE if delivery else rehearsal.RELEASE
                print(f"PASS · {width}px · {theme} · {release}", flush=True)
            finally:
                context.close()


def _exercise(context, folder, width, *, facilitated=False, visit=False, pair=None):
    errors = []
    context.on("request", lambda req: errors.append("network") if req.url.startswith(("http:", "https:")) else None)
    context.on("weberror", lambda _: errors.append("script"))
    page = context.new_page()
    page.on("console", lambda msg: errors.append(msg.type) if msg.type == "error" else None)
    page.goto((folder / "START.html").as_uri())
    if visit:
        with page.expect_popup() as opened:
            page.locator('a[href="REPORT.html"]').click()
        report = opened.value
        expect(report).to_have_url((folder / "REPORT.html").as_uri())
        expect(report.locator("#results")).to_be_visible()
        expect(report.locator("#machine option")).to_have_count(2)
        report.locator("#machine").select_option("aarch64")
        expect(report.locator("#meta")).to_contain_text("Ubuntu")
        assert report.evaluate("window.opener === null && document.documentElement.scrollWidth <= innerWidth")
        report.close()
    expect(page.locator("article")).to_have_count(4)
    if facilitated:
        expect(page.locator("[data-count]")).to_have_text(["0", "0", "0", "4"])
    else:
        expect(page.locator(":checked")).to_have_count(0)
    tasks = rehearsal.DELIVERY_TASKS if pair is not None else rehearsal.FACILITATED_TASKS if facilitated else rehearsal.TASKS
    for i, (_, _, _, href) in enumerate(tasks):
        row = page.locator("article").nth(i)
        row.locator("label").nth(i % 3).click()
        expect(row.locator("input:checked")).to_have_count(1)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        with page.expect_popup() as opened:
            row.locator("a").click()
        tab = opened.value
        tab.wait_for_load_state("domcontentloaded")
        path, marker, fragment = href.partition("#")
        expect(tab).to_have_url((folder / path).as_uri() + marker + fragment)
        assert tab.title() and tab.evaluate("window.opener === null")
        if i == 0:
            _review_scores(tab)
        if facilitated and i == 1:
            expect(tab.locator("#rubric")).to_contain_text("120점 만점")
            if width == 1366:
                _practice(tab)
        if facilitated and i == 2:
            expect(tab.locator("#preset")).to_have_value("addition")
            if width == 1366:
                _editor_handoff(page, tab, pair)
        if fragment == "delivery":
            _saved_pair(tab, width, *pair)
        if fragment == "student":
            expect(tab.locator("#student")).to_have_attribute("aria-pressed", "true")
        tab.close()
    if facilitated:
        _observe(page)
    elif width == 1366:
        page.emulate_media(media="print")
        expect(page.locator("input:checked")).to_have_count(4)
        assert len(re.findall(rb"/Type /Page\b", page.pdf(prefer_css_page_size=True))) == 1
        page.emulate_media(media="screen")
    if not facilitated:
        page.locator("button[type=reset]").click()
        expect(page.locator(":checked")).to_have_count(0)
    assert not errors and not context.cookies(), errors


def _practice(tab):
    get = tab.locator
    get("#examples").click()
    expect(get("#passed")).to_have_text("2 / 3", timeout=45000)
    expect(get("#count")).to_have_text("0")
    for attempt, score in enumerate(("60점", "120점", "60점"), 1):
        if attempt == 2:
            get("#revise").click()
        if attempt == 3:
            get("#samples").click()
            tab.get_by_role("button", name="처음 코드").click()
        get("#submit").click()
        expect(get("#count")).to_have_text(str(attempt), timeout=45000)
        expect(get("#current")).to_have_text(score)
    expect(get("#previous")).to_have_text("120점")


def _editor_handoff(page, tab, pair=None):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from check_professor_workshop import score_mismatch
    finally:
        sys.path.pop(0)
    score_mismatch(tab)
    # Read the next instruction in the parent. Do not reload the editor or lose the rubric.
    page.bring_to_front()
    expect(page.locator("article").last).to_contain_text("3단계 편집기" if pair is None else "저장한 ZIP 두 개 대조")
    tab.bring_to_front()
    get = tab.locator
    get("#studio-preview").click()
    expect(get("#sample")).to_be_visible()
    get("#close").click()
    get("#approve").check()
    if pair is not None:
        with tab.expect_download() as instructor:
            get("#download").click()
        pair.append(instructor.value.path().read_bytes())
        instructor.value.delete()
    with tab.expect_download() as handout:
        get("#student-export").click()
    try:
        with tab.expect_file_chooser() as chooser:
            get("#student-verify").click()
        chooser.value.set_files(handout.value.path())
        expect(get("#student-proof")).to_have_attribute("data-status", "verified", timeout=20000)
        expect(get("#partial")).to_have_text("70점")
        if pair is not None:
            pair.append(handout.value.path().read_bytes())
    finally:
        handout.value.delete()


def _saved_pair(tab, width, instructor, student):
    get = tab.locator
    teacher, public, result, button = map(get, ("#pair-teacher", "#pair-student", "#pair-status", "#pair-save"))
    expect(teacher).to_be_focused()
    expect(public).to_be_disabled()
    expect(button).to_be_hidden()

    def select(control, data, state):
        control.set_input_files(dict(name="수업.zip", mimeType="application/zip", buffer=data))
        expect(result).to_have_attribute("data-state", state, timeout=20000)
        expect(result).to_be_in_viewport()
        assert get("#pair").evaluate("n=>n.scrollWidth<=n.clientWidth")
        if state != "verified":
            expect(button).to_be_hidden()

    if width == 1366:
        select(teacher, student, "error")
        select(teacher, instructor + b"x", "error")
    select(teacher, instructor, "ready")
    expect(public).to_be_in_viewport()
    expect(get("#pair")).to_contain_text("총 100점 · 공개 연습 1개 · 비공개 평가 1개")
    if width == 1366:
        select(public, instructor, "private")
        select(public, student[:-1] + bytes([student[-1] ^ 1]), "mismatch")
    select(public, student, "verified")
    expect(button).to_be_in_viewport()
    assert tab.locator("iframe").count() == 0
    if width == 1366:
        with tab.expect_download() as download:
            button.click()
        assert download.value.suggested_filename == "Autograde-Student-" + sha256(student).hexdigest()[:10] + ".zip"
        assert download.value.path().read_bytes() == student
        download.value.delete()
        select(public, instructor, "private")
        select(public, student, "verified")
        select(teacher, b"wrong", "error")
        expect(public).to_be_disabled()
        expect(public).to_have_value("")
    tab.keyboard.press("Escape")
    get("#pair-open").click()
    expect(teacher).to_have_value("")
    expect(public).to_be_disabled()
    expect(result).to_be_empty()
    expect(button).to_be_hidden()
    get("#pair-close").click()
    expect(get("#partial")).to_have_text("60점")


def _observe(page):
    totals = page.locator("[data-count]")
    expect(totals).to_have_text(["2", "1", "1", "0"])
    expect(page.locator("#followup")).to_contain_text("다시 점검할 단계 03")
    expect(page.locator("#followup")).to_contain_text("도움을 받은 단계 02")
    for choice, counts in ((0, ["4", "0", "0", "0"]), (1, ["0", "4", "0", "0"]),
                           (3, ["0", "0", "0", "4"]), (2, ["0", "0", "4", "0"])):
        for row in page.locator("article").all():
            row.locator("label").nth(choice).click()
        expect(totals).to_have_text(counts)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(page.locator("#followup")).to_have_text("다시 점검할 단계 01, 02, 03, 04")
    expect(page.locator("#print")).to_be_visible()
    page.emulate_media(media="print")
    expect(page.locator("#print")).to_be_hidden()
    expect(page.locator("#followup")).to_be_visible()
    expect(page.locator(".end section")).to_contain_text("기관 도입 승인은 별도")
    expect(page.locator('label:has(:checked)')).to_have_text(["다시 점검"] * 4)
    assert page.locator('label:has(:checked)').evaluate_all(
        "els => els.every(el => getComputedStyle(el, '::before').content.includes('■'))")
    assert len(re.findall(rb"/Type /Page\b", page.pdf(prefer_css_page_size=True))) == 1
    page.emulate_media(media="screen")
    reset = page.locator("button[type=reset]")
    page.once("dialog", lambda dialog: dialog.dismiss())
    reset.click()
    expect(totals).to_have_text(["0", "0", "4", "0"])
    page.once("dialog", lambda dialog: dialog.accept())
    reset.click()
    expect(totals).to_have_text(["0", "0", "0", "4"])
    assert not page.evaluate("localStorage.length || sessionStorage.length")


def _review_scores(tab):
    for key in ("review", "first", "second", "third", "ledger"):
        tab.locator(f'nav a[href="#{key}"]').click()
        panel = tab.locator("section:visible")
        expect(panel).to_have_count(1)
        expect(panel).to_have_attribute("id", key)
        assert panel.locator("img").evaluate("el => el.complete && el.naturalWidth > 700")
        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if key == "first":
            panel.locator("summary").click()
            expect(panel.locator("details")).to_contain_text("나머지")
    for policy, value in (("latest", 60), ("best", 120), ("latest", 60)):
        tab.locator("#" + policy).check()
        expect(tab.locator(".choice:visible b")).to_have_text(f"{value} / 120점")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--folder", required=True, type=Path)
    cli.add_argument("--facilitated", action="store_true")
    cli.add_argument("--delivery", action="store_true", help="Test the instructor ZIP pair after closing the editor")
    cli.add_argument("--visit-source", type=Path, help="Verify a visit folder and its ZIP against the original three files")
    args = cli.parse_args()
    if args.delivery and not args.visit_source:
        cli.error("--delivery requires --visit-source")
    check(args.folder.absolute(), facilitated=args.facilitated, visit_source=args.visit_source, delivery=args.delivery)
