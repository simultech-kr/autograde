"""Exercise the real single-assignment transfer without starting a grading worker."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest

from autograde import assignment_admin as admin
from autograde.assignment_documents import starter_readme
from autograde.course_admin import CourseAdminService, initialize_course_admin
from autograde.platform_state import PlatformConflict, PlatformStateStore
from autograde.settings import AppPaths
from scripts.score_workshop.archives import make_archives
from scripts.score_workshop.problems import PARAMETERS, lesson

COURSE = "come2201"
VARIANTS = [(kind, value) for kind, values in PARAMETERS.items() for value in values]


@pytest.fixture
def service(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path / "db").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    # Importing a draft never executes code. Avoid an external image availability probe.
    monkeypatch.setattr(admin.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    return admin.AssignmentAdminService(
        state, paths, course_status=CourseAdminService(state).get_course,
        grading_runtime="docker", runner_image="registry.example.edu/python@sha256:" + "a" * 64,
        languages=("python",),
    )


@pytest.mark.parametrize("kind,value", VARIANTS)
def test_reproducible_transfer_contains_the_exact_public_starter(kind, value):
    material = lesson(kind, value)
    teacher, student = make_archives(material)
    assert (teacher, student) == make_archives(lesson(kind, value))
    with ZipFile(BytesIO(teacher)) as archive:
        assert sorted(archive.namelist()) == [
            "document.json", "download-info.json", "grading.zip", "negative.zip", "solution.zip", "starter.zip",
        ]
    document, uploads = admin._read_assignment_archive(teacher)
    assert uploads["starter"] == student
    for role in ("solution", "negative"):
        assert admin._zip_files(uploads[role], "python") == {"main.py": material[role + ".py"].encode()}
    files = admin._zip_files(student, "python")
    assert files == {"main.py": material["starter.py"].encode(), "README.md": starter_readme(document).encode()}
    readme = files["README.md"].decode()
    handout = readme + files["main.py"].decode()
    assert material["solution.py"] not in handout and material["negative.py"] not in handout
    for case in material["tests.json"]["tests"]:
        if case["public"]:
            assert case["input"] in readme and case["output"] in readme
        else:
            assert case["input"].strip() not in handout


def test_every_variant_previews_and_imports_once_as_an_unverified_private_draft(service):
    drafts = set()
    for kind, value in VARIANTS:
        material = lesson(kind, value)
        teacher, _ = make_archives(material)
        preview = service.preview_assignment_archive(COURSE, teacher)
        assert "review_blocker" not in preview
        assert preview["sha256"] == sha256(teacher).hexdigest()
        assert (preview["test_count"], preview["public_count"], preview["practice_count"]) == (5, 3, 3)
        assert (preview["max_score"], preview["negative_score"]) == (100, 60)
        request = dict(creation_key=f"score-workshop-{kind}-{value}", review_sha256=preview["sha256"])
        draft = service.import_assignment_archive(COURSE, teacher, **request)
        retry = service.import_assignment_archive(COURSE, teacher, **request)
        assert draft["draft_id"] == retry["draft_id"]
        assert draft["visibility"] == "draft" and not draft["can_publish"]
        assert draft["published_assignment_id"] is draft["latest_check"] is None
        assert draft["opens_at"] is draft["due_at"] is None
        assert (draft["language"], draft["platform"], draft["result_policy"]) == ("python", "linux", "immediate")
        assert draft["description"] == material["README.md"].strip()
        assert draft["title"] == preview["title"] == draft["description"].splitlines()[0].removeprefix("# ")
        assert draft["tests"] == material["tests.json"]["tests"] and draft["negative_score"] == 60
        with service.state._connection() as db:
            service._check_python_starter(db, draft["draft_id"], draft)
        drafts.add(draft["draft_id"])
    assert len(drafts) == len(VARIANTS) == 22


def test_student_zip_is_rejected_without_consuming_the_import_request(service):
    teacher, student = make_archives(lesson("count", 60))
    key = "score-workshop-reused-request"
    with pytest.raises(ValueError, match="등록 자료 전체"):
        service.preview_assignment_archive(COURSE, student)
    with pytest.raises(ValueError, match="등록 자료 전체"):
        service.import_assignment_archive(COURSE, student, creation_key=key)
    assert service.created_draft_id(COURSE, key) is None
    service.import_assignment_archive(COURSE, teacher, creation_key=key)
    other, _ = make_archives(lesson("count", 65))
    with pytest.raises(PlatformConflict):
        service.import_assignment_archive(COURSE, other, creation_key=key)


def test_refuse_accidental_disclosure_before_writing_either_archive():
    material = lesson("count", 60)
    material["starter.py"] += material["solution.py"]
    with pytest.raises(ValueError, match="정답 코드"):
        make_archives(material)
    material = lesson("best", 3)
    material["README.md"] += "\n" + material["tests.json"]["tests"][-1]["input"]
    with pytest.raises(ValueError, match="비공개"):
        make_archives(material)
