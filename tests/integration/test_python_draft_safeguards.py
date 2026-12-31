"""Cross-check the Python draft boundaries used by both ZIP and editor saves."""
from importlib.resources import files
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from autograde.assignment_admin import AssignmentAdminService, RunnerImageAvailabilityChecker, _archive_files
from test_instructor_web import AUTH, BASE, setup


@pytest.fixture
def teacher(setup, monkeypatch):
    browser, state, courses, _, local = setup
    monkeypatch.setattr(RunnerImageAvailabilityChecker, "check", lambda self, image: None)
    admin = AssignmentAdminService(
        state, local.paths, course_status=courses.get_course, grading_runtime="docker",
        runner_image="registry.example.edu/autograde/fixed-stdio@sha256:" + "a" * 64,
    )
    browser.web.assignments = admin
    draft = admin.create_python_workshop("come2201", creation_key="workshop-request-0001")
    return browser, admin, draft["draft_id"], BASE + "/drafts/" + draft["draft_id"]


def simulate_image_check(admin, job):
    """Record a synthetic validation result against the actual pinned image, without starting Docker."""
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from autograde.platform_bundle import BundleStore
    with TemporaryDirectory() as folder:
        (Path(folder) / "main.py").write_text("# TODO\n")
        starter = BundleStore(admin.paths.bundles).create_from_directory(Path(folder), kind="starter")
    release = admin.state.register_bundle_assignment_release(
        assignment_id="basn_" + job["job_id"], course_key=job["course_key"], assignment_key=job["draft_id"],
        release_id=job["job_id"], title="Python", starter_path=str(starter.path),
        starter_digest=starter.archive_sha256, starter_size_bytes=starter.compressed_bytes, assessment_path="/synthetic/private",
        assessment_digest="b" * 64, runner_image=admin.runner_image, rubric_version="fixed-stdio-oci-v1",
        max_score=100, result_policy="immediate", environment_package="python-3.12",
    )
    check = admin.state.begin_bundle_release_check(release.assignment_id, course_key=job["course_key"])
    admin.state.finish_bundle_release_check(check, passed=True, details={"synthetic": True})
    return release.assignment_id, {}


def test_recheck_same_python_draft_on_current_image_without_losing_audit_or_materials(teacher, monkeypatch):
    browser, original, draft_id, path = teacher
    course = "come2201"
    monkeypatch.setattr(original, "_validate", lambda job: simulate_image_check(original, job))
    queued = original.queue_check(course, draft_id, 1, True)
    assert original.run_one()
    old = original.get_draft(course, draft_id)
    assert old["can_publish"]
    assert original.queue_check(course, draft_id, 1, True)["job_id"] == queued["job_id"]
    assert "학생에게 과제 공개</button>" in browser.get(path).body
    current = AssignmentAdminService(original.state, original.paths, original.course_status,
        grading_runtime="docker", runner_image="registry.example.edu/autograde/fixed-stdio@sha256:" + "b" * 64)
    browser.web.assignments = current
    assert not current.get_draft(course, draft_id)["can_publish"]
    assert "채점 환경 변경 · 재검증 필요" in browser.get(BASE + "/assignments").body
    page = browser.get(path).body
    assert "이전 채점 환경의 검증 기록" in page and "현재 버전 검증 통과" not in page
    assert "data-recheck hidden" not in page and "학생에게 과제 공개</button>" not in page
    assert original.runner_image not in page and current.runner_image not in page
    assert browser.post(path + "/publish", revision="1", confirm="yes").status == 409
    response = browser.post(path + "/checks", revision="1", trusted_code="yes")
    assert response.status == 303
    retry = current.queue_check(course, draft_id, 1, True)
    assert retry["status"] == "queued" and retry["job_id"] != queued["job_id"]
    # A failed retry must not bring back the obsolete successful job.
    def fail_once(job):
        raise OSError("synthetic unavailable runtime")

    monkeypatch.setattr(current, "_validate", fail_once)
    assert current.run_one()
    assert not current.get_draft(course, draft_id)["can_publish"]
    another = current.queue_check(course, draft_id, 1, True)
    assert another["status"] == "queued" and another["job_id"] not in (queued["job_id"], retry["job_id"])
    monkeypatch.setattr(current, "_validate", lambda job: simulate_image_check(current, job))
    assert current.run_one()
    fresh = current.get_draft(course, draft_id)
    assert fresh["can_publish"] and fresh["uploads"] == old["uploads"] and fresh["revision"] == 1
    assert current.get_check(course, queued["job_id"]) == old["latest_check"]
    assert current.get_check(course, retry["job_id"])["status"] == "failed"
    assert "채점 환경 변경 · 재검증 필요" not in browser.get(BASE + "/assignments").body
    assert "학생에게 과제 공개</button>" in browser.get(path).body
    assert browser.post(path + "/publish", revision="1", confirm="yes").status == 303
    assert current.state.get_bundle_assignment(fresh["latest_check"]["assignment_id"]).ready
    assert not current.state.get_bundle_assignment(old["latest_check"]["assignment_id"]).ready
    assert not original.get_draft(course, draft_id).get("validation_outdated")


@pytest.mark.parametrize("newlines", [None, b"\r\n", b"\r"])
def test_solution_in_student_files_never_queues_or_publishes(teacher, newlines):
    browser, admin, draft_id, path = teacher
    answer = files("autograde").joinpath("workshops/python_bicycle/instructor/solution.py").read_bytes()
    if newlines:
        answer = b"\xef\xbb\xbf" + newlines + answer.replace(b"\n", newlines) + b"  "
    student = _archive_files({"main.py": answer, "README.md": b"a different document"})
    admin.upload_zip("come2201", draft_id, 1, "starter", student)
    response = browser.post(path + "/checks", revision="2", trusted_code="yes")
    assert response.status == 400 and "학생용 main.py가 정답 코드와 같습니다" in response.body
    assert "extra_minutes" not in response.body
    assert admin.get_draft("come2201", draft_id)["latest_check"] is None

    # Older releases could have passed validation before this safeguard existed.
    with admin.state._write() as db:
        db.execute("INSERT INTO instructor_assignment_jobs(job_id,draft_id,course_key,revision,status,created_at) "
                   "VALUES('check_pre_guard',?,'come2201',2,'succeeded','2026-01-01T00:00:00Z')", (draft_id,))
    response = browser.post(path + "/publish", revision="2", confirm="yes")
    assert response.status == 400 and "학생용 main.py가 정답 코드와 같습니다" in response.body
    assert admin.get_draft("come2201", draft_id)["published_assignment_id"] is None
    admin.upload_zip("come2201", draft_id, 2, "starter", _archive_files({"main.py": b"# TODO\n"}))
    assert admin.queue_check("come2201", draft_id, 3, True)["status"] == "queued"


def test_adding_todo_comments_and_changing_spacing_cannot_turn_an_answer_into_a_starter(teacher):
    browser, admin, draft_id, path = teacher
    solution = b'n = int(input())\nif n:\n    print("#", n + 1)\n'
    starter = b'# TODO\nn=int(input())\n\nif n: # fill this in\n  print("#",n+1)  # TODO\n'
    admin.upload_zip("come2201", draft_id, 1, "solution", _archive_files({"main.py": solution}))
    admin.upload_zip("come2201", draft_id, 2, "starter", _archive_files({"main.py": starter}))
    blocked = browser.post(path + "/checks", revision="3", trusted_code="yes")
    assert blocked.status == 400 and "학생용 main.py가 정답 코드와 같습니다" in blocked.body
    assert not admin.get_draft("come2201", draft_id)["latest_check"]


@pytest.mark.parametrize("location", ["description", "main.py", "notes/README.md", "example.txt"])
def test_solution_pasted_in_public_text_is_blocked_without_echo(teacher, location):
    browser, admin, draft_id, path = teacher
    solution = b"secret_value = int(input())\n# computation\nprint(secret_value + 1)\n"
    admin.upload_zip("come2201", draft_id, 1, "solution", _archive_files({"main.py": solution}))
    if location == "description":
        admin.update_draft("come2201", draft_id, 2, description="문제\n```python\n" + solution.decode() + "```")
    else:
        copy = b"# TODO\r\n# secret_value = int(input())\r\n\r\n# print(secret_value + 1)\r\n"
        admin.upload_zip("come2201", draft_id, 2, "starter", _archive_files({"main.py": b"# TODO\n", location: copy}))
    response = browser.post(path + "/checks", revision="3", trusted_code="yes")
    assert response.status == 400 and "정답 코드 전체" in response.body
    assert "secret_value" not in response.body and "computation" not in response.body
    assert admin.get_draft("come2201", draft_id)["latest_check"] is None


@pytest.mark.parametrize("key", ["hint", "evaluation", "description", "title", "input", "output"])
def test_private_input_cannot_be_released_in_visible_feedback_or_examples(teacher, key):
    browser, admin, draft_id, path = teacher
    sample = "11 29\n-41 59\n"
    private = {"input": sample, "public": False}
    public = {"input": "1 2\n", "public": True}
    fields = {"tests": [private, public], "description": "정수 쌍을 입력하세요."}
    if key == "description":
        fields[key] = "예제\n11 29\r\n-41 59\r\n끝"
    elif key in ("hint", "evaluation"):
        private[key] = "계산할 때\n" + sample + "확인하세요."
    else:
        public[key] = sample
    admin.update_draft("come2201", draft_id, 1, **fields)
    response = browser.post(path + "/checks", revision="2", trusted_code="yes")
    assert response.status == 400 and "비공개 테스트 입력 전체" in response.body
    assert "11 29" not in response.body and "-41 59" not in response.body
    assert admin.get_draft("come2201", draft_id)["latest_check"] is None


@pytest.mark.parametrize("location", ["description", "hint", "main.py"])
def test_single_line_answer_in_visible_material_never_reaches_grading(teacher, location):
    browser, admin, draft_id, path = teacher
    answer = "print(sum(map(int, input().split())))"
    solution = _archive_files({"main.py": ("# my key\n" + answer + "\n").encode()})
    admin.upload_zip("come2201", draft_id, 1, "solution", solution)
    if location == "main.py":
        starter = _archive_files({"main.py": ("# TODO · " + answer + "\nprint(0)").encode()})
        admin.upload_zip("come2201", draft_id, 2, "starter", starter)
    elif location == "hint":
        admin.update_draft("come2201", draft_id, 2, description="두 정수를 더하세요.",
                           tests=[{"input": "1 4\n", "hint": f"예시 `{answer}`"}])
    else:
        admin.update_draft("come2201", draft_id, 2, description="문제\n~~~python\n" + answer + "\n~~~")
    response = browser.post(path + "/checks", revision="3", trusted_code="yes")
    assert response.status == 400 and "정답 코드 전체" in response.body and answer not in response.body
    assert admin.get_draft("come2201", draft_id)["latest_check"] is None


@pytest.mark.parametrize("copy", ["테스트 -10 1 연습", "입력 «-10 1».", "(-10 1)"])
def test_private_example_in_prose_is_rejected_without_blocking_numeric_prefixes(teacher, copy):
    _, admin, draft_id, _ = teacher
    tests = [{"input": "-10 1\n"}, {"input": "-10 1 2\n", "public": True}]
    admin.update_draft("come2201", draft_id, 1, tests=tests, description=copy)
    with pytest.raises(ValueError, match="과제 설명에 비공개 테스트 입력 전체"):
        admin.queue_check("come2201", draft_id, 2, True)
    admin.update_draft("come2201", draft_id, 2, description="입력 -10 10, -10 1.5 또는 -110 1")
    assert admin.queue_check("come2201", draft_id, 3, True)["status"] == "queued"


def test_revised_public_explanation_and_change_note_cannot_bypass_guard(teacher, monkeypatch):
    _, admin, draft_id, _ = teacher
    monkeypatch.setattr(admin, "_validate", lambda job: simulate_image_check(admin, job))
    admin.update_draft("come2201", draft_id, 1, description="계산 문제", tests=[{"input": "hidden12345\n"}])
    admin.queue_check("come2201", draft_id, 2, True)
    assert admin.run_one()
    assignment_id = admin.publish("come2201", draft_id, 2).assignment_id
    original = admin.get_assignment_document("come2201", assignment_id)
    answer = files("autograde").joinpath("workshops/python_bicycle/instructor/solution.py").read_text()
    for text, note in (("설명\n" + answer, "보충"), ("계산 규칙", "예제\nhidden12345")):
        with pytest.raises(ValueError, match="정답 코드 전체|비공개 테스트 입력 전체") as exc:
            admin.update_assignment_document("come2201", assignment_id, 0, text, note)
        assert "hidden12345" not in str(exc.value) and "extra_minutes" not in str(exc.value)
        assert admin.get_assignment_document("come2201", assignment_id) == original
    assert admin.update_assignment_document("come2201", assignment_id, 0, "계산 규칙", "보충")["revision"] == 1


def test_public_guard_ignores_substrings_short_tokens_incomplete_copies_and_nonpublic_fields(teacher):
    _, admin, draft_id, _ = teacher
    tests = [{"input": "7\n"}, {"input": "a b\nc d\n"}, {"input": "-10 1\n"},
             {"input": "hidden12345", "title": "hidden12345", "output": "hidden12345",
              "hint": "hidden12345", "evaluation": "hidden12345"}]
    text = "입력\n7\na b\n-10 10\n문장 안 hidden12345\ndef rental_fee(minutes):\n"
    admin.update_draft("come2201", draft_id, 1, tests=tests, description=text, result_policy="score_only")
    assert admin.queue_check("come2201", draft_id, 2, True)["status"] == "queued"


def test_cached_success_cannot_publish_private_example_even_with_score_only(teacher, monkeypatch):
    _, admin, draft_id, _ = teacher
    tests = [{"input": "-10 1\n"}, {"input": "-10 1\n", "public": True, "practice": True}]
    admin.update_draft("come2201", draft_id, 1, tests=tests, result_policy="score_only")
    # Simulate a pre-upgrade check that did not look at public practice fields.
    with monkeypatch.context() as old:
        old.setattr(admin, "_check_python_starter", lambda *args: None)
        old.setattr(admin, "_validate", lambda job: simulate_image_check(admin, job))
        admin.queue_check("come2201", draft_id, 2, True)
        assert admin.run_one()
    assert admin.get_draft("come2201", draft_id)["latest_check"]["status"] == "succeeded"
    with pytest.raises(ValueError, match="비공개 테스트 입력 전체"):
        admin.queue_check("come2201", draft_id, 2, True)
    with pytest.raises(ValueError, match="비공개 테스트 입력 전체"):
        admin.publish("come2201", draft_id, 2)
    assert admin.get_draft("come2201", draft_id)["published_assignment_id"] is None


def test_prior_validation_kept_but_exposed_one_line_solution_requires_correction(teacher, monkeypatch):
    browser, admin, draft_id, path = teacher
    course = "come2201"
    answer = "print(sum(map(int, input().split())))"
    admin.upload_zip(course, draft_id, 1, "solution", _archive_files({"main.py": (answer + "\n").encode()}))
    student = _archive_files({"main.py": ("# 풀이 예시 " + answer + "\nprint(0)\n").encode()})
    admin.upload_zip(course, draft_id, 2, "starter", student)
    monkeypatch.setattr(admin, "_validate", lambda job: simulate_image_check(admin, job))
    with monkeypatch.context() as old:
        old.setattr(admin, "_check_python_starter", lambda *args: None)
        job = admin.queue_check(course, draft_id, 3, True)
        assert admin.run_one()
        prior = admin.get_draft(course, draft_id)
        assert prior["can_publish"]
    current = admin.get_draft(course, draft_id)
    assert not current["can_publish"] and "학생용 main.py에 정답 코드 전체" in current["disclosure_blocker"]
    assert current["latest_check"] == prior["latest_check"] and current["uploads"] == prior["uploads"]
    assert current["revision"] == 3 and not current["published_assignment_id"]
    for url in (path, BASE + "/checks/" + job["job_id"]):
        page = browser.get(url)
        assert page.status == 200 and current["disclosure_blocker"] in page.body
        assert "학생 공개 보류 · 자료 수정 필요" in page.body and "현재 버전 검증 통과" not in page.body
        assert "아래 학생 공개 영역에서 별도로 승인" not in page.body and answer not in page.body
        assert "학생에게 과제 공개</button>" not in page.body and "data-student-preview-link target=" not in page.body
        assert 'disabled aria-describedby="draft-disclosure-blocker"' in page.body
    stale = browser.web.request("GET", path + "/student-preview", {"revision": "3", "check": job["job_id"]},
                                browser.cookies, authorization=AUTH)
    assert stale.status == 409 and answer not in stale.body
    for action, confirmation in (("checks", {"trusted_code": "yes"}), ("publish", {"confirm": "yes"})):
        response = browser.post(path + "/" + action, revision="3", **confirmation)
        assert response.status == 400 and answer not in response.body
    assert admin.get_check(course, job["job_id"]) == prior["latest_check"]
    admin.upload_zip(course, draft_id, 3, "starter", _archive_files({"main.py": b"# TODO\nprint(0)\n"}))
    updated = admin.get_draft(course, draft_id)
    assert "disclosure_blocker" not in updated and not updated["can_publish"]
    admin.queue_check(course, draft_id, 4, True)
    assert admin.run_one() and admin.get_draft(course, draft_id)["can_publish"]
    assert "학생에게 과제 공개</button>" in browser.get(path).body
    admin.publish(course, draft_id, 4)
    assert not admin.state.get_bundle_assignment(prior["latest_check"]["assignment_id"]).ready
    assert admin.get_check(course, job["job_id"]) == prior["latest_check"]


def test_metadata_poll_and_edit_do_not_rescan_archives_of_validated_draft(teacher, monkeypatch):
    browser, admin, draft_id, path = teacher
    course = "come2201"
    monkeypatch.setattr(admin, "_validate", lambda job: simulate_image_check(admin, job))
    job = admin.queue_check(course, draft_id, 1, True)
    assert admin.run_one()
    monkeypatch.setattr(admin, "_check_python_starter", lambda *args: pytest.fail("unexpected ZIP inspection"))
    draft, = admin.list_drafts(course)
    assert draft["delivery_review_required"] and not draft["can_publish"]
    assert browser.get(BASE + "/assignments").status == 200
    assert browser.get(BASE + "/checks/" + job["job_id"] + "/status").status == 200
    assert browser.post(path, revision="1", title="다음 실습").status == 303
    assert not admin.get_draft(course, draft_id)["can_publish"]


def test_all_faculty_examples_pass_server_disclosure_checks():
    from autograde.assignment_admin import _check_python_disclosure, _document, _public_python_fields
    from autograde.python_faculty import _examples
    examples = _examples()
    assert len(examples) >= 12
    for lesson in examples:
        document = _document(dict(language="python", mode="direct", title=lesson["title"],
                                  description=lesson["task"], tests=lesson["tests"]))
        starter = {"main.py": lesson["starter"].encode()}
        _check_python_disclosure(document, lesson["solution"].encode(), _public_python_fields(document, starter))


@pytest.mark.parametrize("first,second", [
    (b'print("# A")', b'print("# B")'),
    (b'print("""a\n# A""")', b'print("""a\n# B""")'),
    (b'if x:\n    pass\nprint(1)', b'if x:\n    pass\n    print(1)'),
    (b'print(1, 2)', b'print(12)'),
    (b'print(', b'print(1)'),
    (b'print(1)', b'# print(1)'),
])
def test_python_answer_guard_keeps_literals_blocks_and_incomplete_scaffolds(first, second):
    from autograde.assignment_admin import _python_answer
    assert _python_answer(first) != _python_answer(second)


def test_score_only_schedule_round_trip_and_inconsistent_deadlines(teacher):
    browser, admin, draft_id, path = teacher
    due = "2032-12-17T13:50"
    bad = browser.post(path, revision="1", due_at=due, no_deadline="yes", result_policy="score_only")
    assert bad.status == 400 and "동시에 선택할 수 없습니다" in bad.body
    assert admin.get_draft("come2201", draft_id)["revision"] == 1
    assert browser.post(path, revision="1", due_at=due, result_policy="score_only").status == 303
    current = admin.get_draft("come2201", draft_id)
    assert current["due_at"].startswith("2032-12-17T04:50")
    assert '<option value="score_only" selected>' in browser.get(path).body
    assert browser.post(path, revision="2", due_at="", no_deadline="yes", result_policy="after_deadline").status == 400
    assert browser.post(path, revision="2", due_at="", no_deadline="yes", result_policy="score_only").status == 303
    current = admin.get_draft("come2201", draft_id)
    assert current["due_at"] is None and current["result_policy"] == "score_only"


DOM = r"""
const assert = require("node:assert/strict");
const {JSDOM} = require("jsdom");
const {html, path} = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const {window} = new JSDOM(html, {runScripts: "outside-only", url: "https://class.example" + path});
const {document} = window;
let prompts = 0;
window.confirm = () => { prompts++; return true; };
window.matchMedia = () => ({matches:true, addEventListener(){}});
window.eval(document.querySelector("script[data-instructor-enhancement]").textContent);
const schedule = document.querySelector("[data-draft-schedule]");
const due = schedule.querySelector("[name=due_at]");
const none = schedule.querySelector("[name=no_deadline]");
const policy = schedule.querySelector("[name=result_policy]");
const checks = document.querySelector('form[action$="/checks"]');
const publish = document.querySelector('form[action$="/publish"]');
const send = form => form.dispatchEvent(new window.Event('submit', {cancelable:true, bubbles:true}));
assert.ok(none.checked);
due.value = '2032-09-08T15:30';
due.dispatchEvent(new window.Event('input', {bubbles:true}));
assert.equal(none.checked, false);
none.click();
assert.equal(due.value, '');
policy.value = 'after_deadline';
policy.dispatchEvent(new window.Event('change', {bubbles:true}));
assert.equal(none.checked, false);
for (const form of [checks, publish]) {
  assert.equal(send(form), false, 'an unsaved change must not trigger the saved version');
  assert.equal(prompts, 0, 'a generic discard prompt cannot override the guard');
}
assert.match(document.querySelector('[data-draft-check-status]').textContent, /미저장/);
policy.value = 'immediate';
none.click();
assert.equal(send(checks), true);
assert.equal(send(publish), true);

// The practice option is independent of feedback visibility. Never carry it
// to a copied case, but keep it attached to the right case when reindexing.
const active = () => [...document.querySelectorAll('[data-case]:not([hidden])')];
const practice = row => row.querySelector('[data-case-practice]');
const shared = row => row.querySelector('[name$="_public"]');
const selected = active()[1];
for (const row of active()) if (practice(row).checked) practice(row).click();
if (shared(selected).checked) shared(selected).click();
assert.ok(practice(selected).disabled);
shared(selected).click();
assert.ok(!practice(selected).disabled && !practice(selected).checked);
practice(selected).click();
assert.match(document.querySelector('[data-practice-total]').textContent, /1 \/ 5/);
assert.equal(send(checks), false);
assert.equal(send(publish), false);
selected.querySelector('[data-case-copy]').click();
assert.ok(shared(active().at(-1)).checked);
assert.equal(practice(active().at(-1)).checked, false);
active()[0].querySelector('[data-case-remove]').click();
assert.equal(active()[0], selected);
assert.equal(practice(selected).name, 'test_0_practice');
const data = new window.FormData(selected.closest('form'));
assert.equal(data.get('test_0_practice'), 'yes');
assert.deepEqual([...data.keys()].filter(name => name.endsWith('_practice')), ['test_0_practice']);
const stdout = selected.querySelector('[name$="_output"]');
function write(text) {
  stdout.value = text;
  stdout.dispatchEvent(new window.Event('input', {bubbles:true}));
}
write('가'.repeat(1365) + '\n');
assert.ok(practice(selected).validity.valid);
write('가'.repeat(1365) + '\n\n');
assert.match(practice(selected).validationMessage, /4096/);
write('');
assert.ok(practice(selected).validity.valid);
while (active().length < 6) selected.querySelector('[data-case-copy]').click();
for (const row of active().slice(1, 6)) {
  if (!shared(row).checked) shared(row).click();
  practice(row).click();
}
assert.match(practice(active()[5]).validationMessage, /최대 5개/);
shared(selected).click();
assert.ok(!practice(selected).checked && practice(selected).disabled);
assert.ok(practice(active()[5]).validity.valid);
shared(selected).click();
assert.equal(practice(selected).checked, false);
window.close();
"""


def test_real_schedule_controls_and_dirty_approval_guard(teacher, monkeypatch):
    node = shutil.which("node")
    web = Path(__file__).resolve().parents[2] / "web"
    if not node or not (web / "node_modules/jsdom/package.json").is_file():
        pytest.skip("Node.js and jsdom required")
    browser, admin, draft_id, path = teacher
    monkeypatch.setattr(admin, "_validate", lambda job: simulate_image_check(admin, job))
    admin.queue_check("come2201", draft_id, 1, True)
    assert admin.run_one()
    page = browser.get(path)
    assert page.status == 200
    result = subprocess.run([node, "-e", DOM], input=json.dumps({"html": page.body, "path": path}),
                            cwd=web, text=True, capture_output=True, timeout=25)
    assert result.returncode == 0, result.stderr
