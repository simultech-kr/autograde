"""Late C submission while a Python workshop has a backlog, with real OCI workers."""
from contextlib import ExitStack
from importlib.resources import files
import json
import threading
from uuid import uuid4

from autograde.course_admin import CourseAdminService
from autograde.course_runtime import CourseRuntimeRegistry, SharedCourseWorker
from autograde.grading_slots import GradingSlots
from autograde.platform_bundle import BundleStore
from autograde.platform_bundle_worker import BundleSubmissionProcessor
from autograde.platform_service import StudentPlatformService
from autograde.workspace import WorkspaceBuilder
from test_fixed_stdio_acceptance import authoring
from test_fixed_stdio_capacity import MeasuredGrader, SECRET, create_session, request, serving


def test_late_course_enters_next_wave_with_actual_containers(authoring, tmp_path, monkeypatch):
    admin, state = authoring, authoring.state
    courses = CourseAdminService(state)
    early, late = "come2201", "come3105"
    assignments = {}
    for course, draft in (
        (early, admin.create_python_workshop(early, creation_key=uuid4().hex)),
        (late, admin.create_draft(late, language="c", title="Synthetic C lab")),
    ):
        check = admin.queue_check(course, draft["draft_id"], draft["revision"], True)
        assert admin.run_one()
        validation = admin.get_check(course, check["job_id"])
        assert validation["status"] == "succeeded", validation["details"]
        assignments[course] = admin.publish(course, draft["draft_id"], draft["revision"]).assignment_id

    bundles = BundleStore(admin.paths.bundles)
    slots = 4
    grader = MeasuredGrader(runtime=admin.grading_runtime, instance_label="mixed-" + uuid4().hex)

    def factory(course):
        service = StudentPlatformService(state=state, server_secret=SECRET, course_key=course,
            public_base_url="http://127.0.0.1:18080", bundle_store=bundles,
            notify_bundle_submission=pool.submission_available,
            instructor_token="synthetic-mixed-instructor-123456")
        return service, BundleSubmissionProcessor(state=state, course_key=course,
            workspace_builder=WorkspaceBuilder(admin.paths.workspaces), grader=grader)

    registry = CourseRuntimeRegistry(courses, factory)
    pool = SharedCourseWorker(state, registry, worker_count=slots, grading_slots=GradingSlots(slots))
    first_wave = threading.Barrier(slots + 1, timeout=15)
    resume, done = threading.Event(), threading.Event()
    admitted, finished, receipts = [], [], {}
    notify, process = pool.notify, pool.processor.process
    backlog = 2 * slots + 1

    def admit(sid):
        admitted.append(sid)
        return notify(sid)

    def grade(sid, **kwargs):
        if sid in admitted[:slots]:
            first_wave.wait()
            assert resume.wait(30)
        result = process(sid, **kwargs)
        finished.append(sid)
        if len(finished) == backlog + 1:
            done.set()
        return result

    monkeypatch.setattr(pool, "notify", admit)
    monkeypatch.setattr(pool.processor, "process", grade)

    with ExitStack() as resources:
        resources.callback(grader.close)
        servers = {key: resources.enter_context(serving(registry[key])) for key in assignments}

        def submit(course, index):
            token = f"synthetic-mixed-access-{index:02d}-abcdef123456"
            create_session(state, index, token, course=course)
            source = tmp_path / f"test-{index}"
            source.mkdir()
            if course == early:
                answer = "solution.py" if index % 2 == 0 else "partial.py"
                solution = files("autograde").joinpath("workshops", "python_bicycle", "instructor", answer)
                (source / "main.py").write_bytes(solution.read_bytes() + f"\n# test {index}\n".encode())
                score = 100 if index % 2 == 0 else 60
            else:
                (source / "main.c").write_text('#include <stdio.h>\nint main(void){puts("Hello, World!");return 0;}\n')
                score = 10
            bundle = bundles.create_from_directory(source, kind="submission")
            status, body = request(servers[course], "POST", f"/v1/assignments/{assignments[course]}/submissions",
                token, bundle.path.read_bytes(),
                {"Content-Type": "application/gzip", "Idempotency-Key": f"mixed-submission-{index:02d}"})
            assert status == 202, body
            sid = body["submission"]["submission_id"]
            assert sid not in receipts
            receipts[sid] = (course, token, score)
            return sid

        # Populate durable work first. Hold only the dispatch boundary while
        # the other course receives its receipt. All real graders run unmodified.
        for index in range(backlog):
            submit(early, index)
        pool.start()
        try:
            first_wave.wait()
            last = submit(late, backlog)
            resume.set()
            assert done.wait(120)
        finally:
            resume.set()
            assert pool.stop(timeout=30)
        assert admitted[slots] == last
        assert sorted(admitted) == sorted(finished) == sorted(receipts)
        assert grader.grade_calls == len(receipts)
        assert 1 <= grader.peak_jobs <= slots
        for sid, (course, token, score) in receipts.items():
            assert state.get_bundle_submission(sid).state.value == "published"
            status, payload = request(servers[course], "GET", f"/v1/submissions/{sid}/result", token)
            assert status == 200 and payload["result"]["score"] == score
        for course in assignments:
            rows = state.list_bundle_dashboard_rows(course_key=course)
            assert sorted(r.latest_score for r in rows) == sorted(
                score for key, _, score in receipts.values() if key == course)
            assert all(r.submission_count == 1 for r in rows)
        print(json.dumps({"synthetic": True, "docker": admin.grading_runtime == "docker",
            "early_python": backlog, "late_c": 1, "slots": slots, "late_position": admitted.index(last) + 1,
            "grade_calls": grader.grade_calls, "peak_jobs": grader.peak_jobs, "published": len(receipts),
            "student_and_instructor_scores_verified": True}, sort_keys=True))
