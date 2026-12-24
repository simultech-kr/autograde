"""Check restricted release policies in disposable Mac classes, from instructor form to student and guide."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import plistlib
from pathlib import Path
import queue
import re
import sys
import tempfile
import time

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import check_mac_trial_authoring as lesson
finally:
    sys.path.pop(0)


def publish(ui, policy, wait_for_release):
    page = lesson.show(ui, "author")
    card = page.locator("[data-python-quick-start]")
    expect(card.locator("[name=preset]")).to_have_value("python-addition")
    card.locator("button[type=submit]").click()
    revision = page.locator("[data-draft-revision]")
    expect(revision).to_have_text("1")
    url = page.url.split("?")[0].split("#")[0]
    form = page.locator('form[data-form-kind="problem"]')
    form.locator("[name=title]").fill(lesson.TITLE)
    text = form.locator("[name=description]").input_value()
    form.locator("[name=result_policy]").select_option(policy)
    if policy == "after_deadline":
        # The editor accepts minutes. Leave at least one minute for authoring
        # and grading before checking the real deadline, without changing clocks.
        interval = timedelta(minutes=2) if wait_for_release else timedelta(days=1)
        deadline = datetime.now(timezone(timedelta(hours=9))) + interval
        form.locator("[name=no_deadline]").uncheck()
        form.locator("[name=due_at]").fill(deadline.strftime("%Y-%m-%dT%H:%M"))
    form.locator("button[type=submit]").click()
    expect(revision).to_have_text("2")
    expect(form.locator("[name=result_policy]")).to_have_value(policy)
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    link = page.locator("#draft-publish [data-student-preview-link]")
    limit = time.monotonic() + 100
    while not link.is_visible():
        if time.monotonic() >= limit:
            raise AssertionError("Timed out waiting for the private Python validation")
        page.wait_for_timeout(800)
        assert page.goto(url).ok
    with page.context.expect_page(timeout=8_000) as opened:
        link.click()
    preview = opened.value
    result = preview.locator("[data-preview-result]")
    if policy == "score_only":
        expect(result).to_contain_text("점수만 공개")
        expect(result).not_to_contain_text(lesson.HINT)
    else:
        expect(result).to_contain_text("마감 전에는 공개 대기")
    preview.close()
    publish_form = page.locator('form[action$="/publish"]')
    publish_form.locator("[name=confirm]").check()
    publish_form.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    return text


def send(student, field, code):
    field.fill(code)
    get = student.get_by_test_id
    get("practice-editor-run").click()
    expect(get("practice-editor-results")).to_have_text("1 / 1 통과", timeout=30_000)
    get("practice-editor-use").click()
    expect(get("web-submission-preview")).to_have_text(code)
    get("web-submission-confirm").check()
    with student.expect_response("**/submissions") as accepted:
        get("web-submission-send").click()
    assert accepted.value.status == 202
    result = accepted.value.json()["result"]
    assert not result["replayed"]
    return result["submission_id"]


def exercise(ui, policy, evidence, wait_for_release):
    sample, = lesson.refresh(ui)
    assert sample["sample"] and sample["ready"]
    description = publish(ui, policy, wait_for_release)
    ready = lesson.grant(ui, evidence)
    student = lesson.show(ui, "student")
    task = student.locator("article[data-assignment]").filter(has_text=lesson.TITLE)
    key = task.get_attribute("data-assignment")
    assert key == ui.picker.selected_id
    article = student.locator(f'article[data-score-assignment="{key}"]')
    published = policy == "score_only"
    submissions = (lesson.SOLUTION, lesson.PARTIAL) if published else (lesson.PARTIAL,)
    ids = set()
    field = lesson.practice(student, description)
    for index, code in enumerate(submissions):
        submission = send(student, field, code)
        assert submission not in ids
        ids.add(submission)
        label = "결과 공개" if published else "채점 완료 · 공개 대기"
        expect(article).to_contain_text(label, timeout=60_000)
        score = (100, 60)[index] if published else None
        expect(article.locator("dd").nth(0)).to_have_text(f"{score} / 100점" if published else "점수 미확정")
        expect(article.locator("dd").nth(1)).to_have_text("100 / 100점" if index else "—")
        lesson.public_only(article.inner_text())
        expect(article.locator("details[data-status]")).to_have_count(0)
        if published:
            expect(article).to_contain_text("총점만 공개")
        else:
            expect(article).not_to_contain_text("60 / 100점")
        lesson.refresh(ui)
        overview, _ = ui.catalog(reconnect=False)
        receipt, = [r for r in overview["latest"] if r["assignment_id"] == key]
        assert receipt["submission_id"] == submission and receipt["version"] == index + 1
        assert receipt["state"] == ("published" if published else "graded")
        assert receipt["score"] == score and bool(receipt["published_at"]) == published
        assert receipt["feedback_policy"] == ("score_only" if published else None)
        assert not ui.display["grading"] and ui.display["attempts"] == index + 1
        # An accepted receipt counts once, even when no detailed result can be projected.
        summary = ui.display["classSummary"]
        assert summary["submitted"] == 1 and summary["enrolled"] == 3
        assert not summary["teachable"] and ui.display["cohortStage"] is None
        assert all(summary[field] is None for field in ("label", "focus", "missed", "graded", "improved", "perfect"))
        ui.guide.locator("#class-tab").click()
        expect(ui.guide.locator("#class-submitted")).to_have_text("1명")
        expect(ui.guide.locator("#class-perfect")).to_have_text("—")
        for control in ("class-lesson", "class-results", "class-example"):
            expect(ui.guide.locator("#" + control)).to_be_hidden()
        expect(ui.guide.locator("#class-panel")).not_to_contain_text(lesson.HINT)
        ui.guide.locator("#practice-tab").click()
        expect(ui.guide.locator("#grade-label")).to_have_text(label)
        expect(ui.guide.locator("#latest")).to_have_text(f"{score}점" if published else "—")
        expect(ui.guide.locator("#best")).to_have_text("100점" if published else "—")
        expect(ui.guide.locator("#tip")).to_contain_text("점수만 공개" if published else "공개 일정")
        assert all("힌트" not in ui.guide.locator(key).inner_text() for key in ("#tip", "#retry"))
        if published:
            expect(ui.guide.locator("#review-latest")).to_be_enabled()
            if index:
                comparison = lesson.show(ui, "review-compare")
                assert comparison.context == ui.profiles["teacher"]
                expect(comparison.get_by_test_id("submission-case-changes")).to_have_count(0)
                expect(comparison.locator("body")).to_contain_text("공개된 평가 항목")
                expect(comparison.locator("pre.source-code")).to_be_visible()
                expect(comparison.locator("body")).not_to_contain_text(lesson.HINT)
            else:
                expect(ui.guide.locator("#review-compare")).to_be_disabled()
        else:
            expect(ui.guide.locator("#receipt-actions")).to_be_hidden()
            assert not ui.picker.reviews
        article.screenshot(path=evidence / f"student-{index + 1}.png")
        ui.guide.locator('[aria-labelledby="scores"]').screenshot(path=evidence / f"guide-{index + 1}.png")
        if index + 1 < len(submissions):
            # A perfect score has no retry prompt. Return via the course breadcrumb.
            student.locator("[data-parent-link]").click()
            resume = task.get_by_test_id("practice-open")
            expect(resume).to_contain_text("이어서 실습")
            resume.click()
            expect(field).to_have_value(code, timeout=22_000)
    lesson.choose(ui, sample)
    expect(ui.guide.locator("#grade-label")).to_be_empty()
    expect(ui.guide.locator("#receipt-actions")).to_be_hidden()
    lesson.choose(ui, ready)
    expect(ui.guide.locator("#grade-label")).to_have_text(label)
    if wait_for_release and not published:
        print("Waiting for actual deadline and release of the same submission", flush=True)
        until = time.monotonic() + 155
        while ui.display["latest"] is None:
            assert time.monotonic() < until, ui.display["gradeLabel"]
            assert ui.step()
        overview, _ = ui.catalog(reconnect=False)
        receipt, = [r for r in overview["latest"] if r["assignment_id"] == key]
        assert receipt["state"] == "published" and receipt["submission_id"] == submission
        assert receipt["version"] == 1 and receipt["score"] == 60 and receipt["published_at"]
        summary = ui.display["classSummary"]
        assert summary["submitted"] == summary["graded"] == summary["missed"] == 1
        assert summary["teachable"] and summary["perfect"] == 0
        assert ui.picker.visible[key]["closed"]
        expect(ui.guide.locator("#grade-label")).to_have_text("결과 공개")
        expect(ui.guide.locator("#review-latest")).to_be_enabled()
        expect(ui.guide.locator("#review-compare")).to_be_disabled()
        expect(ui.guide.locator("#compare-hint")).to_contain_text("비교할 이전 답안이 없습니다")
        expect(ui.guide.locator("#tip")).to_contain_text("제출 코드와 피드백")
        review = lesson.show(ui, "review-latest")
        assert review.url.endswith("/submissions/" + submission)
        expect(review.get_by_test_id("submission-feedback")).to_contain_text(lesson.HINT)
        expect(ui.guide.locator("#latest")).to_have_text("60점")
        expect(ui.guide.locator("#student")).to_be_disabled()
        ui.guide.locator('[aria-labelledby="scores"]').screenshot(path=evidence / "released.png")
        student.reload()
        expect(article.locator("dd").first).to_have_text("60 / 100점", timeout=15_000)
        article.get_by_role("button", name=re.compile("^평가 항목")).first.click()
        expect(article.locator("details[data-status][open]").filter(has_text=lesson.HINT)).to_be_visible()
        lesson.public_only(article.inner_text(), feedback=True)
        article.screenshot(path=evidence / "student-released.png")
    print("Verified", policy, "· formal submissions", len(ids), flush=True)


def check(root: Path, evidence: Path, wait_for_release=False):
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
    for policy in ("after_deadline", "score_only"):
        folder = evidence / policy
        folder.mkdir(mode=0o700)
        with tempfile.TemporaryDirectory() as temp, trial.running_class(source) as room:
            downloads = Path(temp).resolve() / "trial"
            with trial.windows(room, queue.SimpleQueue(), downloads, headless=True) as ui:
                exercise(ui, policy, folder, wait_for_release)
                lesson.finish(ui)
        assert not downloads.exists() and all(not p.exists() for p in room["temporary"])
    report = dict(passed=True, synthetic=True, local=True, production_approved=False, release="R" + plistlib.loads((resources.parent / "Info.plist").read_bytes())["CFBundleShortVersionString"],
                  application_sha256=sha256((resources / "trial.py").read_bytes()).hexdigest(),
                  guide_sha256=sha256((resources / "guide.html").read_bytes()).hexdigest(),
                  after_deadline_before_release=dict(state="graded", score=None, hints=False),
                  release_after_real_deadline=wait_for_release,
                  score_only=dict(scores=[100, 60], best=100, hints=False),
                  temporary_directories_removed=True)
    (evidence / "policies.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--wait-for-release", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve(), args.wait_for_release)
