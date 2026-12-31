"""No student payloads, input values or reference answers in instructor advisories."""
import json

import pytest

from autograde.assignment_admin_grader import OUTPUT_LIMIT
from autograde.assignment_case_review import case_review
from test_python_draft_safeguards import BASE, setup, simulate_image_check, teacher  # noqa: F401


def document(*pairs):
    return dict(language="python", mode="direct", negative_score=0, description="입력에 맞는 값을 출력하세요.",
                tests=[dict(title="private topic", input=i, output=o, weight=10,
                            public=False, hint="private hint") for i, o in pairs])


@pytest.mark.parametrize("values", [
    [("7", "YES"), ("7\n", "NO")],
    [("9", "YES"), ("9 ", "NO")],
    [("a\n", "yes"), ("a\r\n", "no")],
    [("같음", "yes\n"), ("같음", "yes\r\n")],
    [("", "OK"), ("", "OK")],
])
def test_preserve_stdin_bytes_and_normalize_only_expected_crlf(values):
    result = case_review(document(*values))
    assert not result["blocker"]
    assert bool(result["notes"]) == (values[0][0] == values[1][0])


@pytest.mark.parametrize("language", ["python", "c", "cpp"])
def test_native_and_inline_case_forms_save_the_same_textareas(teacher, language):
    browser, admin, _, _ = teacher
    key = admin.create_draft("come2201", language=language, mode="direct")["draft_id"]
    path = BASE + "/drafts/" + key
    form = dict(tests_present="yes", negative_score="0", test_0_public="yes",
                test_0_input="31\n", test_0_output="500\n", test_0_weight="10",
                test_1_input="31\n", test_1_output="500\n", test_1_weight="10",
                test_1_evaluation="조건\n경계값", test_1_hint="가" * 2047 + "\n")
    if language == "python":
        form["test_0_practice"] = "yes"
    native = {k: v.replace("\n", "\r\n") for k, v in form.items()}
    assert browser.post(path, revision="1", **native).status == 303
    saved = admin.get_draft("come2201", key)
    assert saved["tests"][1]["input"] == "31\n" and saved["tests"][1]["output"] == "500\n"
    if language == "python":
        assert "공개와 비공개" in case_review(saved)["blocker"]
    assert browser.post(path, revision="2", inline_save="yes", **form).status == 200
    assert admin.get_draft("come2201", key)["tests"] == saved["tests"]


def test_impossible_expected_output_is_repairable_before_running_a_check(teacher):
    browser, admin, key, path = teacher
    # Count UTF-8 bytes after the grader's CRLF normalization, not characters.
    boundary = "한" * (OUTPUT_LIMIT // 3) + "\r\n"
    assert len(boundary.replace("\r\n", "\n").encode()) == OUTPUT_LIMIT
    draft = document(("public", "answer"), ("private input", boundary + "x"))
    admin.update_draft("come2201", key, 1, **draft)
    saved = admin.get_draft("come2201", key)
    warning = case_review(saved)["blocker"]
    assert "케이스 2번" in warning and f"{OUTPUT_LIMIT:,}바이트" in warning
    assert 'disabled aria-describedby="case-review-blocker"' in browser.get(path).body
    response = browser.post(path + "/checks", revision="2", trusted_code="yes")
    assert response.status == 400 and warning in response.body
    assert "private" not in warning and "한한" not in response.body
    assert admin.get_draft("come2201", key)["latest_check"] is None
    draft["tests"][1]["output"] = boundary
    repaired = admin.update_draft("come2201", key, 2, **draft)
    assert not case_review(repaired)["blocker"]
    assert admin.queue_check("come2201", key, 3, True)["status"] == "queued"


@pytest.mark.parametrize("last", ["100 ", "100\n", "\n100", "100\r", "101", ""])
def test_disagreement_is_private_and_refers_to_first_differing_case(last):
    data = document(("private example", "100"), ("private example", "100"), ("private example", last))
    data["tests"][2]["public"] = True
    result = case_review(data)
    assert "1번과 3번" in result["blocker"]
    assert "공개" in result["blocker"]
    assert "1, 2, 3" in result["notes"][0]
    assert "비공개 20점" in result["summary"]
    assert not any(word in json.dumps(result, ensure_ascii=False) for word in ("private", "100", "101"))


def test_duplicate_weight_can_be_intentional_and_includes_blank_input(teacher):
    _, admin, key, _ = teacher
    data = document(("", "0\n"), ("", "0\r\n"), ("2", "1"))
    admin.update_draft("come2201", key, 1, **data)
    saved = admin.get_draft("come2201", key)
    result = case_review(saved)
    assert "서로 다른 입력 2개" in result["summary"]
    assert "20점" in result["notes"][0]
    assert admin.queue_check("come2201", key, 2, True)["status"] == "queued"


@pytest.mark.parametrize("value", ["", "41\n", "-7", "hidden\nsource\n"])
@pytest.mark.parametrize("other_public", [False, True])
def test_different_visibility_is_blocked_even_for_matching_outputs(value, other_public):
    data = document(*[(value, "hidden output\n")] * 3)
    first, second, third = data["tests"]
    first.update(public=True, practice=True)
    second.update(public=True, practice=True)
    third.update(public=other_public, output="hidden output\r\n")
    result = case_review(data)
    assert "1번과 3번" in result["blocker"]
    reason = "연습 예제 제공 여부" if other_public else "공개와 비공개"
    assert reason in result["blocker"]
    assert not any(x in json.dumps(result, ensure_ascii=False) for x in ("hidden", "source", "private", "41"))
    third.update(input=value + " ")
    assert not case_review(data)["blocker"]
    third.update(input=value, public=True, practice=True)
    assert not case_review(data)["blocker"]


def test_short_private_input_cannot_be_exported_as_a_practice_case(teacher):
    browser, admin, key, path = teacher
    draft = document(("41\n", "fee=1000\n"), ("41\n", "fee=1000\n"))
    draft["tests"][0].update(public=True, practice=True, weight=40)
    draft["tests"][1].update(weight=60)
    admin.update_draft("come2201", key, 1, **draft)
    page = browser.get(path).body
    assert "공개와 비공개에 서로 다른 입력" in page
    assert 'disabled aria-describedby="case-review-blocker"' in page
    response = browser.post(path + "/checks", revision="2", trusted_code="yes")
    assert response.status == 400 and "1번과 2번" in response.body
    assert "공개와 비공개" in response.body
    assert "fee=1000" not in response.body and "private topic" not in response.body
    assert browser.post(path + "/publish", revision="2", confirm="yes").status == 409
    saved = admin.get_draft("come2201", key)
    assert not saved["can_publish"] and saved["latest_check"] is None
    draft["tests"][1].update(input="42\n")
    admin.update_draft("come2201", key, 2, **draft)
    assert admin.queue_check("come2201", key, 3, True)["status"] == "queued"


@pytest.mark.parametrize("language,mode", [("c", "direct"), ("cpp", "direct"), ("python", "template")])
def test_skip_other_grading_flows(language, mode):
    assert case_review(dict(document(("", "1"), ("", "2")), language=language, mode=mode)) is None
    assert case_review(document()) is None


def test_saved_conflict_is_repairable_and_cannot_reuse_an_old_job(teacher):
    browser, admin, key, path = teacher
    draft = document(("sensitive line", "hidden first"), ("sensitive line", "hidden second"))
    admin.update_draft("come2201", key, 1, **draft)
    page = browser.get(path).body
    assert "서로 다른 입력 1개" in page and 'disabled aria-describedby="case-review-blocker"' in page
    for cached in (False, True):
        if cached:
            with admin.state._write() as db:
                db.execute("INSERT INTO instructor_assignment_jobs(job_id,draft_id,course_key,revision,status,created_at) "
                           "VALUES('check_before_review',?,'come2201',2,'succeeded','2026-02-01T00:00:00Z')", (key,))
        response = browser.post(path + "/checks", revision="2", trusted_code="yes")
        assert response.status == 400 and "예상 출력이 다릅니다" in response.body
        assert "sensitive line" not in response.body and "hidden first" not in response.body
        assert not admin.get_draft("come2201", key)["can_publish"]
    response = browser.post(path + "/publish", revision="2", confirm="yes")
    assert response.status == 400 and "예상 출력이 다릅니다" in response.body
    draft["tests"][1]["input"] += "2"
    admin.update_draft("come2201", key, 2, **draft)
    assert admin.queue_check("come2201", key, 3, True)["status"] == "queued"


@pytest.mark.parametrize("change,expected", [
    ("add", "공개 3개 · 비공개 3개 · 총점 120점"),
    ("weights", "공개 3개 · 비공개 2개 · 총점 100점"),
    ("scope", "공개 2개 · 비공개 3개 · 총점 100점"),
])
def test_bicycle_description_must_reflect_the_saved_rubric(teacher, change, expected):
    browser, admin, key, path = teacher
    original = admin.get_draft("come2201", key)
    tests = original["tests"]
    assert not case_review(original)["blocker"]
    if change == "add":
        tests.append(dict(input="secret case", output="secret expected", public=False, weight=20))
    elif change == "weights":
        tests[0]["weight"], tests[1]["weight"] = 10, 30
    else:
        tests[0].update(public=False, practice=False)
    draft = admin.update_draft("come2201", key, 1, tests=tests)
    assert draft["description"] == original["description"]
    warning = case_review(draft)["blocker"]
    assert expected in warning and "secret" not in warning
    page = browser.get(path).body
    assert warning in page and 'disabled aria-describedby="case-review-blocker"' in page
    assert 'href="#draft-problem">문제 설명 수정' in page
    with pytest.raises(ValueError, match="실제 배점"):
        admin.queue_check("come2201", key, 2, True)
    assert admin.get_draft("come2201", key)["latest_check"] is None


def test_only_precise_total_sentences_are_checked_and_decimal_addition_is_stable():
    draft = document(("sensitive input", "a"), ("b", "c"))
    draft["tests"][0]["weight"], draft["tests"][1]["weight"] = 0.1, 0.2
    for text in ("총점은 0.30000000점입니다.", "사용 예시: 총점은 1점입니다.",
                 "총점은 1점입니다. 예시 문장", "총점은 1.000000001점입니다."):
        assert not case_review(dict(draft, description=text))["blocker"]
    warning = case_review(dict(draft, description="총점은 0.3점입니다.\r\n  총점은  \t0.30000001점입니다.  "))["blocker"]
    assert "총점 0.3점" in warning and "sensitive" not in warning
    assert case_review(dict(draft, description="총점은 " + "9" * 19000 + "점입니다."))["description_mismatch"]


def test_stale_total_in_old_zip_can_be_reviewed_imported_and_repaired(teacher):
    from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads
    _, admin, key, _ = teacher
    old = "문제 설명\n총점은 120점입니다."
    admin.update_draft("come2201", key, 1, description=old)
    package = InstructorAssignmentDownloads(admin).download("come2201", "all", draft_id=key)["path"].read_bytes()
    review = admin.preview_assignment_archive("come2201", package)
    assert "총점 100점" in review["review_blocker"]
    result = admin.import_assignment_archive("come2201", package, creation_key="points-old-zip-001",
                                             review_sha256=review["sha256"])
    imported = result["draft_id"]
    assert imported != key and result["description"] == old and not result["can_publish"]
    with pytest.raises(ValueError, match="총점 100점"):
        admin.queue_check("come2201", imported, 1, True)
    admin.update_draft("come2201", imported, 1, description=old.replace("120", "100"))
    assert admin.queue_check("come2201", imported, 2, True)["status"] == "queued"
    assert admin.get_draft("come2201", key)["description"] == old


def test_outdated_total_blocks_legacy_validation_and_public_edits_are_atomic(teacher, monkeypatch):
    browser, admin, key, path = teacher
    invalid = "문제를 푸세요.\n총점은 120점입니다."
    fixed = invalid.replace("120", "100")
    admin.update_draft("come2201", key, 1, description=invalid)
    monkeypatch.setattr(admin, "_validate", lambda job: simulate_image_check(admin, job))
    with monkeypatch.context() as old:
        old.setattr(admin, "_check_python_starter", lambda *args: None)
        past = admin.queue_check("come2201", key, 2, True)
        assert admin.run_one()
    assert not admin.get_draft("come2201", key)["can_publish"]
    assert "학생에게 과제 공개</button>" not in browser.get(path).body
    for action in ("checks", "publish"):
        reply = browser.post(path + "/" + action, revision="2", trusted_code="yes", confirm="yes")
        assert reply.status == 400 and "총점 100점" in reply.body
    assert admin.get_draft("come2201", key)["published_assignment_id"] is None
    admin.update_draft("come2201", key, 2, description=fixed)
    assert admin.queue_check("come2201", key, 3, True)["job_id"] != past["job_id"]
    assert admin.run_one()
    assignment = admin.publish("come2201", key, 3).assignment_id
    original = admin.get_assignment_document("come2201", assignment)
    with pytest.raises(ValueError, match="총점 100점"):
        admin.update_assignment_document("come2201", assignment, 0, invalid, "배점 안내")
    assert admin.get_assignment_document("come2201", assignment) == original
    revised = admin.update_assignment_document("come2201", assignment, 0, fixed + "\n추가 설명", "보완")
    assert revised["revision"] == 1 and revised["history_total"] == 2
