"""An OCI run is too slow to start the second case. A teacher recovers both receipts.

Run with --isolated-grading-image IMAGE@sha256:... --python-editor-browser chrome.
The clock jump affects only the evaluator's remaining budget. No case outputs,
student time limits, worker state, browser responses or scores are simulated.
"""
import base64
from http.client import HTTPConnection
from importlib.resources import files
import json
import os
import time
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from autograde import assignment_admin_grader
from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.course_runtime import CourseRuntimeRegistry, SharedCourseWorker
from autograde.fixed_stdio_grader import PortalContainerGrader
from autograde.instructor_web import InstructorWeb
from autograde.platform_bundle import BundleStore
from autograde.platform_bundle_worker import BundleSubmissionProcessor, GRADING_BUDGET_MESSAGE
from autograde.platform_portal import CoursePortal
from autograde.platform_service import StudentPlatformService
from autograde.platform_state import BundleSubmissionState as State
from autograde.workspace import WorkspaceBuilder

from test_fixed_stdio_acceptance import authoring
from test_fixed_stdio_capacity import COURSE, SECRET, create_session, request, serving
from test_python_recovery import _check_retry_workspace


def _interrupt_after_one_case(monkeypatch, processor, sid, delay):
    grader = processor.grader
    run = grader._run_case
    clock = SimpleNamespace(monotonic=lambda: 0.0)
    stages = []

    def slow_case(image, language, source, stdin, stage, seconds, *, work):
        evidence = run(image, language, source, stdin, stage, seconds, work=work)
        stages.append((stage, seconds, evidence["run"]["status"]))
        clock.monotonic = lambda: delay
        return evidence

    with monkeypatch.context() as scoped:
        # Do not patch the global time module or the actual OCI watchdog.
        scoped.setattr(assignment_admin_grader, "time", clock)
        scoped.setattr(grader, "_run_case", slow_case)
        outcome = processor.process(sid)
    assert stages == [("python_first", 2, 0)]
    assert outcome.state == State.INFRA_FAILED and outcome.changed
    assert not processor.process(sid).changed


def _select_receipts(origin, teacher, channel):
    from playwright.sync_api import expect, sync_playwright

    auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            page = browser.new_page(viewport={"width": 375, "height": 844}, locale="ko-KR")
            page.set_default_timeout(7000)
            page.route("**/*", lambda route: route.continue_(
                headers={**route.request.headers, "Authorization": auth}
            ) if route.request.url.startswith(origin + "/") else route.abort())
            course = origin + f"/courses/{COURSE}/instructor"
            assert page.goto(course).ok
            page.get_by_role("link", name="중단된 채점 확인").click()
            path = course + "/submissions/interrupted"
            expect(page).to_have_url(path)
            expect(page.get_by_role("main")).to_contain_text("서버의 전체 채점 시간이 부족했습니다")
            table = page.get_by_role("table")
            expect(table.get_by_role("checkbox")).to_have_count(2)
            for i in (1, 2):
                row = table.get_by_role("row").filter(has_text=f"QA-CAPACITY-{i:02d}")
                expect(row).to_contain_text("전체 채점 시간 부족")
                row.get_by_role("checkbox").check()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            retry = page.get_by_role("button", name="선택한 접수로 채점 복구")
            expect(retry).to_be_disabled()
            confirm = page.get_by_role("checkbox", name="선택한 모든 접수의 이전 채점 작업")
            assert not confirm.evaluate("el => el.checkValidity()")
            confirm.check()
            page.set_viewport_size({"width": 1280, "height": 800})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            with page.expect_response(lambda r: r.url == path and r.request.method == "POST") as response:
                retry.click()
            assert response.value.status == 303
            expect(page.get_by_role("heading", name="채점 복구 진행 상황")).to_be_visible()
            expect(page.locator("[data-recovery-badge]")).to_have_text(["채점 대기", "채점 대기"])
            assert page.url.startswith(path + "/requests/")
            receipt_url = page.url
            page.get_by_role("link", name="중단된 채점 목록", exact=True).first.click()
            expect(page.get_by_role("main")).to_contain_text("현재 중단된 채점이 없습니다")
            return receipt_url
        finally:
            browser.close()


def _verify_completed(origin, receipt_url, teacher):
    target = urlsplit(receipt_url)
    assert target.scheme == "http" and target.netloc == urlsplit(origin).netloc
    auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
    conn = HTTPConnection(target.netloc, timeout=7)
    try:
        # Reopen the page first. Passive polling needs the current browser's
        # session cookie and must never mint or renew it on its own.
        conn.request("GET", target.path, headers={"Authorization": auth})
        response = conn.getresponse()
        assert response.status == 200
        assert "2 / 2건 채점 완료" in response.read().decode()
        cookie = response.getheader("Set-Cookie").split(";", 1)[0]
        conn.request("GET", target.path + "/status", headers={"Authorization": auth, "Cookie": cookie})
        response = conn.getresponse()
        assert response.status == 200 and response.getheader("Set-Cookie") is None
        status = json.loads(response.read())
        assert status["completed"] == 2 and status["pending"] == 0
        assert [row["label"] for row in status["rows"]] == ["공개 완료"] * 2
    finally:
        conn.close()


def test_python_budget_exhaustion_preserves_scores_and_recovers_by_batch(
        authoring, tmp_path, monkeypatch, pytestconfig):
    channel = pytestconfig.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select --python-editor-browser chrome or chromium for the instructor recovery form")
    admin, state = authoring, authoring.state
    draft = admin.create_python_workshop(COURSE, creation_key=uuid4().hex)
    args = COURSE, draft["draft_id"], draft["revision"]
    job = admin.queue_check(*args, trusted_code_confirmed=True)
    assert admin.run_one()
    check = admin.get_check(COURSE, job["job_id"])
    assert check["status"] == "succeeded", check["details"]
    assignment = admin.publish(*args)
    store = BundleStore(admin.paths.bundles)
    courses = CourseAdminService(state)
    teacher = uuid4().hex
    instance = "budget-" + uuid4().hex
    private = files("autograde").joinpath("workshops/python_bicycle/instructor")
    answers = {}
    for score, name in ((60, "partial.py"), (100, "solution.py")):
        source = tmp_path / str(score)
        source.mkdir()
        (source / "main.py").write_bytes(private.joinpath(name).read_bytes())
        answers[score] = store.create_from_directory(source, kind="submission")

    with serving(None) as api, serving(None) as web, PortalContainerGrader(
            runtime=admin.grading_runtime, instance_label=instance) as grader:
        processor = BundleSubmissionProcessor(state=state, course_key=COURSE, grader=grader,
            workspace_builder=WorkspaceBuilder(admin.paths.workspaces), discard_completed_workspaces=True)
        api.facade = service = StudentPlatformService(state=state, course_key=COURSE, server_secret=SECRET,
            public_base_url=api.public_base_url, instructor_token=teacher, bundle_store=store)
        ui = InstructorWeb(courses, EnrollmentAdminService(state, SECRET), admin,
            authorize=service._authorize_instructor, secret=SECRET, web_url=web.public_base_url,
            bundle_store=store, submission_review=lambda key, auth, sid, index, **opts:
                service.instructor_submission_page(auth, sid, index, fragment=True, **opts))
        web.facade = CoursePortal({COURSE: service}, SECRET, web.public_base_url, api.public_base_url,
                                  courses=courses, instructor=ui)

        def submit(token, score, replay=False):
            bundle = answers[score]
            status, body = request(api, "POST", f"/v1/assignments/{assignment.assignment_id}/submissions",
                token, bundle.path.read_bytes(), {"Content-Type": "application/gzip",
                "Idempotency-Key": "budget-" + bundle.digest[:32]})
            assert status == 202 and body["replayed"] is replay
            return body["submission"]["submission_id"]

        pending = {}
        for index, old, new, delay in [(1, 60, 100, 119), (2, 100, 60, 121)]:
            token = "synthetic-" + uuid4().hex
            create_session(state, index, token)
            first = submit(token, old)
            assert processor.process(first).state == State.PUBLISHED
            assert not os.path.lexists(admin.paths.workspaces / first)
            sid = submit(token, new)
            receipt = state.get_bundle_receipt(sid)
            assert receipt.source_digest == answers[new].digest
            _interrupt_after_one_case(monkeypatch, processor, sid, delay)
            status, body = request(api, "GET", f"/v1/submissions/{sid}", token)
            assert status == 200
            latest = body["submission"]
            assert latest["state"] == "infra_failed" and "score" not in latest
            assert latest["received_at"] == receipt.received_at
            assert latest["failure"] == {"code": "sandbox_execution_failed", "message": GRADING_BUDGET_MESSAGE}
            assert latest["previous_best"]["submission_id"] == first
            assert latest["previous_best"]["score"] == old
            assert request(api, "GET", f"/v1/submissions/{sid}/result", token)[0] == 404
            pending[sid] = (receipt, token, latest["previous_best"], new)
            # An abandoned extraction is not the accepted source. Reusing it
            # instead of the original receipt would give a real syntax error.
            (admin.paths.workspaces / sid / "submission/main.py").write_bytes(b"if:\n")
        with state._connection() as db:
            assert db.execute("SELECT COUNT(*) FROM bundle_submission_results").fetchone()[0] == 2
        assert not state.list_bundle_submissions_for_processing(course_key=COURSE)
        rows = state.list_bundle_dashboard_rows(course_key=COURSE, assignment_id=assignment.assignment_id)
        assert {item.latest_submission_id for item in rows} == set(pending)
        assert all(item.latest_score is None and item.latest_state == State.INFRA_FAILED for item in rows)

        receipt_url = _select_receipts(web.public_base_url, teacher, channel)
        assert all(state.get_bundle_submission(sid).state == State.QUEUED for sid in pending)
        with state._connection() as db:
            events = db.execute("SELECT * FROM bundle_grading_retries").fetchall()
            assert len(events) == 2 and {row["submission_id"] for row in events} == set(pending)
            assert all(row["actor_id"] == "shared-instructor" for row in events)

        # Inspect exactly what each worker gives the real grader, before a
        # successful retry is discarded. The two students have opposite scores.
        retries = {row["retry_id"]: row["submission_id"] for row in events}
        grade = grader.grade
        checked = []

        def observe_retry(**kwargs):
            workspace = kwargs["workspace"]
            sid = retries[workspace.workspace_key]
            receipt, _, _, expected = pending[sid]
            original = (tmp_path / str(expected) / "main.py").read_bytes()
            _check_retry_workspace(state, admin.paths, workspace, receipt, original)
            checked.append(sid)
            return grade(**kwargs)

        monkeypatch.setattr(grader, "grade", observe_retry)
        registry = CourseRuntimeRegistry(courses, lambda key: (service, processor))
        pool = SharedCourseWorker(state, registry, worker_count=2, recovery_interval_seconds=.1)
        pool.start()
        try:
            deadline = time.monotonic() + 120
            while True:
                statuses = {state.get_bundle_submission(sid).state for sid in pending}
                if statuses == {State.PUBLISHED}:
                    break
                assert statuses <= {State.QUEUED, State.RUNNING, State.GRADED, State.PUBLISHED}
                assert time.monotonic() < deadline, statuses
                time.sleep(.05)
        finally:
            assert pool.stop(timeout=30)
        assert sorted(checked) == sorted(pending)
        _verify_completed(web.public_base_url, receipt_url, teacher)
        for sid, (receipt, token, previous, expected) in pending.items():
            original, retry_id = state.bundle_grading_inputs(sid)
            assert original == receipt and retry_id != sid
            assert not os.path.lexists(admin.paths.workspaces / retry_id)
            assert (admin.paths.workspaces / sid / "submission/main.py").read_bytes() == b"if:\n"
            status, payload = request(api, "GET", f"/v1/submissions/{sid}/result", token)
            assert status == 200
            current = payload["result"]
            assert current["submission_id"] == sid and current["score"] == expected
            assert current["source_sha256"] == receipt.source_digest
            assert current["previous_best"] == previous
            assert submit(token, expected, replay=True) == sid
        rows = state.list_bundle_dashboard_rows(course_key=COURSE, assignment_id=assignment.assignment_id)
        assert {row.latest_submission_id: row.latest_score for row in rows} == {
            sid: values[-1] for sid, values in pending.items()}
        assert all(row.submission_count == 2 and row.latest_state == State.PUBLISHED for row in rows)
        assert all(row.latest_received_at == pending[row.latest_submission_id][0].received_at for row in rows)
        with state._connection() as db:
            for table in ("bundle_submission_receipts", "bundle_submission_results"):
                assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 4
            assert not db.execute("PRAGMA foreign_key_check").fetchone()
        assert not grader.active_container_names
        assert not grader.reconcile_orphans()
    print("\nPYTHON_BUDGET_RECOVERY " + json.dumps(dict(students=2, interrupted=2, retried=2,
          completed_workspaces_removed=4, failed_workspaces_retained=2,
          latest=[100, 60], previous=[60, 100], browser=channel, synthetic=True), sort_keys=True))
