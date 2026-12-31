"""Offline Chrome acceptance check for Ubuntu START.html handoffs."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


BACKUP_GUIDES = {45: "CHECK.html", 46: "README.md", 48: "START-HERE.md", 49: "START-HERE.md",
                 50: "START-HERE.md"}
QUIZ_TARGETS = (44, *BACKUP_GUIDES)
CHECK_COUNTS = {40: 5, 41: 7, 44: 9, **dict.fromkeys(BACKUP_GUIDES, 10), 50: 12}


def state(page, message, count):
    field = page.locator("#field")
    expect(field).to_be_visible()
    summary = field.locator("#field-summary")
    expect(summary).to_have_attribute("role", "status")
    expect(summary).to_contain_text(message)
    expect(summary).not_to_contain_text("운영 승인 완료")
    controls = field.locator("select[data-check]:visible")
    expect(controls).to_have_count(count)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    values = controls.evaluate_all("items => items.map(item => [item.dataset.check, item.value])")
    assert len(dict(values)) == count and all(key for key, _ in values)
    return dict(values)


def pending(page, count):
    values = state(page, f"0 / {count}", count)
    assert set(values.values()) == {"pending"}
    options = page.locator("#field select[data-check]:visible").evaluate_all(
        "items => items.map(item => Array.from(item.options, option => option.value).sort())")
    assert options == [["fail", "pass", "pending"]] * count


def exported(page, checks, edition, workers, status, version):
    with page.expect_download(timeout=5000) as event:
        page.locator("#field-save").click()
    download = event.value
    assert download.failure() is None
    assert download.suggested_filename.lower().endswith(".json")
    data = json.loads(download.path().read_text(encoding="utf-8"))
    assert data["schema"] == "autograde.field-review.v1"
    assert data["version"] == version
    assert data["production_approved"] is False
    assert (data["edition"], data["workers"]) == (edition, workers)
    assert data["status"] == status and data["checks"] == checks
    assert set(data) == {"schema", "version", "saved_utc", "edition", "workers", "production_approved", "status", "checks"}
    return download.path().read_bytes()


def reopen(page, raw):
    page.locator("#field-file").set_input_files(
        {"name": "review.json", "mimeType": "application/json", "buffer": raw})


def rejected(page, raw, initial):
    saved = json.loads(raw)

    def altered(**changes):
        return json.dumps({**saved, **changes}, indent=2).encode()

    for invalid in (
        b"invalid", b"x" * 2049, b"{}", altered(version="R10.49.40"), altered(version="R10.49.44" if len(initial) == 10 else "R10.49.45"),
        altered(version="R10.49.48" if saved["version"] == "R10.49.49" else "R10.49.49"),
        altered(status="reviewed"),
        altered(production_approved=True), altered(saved_utc="2099-01-01T00:00:00.000Z"),
        altered(checks={**initial, "draft": "repeat"}), altered(checks={**initial, "google": "pass"}),
        altered(checks={key: value for key, value in initial.items() if key != "access"}),
        altered(notes="not allowed"), raw.replace(b'"version":', b'"version": "old", "version":'),
    ):
        page.locator("#field-message").evaluate("e => {e.textContent=''}")
        reopen(page, invalid)
        expect(page.locator("#field-message")).to_contain_text("원본 JSON")
        assert state(page, "보류", len(initial)) == initial


def can_leave(page):
    return page.evaluate("window.dispatchEvent(new Event('beforeunload', {cancelable:true}))")


def exercise(page, screens, width, theme, target):
    controls = page.locator("#field select[data-check]:visible")
    edition, workers = page.locator("#edition"), page.locator("#workers")
    version = f"R10.49.{target}"
    draft = target in (41, *QUIZ_TARGETS)
    base = CHECK_COUNTS[target]
    google = base + 1
    dialogs = []
    confirm = False

    def on_dialog(dialog):
        dialogs.append(dialog.type)
        if confirm:
            dialog.accept()
        else:
            dialog.dismiss()

    page.on("dialog", on_dialog)
    expect(edition).to_have_value("standard")
    expect(workers).to_have_value("4")
    results = page.locator('a[href="RESULTS.html"]')
    guide = page.locator('a[href="README.md"]')
    expect(results).to_have_attribute("target", "_self")
    pending(page, base)
    if draft:
        assert can_leave(page)
    controls.first.select_option("pass")
    if draft:
        assert not can_leave(page)
    partial = state(page, f"1 / {base}", base)
    for link in (results, guide):
        expect(link).to_have_attribute("target", "_blank")
        expect(link).to_have_attribute("rel", "noopener")
    expect(page.locator(".fix:visible")).to_have_count(0)
    exported(page, partial, "standard", 4, "incomplete", version)
    if target in QUIZ_TARGETS:
        expected = ["access", "quiz", "draft", "handover", "resume", "feedback", "attempts", "release"]
        if target == 50:
            expected[6:6] = ["courseMenu", "studentReturn"]
            expect(page.locator("#check-courseMenu-detail")).to_contain_text("다른 시험 분반")
            expect(page.locator("#check-studentReturn-detail")).to_contain_text("뒤로 가기")
        if target in BACKUP_GUIDES:
            expected.append("backup")
            expect(page.locator("#check-backup-detail")).to_contain_text(BACKUP_GUIDES[target])
            expect(page.locator("#check-restore-detail")).to_contain_text("격리된 빈 시험 서버")
            page.locator("#check-backup").select_option("fail")
            expect(page.locator(".fix:visible")).to_contain_text("파기 이력만")
            page.locator("#check-backup").select_option("pending")
        assert list(partial) == [*expected, "restore"]
        expect(page.locator("#field")).to_contain_text("임시 서버가 종료됩니다")
        expect(page.locator("#check-quiz-detail")).to_contain_text("정답 100점")
        expect(page.locator("#check-feedback-detail")).to_contain_text("최신 100점, 이전 최고 60점")
        for name, text, fix in (("quiz", "71 72 69 70 70 75", "69에서"), ("feedback", "60점", "미제출")):
            control = page.locator("#check-" + name)
            expect(page.locator("#check-" + name + "-detail")).to_contain_text(text)
            control.select_option("fail")
            expect(page.locator(".fix:visible")).to_contain_text(fix)
            control.select_option("pending")
    controls.nth(2 if target in QUIZ_TARGETS else 1).select_option("fail")
    blocked = state(page, "보류", base)
    expect(page.locator(".fix:visible")).to_have_count(1)
    expect(page.locator(".fix:visible")).to_contain_text("임시본" if draft else "채점 작업자")
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    raw = exported(page, blocked, "standard", 4, "blocked", version)
    if draft:
        assert can_leave(page)
        expect(page.locator("#check-draft-detail")).to_contain_text("미제출")
        expect(page.locator("#check-resume-detail")).to_contain_text("A의 코드가 보이지")
        page.locator("#field-next").click()
        expect(page.locator("#check-draft")).to_be_focused()
        rejected(page, raw, blocked)
        page.locator("#install").check()
        command = page.locator("#command").inner_text()
        edition.select_option("google")
        workers.select_option("8")
        assert dialogs == ["confirm"] * 2
        dialogs.clear()
        expect(edition).to_have_value("standard")
        expect(workers).to_have_value("4")
        expect(page.locator("#install")).to_be_checked()
        assert command == page.locator("#command").inner_text()
        assert state(page, "보류", base) == blocked
        page.locator("#check-resume").select_option("fail")
        reopen(page, raw)
        expect(page.locator("#field-message")).to_contain_text("취소")
        expect(page.locator("#check-resume")).to_have_value("fail")
        assert dialogs == ["confirm"]
        dialogs.clear()
    if screens and (width, theme) == (320, "dark"):
        page.locator("#field").screenshot(path=screens / "field-320-dark.png")
    page.locator("#field-reset").click()
    assert dialogs == ["confirm"]
    assert state(page, "보류", base)["access"] == "pass"
    confirm = True
    page.locator("#field-reset").click()
    assert dialogs == ["confirm", "confirm"]
    pending(page, base)
    expect(page.locator(".fix:visible")).to_have_count(0)
    expect(results).to_have_attribute("target", "_self")
    if draft:
        reopen(page, raw)
        expect(page.locator("#field-origin")).to_contain_text("불러온 기록")
        assert state(page, "보류", base) == blocked
        expect(page.locator("#check-draft")).to_have_attribute("aria-describedby", "check-draft-detail check-draft-fix")
        assert dialogs == ["confirm"] * 3
        expect(page.locator("#field-title")).to_be_focused()
        if target in QUIZ_TARGETS:
            page.locator("#check-quiz").select_option("pass")
        page.locator("#check-draft").select_option("pass")
        page.locator("#field-next").click()
        expect(page.locator("#check-handover")).to_be_focused()

    controls.first.select_option("fail")
    edition.select_option("google")
    pending(page, google)
    if draft:
        expect(page.locator("#field-origin")).to_be_empty()
        reopen(page, raw)
        expect(page.locator("#field-message")).to_contain_text("일치하지 않습니다")
        pending(page, google)
    controls.last.select_option("pass")
    workers.select_option("8")
    pending(page, google)
    for i in range(google):
        controls.nth(i).select_option("pass")
    reviewed = state(page, "확인 완료", google)
    assert set(reviewed.values()) == {"pass"}
    verified = exported(page, reviewed, "google", 8, "reviewed", version)
    if draft:
        expect(page.locator("#field-next")).to_be_disabled()
        page.locator("#field-reset").click()
        reopen(page, verified)
        expect(page.locator("#field-origin")).to_contain_text("다시 확인")
        assert state(page, "확인 완료", google) == reviewed
        exported(page, reviewed, "google", 8, "reviewed", version)
    if screens and (width, theme) == (1280, "light"):
        page.locator("#field").screenshot(path=screens / "field-1280-light.png")
    expect(page.locator(".steps")).to_be_visible()
    page.emulate_media(media="print")
    expect(page.locator("#field")).to_be_visible()
    expect(page.locator("#field-summary")).to_contain_text("확인 완료")
    expect(page.locator(".steps")).to_be_hidden()
    pdf = page.pdf(prefer_css_page_size=True)
    assert pdf.startswith(b"%PDF") and len(re.findall(rb"/Type /Page\b", pdf)) == 1
    page.emulate_media(media="screen")
    edition.select_option("standard")
    pending(page, base)
    if draft:
        reopen(page, raw)
        expect(page.locator("#field-message")).to_contain_text("일치하지 않습니다")
        pending(page, base)
    workers.select_option("4")
    pending(page, base)
    assert dialogs == ["confirm"] * (8 if draft else 2)


def check(folder, screens, target=40):
    version = f"R10.49.{target}"
    name = "Autograde-Ubuntu-Field-" + version
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    direct = folder / "START.html"
    assert direct.is_file()
    if target in BACKUP_GUIDES:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from check_ubuntu_room import _instructions
        with (folder / (name + ".zip")).open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        assert (folder / (name + ".zip.sha256")).read_text() == f"{digest}  {name}.zip\n"
    with TemporaryDirectory() as tmp, ZipFile(folder / (name + ".zip")) as archive:
        extracted = Path(tmp).resolve() / "START.html"
        member = name + "/START.html"
        assert archive.namelist().count(member) == 1
        extracted.write_bytes(archive.read(member))
        screens.mkdir(mode=0o700)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            for path in (direct, extracted):
                for width in (320, 1280):
                    for theme in ("dark", "light"):
                        errors = []
                        with browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                                 color_scheme=theme, viewport={"width": width, "height": 960},
                                                 accept_downloads=True) as context:
                            context.on("request", lambda r: errors.append(r.url)
                                       if not r.url.startswith(("file:", "blob:", "data:")) else None)
                            context.on("weberror", lambda event: errors.append(str(event.error)))
                            page = context.new_page()
                            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                            if target in BACKUP_GUIDES:
                                page.add_init_script("""Object.defineProperty(navigator,'clipboard',
                                    {value:{writeText:async text => {window.copiedCommand = text;}}});""")
                            page.goto(path.as_uri())
                            if target in BACKUP_GUIDES:
                                expect(page.locator(".intro")).to_contain_text("임시 서버와 모의 계정이 삭제")
                                if path == direct and (width, theme) in ((1280, "light"), (320, "dark")):
                                    page.screenshot(path=screens / f"start-{width}.png")
                                _instructions(page, digest=digest if path == direct else None, name=name)
                                page.locator("#workers").select_option("4")
                            exercise(page, screens if path == direct else None, width, theme, target)
                            assert not context.cookies()
                        assert not errors, errors
                        print(version, "direct" if path == direct else "extracted", width, theme, "OK")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--screens", type=Path, required=True, help="New directory for the two panel captures")
    parser.add_argument("--target", type=int, choices=tuple(CHECK_COUNTS), default=40)
    args = parser.parse_args()
    check(args.folder.resolve(strict=True), args.screens, args.target)
