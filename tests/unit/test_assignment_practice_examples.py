"""A test visible after grading is not automatically visible before a submission."""
import json
import sqlite3

import pytest

from autograde import assignment_admin as service
from autograde import assignment_admin_operations
from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


def document(*tests):
    return service._document({"mode": "direct", "language": "python", "tests": list(tests)})


EXAMPLE = {"title": "예시", "input": "2 3\n", "output": "5\n", "public": True, "practice": True,
           "weight": 10, "evaluation": "공식 채점에서 표시", "hint": "실패한 뒤에만 표시"}


def test_public_cases_are_not_retroactively_opted_in_and_runner_keeps_the_old_format():
    old = document({"public": True, "input": "not a sample\r\n", "output": "A" * 4097},
                   {"public": False, "input": "private"})
    assert all("practice" not in item for item in old["tests"])
    assert service.practice_examples(old) == []
    assert json.dumps(service._grading_configuration(old)) == json.dumps(
        {key: old[key] for key in ("mode", "language", "tests")})
    unchecked = document(EXAMPLE | {"practice": False})
    assert service.practice_examples(unchecked) == []
    assert "practice" not in service._grading_configuration(unchecked)["tests"][0]


def test_projection_preserves_exact_bytes_order_and_empty_values_without_other_fields():
    maximum = EXAMPLE | {"title": "🐍" * 200, "input": "가" * 1365 + "\n", "output": " " * 4095 + "\n"}
    empty = EXAMPLE | {"input": "", "output": ""}
    examples = [maximum, empty, EXAMPLE, EXAMPLE | {"input": " \t\n\n"}, EXAMPLE | {"output": "5"}]
    draft = document({"public": False, "title": "비공개"}, *examples, {"public": True})
    result = service.practice_examples(draft)
    assert result == [{key: test[key] for key in ("title", "input", "output")} for test in examples]
    result[0]["input"] = "changed"
    assert draft["tests"][1]["input"] == maximum["input"]
    with pytest.raises(ValueError, match="최대 5개"):
        document(*examples, EXAMPLE)


@pytest.mark.parametrize("changes", [
    {"public": False}, {"public": 1}, {"practice": 1}, {"practice": None}, {"practice": "true"},
    {"title": "x" * 201}, {"input": "가" * 1365 + "  "}, {"output": "🐍" * 1024 + "\n"},
    {"title": "A\r"}, {"title": "A\x00"}, {"input": "\r\n"}, {"input": "x\x00"},
    {"output": "x\r"}, {"output": "x\x00"}, {"input": "\ud800"},
])
def test_invalid_or_private_examples_are_rejected_and_never_projected(changes):
    with pytest.raises(ValueError):
        document(EXAMPLE | changes)
    damaged = document(EXAMPLE, EXAMPLE)
    damaged["tests"][1].update(changes)
    assert service.practice_examples(damaged) == []


@pytest.mark.parametrize("change", [{"mode": "template"}, {"language": "cpp"}, {"language": "c"}])
def test_only_direct_python_exercises_may_choose_practice_cases(change):
    draft = document(EXAMPLE) | change
    with pytest.raises(ValueError, match="Python"):
        service._document(draft)
    assert service.practice_examples(draft) == []
    assert service.practice_examples({"language": "python", "mode": "direct", "tests": [EXAMPLE]}) == []
    with pytest.raises(ValueError, match="공개"):
        document({"practice": True})


def test_workshop_selection_survives_archives_and_database_restore_but_not_runner_payload(tmp_path, monkeypatch):
    monkeypatch.setattr(service.RunnerImageAvailabilityChecker, "check", lambda *_: None)

    def admin(root):
        paths = AppPaths.from_value(root).ensure()
        return service.AssignmentAdminService(
            PlatformStateStore(paths.database), paths, grading_runtime="docker",
            runner_image="registry.example.edu/grading@sha256:" + "b" * 64)

    server = admin(tmp_path / "author")
    draft = server.create_python_workshop("come2201", creation_key="select-examples-001")
    expected = service.practice_examples(draft)
    assert [(item["input"], item["output"]) for item in expected] == [
        ("30\n", "0\n"), ("50\n", "1000\n"), ("31\n", "500\n")]
    assert [item.get("practice") for item in draft["tests"]] == [True, True, True, None, None]

    downloads = InstructorAssignmentDownloads(server)
    grading = downloads.download("come2201", "grading", draft_id=draft["draft_id"])["path"].read_bytes()
    target = server.create_draft("come3105", mode="direct", language="python")
    replaced = server.import_grading_template("come3105", target["draft_id"], 1, grading)
    assert service.practice_examples(replaced) == expected
    archive = downloads.download("come2201", "all", draft_id=draft["draft_id"])["path"].read_bytes()
    imported = server.import_assignment_archive("come3105", archive, creation_key="select-examples-002")
    with pytest.raises(ValueError, match="공개"):
        server.update_draft("come3105", imported["draft_id"], 1, tests=[EXAMPLE | {"public": False}])

    restored_path = AppPaths.from_value(tmp_path / "restore").ensure()
    with server.state._connection() as source:
        backup = sqlite3.connect(restored_path.database)
        try:
            source.backup(backup)
        finally:
            backup.close()
    restored = admin(tmp_path / "restore")
    saved = restored.get_draft("come3105", imported["draft_id"])
    assert service.practice_examples(saved) == expected
    assert saved["tests"] == draft["tests"]

    # Stop at the real bundle handoff, before an image is started.
    class Handoff(Exception):
        pass

    def inspect(args, *_):
        payload = json.loads((args.data / "tests.json").read_text(encoding="utf-8"))
        assert set(payload) == {"mode", "language", "tests"}
        assert payload["tests"] == [{k: v for k, v in row.items() if k != "practice"} for row in saved["tests"]]
        assert len(payload["tests"]) == 5 and payload["tests"][-1]["public"] is False
        raise Handoff

    monkeypatch.setattr(assignment_admin_operations, "_add_bundle_assignment", inspect)
    with pytest.raises(Handoff):
        restored._validate({"course_key": "come3105", "draft_id": imported["draft_id"],
                            "revision": 1, "job_id": "example-check"})
