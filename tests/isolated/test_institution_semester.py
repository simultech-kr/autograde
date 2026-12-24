"""Opt-in Python semester rehearsal against the installed release behind loopback HTTPS."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import secrets
import tempfile
from urllib.parse import urlsplit

import pytest

from autograde import python_semester
from autograde.domain import utc_iso
import test_python_institution_install as installation
from test_institution_table_browser import _teacher_page


STUDENT = "993001"
LESSONS = ("02-signal", "10-summary")
KST = timezone(timedelta(hours=9))


def _capture(panel, screens, key):
    if screens:
        panel.screenshot(path=screens / (key + ".png"), animations="disabled")


def _schedule(page, root, course, admin, screens):
    from playwright.sync_api import expect

    assert page.goto(root + "/assignments/new").ok
    panel = page.locator("[data-term-picker]")
    panel.locator("summary").click()
    # The week follows the chosen lesson order, not the textbook numbering or click order.
    for key in reversed(LESSONS):
        panel.locator(f'input[value="{key}"]').check()
    now = datetime.now(KST).replace(second=0, microsecond=0)
    start, due = now - timedelta(hours=1), now + timedelta(days=1)
    panel.locator("input[name=term_start]").fill(start.strftime("%Y-%m-%dT%H:%M"))
    panel.locator("input[name=term_due]").fill(due.strftime("%Y-%m-%dT%H:%M"))
    panel.locator("button[type=submit]").click()
    preview = page.locator("[data-term-schedule]")
    expect(preview).to_be_visible()
    assert not admin.list_drafts(course)
    for week, key in enumerate(LESSONS):
        expect(preview).to_contain_text(python_semester.public_lab(key)["title"])
        for field, stamp in (("start", start), ("due", due)):
            expected = (stamp + timedelta(weeks=week)).strftime("%Y-%m-%dT%H:%M")
            expect(preview.locator(f'input[name={field}_{key[:2]}]')).to_have_value(expected)
    _capture(preview, screens, "schedule")
    preview.locator("[data-term-confirm]").click()
    receipt = page.locator("[data-term-result]")
    expect(receipt).to_be_visible()
    _capture(receipt, screens, "drafts")
    links = receipt.locator('a[href*="/drafts/"]').evaluate_all("xs => xs.map(x => x.href)")
    assert len(links) == len(set(links)) == len(admin.list_drafts(course)) == len(LESSONS)
    for week, (key, link) in enumerate(zip(LESSONS, links, strict=True)):
        assert link.startswith(root + "/drafts/")
        draft_id = urlsplit(link).path.rsplit("/", 1)[1]
        draft = admin.get_draft(course, draft_id)
        assert draft["title"] == python_semester.public_lab(key)["title"]
        assert draft["visibility"] == "draft" and draft["latest_check"] is None
        assert not draft["published_assignment_id"] and not draft["can_publish"]
        offset = timedelta(weeks=week)
        assert draft["opens_at"] == utc_iso(start + offset)
        assert draft["due_at"] == utc_iso(due + offset)
        # Only approve the original, pinned course materials in this test.
        lesson = python_semester.lesson(key)
        for section, roles in (("starter", ("starter",)), ("grading", ("solution", "negative"))):
            sources = admin.python_sources(course, draft_id, draft["revision"], section)
            assert sources == {role: lesson[role + ".py"] for role in roles}
    with admin.state._connection() as db:
        assert not db.execute("SELECT 1 FROM bundle_assignment_releases WHERE course_key=?", (course,)).fetchone()
    print("Installed HTTPS semester · preview without writes, two private drafts, KST → UTC and 7-day gap", flush=True)
    return links


def _back_to_schedule(page, root, number):
    from playwright.sync_api import expect

    back = page.get_by_role("link", name="Python 학기 일정", exact=True)
    expect(back).to_have_count(1)
    back.click()
    address = urlsplit(page.url)
    assert address.path == urlsplit(root).path + "/assignments/semester"
    assert address.fragment == "term-" + number
    expect(page.locator("#term-" + number)).to_be_in_viewport()


def _check_together(page, root, links, course, admin, screens):
    """Review the same pinned files that were just read from the private drafts."""
    from playwright.sync_api import expect

    page.get_by_role("link", name="학기 일정 전체 보기").click()
    overview = page.locator("[data-term-overview]")
    states = overview.locator(".term-state")
    expect(states).to_have_text(["초안 · 검증 전 →"] * len(LESSONS))
    assert all(python_semester.lesson(k)["solution.py"] not in page.locator("body").text_content()
               for k in LESSONS)
    overview.get_by_role("link", name="기본 실습 일괄 검증").click()
    review = page.locator("[data-term-checks]")
    expect(review.locator(".term-check")).to_have_count(len(LESSONS))
    approve = review.locator("input[name=trusted_code]")
    run = review.locator("button[type=submit]")
    expect(run).to_be_disabled()
    expect(approve).not_to_be_checked()
    for key in LESSONS:
        row = review.locator(".term-check").filter(has=page.locator(f"input[name=check_{key[:2]}]"))
        row.locator("summary").click()
        source = python_semester.lesson(key)
        assert row.locator("pre").all_text_contents() == [source[r + ".py"] for r in ("starter", "solution", "negative")]
        row.locator("summary").click()
        row.locator("input").check()
    expect(review.locator("[data-check-count]")).to_have_text("2개 중 2개 선택")
    approve.check()
    _capture(review, screens, "validation-review")
    run.click()
    expect(overview).to_be_visible()
    # Do not reload or press the manual refresh control. Observe progress in this same document.
    progress = overview.locator("[data-term-progress]")
    pending = int(overview.get_attribute("data-checking"))
    assert pending > 0
    expect(progress).to_contain_text("자동으로 확인")
    _capture(overview, screens, "validation-pending")
    expect(progress).to_contain_text("검증이 끝났습니다", timeout=260_000)
    expect(states).to_have_text(["초안 · 검증 통과 →"] * len(LESSONS))
    expect(overview.locator("[data-check-review]")).to_have_count(0)
    _capture(overview, screens, "validation-complete")
    jobs = []
    for key, link in zip(LESSONS, links, strict=True):
        draft_id = urlsplit(link).path.rsplit("/", 1)[1]
        draft = admin.get_draft(course, draft_id)
        assert draft["visibility"] == "draft" and draft["can_publish"] and not draft["published_assignment_id"]
        job = draft["latest_check"]
        assert job["status"] == "succeeded" and job["revision"] == draft["revision"] == 1
        jobs.append(job["job_id"])
        overview.locator("#term-" + key[:2] + " a").click()
        assert urlsplit(page.url).path == urlsplit(link).path
        _back_to_schedule(page, root, key[:2])
    assert len(set(jobs)) == len(LESSONS)
    print("Installed HTTPS semester · private batch review, automatic status and draft navigation verified", flush=True)
    return jobs


def _publish(page, link, course, admin, visibility, *, job_id=None):
    from playwright.sync_api import expect

    assert page.goto(link).ok
    draft_id = urlsplit(link).path.rsplit("/", 1)[1]
    if job_id is None:
        page.locator("[name=trusted_code]").check()
        page.locator('form[action$="/checks"] button[type=submit]').click()
    expect(page.locator("[data-student-preview-link]")).to_be_visible(timeout=130_000)
    checked = admin.get_draft(course, draft_id)
    assert checked["can_publish"] and not checked["published_assignment_id"]
    if job_id is not None:
        assert checked["latest_check"]["job_id"] == job_id
    assert [c["score"] for c in checked["latest_check"]["details"]["cases"]] == [100, checked["negative_score"]]
    publish = page.locator('form[action$="/publish"]')
    publish.locator("[name=confirm]").check()
    publish.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    draft = admin.get_draft(course, draft_id)
    assert draft["visibility"] == visibility and draft["published_assignment_id"]
    assert draft["release_due_at"] == checked["due_at"]
    if job_id is not None:
        with admin.state._connection() as db:
            saved, = db.execute("SELECT job_id,assignment_id FROM instructor_assignment_jobs "
                                "WHERE course_key=? AND draft_id=?", (course, draft_id))
            assert tuple(saved) == (job_id, draft["published_assignment_id"])
    return draft


def _submit(demo, teacher, portal, api, course, draft):
    route = "/student/api/course/" + course
    assignment = draft["published_assignment_id"]
    current = portal.request(route)["result"]
    row, = current["overview"]["assignments"]
    assert row["assignment_id"] == assignment and row["due_at"] == draft["due_at"]
    claim = portal.request(route + "/claims", form=dict(
        assignment_id=assignment, csrf=current["csrf"], request_id=secrets.token_hex(16)))["result"]["claim"]
    assert claim["api_url"] == api.public_base_url
    lesson = python_semester.lesson(LESSONS[0])
    client = demo["redeem"](api, claim["code"], assignment, starter_source=lesson["starter.py"].encode())
    try:
        entry, = client.request("/v1/accepted-assignments")["assignments"]
        assert entry["practice_examples"] == [
            {k: case[k] for k in ("title", "input", "output")} for case in draft["tests"] if case["public"]]
        with tempfile.TemporaryDirectory() as tmp:
            bundles = installation.BundleStore(Path(tmp).resolve())
            ids = set()
            for role, expected, previous in (("negative", 60, None), ("solution", 100, 60)):
                source = lesson[role + ".py"].encode()
                sid, result = demo["submit"](client, assignment, bundles, source)
                ids.add(sid)
                assert result["score"] == expected and (result.get("previous_best") or {}).get("score") == previous
                overview = portal.request(route + "/assignments/" + assignment)["result"]["overview"]
                recent, = overview["latest"]
                assert recent["submission_id"] == sid and recent["score"] == expected
                assert recent.get("previous_best_score") == previous
                record = sid, expected, result["source_sha256"]
                installation._check_grade_files(teacher, course, "latest", record, source, student_key=STUDENT)
            assert len(ids) == 2
            installation._check_grade_files(teacher, course, "best", record, source, student_key=STUDENT)
    finally:
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    print("Installed HTTPS semester · current lesson claimed, 60 → 100, previous best and CSV/ZIP sources matched", flush=True)
    return record, source


def _check_opening(teacher, demo, base, course, current, future):
    """One opened submission and one scheduled lesson across all instructor surfaces."""
    api = f"/instructor/api/v1/courses/{course}"
    overview = teacher.request(base + "/submissions?legacy=1").decode()
    assert f'data-assignment-id="{current}"' in overview and f'data-assignment-id="{future}"' not in overview
    assert 'data-total="1" data-submitted="1" data-unsubmitted="0"' in overview
    detail = teacher.request(base + "/assignments/" + future).decode()
    assert "KST부터 제출 현황을 집계합니다." in detail
    assert f"/submissions?assignment_id={future}" not in detail
    room = teacher.request(api + "/classroom")
    assert [a["assignment_id"] for a in room["assignments"]] == [current]
    teacher.request(api + "/classroom?assignment_id=" + future, expected=(404,))
    settings = base + "/settings"
    form = installation._results_form(teacher.request(settings), settings, demo["field"])
    assert form["action"] == "enable"
    teacher.request(settings + "/results-screen", expected=(303,), form=form)
    try:
        data = teacher.request(api + "/results")
        assert [a["assignment_id"] for a in data["assignments"]] == [current]
        assert data["summary"]["submitted"] == 1 and data["summary"]["unsubmitted"] == 0
        assert data["total"] == 1 and data["rows"][0]["score"] == 100
        assert teacher.request(api + "/results?status=unsubmitted")["total"] == 0
        assert teacher.request(api + "/results?progress_only=1")["version"] == data["version"]
        for suffix in ("", "&progress_only=1"):
            response = teacher.request(api + "/results?assignment_id=" + future + suffix, expected=(404,))
            assert response["error"]["code"] == "not_found"
    finally:
        form = installation._results_form(teacher.request(settings), settings, demo["field"])
        assert form["action"] == "disable"
        teacher.request(settings + "/results-screen", expected=(303,), form=form)
    print("Installed HTTPS semester · one active result and zero missing across Next, HTML and classroom", flush=True)


def _exercise(demo, teacher, root, web, api, admin, screens, *, batch=False, opening=False):
    csrf = demo["field"](teacher.request("/instructor/admin"), "csrf")
    base = teacher.request("/instructor/courses", expected=(303,), form=dict(
        csrf=csrf, code="py105", name="Python 학기 실습", year="2026", semester="2",
        section="05", description="합성 수업"))
    course = base.split("/")[2]
    teacher.request(base + "/status", expected=(303,), form=dict(csrf=csrf, confirm="yes", status="active"))
    pin = installation.enroll_one(demo, teacher, course, STUDENT)
    portal = demo["Browser"](web)
    token = portal.request("/student/api/bootstrap")["result"]["csrf"]
    auth = portal.request("/student/api/login", form=dict(student_key=STUDENT, password=pin, csrf=token))
    assert auth["result"]["student"] == {"student_key": STUDENT, "verified": True}
    route = "/student/api/course/" + course
    try:
        with _teacher_page(teacher, root, web, base) as page:
            home = web.public_base_url + base
            first, second = _schedule(page, home, course, admin, screens)
            assert not portal.request(route)["result"]["overview"]["assignments"]
            jobs = (None, None)
            if batch:
                jobs = _check_together(page, home, (first, second), course, admin, screens)
                assert not portal.request(route)["result"]["overview"]["assignments"]
            current = _publish(page, first, course, admin, "open", job_id=jobs[0])
            record, source = _submit(demo, teacher, portal, api, course, current)
            future = _publish(page, second, course, admin, "scheduled", job_id=jobs[1])["published_assignment_id"]
            info = portal.request(route)["result"]
            row, = info["overview"]["assignments"]
            assert row["assignment_id"] == current["published_assignment_id"]
            assert not portal.request(route + "/assignments/" + future)["result"]["overview"]["assignments"]
            rejected = portal.request(route + "/claims", expected=(403,), form=dict(
                assignment_id=future, csrf=info["csrf"], request_id=secrets.token_hex(16)))
            assert rejected["error"]["code"] == "assignment_claim_denied"
            assert page.goto(web.public_base_url + base + "/assignments").ok
            page.get_by_role("link", name="Python 학기 일정", exact=True).first.click()
            overview = page.locator("[data-term-overview]")
            assert overview.locator(".term-state").all_text_contents() == ["진행 중 →", "수령 예정 →"]
            _capture(overview, screens, "overview")
            if batch:
                overview.locator("#term-10 a").click()
                assert urlsplit(page.url).path == base + "/assignments/" + future
                _back_to_schedule(page, home, "10")
                print("Installed HTTPS semester · published original batch jobs once and returned to lesson 10", flush=True)
            # Publishing a later lesson must not penalize students before its first possible claim.
            if opening:
                _check_opening(teacher, demo, base, course, current["published_assignment_id"], future)
            for policy in ("latest", "best"):
                installation._check_grade_files(teacher, course, policy, record, source, student_key=STUDENT)
            print("Installed HTTPS semester · scheduled lesson hidden from student and early claim denied", flush=True)
            print("Installed HTTPS semester · both faculty statuses, no future grades in either CSV or ZIP", flush=True)
    finally:
        portal.request("/student/api/logout", form=dict(csrf=auth["result"]["csrf"]))


def test_institution_semester(request, isolated_image, monkeypatch, tmp_path):
    option = request.config.getoption
    if not option("--rehearse-institution-install") or option("--python-editor-browser") != "chrome":
        pytest.skip("Requires an explicit disposable installation rehearsal and Chrome")
    if not option("--candidate-archive") or not option("--candidate-sha256"):
        pytest.skip("Provide the trusted installer and its independent SHA-256")
    if option("--upgrade-from-archive") or option("--upgrade-from-sha256") or option("--institution-class-size"):
        pytest.skip("Use a fresh browser rehearsal separate from rollback and timed classes")
    original = installation._check_precheck_lesson
    completed = []
    batch = os.getenv("AUTOGRADE_CHECK_BATCH") == "1"
    opening = os.getenv("AUTOGRADE_CHECK_OPENING") == "1"
    monkeypatch.delenv("AUTOGRADE_CHECK_OPENING", raising=False)
    monkeypatch.delenv("AUTOGRADE_CHECK_BATCH", raising=False)
    screens = None
    if "AUTOGRADE_SEMESTER_SCREENS" in os.environ:
        screens = Path(os.environ["AUTOGRADE_SEMESTER_SCREENS"])
        screens.mkdir(mode=0o700, exist_ok=False)
        monkeypatch.delenv("AUTOGRADE_SEMESTER_SCREENS")

    def exercise(demo, teacher, root, web, api, admin, phase, saved):
        original(demo, teacher, root, web, api, admin, phase, saved)
        if phase == "fresh":
            _exercise(demo, teacher, root, web, api, admin, screens, batch=batch, opening=opening)
            completed.append(phase)

    monkeypatch.setattr(installation, "_check_precheck_lesson", exercise)
    installation.test_python_institution_from_clean_archive(request, isolated_image, tmp_path)
    assert completed == ["fresh"], "The installed HTTPS rehearsal did not exercise the semester picker"
