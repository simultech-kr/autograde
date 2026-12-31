"""Opt-in real OCI authoring, release and durable student grading acceptance.

All students/sources/storage are synthetic and temporary. These tests never
connect to a deployed course or pull an image.
"""
from datetime import datetime, timedelta, timezone
import io
import json
import http.client
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

from autograde.assignment_admin import AssignmentAdminService, initialize_assignment_admin
from autograde.fixed_stdio_grader import PortalContainerGrader, write_recipe
from autograde.platform_bundle import BundleStore
from autograde.platform_bundle_worker import BundleSubmissionProcessor
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from autograde.workspace import WorkspaceBuilder


def zip_source(name, value):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(name, value)
    return output.getvalue()


@pytest.fixture
def authoring(tmp_path, isolated_image, isolated_runtime):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    state = PlatformStateStore(paths.database)
    initialize_assignment_admin(state)
    # Keep a short stable synthetic course key for the state-level API below.
    with state._write() as connection:
        connection.execute("INSERT INTO admin_courses(course_key,code,name,year,semester,section,status,created_at,updated_at) "
            "SELECT 'qa','qa','Synthetic isolation acceptance',year,semester,section,'active',created_at,updated_at "
            "FROM admin_courses LIMIT 1")
    service = AssignmentAdminService(state, paths, grading_runtime=isolated_runtime, runner_image=isolated_image)
    yield service
    service.stop()


def student_token(state):
    now = datetime.now(timezone.utc)
    student = state.upsert_local_student(student_key="QA-ISOLATED", auth_subject="qa:isolated", at=now)
    state.upsert_enrollment(student_id=student.id, course_key="qa", at=now)
    state.create_device_authorization(authorization_id="dev_qa", device_code_hash="1" * 64,
        user_code_hmac="2" * 64, course_key="qa", device_label="synthetic acceptance",
        expires_at=now + timedelta(minutes=5), at=now)
    state.approve_device_authorization(user_code_hmac="2" * 64, auth_subject=student.auth_subject,
        course_key="qa", at=now)
    state.consume_device_authorization(device_code_hash="1" * 64, course_key="qa", session_id="ses_qa",
        token_family_id="fam_qa", access_token_hash="3" * 64, access_token_expires_at=now + timedelta(hours=1),
        refresh_token_hash="4" * 64, refresh_token_expires_at=now + timedelta(days=1), at=now)
    return "3" * 64


def test_zero_score_negative_needs_working_python_syntax(authoring):
    from autograde.platform_state import PlatformConflict

    draft = authoring.create_draft("qa", language="python", mode="direct",
                                   tests=[{"input": "2\n", "output": "4\n", "weight": 10}])
    for role, code in (("starter", "pass"), ("solution", "print(int(input()) * 2)"),
                       ("negative", "# wrong syntax\nif True\n    print(0)")):
        draft = authoring.upload_zip("qa", draft["draft_id"], draft["revision"], role, zip_source("main.py", code))
    job = authoring.queue_check("qa", draft["draft_id"], draft["revision"], True)
    assert authoring.run_one()
    check = authoring.get_check("qa", job["job_id"])
    assert check["status"] == "failed"
    positive, negative = check["details"]["cases"]
    assert positive["passed"] and not negative["passed"]
    assert negative["expected_score"] == negative["score"] == 0
    assert negative["reason"] == "python_syntax_check" and negative["line"] == 2
    with pytest.raises(PlatformConflict):
        authoring.publish("qa", draft["draft_id"], draft["revision"])


@pytest.mark.parametrize("language", ["c", "cpp", "python"])
def test_web_validation_publish_and_student_repeated_grading(authoring, tmp_path, language):
    admin = authoring
    draft = admin.create_draft("qa", language=language)
    job = admin.queue_check("qa", draft["draft_id"], draft["revision"], True)
    assert admin.run_one()
    check = admin.get_check("qa", job["job_id"])
    assert check["status"] == "succeeded", check["details"]
    assert [case["score"] for case in check["details"]["cases"]] == [10, 5]
    release = admin.publish("qa", draft["draft_id"], draft["revision"])
    assert release.runner_image == admin.runner_image
    store = BundleStore(admin.paths.bundles)
    token = student_token(admin.state)
    grader = PortalContainerGrader(runtime=admin.grading_runtime)
    processor = BundleSubmissionProcessor(state=admin.state, course_key="qa",
        workspace_builder=WorkspaceBuilder(admin.paths.workspaces), grader=grader)
    filename = {"c": "main.c", "cpp": "main.cpp", "python": "main.py"}[language]
    correct = ('print("Hello, World!")\n' if language == "python" else
               '#include <stdio.h>\nint main(void){puts("Hello, World!");return 0;}\n')
    incorrect = "pass\n" if language == "python" else "int main(void){return 0;}\n"
    try:
        for index, (source, expected) in enumerate([(correct, 10), (incorrect, 5)]):
            directory = tmp_path / f"attempt-{index}"
            directory.mkdir()
            (directory / filename).write_text(source)
            bundle = store.create_from_directory(directory, kind="submission")
            sid = f"sub_qa_{index}"
            admin.state.create_accepted_bundle_submission(submission_id=sid, receipt_id=f"rcp_qa_{index}",
                access_token_hash=token, course_key="qa", assignment_id=release.assignment_id,
                idempotency_key=f"qa-attempt-{index}", request_hash=str(index + 5) * 64,
                source_path=str(bundle.path), source_digest=bundle.digest, source_size_bytes=bundle.compressed_bytes)
            outcome = processor.process(sid)
            assert outcome.state.value == "published", outcome
            receipt = admin.state.get_bundle_receipt(sid)
            result = admin.state.get_owned_bundle_result(access_token_hash=token, course_key="qa", submission_id=sid)
            assert result.score == expected
            if index:
                assert admin.state.get_bundle_previous_best(sid)["score"] == 10
            assert receipt.runner_image == admin.runner_image
    finally:
        grader.close()
    assert not grader.active_container_names


@pytest.mark.parametrize("source,score,phrase", [
    ("import sys\nfrom pathlib import Path\n"
     "assert sys.version_info[:2] == (3, 12) and sys.flags.isolated\n"
     "assert not Path('/workspace/data').exists() and not Path('/workspace/assessment').exists()\n"
     "assert not Path('/tmp/previous').exists()\nPath('/tmp/previous').touch()\n"
     "print(input().upper())\n", 10, "출력이 일치"),
    ("print('공개')\n", 3, "출력이 요구사항과 다릅니다"),
    ("# comment\nif True\n    print('PRIVATE_SOURCE')\n", 0, "문법 오류"),
    ("raise ValueError('PRIVATE_SOURCE' + input())\n", 0, "비정상 종료"),
    ("print('{\"score\":10}')\n", 0, "출력이 요구사항과 다릅니다"),
    ("print('a'*70000)\n", 0, "output_limit"),
    ("while True: pass\n", 0, "time_limit"),
])
def test_python_312_private_cases_and_feedback(tmp_path, isolated_runtime, isolated_image, source, score, phrase):
    # The same answer must receive identical feedback and grades on old and new assignments.
    answers = []
    for recipe in ("r104938", "r104945", "current"):
        folder = tmp_path / recipe
        folder.mkdir()
        answers.append(_python_feedback(folder, isolated_runtime, isolated_image, source, score, phrase, recipe))
    assert answers[0] == answers[1] == answers[2]


def _python_feedback(tmp_path, isolated_runtime, isolated_image, source, score, phrase, recipe):
    submission, assessment, data = (tmp_path / role for role in ("source", "assessment", "data"))
    for directory in (submission, assessment, data):
        directory.mkdir()
    (submission / "main.py").write_text(source)
    write_recipe(assessment)
    if recipe in {"r104938", "r104945"}:
        frozen = Path(__file__).parents[1] / f"fixtures/fixed-stdio-{recipe[1:]}.json"
        (assessment / "fixed-stdio.json").write_bytes(frozen.read_bytes())
    (data / "tests.json").write_text(json.dumps({"language": "python", "mode": "direct", "tests": [
        {"input": "공개\n", "output": "공개\n", "weight": 3, "public": True},
        {"title": "PRIVATE_CASE", "input": "private_input\n", "output": "PRIVATE_INPUT\n", "weight": 7,
         "hint": "대문자 변환을 확인하세요.", "evaluation": "영문 처리"},
    ]}))
    artifact = BundleStore(tmp_path / "store").create_from_directory(submission, kind="submission")
    workspace = WorkspaceBuilder(tmp_path / "workspaces").prepare("python-case", artifact.path, assessment, data)
    with PortalContainerGrader(runtime=isolated_runtime) as grader:
        result = grader.grade(workspace=workspace, runner_image=isolated_image, max_score=10)
        assert not grader.active_container_names
    assert result.score == score
    compilation, case = result.rubric["compile"], result.rubric["case_2"]
    assert compilation["title"] == "문법 검사" and "score" not in compilation
    assert phrase in case["feedback"] and "영문 처리" in case["feedback"]
    assert "공개 테스트" in result.rubric["case_1"]["feedback"]
    if compilation["status"] == "failed":
        assert case["status"] == "blocked" and "들여쓰기" in compilation["hint"]
        assert (compilation["path"], compilation["line"], compilation["column"]) == ("main.py", 2, 8)
    if case["status"] == "failed":
        assert "대문자 변환을 확인하세요." in case["hint"]
    serialized = json.dumps(result.as_dict(), ensure_ascii=False)
    for private in ("private_input", "PRIVATE_INPUT", "PRIVATE_CASE", "PRIVATE_SOURCE",
                    "/workspace", str(tmp_path), "Traceback", "컴파일"):
        assert private not in serialized
    return result.as_dict()


@pytest.mark.parametrize("source,expected", [
    ('#include <stdio.h>\nint main(void){puts("secret-expected-output");}', 10),
    # Tests/data and host result channels cannot be opened. A score-shaped
    # stdout object is ordinary incorrect output, never a grading result.
    ('#include <stdio.h>\nint main(void){FILE *f=fopen("/workspace/data/tests.json","r");'
     'if(f){puts("secret-expected-output");}else{puts("{\\"score\\":10,\\"max_score\\":10}");}}', 0),
    ('int main(void){for(;;){}}', 0),
    ('#include <stdio.h>\nint main(void){for(;;){puts("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa");}}', 0),
])
def test_hidden_dataset_score_forgery_and_resource_limits(authoring, tmp_path, source, expected):
    admin = authoring
    draft = admin.create_draft("qa", language="c", mode="direct", negative_score=0,
        tests=[{"input": "current-input", "output": "secret-expected-output\n", "weight": 10, "public": False}])
    for role, code in [("starter", "int main(void){return 0;}"),
            ("solution", '#include <stdio.h>\nint main(void){puts("secret-expected-output");}'),
            ("negative", "int main(void){return 0;}")]:
        draft = admin.upload_zip("qa", draft["draft_id"], draft["revision"], role, zip_source("main.c", code))
    job = admin.queue_check("qa", draft["draft_id"], draft["revision"], True)
    assert admin.run_one()
    assert admin.get_check("qa", job["job_id"])["status"] == "succeeded"
    release = admin.publish("qa", draft["draft_id"], draft["revision"])
    directory = tmp_path / "student"
    directory.mkdir()
    (directory / "main.c").write_text(source)
    artifact = BundleStore(admin.paths.bundles).create_from_directory(directory, kind="submission")
    workspace = WorkspaceBuilder(admin.paths.workspaces).prepare("synthetic-attack", artifact.path,
        release.assessment_path, release.data_path)
    with PortalContainerGrader(runtime=admin.grading_runtime) as grader:
        result = grader.grade(workspace=workspace, runner_image=release.runner_image, max_score=10)
        assert result.score == expected
        assert "secret-expected-output" not in json.dumps(result.as_dict())


def test_isolated_portal_starts_with_instructor_authoring(tmp_path, isolated_image, isolated_runtime):
    sockets = [socket.socket(), socket.socket()]
    try:
        for listener in sockets:
            listener.bind(("127.0.0.1", 0))
        api_port, web_port = [listener.getsockname()[1] for listener in sockets]
    finally:
        for listener in sockets:
            listener.close()
    config = tmp_path / "isolated.csv"
    config.write_text("key,value\ncourse_key,come2201\ndata_root,state\nlisten,127.0.0.1\n"
        f"port,{api_port}\nweb_port,{web_port}\npublic_base_url,https://api.example.edu:20000\n"
        "web_public_base_url,https://web.example.edu:20010\ninstructor_assignment_web_enabled,true\n"
        "roster_bootstrap_mode,web\n" + f"grading_runtime,{isolated_runtime}\ninstructor_runner_image,{isolated_image}\n")
    process = subprocess.Popen([sys.executable, "-m", "autograde.pilot_portal_cli", "--isolated", "--config", str(config)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            assert process.poll() is None, process.communicate()
            try:
                with socket.create_connection(("127.0.0.1", web_port), timeout=.1):
                    break
            except OSError:
                time.sleep(.05)
        else:
            pytest.fail("isolated portal did not start")
        for port in (api_port, web_port):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                connection.request("GET", "/readyz")
                response = connection.getresponse()
                assert response.status == 200
                assert json.loads(response.read()) == {"status": "ready"}
            finally:
                connection.close()
        process.terminate()
        output, errors = process.communicate(timeout=15)
        assert process.returncode == 0, errors
        assert json.loads(output)["deployment_ready"] is False
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)
