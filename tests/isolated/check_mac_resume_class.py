"""Run a browser restart and exact-answer recovery in the installed Mac trial.

Use the disposable install's .local/venv/bin/python -IB. No existing student
data, portal addresses, profiles, deployment credentials or uploads are used.
Pass --follow-guide to make the one-line edit shown in START.html rather than
using the instructor's alternative worked solution.
"""
from __future__ import annotations

import argparse
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import plistlib
import queue
import runpy
import sys
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
PORTAL = runpy.run_path(str(HERE / "check_mac_portal_trial.py"))
AUTHOR = runpy.run_path(str(HERE / "check_mac_trial_authoring.py"))
SHOW = AUTHOR["show"]
REFRESH = AUTHOR["refresh"]
RELEASE = "10.49.8"
APPLICATION = "9f857c1a409a6b886df3f61277480d832114e8f5e6abc3b1bf95a874d72e35bc"


FLOOR_LINE = "blocks = extra_minutes // 10"
GUIDE_LINE = "blocks = (extra_minutes + 9) // 10"
COMMENT = "\n# 세 번째 제출\n"


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def watch(student, room, actions, errors):
    assert student.url.startswith(room["origin"] + "/app/student")
    student.on("pageerror", lambda _: errors.append("student page"))
    student.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
    student.on("request", lambda r: actions.append(parse_qs(r.post_data or "").get("action", ["submit"])[0])
               if r.method == "POST" and r.url.endswith("/submissions") else None)
    student.set_viewport_size(dict(width=1366, height=970))


def logout(student):
    student.bring_to_front()
    student.get_by_role("button", name="로그아웃", exact=True).click()
    expect(student.locator("form input[name=student_key]")).to_be_visible()
    assert student.evaluate("!sessionStorage.length && !localStorage.length")
    expect(student.get_by_test_id("practice-editor-code")).to_have_count(0)


def practice(student, code, passed):
    get = student.get_by_test_id
    expect(get("practice-editor-code")).to_have_value(code, timeout=20000)
    get("practice-editor-run").click()
    expect(get("practice-editor-results")).to_have_text(f"{passed} / 3 통과", timeout=30000)


def send(ui, student, code, score, previous, records, evidence):
    get = student.get_by_test_id
    practice(student, code, 3 if score == 100 else 2)
    get("practice-editor-use").click()
    expect(get("web-submission-preview")).to_have_text(code)
    expect(get("web-submission-send")).to_be_disabled()
    expect(get("web-submission-confirm")).not_to_be_checked()
    assert ui.room["status"]()["attempts"] == len(records)
    get("web-submission-confirm").check()
    with student.expect_response("**/submissions") as accepted:
        get("web-submission-send").click()
    assert accepted.value.status == 202
    response = accepted.value.json()["result"]
    assert not response["replayed"]
    sid = response["submission_id"]
    assert sid not in {pair[0] for pair in records}
    records.append((sid, code.encode()))
    expect(get("web-submission-receipt")).to_have_attribute("data-submission-id", sid)
    card = student.locator(f'article[data-score-assignment="{ui.room["assignment"]}"]')
    expect(card.locator("dd").nth(0)).to_have_text(f"{score} / 100점", timeout=60000)
    expect(card.locator("dd").nth(1)).to_have_text("—" if previous is None else f"{previous} / 100점")
    card.screenshot(path=evidence / f"score-{len(records)}.png", animations="disabled",
                    mask=[card.get_by_text("KST", exact=False)], mask_color="#e2e8f0")
    REFRESH(ui)
    best = max(score, previous or 0)
    assert ui.room["status"]() == dict(attempts=len(records), latest=score, best=best)
    expect(ui.guide.locator("#latest")).to_have_text(f"{score}점")
    expect(ui.guide.locator("#best")).to_have_text(f"{best}점")
    print("Confirmed submission", len(records), "score", score, "previous best", previous, flush=True)


def restore(ui, student, records, actions, evidence, *, repeat=False):
    index = len(records)
    sid, payload = records[-1]
    room = ui.room
    student.bring_to_front()
    get = student.get_by_test_id
    button = get("restore-server-submission")
    expect(button).to_contain_text(f"서버 제출본으로 이어서 실습 · 버전 {index}", timeout=15000)
    expect(get("practice-submitted-open")).to_have_count(0)
    expect(get("practice-editor-code")).to_have_count(0)
    assert student.evaluate("!sessionStorage.length && !localStorage.length")
    expected = ["submit", "restore"] * (index - 1) + ["submit"]
    if repeat:
        expected.append("restore")
    assert actions == expected
    card = student.locator(f'article[data-assignment="{room["assignment"]}"]')
    if index == 3:
        expect(card).to_contain_text("60 / 100점")
        expect(card).to_contain_text("100 / 100점")
    card.screenshot(path=evidence / f"task-{index}.png", animations="disabled",
                    mask=[card.get_by_text("KST", exact=False)], mask_color="#e2e8f0")
    with student.expect_response("**/submissions") as opened:
        button.click()
    response = opened.value
    assert response.status == 200 and "no-store" in response.headers["cache-control"]
    assert response.request.method == "POST"
    form = parse_qs(response.request.post_data)
    assert set(form) == {"action", "csrf", "revision", "submission_id"}
    assert form["action"] == ["restore"] and form["submission_id"] == [sid]
    data = response.json()["result"]
    assert data["submission_id"] == sid and data["revision"] == form["revision"][0]
    assert data["student_key"] == "990002" and data["course_key"] == room["course"]
    assert data["assignment_id"] == room["assignment"]
    assert data["source"] == base64.urlsafe_b64encode(payload).decode().rstrip("=")
    expect(get("practice-editor-code")).to_have_value(payload.decode(), timeout=20000)
    expect(get("practice-source-version")).to_have_text(f"서버 제출본 · 버전 {index}")
    assert actions == expected + ["restore"]
    assert room["status"]()["attempts"] == index
    if index != 2 and not repeat:  # Never export a screenshot of the solution.
        practice(student, payload.decode(), 2)
        get("practice-editor").screenshot(path=evidence / f"restore-{index}.png", animations="disabled")
    print("Verified exact server copy", index, "and unchanged submission count.", flush=True)


def edit_line(student, restored, before, after, *, comment=False):
    """Exercise actual textarea edits, keeping indentation and every other line."""
    editor = student.get_by_test_id("practice-editor-code")
    assert editor.input_value() == restored and restored.count(before) == 1
    start = restored.index(before)
    editor.focus()
    editor.evaluate("(el, range) => el.setSelectionRange(...range)", [start, start + len(before)])
    student.keyboard.insert_text(after)
    edited = restored.replace(before, after)
    assert editor.input_value() == edited
    if comment:
        editor.evaluate("el => el.setSelectionRange(el.value.length, el.value.length)")
        student.keyboard.insert_text(COMMENT)
        assert editor.input_value() == edited + COMMENT


def open_from_score(student):
    student.get_by_role("navigation", name="수업 메뉴").get_by_role("link", name="실습 과제", exact=True).click()


def lesson(trial, room, downloads, evidence, records, samples, *, follow_guide=False):
    commands = queue.SimpleQueue()
    actions, errors = [], []
    partial = room["samples"]["partial"]
    corrected = partial.replace(FLOOR_LINE, GUIDE_LINE) if follow_guide else room["samples"]["solution"]
    last = partial + COMMENT
    assert len({partial, corrected, last}) == 3
    with trial.windows(room, commands, downloads, headless=True) as ui:
        guide = ui.guide
        guide.locator("#resume-help summary").click()
        help_panel = guide.locator("#resume-help")
        for phrase in ("목록 새로고침", "학생 화면 열기", "서버 제출본으로 이어서 실습", "삭제"):
            expect(help_panel).to_contain_text(phrase)
        for width in (320, 1366):
            guide.set_viewport_size(dict(width=width, height=900))
            guide.emulate_media(color_scheme="dark" if width == 320 else "light")
            assert guide.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            help_panel.screenshot(path=evidence / f"guide-resume-{width}.png", animations="disabled")
        guide.locator("#resume-help summary").click()
        guide.locator("#partial").click()
        assert ui.step() and not ui.display.get("message")
        student = ui.pages["student"]
        watch(student, room, actions, errors)
        send(ui, student, partial, 60, None, records, evidence)
        logout(student)
        # Wait for the launcher to notice the invalidated student session. An
        # explicit catalogue refresh must really authenticate the demo account.
        REFRESH(ui)
        assert ui.catalog_error and not ui.display["assignments"]
        ui.guide.bring_to_front()
        ui.guide.locator("#refresh").click()
        assert ui.step() and not ui.catalog_error
        item, = ui.display["assignments"]
        assert item["ready"] and item["sample"]
        if not ui.display["selected"]:
            AUTHOR["choose"](ui, item)
        returned = SHOW(ui, "student")
        assert returned is not student
        watch(returned, room, actions, errors)
        restore(ui, returned, records, actions, evidence)
        if follow_guide:
            edit_line(returned, partial, FLOOR_LINE, GUIDE_LINE)
        else:
            returned.get_by_test_id("practice-editor-code").fill(corrected)
        expect(returned.get_by_test_id("practice-source-version")).to_have_text("버전 1에서 수정 중 · 미제출")
        send(ui, returned, corrected, 100, 60, records, evidence)
        if not follow_guide:
            assert returned.reload().ok
        score = returned.locator(f'article[data-score-assignment="{room["assignment"]}"]')
        # A full mark closes the remediation prompt. The course's normal
        # navigation still grants a return to the latest submitted file.
        expect(score).to_contain_text("자동채점 만점")
        open_from_score(returned)
        if follow_guide:
            # Direct navigation keeps the just-submitted file in this tab. Verify
            # it first, then reload and independently check the server's copy.
            get = returned.get_by_test_id
            expect(get("practice-open")).to_have_text("작성한 코드 이어서 실습")
            expect(get("practice-submitted-open")).to_have_count(0)
            get("practice-open").click()
            expect(get("practice-editor-code")).to_have_value(corrected, timeout=20000)
            assert get("practice-editor-code").input_value().encode() == records[1][1]
            assert actions == ["submit", "restore", "submit"] and room["status"]()["attempts"] == 2
            get("practice-editor-close").click()
            expect(get("practice-editor-code")).to_have_count(0)
            print("Verified version 2 from the course menu before reloading.", flush=True)
            assert returned.reload().ok
        restore(ui, returned, records, actions, evidence)
        if follow_guide:
            edit_line(returned, corrected, GUIDE_LINE, FLOOR_LINE, comment=True)
        else:
            returned.get_by_test_id("practice-editor-code").fill(last)
        expect(returned.get_by_test_id("practice-source-version")).to_have_text("버전 2에서 수정 중 · 미제출")
        send(ui, returned, last, 60, 100, records, evidence)
        if follow_guide:
            assert returned.reload().ok
            open_from_score(returned)
            restore(ui, returned, records, actions, evidence)
            get("practice-editor-close").click()
            expect(get("practice-editor-code")).to_have_count(0)
        logout(returned)
        prior_browser = ui.browser
        prior_browser.close()
    ui.detach()
    with trial.windows(room, commands, downloads, headless=True, session=ui) as ui:
        assert ui.browser is not prior_browser and not prior_browser.is_connected()
        student = SHOW(ui, "student")
        watch(student, room, actions, errors)
        restore(ui, student, records, actions, evidence, repeat=follow_guide)
        teacher = SHOW(ui, "teacher")
        assert len({teacher.context, student.context, ui.guide.context}) == 3
        comparison = SHOW(ui, "review-compare")
        assert comparison.url.endswith("/submissions/" + records[2][0] + "/compare/" + records[1][0])
        expect(comparison.get_by_test_id("submission-case-changes")).to_contain_text("다시 확인 2개")
        expect(comparison.locator("pre.source-code")).to_contain_text("+# 세 번째 제출")
        if follow_guide:
            diff = comparison.locator("pre.source-code").inner_text().splitlines()
            assert "-    " + GUIDE_LINE in diff and "+    " + FLOOR_LINE in diff
        peer = PORTAL["check_class_guide"](ui, room, lambda role: SHOW(ui, role), teacher, student, evidence)
        assert peer not in {record[0] for record in records}
        semester = SHOW(ui, "semester")
        assert semester.context == teacher.context
        PORTAL["check_semester_exports"](ui, semester, RELEASE, records, peer, samples=samples)
        assert not errors and actions == ["submit", "restore"] * 3 + (["restore"] if follow_guide else [])
        ui.guide.bring_to_front()
        ui.guide.locator("#finish").click()
        ui.guide.locator("#confirm-finish").click()
        assert not ui.step()
        return ui.browser.version


def check(root, evidence, *, follow_guide=False):
    os.umask(0o077)
    resources = root / "Autograde Python.app/Contents/Resources"
    source = root / ".runtime/Autograde-Institution-Python/source"
    assert digest(resources / "trial.py") == APPLICATION
    assert plistlib.loads((resources.parent / "Info.plist").read_bytes())["CFBundleShortVersionString"] == RELEASE
    runpy.run_path(str(HERE / "check_mac_trial_startup.py"))["check_private_runtime"](root)
    os.environ["PATH"] = (f"{root}/.local/nginx/commands:{root}/.local/bin:/usr/local/bin:"
                          "/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    sys.path.insert(0, str(resources))
    import trial

    assert trial.RESOURCES == resources and trial.STUDENT == "990002"
    trial.verify_source(source)
    trial.verify_web(source)
    trial.check_tools()
    trial.docker_check()
    sys.path[:0] = [str(source / p) for p in ("src", "scripts", "tests/isolated")]
    evidence.mkdir(mode=0o700)
    records, samples = [], {}
    with TemporaryDirectory() as temp:
        downloads = Path(temp).resolve() / "downloads"
        with trial.running_class(source) as room:
            PORTAL["check_https"](room, source)
            browser = lesson(trial, room, downloads, evidence, records, samples, follow_guide=follow_guide)
        assert all(not path.exists() for path in room["temporary"])
    assert not downloads.exists()
    report = dict(release="R" + RELEASE, passed=True, local=True, synthetic=True, production_approved=False,
                  browser=browser, application_sha256=APPLICATION, guide_sha256=digest(resources / "guide.html"),
                  source_manifest_sha256=digest(source / ".autograde-source-manifest.json"),
                  static_inventory_sha256=digest(root / ".runtime/static-portal/inventory.json"),
                  restored_versions=[1, 2, 3], recovered_after=["guide_login", "reload", "browser_restart"],
                  exact_server_answer=True, restore_generated_no_submission=True, feedback_previous_best=[None, 60, 100],
                  scores=[60, 100, 60], distinct_submissions=len({pair[0] for pair in records}),
                  peer_scores=[60, 100], class_submitted=2, class_missing=1, cohort_submissions=5,
                  class_improved=1, all_students_csv_and_sources=True, latest_version=3, best_version=2,
                  temporary_directories_removed=True, screens={p.name: digest(p) for p in sorted(evidence.glob("*.png"))})
    if follow_guide:
        report.update(followed_guide=True, one_line_edit=True, local_version_two=True,
                      comparison_verified=True, repeated_latest_restore=True,
                      recovered_after=["guide_login", "reload", "reload", "browser_restart"],
                      restored_versions=[1, 2, 3, 3])
    report["samples_sha256"] = PORTAL["write_samples"](evidence, report, samples)
    (evidence / "resume.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified synthetic class cleanup and the instructor-only semester bundle.", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--follow-guide", action="store_true",
                        help="Edit one line as in START.html, undo it and append the third submission comment.")
    args = parser.parse_args()
    check(args.prepared.resolve(strict=True), args.evidence.absolute(), follow_guide=args.follow_guide)
