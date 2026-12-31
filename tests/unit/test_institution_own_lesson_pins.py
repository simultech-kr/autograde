"""Only release-matched, reviewed instructor materials enter the classroom rehearsal."""
import os
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Installer rehearsals require a POSIX host")


@pytest.fixture(scope="module")
def suite():
    directory = ROOT / "tests/isolated"
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(ROOT))
        patch.syspath_prepend(str(ROOT / "src"))
        patch.syspath_prepend(str(directory))
        yield SimpleNamespace(**runpy.run_path(str(directory / "test_institution_own_lesson.py")))


def test_checked_release_identity(suite):
    from scripts import build_professor_demonstration_4929, classroom_maintenance

    assert suite.PORTAL == classroom_maintenance.PORTAL
    assert suite.PROFESSOR == build_professor_demonstration_4929.PIN
    assert suite._handoff(suite.STANDARD, None) == suite.WORKSHOP
    assert suite._handoff(suite.STANDARD, suite.WORKSHOP[1]) == suite.WORKSHOP
    for server in suite.PORTAL.values():
        for pin in (suite.PROFESSOR, suite.VISIT, suite.VISIT_PATCH):
            assert suite._handoff(server, pin[1]) == pin


def test_inline_review_uses_only_the_current_teacher_and_public_exercise_pair(suite):
    from scripts import build_classroom_receiving as receiving
    assert suite.PRACTICE_VISIT == receiving.VISITS["R10.49.31"]
    for old in suite.OUTPUT_LOCATION.values():
        with pytest.raises(pytest.UsageError):
            suite._handoff(old, suite.PRACTICE_VISIT[1])
    assert set(suite.PUBLIC_REVIEW) == {"standard", "google"}
    for server in suite.PUBLIC_REVIEW.values():
        assert server not in suite.OUTPUT_LOCATION.values()
        assert suite._handoff(server, suite.PRACTICE_VISIT[1]) == suite.PRACTICE_VISIT
        assert suite._handoff(server, suite.FEEDBACK_VISIT[1]) == suite.FEEDBACK_VISIT
        for pin in (None, suite.WORKSHOP[1], suite.VISIT_PATCH[1], "0"*64):
            with pytest.raises(pytest.UsageError):
                suite._handoff(server, pin)


def test_coaching_editor_is_accepted_only_with_the_matching_server(suite):
    from scripts import build_classroom_receiving as receiving

    assert suite.COACHING_VISIT == receiving.COACHING_PROFESSOR
    for server in suite.COACHING.values():
        for pair in (suite.COACHING_VISIT, suite.PRACTICE_VISIT):
            assert suite._handoff(server, pair[1]) == pair
        for other in (suite.FEEDBACK_VISIT[1], suite.VISIT_STUDENT, None):
            with pytest.raises(pytest.UsageError):
                suite._handoff(server, other)
    for prior in suite.PUBLIC_REVIEW.values():
        with pytest.raises(pytest.UsageError):
            suite._handoff(prior, suite.COACHING_VISIT[1])


def test_inline_review_evidence_is_web_only_and_bound_to_both_installers(suite):
    directory = ROOT / "docs/operations/evidence/python-portal-practice"
    delta = json.loads((directory / "source-delta.json").read_bytes())
    result = json.loads((directory / "check.json").read_bytes())
    assert result["trial"] is True and result["production_approved"] is False
    assert result["external_google_called"] is False
    assert delta.keys() == result["editions"].keys() == suite.PUBLIC_REVIEW.keys()
    assert delta["standard"]["changed"] == delta["google"]["changed"]
    expected = {"web/src/features/student/" + name for name in (
        "PracticeEditor.tsx", "PythonSubmission.tsx", "practiceEditor.module.css", "publicOutput.ts",
    )} | {"web/tests/" + name + ".test.ts" for name in (
        "publicOutput", "practice-comparison", "student-continuity", "student-python-picker",
    )}
    for edition, pin in suite.PUBLIC_REVIEW.items():
        evidence = result["editions"][edition]
        assert pin == evidence["sha256"] == delta[edition]["archive_sha256"]
        assert set(delta[edition]["changed"]) == expected
        assert delta[edition]["receipt"].get("google_client_available", False) == (edition == "google")
        assert evidence["latest_previous"] == [[100, 70], [100, 0]]
        assert evidence["public_first_difference"] == [1, 410] and evidence["missing_newline"] == [1, 421]
        load = evidence["load"]
        assert load["students"] == load["previous_verified"] == load["verified_logouts"] == 20
        assert load["submissions"] == load["portal_results"] == 40
    assert result["editions"]["standard"]["rental_scores"] == [60, 120, 60]
    gallery = (directory / "index.html").read_text(encoding="utf-8")
    assert len(result["captures"]) == 8
    for name, checksum in result["captures"].items():
        assert Path(name).name == name and name.endswith(".png")
        assert sha256((directory / name).read_bytes()).hexdigest() == checksum
        assert f'src="{name}"' in gallery and f'href="{name}"' in gallery


def test_output_location_installer_requires_the_matching_visit_and_studio(suite):
    from autograde import python_faculty, python_faculty_studio
    from scripts import build_python_visit as visit, classroom_maintenance

    assert suite.OUTPUT_LOCATION == classroom_maintenance.FEEDBACK
    assert suite.OUTPUT_LOCATION.keys() == {"standard", "google"}
    editor = python_faculty.render(review_points=True)
    assert (len(editor), sha256(editor).hexdigest()) == suite.EDITOR
    size, pin = suite.STUDIO
    assert size in suite.bulk.STUDIO_SIZES
    # Keep the archived Visit's editor separate from newly generated classroom handouts.
    assert pin == suite.bulk.faculty.STUDIO_PINS[size]
    assert suite.bulk.faculty.STUDIO_PINS[18_487_100] == python_faculty_studio.STUDIO_SHA256
    assert suite.bulk.faculty.STUDIO_PINS[max(suite.bulk.STUDIO_SIZES)] == python_faculty_studio.BULK_STUDIO_SHA256
    assert pin != python_faculty_studio.BULK_STUDIO_SHA256
    assert pin == visit.PORTAL and suite.VISIT_STUDIO[1] == visit.EDITOR != pin
    assert suite.VISIT_STUDENT == visit.LEARNER_ZIP != suite.LONG_STUDENT
    assert suite.LONG.digest == visit.LESSON
    assert suite.VISIT_ADDITION != suite.STUDENT
    for server in suite.OUTPUT_LOCATION.values():
        assert suite._handoff(server, suite.VISIT_PATCH[1]) == suite.VISIT_PATCH
        assert suite._handoff(server, suite.FEEDBACK_VISIT[1]) == suite.FEEDBACK_VISIT
        for other in (None, suite.VISIT[1], suite.PROFESSOR[1], suite.WORKSHOP[1], "0" * 64,
                      suite.VISIT_STUDENT, suite.VISIT_STUDIO[1], suite.LONG.digest, suite.VISIT_ADDITION):
            with pytest.raises(pytest.UsageError):
                suite._handoff(server, other)


def test_reject_mismatched_or_unreviewed_presenters(suite):
    for server in suite.PORTAL.values():
        for pin in (None, "", "0" * 64, suite.WORKSHOP[1], suite.FEEDBACK_VISIT[1], server):
            with pytest.raises(pytest.UsageError):
                suite._handoff(server, pin)
    for pin in (suite.PROFESSOR, suite.VISIT, suite.VISIT_PATCH, suite.FEEDBACK_VISIT):
        for server in (None, suite.STANDARD, "0" * 64):
            with pytest.raises(pytest.UsageError):
                suite._handoff(server, pin[1])


@pytest.mark.parametrize("private", ["INSTRUCTOR_ONLY", "print(x + y)", "print(abs(x + y))",
                                    "음수 부호 누락 점검", "-537 29", "-508"])
def test_feedback_is_public_but_private_answers_are_not(suite, private):
    suite._public("70 / 100점 · 부호를 확인하세요")
    with pytest.raises(AssertionError):
        suite._public(f"<details hidden>{private}</details>")


@pytest.mark.parametrize("leak", ["json", "hidden", "solution", "negative", "grading"])
def test_student_guard_checks_hidden_content_and_each_denied_download(suite, leak):
    def fetch(_script, url):
        if url == "/overview":
            return {"overview": {"assignments": [{"practice_zip": True}]},
                    "history": [{"case": "음수 부호 누락 점검" if leak == "json" else "연습"}]}
        return url != f"/downloads/{leak}.zip"

    page = SimpleNamespace(evaluate=fetch, content=lambda: "<div hidden>-537 29</div>" if leak == "hidden" else "70점")
    with pytest.raises(AssertionError):
        suite._student_view(page, "/overview", "/downloads")


def test_extended_feedback_guard_distinguishes_columns_from_bytes_and_private_cases(suite):
    from autograde.assignment_admin_grader import _case_feedback, _python_output_hint

    text = suite.LONG_LINE + "\n"
    observed = text[:409] + "!" + text[410:]
    example = dict(input=text, output=text, public=True)
    result = _case_feedback("실패", example, True) + _python_output_hint(observed.encode(), text.encode())
    suite._long_feedback(result)
    for altered in (result.replace("410열", "1228열"), result.replace("일부 생략", ""),
                    result + "\n첫 차이 1행 4열", result + suite.HIDDEN, result + observed):
        with pytest.raises(AssertionError):
            suite._long_feedback(altered)
