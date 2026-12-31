"""Two sections on disposable loopback listeners, including the grading worker.

For a real OCI run, add -p tests.isolated.conftest --python-grading-image=REPO@sha256:DIGEST
to pytest. Ordinary CI simulates only container evidence. Neither path executes uploads on the host.
"""
import base64
import io
from pathlib import Path
import runpy
import secrets
import tarfile
import time
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit
from zipfile import ZipFile

from autograde.assignment_documents import starter_readme
from autograde.fixed_stdio_grader import FixedStdioContainerGrader
from autograde.platform_runner_image import RunnerImageAvailabilityChecker
from autograde.python_workshop import QUICK_START, build_workshop
from test_instructor_web import Forms


def _synthetic_evidence(monkeypatch, correct, wrong):
    """Exercise the real fixed-stdio evaluator without a daemon or fabricated grades."""
    def run_case(self, image, language, source, stdin, stage, seconds, *, work):
        assert language == "python" and stage in {"python_first", "run"}
        assert source in (correct, wrong)
        x, y = map(int, stdin.split())
        answer = x + y if source == correct else abs(x + y)
        success = dict(status=0, stdout=b"", stderr=b"", failure=None)
        return {"compile": None if stage == "run" else success, "run": dict(success, stdout=f"{answer}\n".encode())}

    monkeypatch.setattr(RunnerImageAvailabilityChecker, "check", lambda *_: None)
    monkeypatch.setattr(RunnerImageAvailabilityChecker, "check_many", lambda *_: ())
    monkeypatch.setattr(FixedStdioContainerGrader, "reconcile_orphans", lambda _: 0)
    monkeypatch.setattr(FixedStdioContainerGrader, "_run_case", run_case)
    return "registry.example.edu/transfer@sha256:" + "a" * 64


def _transfer(teacher, source, target, original):
    path = f"/courses/{target}/instructor/assignments/from-course"
    catalog = teacher.request(path + "?" + urlencode(dict(source=source)))
    assert original["draft_id"].encode() in catalog
    page = teacher.request(path + "?" + urlencode(dict(source=source, item=original["draft_id"])))
    form, = [f["fields"] for f in Forms(page.decode()).forms if "review_sha256" in f["fields"]]
    assert form["source"] == source and form["item"] == original["draft_id"]
    location = teacher.request(path, form=dict(form, no_deadline="yes", confirm="yes"), expected=(303,))
    destination = urlsplit(location).path
    assert destination.startswith(f"/courses/{target}/instructor/drafts/")
    return destination


def _check_and_publish(teacher, demo, admin, course, path):
    draft_id = path.rsplit("/", 1)[1]
    draft = admin.get_draft(course, draft_id)
    assert draft["latest_check"] is draft["published_assignment_id"] is None
    assert draft["accepted_count"] == draft["submission_count"] == 0
    assert draft["opens_at"] is draft["due_at"] is None
    form = dict(csrf=demo.field(teacher.request(path), "csrf"), revision=str(draft["revision"]))
    teacher.request(path + "/publish", form=dict(form, confirm="yes"), expected=(409,))
    teacher.request(path + "/checks", form=dict(form, trusted_code="yes"), expected=(303,))
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        draft = admin.get_draft(course, draft_id)
        check = draft["latest_check"]
        if check["status"] not in ("queued", "running"):
            break
        time.sleep(.15)
    assert draft["can_publish"], check["details"]
    assert [(c["case"], c["score"], c["passed"]) for c in check["details"]["cases"]] == [
        ("solution", 100, True), ("negative", 60, True)]
    teacher.request(path + "/publish", form=dict(form, confirm="yes"), expected=(303,))
    assert admin.state.get_bundle_assignment(check["assignment_id"]).ready
    return admin.get_draft(course, draft_id)


def test_python_transferred_lesson_is_independently_graded_and_scoped(request, monkeypatch, tmp_path):
    script = Path(__file__).resolve().parents[2] / "scripts/demo_python_class.py"
    demo = SimpleNamespace(**runpy.run_path(str(script)))
    materials = build_workshop(QUICK_START)
    with ZipFile(io.BytesIO(materials["starter"])) as archive:
        starter = archive.read("main.py")
    with ZipFile(io.BytesIO(materials["grading"])) as archive:
        correct, wrong = (archive.read(f"{role}/main.py") for role in ("solution", "negative"))
    image = request.config.getoption("--python-grading-image", default=None)
    if image is None:
        image = _synthetic_evidence(monkeypatch, correct, wrong)
    runtime = request.config.getoption("--isolated-grading-runtime", default="docker")
    image = demo.demo_image_reference(image, runtime)
    with demo.classroom(image, runtime) as (web, api, source, credential, pins, admin, bundles):
        root = admin.paths.root
        courses = web.facade.courses
        first = courses.get_course(source)
        second = courses.create_course(code=first["code"], name=first["name"], year=first["year"],
                                       semester=first["semester"], section="02")
        target = second["course_key"]
        courses.set_status(target, "active")
        student, password = "990004", secrets.token_hex(12)
        demo.seed_members(admin.state, target, {student: password})
        teacher = demo.Browser(web, "Basic " + base64.b64encode(("instructor:" + credential).encode()).decode())
        old_id = demo.publish(teacher, f"/courses/{source}/instructor", source, admin, preset=QUICK_START,
                              due_at="2099-09-01T04:00:00Z")
        original_student = demo.connect(web, api, source, "990001", pins["990001"], old_id, starter_source=starter)
        old_receipt, old_score = demo.submit(original_student, old_id, bundles, correct)
        assert old_score["score"] == 100
        # The correction should become part of the new immutable handout, even after prior submissions.
        corrected = materials["document"]["description"] + "\n\n검토 후 출력 형식을 확인하세요."
        admin.update_assignment_document(source, old_id, 0, corrected, "설명 보완")
        original, = admin.list_drafts(source)
        path = _transfer(teacher, source, target, original)
        copied = _check_and_publish(teacher, demo, admin, target, path)
        new_id = copied["published_assignment_id"]
        assert new_id != old_id and copied["description"] == corrected
        assert copied["latest_check"]["job_id"] != original["latest_check"]["job_id"]
        assert copied["tests"] == original["tests"] and copied["uploads"] == original["uploads"]

        learner = demo.connect(web, api, target, student, password, new_id, starter_source=starter)
        accepted, = learner.request("/v1/accepted-assignments")["assignments"]
        assert accepted["course_key"] == target and accepted["assignment_id"] == new_id
        assert accepted["practice_examples"] == [{"title": "기본 덧셈", "input": "2 3\n", "output": "5\n"}]
        archive = learner.request(f"/v1/assignments/{new_id}/starter")
        with tarfile.open(mode="r:gz", fileobj=io.BytesIO(archive)) as files:
            assert files.extractfile("README.md").read().decode() == starter_readme(copied)
        for client, other in ((learner, old_id), (original_student, new_id)):
            client.request(f"/v1/assignments/{other}/starter", expected=(403, 404))

        # Rehearse the student's public example in a disposable runner, independent
        # of the submission queue. The first answer passes it but fails a hidden case.
        sample, = accepted["practice_examples"]
        with FixedStdioContainerGrader(runtime=runtime) as sandbox:
            evidence = sandbox._run_case(image, "python", wrong, sample["input"].encode(),
                                         "python_first", 2, work=tmp_path)
        assert evidence["compile"]["status"] == evidence["run"]["status"] == 0
        assert evidence["run"]["stdout"] == sample["output"].encode()
        assert admin.get_draft(target, copied["draft_id"])["submission_count"] == 0
        first_id, partial = demo.submit(learner, new_id, bundles, wrong)
        assert partial["score"] == 60 and not partial["previous_best"]
        assert partial["rubric"]["case_2"]["status"] == "failed" and partial["rubric"]["case_2"]["hint"]
        last_id, result = demo.submit(learner, new_id, bundles, correct)
        assert len({first_id, last_id, old_receipt}) == 3
        assert result["score"] == 100 and result["previous_best"]["score"] == 60
        assert learner.request(f"/v1/submissions/{first_id}/result")["result"]["score"] == 60
        learner.request(f"/v1/submissions/{old_receipt}/result", expected=(403, 404))
        original_student.request(f"/v1/submissions/{last_id}/result", expected=(403, 404))
        unchanged = original_student.request(f"/v1/submissions/{old_receipt}/result")["result"]
        assert unchanged["score"] == 100 and not unchanged["previous_best"]
        assert admin.get_draft(source, original["draft_id"])["submission_count"] == 1
        assert admin.get_draft(target, copied["draft_id"])["submission_count"] == 2
        teacher.request(f"/courses/{target}/instructor/submissions/{last_id}")
        detail = teacher.request(f"/courses/{target}/instructor/assignments/{new_id}").decode()
        assert 'id="case-insights"' in detail and "재제출로 만점 달성</dt><dd>1명" in detail
        for client in (learner, original_student):
            client.request("/v1/sessions/current", method="DELETE", expected=(204,))
    assert not root.exists()
