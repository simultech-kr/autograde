"""Automate the facilitator controls. Not a human acceptance or a site check."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import queue
import sys
import tempfile
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import check_mac_trial_authoring as lesson
    from check_mac_trial_drafts import edit_and_export
    from check_mac_trial_policies import send
finally:
    sys.path.pop(0)


def command(ui, verb):
    ui.guide.bring_to_front()
    ui.guide.locator("#review-" + verb).click()
    assert ui.step()
    state = ui.display["review"]
    expect(ui.guide.locator("#review-task")).to_have_text(state["title"])
    assert lesson.TITLE not in json.dumps(state, ensure_ascii=False)
    return state


def confirm(ui, index, choice):
    state = command(ui, "check")
    assert state["index"] == index and state["verified"], state["notice"]
    assert state["outcomes"][index] in (None, "incomplete")
    assert command(ui, choice)["outcomes"][index] == choice
    if index < 3:
        assert command(ui, "next")["index"] == index + 1


def start(ui, evidence):
    guide = ui.guide
    expect(guide.locator("#review-panel")).to_be_hidden()
    guide.locator("#review-toggle").click()
    assert ui.review is None
    assert command(ui, "start")["outcomes"] == [None]*4
    assert not command(ui, "check")["verified"]
    expect(guide.locator("#review-alone")).to_be_disabled()
    expect(guide.locator("#review-helped")).to_be_disabled()
    assert command(ui, "incomplete")["dirty"]
    guide.locator("#finish").click()
    expect(guide.locator("#review-warning")).to_be_visible()
    guide.locator("#cancel-finish").click()
    guide.reload()
    assert ui.step()
    if guide.locator("#review-panel").is_hidden():
        guide.locator("#review-toggle").click()
    expect(guide.locator("#review-incomplete")).to_have_attribute("aria-pressed", "true")
    assert command(ui, "next")["index"] == 1
    assert not command(ui, "check")["verified"]
    assert command(ui, "prev")["index"] == 0
    assert not command(ui, "save")["dirty"]
    saved, = ui.downloads.glob("*.json")
    data = json.loads(saved.read_bytes())
    assert data["counts"] == {"incomplete": 1, "unanswered": 3, "alone": 0, "helped": 0}
    assert not any(s["verified_at_check"] for s in data["tasks"])
    print("Verified incomplete status, reload and partial record", flush=True)
    return saved


def download(ui, page, name, policy):
    page.bring_to_front()
    link = page.locator(f'a[href*="/{name}?"][href*="scope=all"][href*="policy={policy}"]').first
    with page.expect_download() as received:
        link.click()
    assert not received.value.failure()
    assert ui.step()
    return received.value.path()


def reconfirm(ui, evidence):
    """Repeat the improvement after the facilitator already recorded the first one."""
    first = ui.review.receipt
    student = lesson.show(ui, "student")
    article = student.locator(f'article[data-score-assignment="{ui.review.assignment}"]')
    task = student.locator(f'article[data-assignment="{ui.review.assignment}"]')
    revised = lesson.SOLUTION + "# 부호를 유지합니다.\n"
    for version, payload, score in ((3, lesson.PARTIAL, 60), (4, revised, 100)):
        student.bring_to_front()
        if version == 3:
            # There is no retry prompt after a perfect score.
            student.locator("[data-parent-link]").click()
        else:
            article.get_by_text("과제로 돌아가기", exact=True).click()
        resume = task.get_by_test_id("practice-open")
        expect(resume).to_contain_text("이어서 실습")
        resume.click()
        field = student.get_by_test_id("practice-editor-code")
        expect(field).to_be_visible(timeout=22_000)
        receipt = send(student, field, payload)
        expect(article.locator("dd").nth(0)).to_have_text(f"{score} / 100점", timeout=60_000)
        lesson.refresh(ui)
        assert ui.display["attempts"] == version and ui.review.receipt == first != receipt

    # This pair is for the newest answer, but precedes the explicit reconfirmation.
    page = lesson.show(ui, "semester")
    for name in ("grades.csv", "submissions.zip"):
        download(ui, page, name, "latest")
    result = command(ui, "check")
    assert not result["verified"] and "재제출 다시 확인" in result["notice"]
    assert command(ui, "prev")["canRecheck"]
    ui.guide.locator("#review-panel").screenshot(path=evidence / "recheck.png")
    result = command(ui, "recheck")
    assert result["outcomes"] == ["alone", "helped", None, None] and result["verified"]
    assert ui.review.receipt == receipt and ui.review.receipt_version == 4
    assert command(ui, "helped")["outcomes"][2] == "helped"
    assert command(ui, "next")["index"] == 3
    assert not command(ui, "check")["verified"]
    print("Reconfirmed a later improvement and required fresh downloads", flush=True)
    return revised


def reconcile(ui, evidence, partial, revised):
    earlier = partial.read_bytes()
    if ui.guide.locator("#save-results").count():
        guide = ui.guide
        guide.locator("#finish").click()
        guide.locator("#settlement-policy").select_option("latest")
        guide.locator("#save-results").click()
        assert ui.step()
        expect(guide.locator("#settlement-status")).to_contain_text("최신 제출 저장 완료")
        guide.locator("#cancel-finish").click()
        review = ui.review
        cookies, _ = ui.faculty_context()
        args = (ui.room, cookies, review.assignment, review.student, review.receipt)
        assert tuple(review.pairs.matched(*args)) == ("latest",)
        assert not review.verified[3] and review.outcomes[3] is None
        # Changing one file in this test's own temporary export invalidates the pair.
        folder, = ui.downloads.glob("Autograde-latest-*")
        (folder / "grades.csv").rename(folder / "moved.csv")
        assert not review.pairs.matched(*args)
        assert not command(ui, "check")["verified"]
        print("Verified exit export binding and rejected a moved file before review", flush=True)
    page = lesson.show(ui, "semester")
    download(ui, page, "grades.csv", "latest")
    assert not command(ui, "check")["verified"]
    page.locator('select[name="policy"]').select_option(value="best")
    page.get_by_role("button", name="기준 적용 · 조회").click()
    archive = download(ui, page, "submissions.zip", "best")
    assert not command(ui, "check")["verified"]
    sheet = download(ui, page, "grades.csv", "best")
    with ZipFile(archive) as bundle:
        assert sheet.read_bytes() == bundle.read("grades.csv")
        manifest = json.loads(bundle.read("manifest.json"))
        assert len(manifest["students"]) == 3 and manifest["policy"] == "best"
        cell, = (c for student in manifest["students"] for c in student["cells"] if c.get("submission_id"))
        assert cell["submission_id"] == ui.review.receipt
        assert bundle.read(cell["directory"] + "/main.py") == revised.encode()
    confirm(ui, 3, "alone")
    assert not command(ui, "prev")["canRecheck"]
    expect(ui.guide.locator("#review-recheck")).to_be_hidden()
    assert command(ui, "next")["verified"]
    for width in (320, 375, 768, 1260):
        guide = ui.guide
        guide.set_viewport_size(dict(width=width, height=800))
        guide.emulate_media(color_scheme="dark" if width == 375 else "light")
        assert guide.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        guide.locator("#review-panel").screenshot(path=evidence / f"panel-{width}.png")
    ui.guide.screenshot(path=evidence / "facilitator.png", full_page=True)
    assert not command(ui, "save")["dirty"]
    assert partial.read_bytes() == earlier
    file, = set(ui.downloads.glob("*.json")) - {partial}
    obj = json.loads(file.read_bytes())
    assert obj["settlement_policies"] == ["best"] and obj["synthetic_class"] and not obj["production_approved"]
    assert obj["counts"] == dict(alone=2, helped=2, incomplete=0, unanswered=0)
    assert all(row["verified_at_check"] for row in obj["tasks"])
    for value in [ui.review.draft, ui.review.assignment, ui.review.receipt, ui.room["origin"],
                  lesson.TITLE, lesson.NOTE, lesson.HINT, "990002", "main.py", "100점", "60점"]:
        assert value not in file.read_text()
    print("Matched the same assignment and receipt, rejected mixed criteria, saved anonymous counts", flush=True)
    return file


def inspect_session(tour, partial, completed, evidence):
    """Feed the app's actual outputs to an isolated, offline instructor browser."""
    uri = tour.resolve(strict=True).as_uri()
    with sync_playwright() as engine, engine.chromium.launch(channel="chrome") as browser:
        for width, theme in ((320, "dark"), (1366, "light")):
            ctx = browser.new_context(offline=True, service_workers="block", color_scheme=theme,
                                      viewport={"width": width, "height": 840})
            errors = []
            ctx.on("request", lambda r: errors.append(r.resource_type) if r.url != uri else None)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.goto(uri)
            page.locator("#next").click()
            page.locator("#open-debrief").press("Enter")
            expect(page.locator("#record-title")).to_be_focused()
            page.keyboard.press("ArrowRight")
            expect(page.locator("#counter")).to_have_text("2 / 5")
            picker = page.locator("#session-json")
            with page.expect_file_chooser() as choice:
                page.locator("#read-session").click()
            choice.value.set_files(partial)
            expect(page.locator("#priority")).to_contain_text("1단계")
            expect(page.locator("#record-overview")).to_contain_text("미기록 3")
            picker.set_input_files(completed)
            expect(page.locator("#priority")).to_contain_text("2단계")
            expect(page.locator("#settlement-rule")).to_contain_text("공개 최고점")
            expect(page.locator('[data-result="alone"]')).to_have_count(2)
            expect(page.locator('[data-result="helped"]')).to_have_count(2)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not any(x in page.inner_text("body") for x in [completed.name, str(completed), "990002", "main.py"])
            page.screenshot(path=evidence / f"review-{width}.png", full_page=True)
            page.emulate_media(media="print")
            expect(page.locator("#report-actions")).to_be_hidden()
            expect(page.locator("#observations li")).to_have_count(4)
            if width == 1366:
                assert page.pdf(format="A4", print_background=True).startswith(b"%PDF")
            page.emulate_media(media="screen")
            page.locator("#clear-session").click()
            expect(page.locator("#read-session")).to_be_focused()
            expect(page.locator("#settlement-rule")).to_be_empty()
            page.locator("#return-tour").click()
            expect(page.locator("#counter")).to_have_text("2 / 5")
            expect(page.locator("#open-debrief")).to_be_focused()
            assert not errors and not ctx.cookies()
            ctx.close()


def check(root, evidence, tour=None):
    resources = root / "Autograde Python.app/Contents/Resources"
    source = root / ".runtime/Autograde-Institution-Python/source"
    sys.path.insert(0, str(resources))
    import trial

    assert trial.RESOURCES == resources and resources.parents[2] == root
    trial.verify_source(source)
    trial.verify_web(source)
    trial.docker_check()
    sys.path[:0] = [str(source / p) for p in ("src", "scripts", "tests/isolated")]
    evidence.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as temp:
        downloads = Path(temp).resolve() / "trial"
        with trial.running_class(source) as first:
            with trial.windows(first, queue.SimpleQueue(), downloads, headless=True) as ui:
                original, url, text = edit_and_export(ui, downloads, evidence)
                assert ui.review is None and not list(downloads.glob("*.json"))
                lesson.finish(ui)
        assert original.is_file() and all(not p.exists() for p in first["temporary"])
        with trial.running_class(source) as second:
            with trial.windows(second, queue.SimpleQueue(), downloads, headless=True) as ui:
                partial = start(ui, evidence)
                sample, = lesson.refresh(ui)
                page = lesson.restore(ui, original, url, text)
                confirm(ui, 0, "alone")
                draft = urlsplit(page.url)._replace(query="", fragment="").geturl()
                lesson.publish(ui, sample, evidence, page, draft, text)
                assert not command(ui, "check")["verified"]
                ready = lesson.grant(ui, evidence)
                lesson.show(ui, "student")
                lesson.choose(ui, sample)
                assert not command(ui, "check")["verified"]
                lesson.choose(ui, ready)
                confirm(ui, 1, "helped")
                assert not command(ui, "check")["verified"]
                example = ui.guide.locator("#review-example")
                lesson.choose(ui, sample)
                expect(example).to_be_hidden()
                lesson.choose(ui, ready)
                example.locator("summary").click()
                expect(ui.guide.locator("#review-code")).to_be_visible()
                practice = ui.guide.locator("#review-code").input_value()
                assert "max(0, x + y)" in practice
                ui.guide.locator("#review-panel").screenshot(path=evidence / "retry.png")
                lesson.submit(ui, sample, ready, text, evidence, partial=practice)
                confirm(ui, 2, "helped")
                expect(example).to_be_hidden()
                revised = reconfirm(ui, evidence)
                completed = reconcile(ui, evidence, partial, revised)
                lesson.finish(ui)
        assert all(not p.exists() for p in second["temporary"])
        if tour:
            inspect_session(tour, partial, completed, evidence)
    assert not downloads.exists()
    files = ("guide.html", "trial.py", "trial_drafts.py", "trial_review.py", "trial_receipts.py", "trial_import.py")
    summary = dict(passed=True, synthetic=True, automated=True, faculty_acceptance=False, production_approved=False,
                   source_sha256={f: sha256((resources / f).read_bytes()).hexdigest() for f in files},
                   restored_private=True, same_assignment=True, improved_score=True, mixed_policy_rejected=True,
                   later_improvement_reconfirmed=True, fresh_export_pair_required=True,
                   temporary_directories_removed=True, partial_and_final_records_checked=True,
                   offline_reader_sha256=sha256(tour.read_bytes()).hexdigest() if tour else None)
    (evidence / "faculty.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("Automated facilitator workflow passed. No human assessment was recorded.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--tour", type=Path, help="Check the locally built Mac tour with both records")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve(), args.tour)
