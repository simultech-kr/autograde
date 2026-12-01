"""Submit the Python 3.12 starter and a solution through the official isolated grading path."""
import json
from pathlib import Path
import subprocess
import time
from urllib.request import Request, urlopen

import pytest

from autograde.pilot_portal_cli import _course_grader
from autograde.platform_bundle import BundleStore
from autograde.platform_bundle_worker import BundleSubmissionProcessor, BundleSubmissionWorker
from autograde.platform_portal import CourseAPI
from autograde.platform_service import StudentPlatformService
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from autograde.workspace import WorkspaceBuilder
from test_fixed_stdio_capacity import request as http_request, serving


def run_linux_client(package, settings):
    script = Path(__file__).resolve().parents[2] / "scripts/ide/check-linux-grade.cjs"
    result = subprocess.run([Path(package) / "runtime/bin/node", script, package],
        input=json.dumps(settings), text=True, stdout=subprocess.PIPE, check=True, timeout=150)
    return json.loads(result.stdout)


@pytest.mark.parametrize("client", ["http", "linux-package"])
def test_local_practice_course_grades_python_submissions_in_oci(tmp_path, request, isolated_runtime, client):
    package = request.config.getoption("--linux-ide-package")
    if client == "linux-package" and not package:
        pytest.skip("Packaged Linux client requires --linux-ide-package")

    image = request.config.getoption("--python-grading-image")
    if not image:
        pytest.skip("Real Python 3.12 grading requires --python-grading-image")

    sample = Path(__file__).resolve().parents[2] / "examples" / "direct-bundle"
    paths = AppPaths.from_value(tmp_path / "course").ensure()
    state = PlatformStateStore(paths.database)
    bundles = BundleStore(paths.bundles)
    workspace = WorkspaceBuilder(paths.workspaces)
    starter = bundles.create_from_directory(sample / "starter", kind="starter")
    course, assignment, secret = "come2201", "qa_py312", b"synthetic-python-grading-fixture!"
    state.register_bundle_assignment_release(assignment_id=assignment, course_key=course,
        assignment_key="double", release_id="v1", title="Double the input", environment_package="python-3.12",
        starter_path=str(starter.path), starter_digest=starter.digest, starter_size_bytes=starter.compressed_bytes,
        assessment_path=str(sample / "assessment"), assessment_digest=workspace.digest_instructor_tree(sample / "assessment").sha256,
        data_path=str(sample / "data"), dataset_digest=workspace.digest_instructor_tree(sample / "data").sha256,
        runner_image=image, rubric_version="v1", max_score=10, result_policy="immediate", ready=True)
    student = state.upsert_local_student(student_key="QA-PY312", auth_subject="qa:py312")
    state.upsert_enrollment(student_id=student.id, course_key=course)

    with _course_grader({"grading_runtime": isolated_runtime}, paths, state, course, isolated=True) as grader:
        processor = BundleSubmissionProcessor(state=state, course_key=course, workspace_builder=workspace, grader=grader)
        worker = BundleSubmissionWorker(processor, course_key=course, worker_count=1)
        service = StudentPlatformService(state=state, server_secret=secret, course_key=course, bundle_store=bundles,
            public_base_url="http://127.0.0.1:18080", notify_bundle_submission=worker.notify)
        service.set_student_password(student_key=student.student_key, password="781423")
        credential = service.authenticate_student_password(student.student_key, "781423")
        _, claim = service.create_authenticated_assignment_claim(credential, assignment)
        worker.start()
        try:
            with serving(CourseAPI({course: service}, secret)) as server:
                service.public_base_url = f"http://127.0.0.1:{server.server_port}"
                if client == "linux-package":
                    report = run_linux_client(package, {"origin": service.public_base_url, "claim": claim})
                    assert [row["score"] for row in report["submissions"]] == [2, 10]
                    for row in report["submissions"]:
                        assert state.get_bundle_receipt(row["id"]).runner_image == image
                    return
                device = service.create_device_authorization({"device_name": "Python acceptance", "claim_code": claim})
                service.redeem_assignment_claim({"claim_code": claim, "device_code": device["device_code"]})
                token = service.exchange_device_authorization({"device_code": device["device_code"]})["access_token"]
                status, body = http_request(server, "GET", "/v1/accepted-assignments", token)
                assert status == 200
                item, = body["assignments"]
                assert item["remote_practice_enabled"] is False and item["environment_package"] == "python-3.12"
                base = f"/v1/assignments/{assignment}"
                with urlopen(Request(f"http://127.0.0.1:{server.server_port}{base}/starter",
                                     headers={"Authorization": "Bearer " + token}), timeout=10) as response:
                    assert response.read() == starter.path.read_bytes()
                status, denied = http_request(server, "POST", base + "/learning-runtime/sessions", token,
                    json.dumps({"checkpoint_id": "lcp_" + "a" * 32}).encode(), {"Content-Type": "application/json"})
                assert status == 403 and denied["error"]["code"] == "remote_practice_disabled"
                assert all(row.submission_count == 0 for row in state.list_bundle_dashboard_rows(course_key=course))

                solution = tmp_path / "solution"
                solution.mkdir()
                (solution / "main.py").write_text("import sys\nassert sys.version_info[:2] == (3, 12)\nprint(int(input()) * 2)\n")
                for directory, score in ((sample / "starter", 2), (solution, 10)):
                    source = bundles.create_from_directory(directory, kind="submission")
                    status, accepted = http_request(server, "POST", base + "/submissions", token, source.path.read_bytes(),
                        {"Content-Type": "application/gzip", "Idempotency-Key": f"python-official-{score}"})
                    assert status == 202, accepted
                    sid = accepted["submission"]["submission_id"]
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline:
                        status, body = http_request(server, "GET", f"/v1/submissions/{sid}/result", token)
                        if status == 200 and body.get("result"):
                            break
                        time.sleep(0.1)
                    else:
                        pytest.fail(f"Official grader did not publish a result for {sid}: {body}")
                    result = body["result"]
                    assert (result["score"], result["max_score"]) == (score, 10)
                    assert state.get_bundle_receipt(sid).runner_image == image
        finally:
            assert worker.stop()
            assert not grader.active_container_names
