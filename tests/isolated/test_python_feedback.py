"""Exercise real HTTP publication of privacy-limited Python editor diagnostics."""
import base64
from importlib.resources import files
import json
from pathlib import Path
import runpy
import time

import pytest

from autograde.assignment_admin import _archive_files
from autograde.platform_state import PlatformConflict


ROOT = Path(__file__).resolve().parents[2]


def test_instructor_cannot_validate_a_python_example_by_crashing_in_a_hidden_case(isolated_image, isolated_runtime):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session:
        web, api, key, teacher, pins, admin, bundles = session
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        instructor = demo["Browser"](web, auth)
        draft = admin.create_draft(key, language="python", mode="direct", negative_score=4,
            tests=[{"input": "2\n", "output": "4\n", "weight": 4, "public": True},
                   {"title": "PRIVATE_CASE", "input": "310071\n", "output": "620142\n", "weight": 6,
                    "evaluation": "곱셈 결과를 비교합니다.", "hint": "입력에 따라 계산 결과가 달라지는지 확인하세요."}])
        path = f"/courses/{key}/instructor/drafts/{draft['draft_id']}"

        def upload(role, code):
            nonlocal draft
            draft = admin.upload_zip(key, draft["draft_id"], draft["revision"], role,
                                     _archive_files({"main.py": code}))

        def verify():
            csrf = demo["field"](instructor.request(path), "csrf")
            instructor.request(path + "/checks", form=dict(csrf=csrf, revision=str(draft["revision"]),
                               trusted_code="yes"), expected=(303,))
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                check = admin.get_draft(key, draft["draft_id"])["latest_check"]
                if check["status"] not in ("queued", "running"):
                    return check
                time.sleep(.1)
            pytest.fail("instructor check did not finish")

        upload("starter", b"pass\n")
        upload("solution", b"print(int(input()) * 2)\n")
        upload("negative", b"n = int(input())\nif n == 310071: raise ValueError('PRIVATE_EXCEPTION')\nprint(4)\n")
        failed = verify()
        assert failed["status"] == "failed"
        positive, negative = failed["details"]["cases"]
        assert positive["passed"] and not negative["passed"]
        assert negative["expected_score"] == negative["score"] == 4
        assert negative["reason"] == "python_runtime_error" and negative["test_number"] == 2
        assert "preview" not in negative and "preview" not in positive
        assert "PRIVATE_EXCEPTION" not in json.dumps(failed)
        assert "오답 main.py의 테스트 2에서 실행 중 오류" in instructor.request(path).decode()
        with pytest.raises(PlatformConflict):
            admin.publish(key, draft["draft_id"], draft["revision"])

        wrong = b"print('PRIVATE_STDOUT' if int(input()) != 2 else 4)\n"
        upload("negative", wrong)
        checked = verify()
        assert checked["status"] == "succeeded"
        positive, negative = checked["details"]["cases"]
        assert "preview" not in positive and negative["score"] == 4
        preview = negative["preview"]
        assert preview["case_1"]["status"] == "passed"
        assert preview["case_2"]["status"] == "failed"
        assert "곱셈 결과" in preview["case_2"]["feedback"]
        assert "입력에 따라" in preview["case_2"]["hint"]
        for private in ("PRIVATE_CASE", "310071", "620142", "PRIVATE_STDOUT", "print('PRIVATE", "print(int"):
            assert private not in json.dumps(preview)
        assert "preview" not in json.dumps(admin.state.bundle_operation_history(
            checked["assignment_id"], course_key=key)["checks"])
        receipt = admin.publish(key, draft["draft_id"], draft["revision"])
        assert receipt.ready
        client = demo["connect"](web, api, key, "990001", pins["990001"], receipt.assignment_id,
                                 starter_source=b"pass\n")
        _, result = demo["submit"](client, receipt.assignment_id, bundles, wrong)
        assert result["score"] == 4 and result["rubric"] == preview


@pytest.mark.parametrize("policy", ["after_deadline", "score_only"])
def test_python_preview_keeps_the_release_policy_on_real_submissions(isolated_image, isolated_runtime, policy):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session:
        web, api, course, _, pins, admin, bundles = session
        draft = admin.create_draft(course, language="python", mode="template", result_policy=policy,
                                   due_at="2099-01-01T00:00:00Z")
        job = admin.queue_check(course, draft["draft_id"], 1, True)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            job = admin.get_check(course, job["job_id"])
            if job["status"] not in ("queued", "running"):
                break
            time.sleep(.2)
        assert job["status"] == "succeeded"
        solution, negative = job["details"]["cases"]
        assert "preview" not in solution
        assert negative["score"] == 5
        assert admin.queue_check(course, draft["draft_id"], 1, True, refresh_preview=True) == job
        release = admin.publish(course, draft["draft_id"], 1)
        client = demo["connect"](web, api, course, "990001", pins["990001"], release.assignment_id,
                                 starter_source="# 아래에 답안을 작성하세요.\n".encode())
        if policy == "score_only":
            assert "preview" not in negative
            _, result = demo["submit"](client, release.assignment_id, bundles, b"pass\n")
            assert result["score"] == 5 and result["rubric"] == {} and result["diagnostics"] == []
        else:
            assert negative["preview"]["output"]["status"] == "failed"
            bundle = demo["_submission_bundle"](bundles, b"pass\n")
            accepted = client.request(f"/v1/assignments/{release.assignment_id}/submissions",
                                      archive=bundle.path.read_bytes(), expected=(202,))
            path = "/v1/submissions/" + accepted["submission"]["submission_id"]
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                submission = client.request(path)["submission"]
                if submission["state"] not in ("received", "accepted", "queued", "running"):
                    break
                time.sleep(.2)
            assert submission["state"] == "graded" and "score" not in submission
            response = client.request(path + "/result", expected=(404,))
            assert "result" not in response and "preview" not in response


def test_public_python_hints_hidden_case_redaction_and_corrected_receipt(isolated_image, isolated_runtime):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session:
        web, api, key, teacher, pins, admin, bundles = session
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        instructor = demo["Browser"](web, auth)
        release = demo["publish"](instructor, f"/courses/{key}/instructor", key, admin)
        client = demo["connect"](web, api, key, "990001", pins["990001"], release)

        _, syntax = demo["submit"](client, release, bundles, b"if True\n    print('STUDENT_PRIVATE')\n")
        assert syntax["score"] == 0
        assert "콜론" in syntax["rubric"]["compile"]["hint"]
        assert syntax["rubric"]["case_1"]["status"] == "blocked"
        diagnostic, = syntax["diagnostics"]
        assert (diagnostic["path"], diagnostic["line"], diagnostic["column"]) == ("main.py", 1, 8)
        assert diagnostic["code"] == "python_SyntaxError"
        source = (
            b"minutes = int(input())\n"
            b"if minutes == 30:\n"
            b"    print(STUDENT_PRIVATE)\n"
            b"elif minutes == 50:\n"
            b"    print(input())\n"
            b"elif minutes == 31:\n"
            b"    print(int('STUDENT_PRIVATE'))\n"
            b"else:\n"
            b"    raise KeyError('STUDENT_PRIVATE' + str(minutes))\n"
        )
        previous, runtime = demo["submit"](client, release, bundles, source)
        assert runtime["score"] == 0
        assert [(d["code"], d["line"]) for d in runtime["diagnostics"]] == [
            ("python_NameError", 3), ("python_EOFError", 5), ("python_ValueError", 7)]
        for index, text in enumerate(("대소문자", "input()", "int()"), 1):
            item = runtime["rubric"][f"case_{index}"]
            assert text in item["hint"] and item["path"] == "main.py"
            assert item["line"] == 2 * index + 1 and "공개 테스트" in item["feedback"]
        for index in (4, 5):
            item = runtime["rubric"][f"case_{index}"]
            assert "비정상 종료" in item["feedback"] and "평가 요소" in item["feedback"]
            assert not {"path", "line", "column"} & set(item)
        assert "40분과 41분" in runtime["rubric"]["case_4"]["hint"]
        student_view = json.dumps([syntax, runtime], ensure_ascii=False)
        for private in ("STUDENT_PRIVATE", "KeyError", "Traceback", "/workspace", "세 구간을 채운 뒤 남은 시간"):
            assert private not in student_view

        solution = files("autograde").joinpath("workshops/python_bicycle/instructor/solution.py")
        current, corrected = demo["submit"](client, release, bundles, solution.read_bytes())
        assert current != previous and corrected["score"] == 100
        assert corrected["diagnostics"] == []
        assert corrected["previous_best"]["score"] == 0
        # Existing feedback must remain bound to the exact submitted source.
        recorded = client.request(f"/v1/submissions/{previous}/result")["result"]
        assert recorded["diagnostics"] == runtime["diagnostics"]
