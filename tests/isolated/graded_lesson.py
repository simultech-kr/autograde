"""Compare three actual Python grades across the HTTPS portals and the device API."""
from __future__ import annotations

from contextlib import nullcontext
import csv
from hashlib import sha256
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

import check_first_course as first
from board_seat_enrollment import STUDENTS, enroll_pair, get_score, issue
from autograde.platform_bundle import BundleStore
from autograde.pilot_config import NextResultsPolicy, load_pilot_config
import demo_python_class as device


def _enable(session, key):
    # Only the CSV just rendered by first_course_server, never a user installation.
    folder = session.proxy.ca_path.parent
    assert folder.parent == first.ROOT / "build" and folder.name.startswith("tls-class-")
    config = folder / "pilot.csv"
    loaded = load_pilot_config(config)
    assert Path(loaded.values["data_root"]) == session.paths.root == folder / "data"
    policy = NextResultsPolicy(loaded)
    assert not policy()
    with config.open(encoding="utf-8", newline="") as f:
        rows = dict(csv.reader(f))
    rows.update(instructor_next_course_keys=key, instructor_next_results_enabled="true")
    tmp = config.with_suffix(".new")
    with tmp.open("x", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows(rows.items())
    tmp.replace(config)
    assert policy() == {key}


def _zip(page, row, expected, source):
    link = row.get_by_test_id("submission-download")
    url = link.get_attribute("href")
    assert url.endswith("/submissions/" + expected + "/download.zip")
    assert url.startswith("/courses/") and not urlsplit(url).netloc
    # Use the same authenticated Chrome tab and its test certificate, with
    # no separate HTTP client's certificate store or copied credentials.
    with page.expect_download() as event:
        link.click()
    download = event.value
    try:
        assert download.failure() is None
        with ZipFile(download.path()) as archive:
            files = [x for x in archive.namelist() if x.split("/")[-1] == "main.py"]
            assert len(files) == 1 and archive.read(files[0]).decode().strip() == source.strip()
    finally:
        download.delete()


def _launch(session, browser, private, failure=None):
    errors = []

    def new_page():
        context = browser.new_context(base_url=session.origin, locale="ko-KR", service_workers="block",
                                      viewport={"width": 1366, "height": 1000})
        context.set_default_timeout(12_000)
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(session.origin + "/")
                      else route.abort())
        context.on("weberror", lambda _: errors.append("page"))
        return context.new_page()

    admin, teacher, student, peer = (new_page() for _ in range(4))
    base, codes = first.create_class(admin, session)
    key = base.split("/")[2]
    first.permission_setup(admin, session, base, codes, teacher, private)
    invite, password = enroll_pair(teacher, [student, peer], base, private, relogin=True)
    print("PASS two enrolled students and assigned faculty", flush=True)
    task = first.publish(teacher, base, private, readiness=True)
    _enable(session, key)
    assert teacher.goto(base).ok
    teacher.get_by_test_id("course-lessons").locator('a[href$="/classroom?assignment_id=' + task + '"]').click()
    expect(teacher.locator('[data-stream="live"]')).to_be_visible()
    expect(teacher.get_by_test_id("room-receipts")).to_contain_text("미제출 2명")
    assert urlsplit(teacher.url).path == "/app/classroom"
    grade_url = teacher.get_by_test_id("room-receipts").get_by_role("link").get_attribute("href")
    assert grade_url.startswith("/app?") and task in grade_url
    results = teacher.context.new_page()
    assert results.goto(grade_url).ok
    expect(results.get_by_test_id("assignment-select")).to_have_value(task)
    expect(results.get_by_test_id("result-row")).to_have_count(2)
    # A reader may have the two dashboards open on separate displays.
    assert not teacher.evaluate("document.hidden") and not results.evaluate("document.hidden")
    teacher.locator('button[data-student="' + STUDENTS[0] + '"]').click()
    expect(teacher.get_by_test_id("classroom-current-score")).to_have_text("제출 없음")
    loads = []
    for page in (teacher, results):
        page.on("domcontentloaded", lambda _: loads.append(True))
    print("PASS new classroom and results with no submissions", flush=True)
    history = []
    main = "x, y = map(int, input().split())\n"

    def compare(current, previous):
        latest = get_score(student, key, task)
        sid = latest["submission_id"]
        assert get_score(peer, key, task) is None
        assert (latest["score"], latest["previous_best_score"]) == (current, previous)
        assert latest["previous_best_id"] == (history[-1] if history else None)
        assert latest["version"] == len(history) + 1 and sid not in history
        ledger = {r.student_key: r for r in session.state.list_bundle_dashboard_rows(
            course_key=key, assignment_id=task)}
        assert set(ledger) == set(STUDENTS) and not ledger[STUDENTS[1]].submission_count
        owner = ledger[STUDENTS[0]]
        assert (owner.submission_count, owner.latest_submission_id, owner.latest_score) == (len(history) + 1, sid, current)
        score = str(current) + " / 100점"
        best = "공개된 이전 점수 없음" if previous is None else str(previous) + " / 100점"
        expect(teacher.get_by_test_id("classroom-current-score")).to_have_text(score, timeout=30000)
        expect(teacher.get_by_test_id("classroom-previous-best")).to_contain_text(best)
        expect(teacher.get_by_test_id("room-receipts")).to_contain_text("미제출 1명")
        expect(teacher.get_by_test_id("classroom-counts")).to_contain_text("1 / 2명")
        row = results.get_by_test_id("result-row").filter(has_text=STUDENTS[0])
        notice = results.get_by_test_id("update-notice")
        expect(notice).to_be_visible(timeout=30000)
        expect(row.get_by_test_id("current-score")).to_have_attribute("data-label", "조회 당시 점수")
        if len(history) == 2:
            _zip(results, row, history[-1], main + "print(x + y)")
        notice.get_by_role("button").click()
        expect(row.get_by_test_id("current-score")).to_have_attribute("data-label", "최신 제출 점수")
        expect(row.get_by_test_id("current-score")).to_contain_text(score)
        expect(row.get_by_test_id("previous-best")).to_contain_text(best)
        assert row.get_by_test_id("submission-download").get_attribute("href").endswith("/" + sid + "/download.zip")
        assert not loads and not errors
        history.append(sid)
        print("PASS grade", len(history), current, previous, flush=True)
        return sid

    def inspect_grade(_panel, name, _folder):
        # first.exercise checks the student UI, receipt identities and hints.
        assert name in ("hint", "result")
        compare(*((60, None) if name == "hint" else (100, 60)))

    with patch.object(first, "capture", inspect_grade):
        web_ids = first.exercise(student, invite, task, private)
    assert web_ids == set(history) and len(history) == 2
    code = issue(student, key, task, session.api_origin)
    api = SimpleNamespace(public_base_url=session.api_origin, demo_tls_context=session.tls_context)
    client = device.redeem(api, code, task, starter_source=("# 계산식을 완성하세요.\n" + main).encode())
    answer = main + "print(abs(x + y))\n# third version\n"
    bundle = device._submission_bundle(BundleStore(private / "bundles"), answer.encode())
    route = f"/v1/assignments/{task}/submissions"
    body = bundle.path.read_bytes()
    assert bundle.digest == "sha256:" + sha256(body).hexdigest()
    retry = secrets.token_hex(16)
    def send():
        return client.request(route, archive=body, expected=(202,), idempotency_key=retry)
    accepted, duplicate = send(), send()
    sid = accepted["submission"]["submission_id"]
    assert not accepted["replayed"] and duplicate["replayed"] and duplicate["submission"]["submission_id"] == sid
    expect(teacher.get_by_test_id("classroom-current-score")).to_have_text("60 / 100점", timeout=60000)
    assert sid == compare(60, 100)
    graded = client.request(f"/v1/submissions/{sid}/result")["result"]
    assert (graded["submission_id"], graded["score"], graded["source_sha256"]) == (sid, 60, bundle.digest)
    assert (graded["previous_best"]["submission_id"], graded["previous_best"]["score"]) == (history[1], 100)
    row = results.get_by_test_id("result-row").filter(has_text=STUDENTS[0])
    _zip(results, row, sid, answer)
    student.set_viewport_size({"width": 390, "height": 950})
    student.emulate_media(color_scheme="dark")
    student.get_by_role("button", name="상태 새로고침", exact=True).click()
    banner = student.get_by_test_id("web-submission-receipt")
    expect(banner).to_contain_text("웹 제출 버전 2")
    expect(banner).to_contain_text("최신 제출 버전 3")
    expect(banner).not_to_contain_text("이번 제출")
    selected = student.locator('article[data-score-assignment="' + task + '"]')
    expect(selected.locator("dd").first).to_have_text("100 / 100점")
    expect(selected.locator("dt").first).to_have_text("버전 2 점수")
    selected.get_by_role("button", name=re.compile("최신 제출 보기")).click()
    expect(selected.locator("dd").first).to_have_text("60 / 100점")
    expect(selected.locator("dd").nth(1)).to_have_text("100 / 100점")
    expect(selected.locator("dt").first).to_have_text("이번 제출 점수")
    assert all(page.evaluate("document.documentElement.scrollWidth <= innerWidth") for page in (student, teacher, results))
    assert not loads and not errors and not student.evaluate("localStorage.length || sessionStorage.length")
    print("PASS historical versus latest score and source", flush=True)
    data = dict(browser=browser.version, official=3, students=2, send_attempts=4, channels=["web", "web", "ide_api"],
                current=[60, 100, 60], best_before=[None, 60, 100], same_receipt_retry=True, peer_submissions=0,
                instructor_reloads=len(loads), archive_checks=2, grading_workers=session.proxy.configured_workers)
    if failure is not None:
        from graded_interruption import recover
        data["recovery"] = recover(session, student, peer, teacher, results, invite, task, failure, history, password)
        assert not errors
    return data


def verify(web, lab, *, with_interruption=False):
    if with_interruption:
        from graded_interruption import fail_one_execution
    with TemporaryDirectory() as temp, (fail_one_execution(Path(temp)) if with_interruption else nullcontext()) as failure, \
            first.first_course_server(web, first.IMAGE, lab=lab) as session, \
            sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True, headless=True,
                args=[first.certificate_flag(session.proxy), "--no-proxy-server"]) as browser:
        result = _launch(session, browser, Path(temp), failure)
    assert not Path(temp).exists() and not session.paths.root.parent.exists()
    return result
