"""Crash a disposable grading pool before, during and after OCI execution."""
import base64
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from importlib.resources import files
import json
import multiprocessing
import os
from pathlib import Path
import signal
import subprocess
import threading
import time
from uuid import uuid4

import pytest

from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.course_deletion_runtime import configure_course_deletion
from autograde.course_runtime import CourseRuntimeRegistry, SharedCourseWorker
from autograde.fixed_stdio_grader import PortalContainerGrader
from autograde.grading_recovery import retry_interrupted
from autograde.instructor_web import InstructorWeb
from autograde.platform_bundle import BundleStore
from autograde.platform_bundle_worker import BundleSubmissionProcessor
from autograde.platform_portal import CoursePortal
from autograde.platform_service import StudentPlatformService
from autograde.platform_state import BundleSubmissionState, PlatformConflict, PlatformStateStore
from autograde.workspace import WorkspaceBuilder

from test_fixed_stdio_acceptance import authoring
from test_fixed_stdio_capacity import COURSE, SECRET, create_session, request, serving


def _check_retry_workspace(state, paths, workspace, receipt, original):
    """Check the running retry against the accepted owner and bytes, before disposal."""
    saved, retry_id = state.bundle_grading_inputs(receipt.submission_id)
    request = state.get_bundle_submission(receipt.submission_id)
    assert saved == receipt and request.state == BundleSubmissionState.RUNNING
    assert request.student_id == receipt.student_id and request.assignment_id == receipt.assignment_id
    assert retry_id.startswith("bretry_") and retry_id == workspace.workspace_key
    assert workspace.path == paths.workspaces / retry_id
    assert workspace.submission_path == workspace.path / "submission"
    source = workspace.submission_path / "main.py"
    for path in (workspace.path, workspace.submission_path, source):
        assert not path.is_symlink() and path.lstat().st_uid == os.geteuid()
    assert "sha256:" + workspace.source_sha256 == receipt.source_digest
    assert source.read_bytes() == original


def _pool_process(paths, runtime, instance, target_digest, checkpoint, control, orphans, interrupt_stage,
                  retry_input):
    """All queues, worker threads, database handles and graders are new on each start."""
    state = PlatformStateStore(paths.database)
    stopping = threading.Event()
    grading = threading.local()

    def pause():
        control.send(checkpoint)
        # Wait for the parent to kill this process, never simulate a failed grade.
        stopping.wait()

    class ObservedGrader(PortalContainerGrader):
        def grade(self, **kwargs):
            workspace = kwargs["workspace"]
            if retry_input is not None:
                try:
                    _check_retry_workspace(state, paths, workspace, *retry_input)
                except Exception:
                    # Surface a failed check before the parent's checkpoint timeout.
                    control.send("retry workspace mismatch")
                    raise
            grading.interrupt = checkpoint == "running" and "sha256:" + workspace.source_sha256 == target_digest
            with (paths.root / "grade-calls").open("a") as log:
                print(workspace.workspace_key, file=log)
            result = super().grade(**kwargs)
            assert not list(workspace.path.glob(".fixed-stdio-*"))
            return result

        def _run_case(self, image, language, source, stdin, stage, seconds, *, work):
            grading.executing = stage == interrupt_stage
            return super()._run_case(image, language, source, stdin, stage, seconds, work=work)

        def _execute(self, argv, *, timeout_seconds):
            command = tuple(argv[1:3])
            if (command in {("start", "--attach"), ("run", "--rm")}
                    and getattr(grading, "interrupt", False) and grading.executing):
                # Start the real, labeled student container detached so the
                # hard kill cannot leave an attached CLI process behind.
                if command == ("run", "--rm"):
                    created = subprocess.run([*argv[:3], "--detach", *argv[3:]], check=True,
                                             capture_output=True, text=True, timeout=30)
                    name = created.stdout.strip()
                    assert len(name) == 64 and all(c in "0123456789abcdef" for c in name)
                    # Keep this disposable auto-removing sandbox present
                    # until the freshly spawned worker reconciles it.
                    subprocess.run([runtime, "pause", name], check=True, capture_output=True, timeout=15)
                else:
                    name = argv[-1]
                    subprocess.run([runtime, "start", name], check=True, capture_output=True, timeout=15)
                status = subprocess.run([runtime, "inspect", "--format", "{{.State.Running}}", name],
                                        check=True, capture_output=True, timeout=15, text=True)
                if status.stdout.strip() != "true":
                    control.send("student container did not stay running")
                pause()
            return super()._execute(argv, timeout_seconds=timeout_seconds)

    class ObservedProcessor(BundleSubmissionProcessor):
        def process(self, submission_id):
            if checkpoint == "accepted" and state.get_bundle_submission(submission_id).source_digest == target_digest:
                pause()  # The pool picked up the receipt but has not started grading it.
            return super().process(submission_id)

        def _should_publish(self, assignment):
            if checkpoint == "graded":
                pause()  # The result transaction committed. Publication has not started.
            return super()._should_publish(assignment)

    with ObservedGrader(runtime=runtime, instance_label=instance) as grader:
        assert grader.reconcile_orphans() == orphans

        def factory(course):
            # The loopback HTTP service stays in the parent throughout the drill.
            return None, ObservedProcessor(state=state, course_key=course, grader=grader,
                                           workspace_builder=WorkspaceBuilder(paths.workspaces),
                                           discard_completed_workspaces=True)

        registry = CourseRuntimeRegistry(CourseAdminService(state), factory)
        pool = SharedCourseWorker(state, registry, worker_count=2, recovery_interval_seconds=.1)
        pool.start()
        try:
            control.recv()
        finally:
            stopping.set()
            assert pool.stop(timeout=30)
            assert not grader.active_container_names


@contextmanager
def _worker(admin, instance, target_digest, checkpoint=None, *, orphans=0, interrupt_stage=None,
            retry_input=None):
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    process = ctx.Process(target=_pool_process, args=(
        admin.paths, admin.grading_runtime, instance, target_digest, checkpoint, child, orphans, interrupt_stage,
        retry_input))
    process.start()
    child.close()
    try:
        yield process
        if checkpoint:
            assert parent.poll(150), f"worker did not reach {checkpoint}"
            assert parent.recv() == checkpoint
            process.kill()
        else:
            parent.send("stop")
        process.join(35)
        assert process.exitcode == (-signal.SIGKILL if checkpoint else 0)
    finally:
        parent.close()
        if process.is_alive():
            process.kill()
            process.join(10)
        process.close()


def _result(server, token, state, sid, process):
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        assert process.is_alive(), process.exitcode
        row = state.get_bundle_submission(sid)
        assert row.failure_code is None, row.failure_code
        if row.state == BundleSubmissionState.PUBLISHED:
            status, payload = request(server, "GET", f"/v1/submissions/{sid}/result", token)
            assert status == 200
            return payload["result"]
        time.sleep(.05)
    pytest.fail("the restarted pool did not publish the durable submission")


def _browser_recovery(admin, receipt, channel):
    from playwright.sync_api import expect, sync_playwright

    teacher = uuid4().hex
    auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
    state = admin.state
    store = BundleStore(admin.paths.bundles)
    courses = CourseAdminService(state)
    with serving(None) as web, sync_playwright() as pw:
        origin = web.public_base_url
        api = "http://127.0.0.1:18080"
        service = StudentPlatformService(state=state, course_key=COURSE, server_secret=SECRET,
            public_base_url=api, instructor_token=teacher, bundle_store=store)
        ui = InstructorWeb(courses, EnrollmentAdminService(state, SECRET), admin,
            authorize=service._authorize_instructor, secret=SECRET, web_url=origin,
            bundle_store=store, submission_review=lambda key, auth, sid, index, **opts:
                service.instructor_submission_page(auth, sid, index, fragment=True, **opts))
        web.facade = CoursePortal({COURSE: service}, SECRET, origin, api, courses=courses, instructor=ui)
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844}, locale="ko-KR")
            page.set_default_timeout(7000)
            page.route("**/*", lambda route: route.continue_(
                headers={**route.request.headers, "Authorization": auth}
            ) if route.request.url.startswith(origin + "/") else route.abort())
            base = origin + f"/courses/{COURSE}/instructor"
            assert page.goto(base).ok
            page.get_by_role("link", name="중단된 채점 확인").click()
            expect(page.get_by_role("table")).to_contain_text("QA-CAPACITY-01")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_role("link", name="답안·복구 확인").click()
            expect(page).to_have_url(base + "/submissions/" + receipt.submission_id)
            panel = page.get_by_role("region", name="채점 복구")
            expect(panel).to_contain_text("QA-CAPACITY-01")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            button = panel.get_by_role("button", name="이 접수로 채점 복구")
            button.click()
            assert not panel.locator("form").evaluate("form => form.checkValidity()")
            panel.get_by_role("checkbox").check()
            page.set_viewport_size({"width": 1280, "height": 900})
            with page.expect_response(lambda r: r.url.endswith("/retry")) as response:
                button.click()
            assert response.value.status == 303
            expect(panel).to_contain_text("복구를 1회 요청")
            expect(button).to_have_count(0)
            panel.get_by_role("link", name="중단된 채점 목록").click()
            expect(page.locator("main")).to_contain_text("현재 중단된 채점이 없습니다")
        finally:
            browser.close()


def _authorize_recovery(admin, worker, server, token, receipt, calls, expected, channel):
    state = admin.state
    sid = receipt.submission_id
    deadline = time.monotonic() + 45
    while state.get_bundle_submission(sid).state == BundleSubmissionState.RUNNING:
        assert worker.is_alive(), worker.exitcode
        assert time.monotonic() < deadline, "worker did not record the interruption"
        time.sleep(.05)
    interrupted = state.get_bundle_submission(sid)
    assert interrupted.state == BundleSubmissionState.INFRA_FAILED
    assert interrupted.failure_code == "worker_interrupted"
    assert receipt.received_at < receipt.due_at
    assert not state.list_bundle_submissions_for_processing(course_key=COURSE)
    # Let the live worker scan the queue again, and let a real deadline pass.
    remaining = datetime.fromisoformat(receipt.due_at.replace("Z", "+00:00")) - datetime.now(timezone.utc)
    assert remaining.total_seconds() <= 30
    time.sleep(max(.35, remaining.total_seconds() + .05))
    assert worker.is_alive() and state.get_bundle_submission(sid) == interrupted
    assert calls.read_text().splitlines() == expected
    assert state.get_bundle_receipt(sid) == receipt
    assert request(server, "GET", f"/v1/submissions/{sid}/result", token)[0] == 404
    with state._connection() as db:
        assert not db.execute("SELECT 1 FROM bundle_submission_results WHERE submission_id=?", (sid,)).fetchone()
    # A new student attempt is unavailable now. Recovery must use the original
    # receipt, including all release digests and the original admission time.
    status, _ = request(server, "POST", f"/v1/assignments/{receipt.assignment_id}/submissions",
                        token, Path(receipt.source_path).read_bytes(),
                        {"Content-Type": "application/gzip", "Idempotency-Key": uuid4().hex})
    assert status == 403
    authorization = dict(course_key=COURSE, submission_id=sid, failure_at=interrupted.updated_at,
                         actor_id="shared-instructor" if channel else "synthetic-instructor")
    if channel:
        _browser_recovery(admin, receipt, channel)
        _, retry_id = state.bundle_grading_inputs(sid)
    else:
        retry_id = retry_interrupted(state, **authorization)
    with pytest.raises(PlatformConflict):
        retry_interrupted(state, **authorization)
    with state._connection() as db:
        [retry] = db.execute("SELECT * FROM bundle_grading_retries WHERE submission_id=?", (sid,))
    assert retry["retry_id"] == retry_id and retry_id != sid
    assert retry["requested_at"] > receipt.due_at
    assert all(retry[key] == value for key, value in authorization.items())
    return retry_id


def test_python_workshop_recovers_receipt_and_unpublished_result(authoring, tmp_path, record_property):
    _exercise(authoring, tmp_path, record_property, "accepted")


@pytest.mark.parametrize("interrupt_stage", ["python_first", "run"])
def test_python_workshop_recovers_interrupted_grading_after_deadline(
        authoring, tmp_path, record_property, pytestconfig, interrupt_stage):
    _exercise(authoring, tmp_path, record_property, "running", pytestconfig.getoption("--python-editor-browser"),
              interrupt_stage=interrupt_stage)


def _archive_recovered_course(admin, workspace_keys, receipt):
    courses = CourseAdminService(admin.state)
    registry = CourseRuntimeRegistry(courses, lambda key: (None, None))
    configure_course_deletion(admin.paths, courses, registry)
    preview = courses.privacy_archive_preview(COURSE)
    courses.set_status(COURSE, "archived", expected_state=preview["expected_state"])
    assert courses.archive_status(COURSE)["cleanup_status"] == "complete"
    # Archival removes the failed copy and must not recreate completed copies.
    for key in workspace_keys:
        assert not os.path.lexists(admin.paths.workspaces / key)
    assert not Path(receipt.source_path).exists()
    with admin.state._connection() as db:
        assert not db.execute("SELECT 1 FROM bundle_grading_retries WHERE course_key=?", (COURSE,)).fetchone()
        assert not db.execute("PRAGMA foreign_key_check").fetchone()


def _exercise(admin, tmp_path, record_property, checkpoint, channel=None, *, interrupt_stage=None):
    started = time.monotonic()
    state = admin.state
    interrupt = checkpoint == "running"
    draft = admin.create_python_workshop(COURSE, creation_key=uuid4().hex)
    if interrupt:
        due = datetime.now(timezone.utc) + timedelta(seconds=25)
        draft = admin.update_draft(COURSE, draft["draft_id"], draft["revision"], due_at=due.isoformat())
    args = COURSE, draft["draft_id"], draft["revision"]
    job = admin.queue_check(*args, trusted_code_confirmed=True)
    assert admin.run_one()
    check = admin.get_check(COURSE, job["job_id"])
    assert check["status"] == "succeeded", check["details"]
    assignment = admin.publish(*args)
    token = "synthetic-recovery-" + uuid4().hex
    create_session(state, 1, token)
    bundles = BundleStore(admin.paths.bundles)
    service = StudentPlatformService(state=state, server_secret=SECRET, course_key=COURSE,
        public_base_url="http://127.0.0.1:18080", bundle_store=bundles)
    private = files("autograde").joinpath("workshops").joinpath("python_bicycle").joinpath("instructor")

    def bundle(name):
        folder = tmp_path / name
        folder.mkdir()
        source = private.joinpath(name + ".py").read_bytes()
        if interrupt and name == "solution":
            # Keep the sandbox alive long enough to inspect it before the kill.
            source = b"import time\ntime.sleep(.75)\n" + source
        (folder / "main.py").write_bytes(source)
        return bundles.create_from_directory(folder, kind="submission")

    partial, correct = bundle("partial"), bundle("solution")
    instance = "recovery-" + uuid4().hex
    calls = admin.paths.root / "grade-calls"
    metrics = {}
    with serving(service) as server, PortalContainerGrader(runtime=admin.grading_runtime, instance_label=instance) as cleanup:
        def submit(artifact, replay=False):
            status, body = request(server, "POST", f"/v1/assignments/{assignment.assignment_id}/submissions",
                token, artifact.path.read_bytes(), {"Content-Type": "application/gzip",
                "Idempotency-Key": "recovery-" + artifact.digest[:32]})
            assert status == 202 and body["replayed"] is replay
            return body["submission"]["submission_id"]

        try:
            with _worker(admin, instance, correct.digest, checkpoint, interrupt_stage=interrupt_stage) as worker:
                first = submit(partial)
                previous = _result(server, token, state, first, worker)
                assert previous["score"] == 60 and previous["previous_best"] is None
                if interrupt and due < datetime.now(timezone.utc) + timedelta(seconds=5):
                    admin.extend_deadline(COURSE, assignment.assignment_id,
                                          datetime.now(timezone.utc) + timedelta(seconds=5), "합성 복구 시험")
                second = submit(correct)
                receipt = state.get_bundle_receipt(second)
            assert state.get_bundle_submission(second).state.value == checkpoint
            assert receipt.source_digest == correct.digest and receipt.runner_image == admin.runner_image
            expected = [first, second] if interrupt else [first]
            assert calls.read_text().splitlines() == expected
            assert state.get_bundle_receipt(second) == receipt
            assert not os.path.lexists(admin.paths.workspaces / first)
            retry_input = None
            if interrupt:
                workspace = admin.paths.workspaces / second
                # SIGKILL bypasses normal cleanup. Both the extracted source and
                # the mounted case input must remain within the managed workspace.
                [mount] = workspace.glob(".fixed-stdio-evaluation-*/.fixed-stdio-input-*")
                original = (tmp_path / "solution/main.py").read_bytes()
                assert (mount / "main.py").read_bytes() == original
                assert json.loads((mount / "request.json").read_bytes())["stage"] == interrupt_stage
                # A stale extraction must not be used as the recovered source.
                stale = workspace / "submission/main.py"
                stale.write_bytes(b"raise Exception('stale')\n")
                retry_input = (receipt, original)

            # Neither a client replay nor an in-memory notification wakes the new pool.
            recovered = time.monotonic()
            with _worker(admin, instance, correct.digest, "graded", orphans=int(interrupt),
                         retry_input=retry_input) as worker:
                if interrupt:
                    retry_id = _authorize_recovery(admin, worker, server, token, receipt, calls, expected, channel)
                    metrics["teacher_action"] = channel or "service"
                    metrics["interrupted_to_retry_seconds"] = round(time.monotonic() - recovered, 3)
                    recovered = time.monotonic()
            elapsed = round(time.monotonic() - recovered, 3)
            metrics["retry_to_graded_seconds" if interrupt else "restart_to_graded_seconds"] = elapsed
            assert state.get_bundle_submission(second).state == BundleSubmissionState.GRADED
            assert state.get_bundle_receipt(second) == receipt
            completed_calls = calls.read_text().splitlines()
            assert completed_calls == expected + [retry_id if interrupt else second]
            # Even a kill before publication must leave no successful working copy.
            assert not os.path.lexists(admin.paths.workspaces / completed_calls[-1])
            if interrupt:
                assert stale.read_bytes() == b"raise Exception('stale')\n"
            with state._connection() as db:
                [saved] = db.execute("SELECT result_id, score, published_at FROM bundle_submission_results "
                                     "WHERE submission_id=?", (second,))
            assert saved["score"] == 100 and saved["published_at"] is None
            assert request(server, "GET", f"/v1/submissions/{second}/result", token)[0] == 404

            recovered = time.monotonic()
            with _worker(admin, instance, correct.digest) as worker:
                result = _result(server, token, state, second, worker)
                metrics["restart_to_published_seconds"] = round(time.monotonic() - recovered, 3)
                assert result["result_id"] == saved["result_id"] and result["score"] == 100
                assert result["previous_best"]["submission_id"] == first and result["previous_best"]["score"] == 60
                assert submit(correct, replay=True) == second
                assert _result(server, token, state, second, worker) == result
            assert state.get_bundle_receipt(second) == receipt
            assert calls.read_text().splitlines() == completed_calls
            [row] = state.list_bundle_dashboard_rows(course_key=COURSE, assignment_id=assignment.assignment_id)
            assert (row.submission_count, row.latest_submission_id, row.latest_score) == (2, second, 100)
            with state._connection() as db:
                for table in ("bundle_submission_receipts", "bundle_submission_results"):
                    assert db.execute(f"SELECT count(*) FROM {table} WHERE submission_id=?", (second,)).fetchone()[0] == 1
            assert not state.list_bundle_submissions_for_processing(course_key=COURSE)
            assert not state.list_publishable_bundle_submissions(course_key=COURSE)
            inventory = subprocess.run([admin.grading_runtime, "ps", "-aq",
                "--filter", "label=io.autograde.managed=true", "--filter", "label=io.autograde.instance=" + instance],
                capture_output=True, text=True, timeout=15, check=True)
            assert not inventory.stdout.strip()
        finally:
            cleanup.reconcile_orphans()  # Only this invocation's random instance label.
    if interrupt:
        assert stale.read_bytes() == b"raise Exception('stale')\n"
        assert (mount / "main.py").read_bytes() == original
        assert not os.path.lexists(admin.paths.workspaces / retry_id)
        _archive_recovered_course(admin, completed_calls, receipt)
        metrics["archive_workspaces_removed"] = 1
    metrics.update(total_seconds=round(time.monotonic() - started, 3), restarts=2, grade_calls=len(completed_calls),
                   completed_workspaces_removed=2,
                   checkpoint=checkpoint, reconciled_containers=int(interrupt), instructor_retries=int(interrupt),
                   target_results=1, previous_best=60, latest=100, remaining_containers=0)
    for key, value in metrics.items():
        record_property(key, value)
    print("\nPYTHON_RECOVERY " + json.dumps(metrics, sort_keys=True))
