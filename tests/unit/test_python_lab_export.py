"""Offline practice must be a projection of one actual public student delivery."""
import json

import pytest

from autograde import assignment_admin as service
from autograde import assignment_documents
from autograde.course_admin import initialize_course_admin
from autograde.instructor_assignment_downloads import AssignmentDownloadUnavailable
from autograde.platform_bundle import BundleStore
from autograde.platform_state import PlatformNotFound, PlatformStateStore
from autograde.python_lab_export import public_lesson
from autograde.settings import AppPaths


COURSE = "come2201"
RELEASE = "exercise-one"
STARTER = "\ufeff# 작성하세요\r\nn = int(input())\r".encode()


@pytest.fixture
def publish(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    monkeypatch.setattr(service.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    admin = service.AssignmentAdminService(
        state, paths, grading_runtime="docker", languages=("python",),
        runner_image="registry.example.edu/grading@sha256:" + "a" * 64)
    store = BundleStore(paths.bundles)

    def create(*, starter=STARTER, extra=None, selected=True, published=True, **overrides):
        tests = [
            dict(title="첫 예제", input="1\n", output=" 2\n\n", public=True, practice=selected,
                 hint="Only after submitting", evaluation="Private evaluation"),
            dict(title="End only", input="after", output="after-answer", public=True),
            dict(title="Hidden", input="secret", output="hidden-answer", public=False),
            dict(title="빈 입력", input="", output="", public=True, practice=selected),
        ]
        doc = service._document(dict(title="수업 자료", description="원본 안내", mode="direct",
                                     language="python", tests=tests))
        draft = admin._create_draft(COURSE, None, doc, {
            "starter": service._archive_files({"main.py": starter}),
            "solution": service._archive_files({"main.py": b"# PRIVATE SOLUTION"}),
            "negative": service._archive_files({"main.py": b"# PRIVATE NEGATIVE"}),
        })
        directory = tmp_path / "published"
        directory.mkdir()
        (directory / "main.py").write_bytes(starter)
        (directory / "README.md").write_bytes(assignment_documents.starter_readme(doc).encode())
        if extra:
            (directory / extra).write_bytes(b"additional resource")
        artifact = store.create_from_directory(directory, kind="starter")
        state.register_bundle_assignment_release(**(dict(
            assignment_id=RELEASE, course_key=COURSE, assignment_key="exercise", release_id="v1",
            title=doc["title"], starter_path=str(artifact.path), starter_digest=artifact.digest,
            starter_size_bytes=artifact.compressed_bytes, assessment_path="/private/assessment",
            assessment_digest="b" * 64, runner_image=admin.runner_image, environment_package="python-3.12",
            rubric_version="fixed-stdio-oci-v1", ready=True, max_score=4, result_policy="immediate",
        ) | overrides))
        if published:
            with state._write() as db:
                db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                           (RELEASE, draft["draft_id"]))
                assignment_documents.ensure_original(db, COURSE, RELEASE)
        return admin, store, artifact

    return create


def test_exact_public_fields_and_latest_instructions_only(publish):
    admin, store, _ = publish()
    expected = dict(id="assigned", topic="수업 과제", title="수업 자료", task="원본 안내",
                    starter="# 작성하세요\nn = int(input())\n",
                    cases=[dict(name="첫 예제", input="1\n", output=" 2\n\n"),
                           dict(name="빈 입력", input="", output="")])
    assert public_lesson(admin, store, COURSE, RELEASE) == expected
    task = "## 수정한 설명\n</script> 🐍"
    admin.update_assignment_document(COURSE, RELEASE, 0, task, "Do not export change notes")
    # The published delivery is authoritative. Never load the original ZIP BLOB
    # or fall back to either private upload when preparing a student artifact.
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_uploads SET archive=x'00'")
    assert public_lesson(admin, None, COURSE, RELEASE) == expected | dict(task=task)
    with pytest.raises(PlatformNotFound):
        public_lesson(admin, store, "come3105", RELEASE)


@pytest.mark.parametrize("fields", [
    {"published": False}, {"selected": False}, {"ready": False}, {"active": False},
    {"environment_package": None}, {"rubric_version": "unrelated"},
    {"opens_at": "2099-01-01T00:00:00Z"}, {"due_at": "2001-01-01T00:00:00Z"},
])
def test_only_currently_public_python_releases_are_exportable(publish, fields):
    admin, store, _ = publish(**fields)
    with pytest.raises(PlatformNotFound):
        public_lesson(admin, store, COURSE, RELEASE)


def test_visibility_is_rechecked_even_after_a_previous_export(publish):
    admin, store, _ = publish()
    assert public_lesson(admin, store, COURSE, RELEASE)["cases"]
    with admin.state._write() as db:
        db.execute("UPDATE admin_courses SET status='archived' WHERE course_key=?", (COURSE,))
    with pytest.raises(PlatformNotFound):
        public_lesson(admin, store, COURSE, RELEASE)


@pytest.mark.parametrize("change", ["bundle", "metadata", "examples", "revision"])
def test_damaged_or_divergent_records_cannot_change_a_public_export(publish, change):
    admin, store, artifact = publish()
    with admin.state._write() as db:
        if change == "bundle":
            artifact.path.chmod(0o600)
            artifact.path.write_bytes(b"x" * artifact.compressed_bytes)
        elif change == "metadata":
            db.execute("UPDATE instructor_assignment_uploads SET metadata_json='{}' WHERE role='starter'")
        elif change == "revision":
            db.execute("INSERT INTO assignment_document_revisions VALUES (?,?,?,?,'','','')",
                       (RELEASE, 1, "sensitive content", "wrong hash"))
        else:
            doc = json.loads(db.execute("SELECT document_json FROM instructor_assignment_drafts").fetchone()[0])
            doc["tests"][2].update(public=True, practice=True)
            db.execute("UPDATE instructor_assignment_drafts SET document_json=?", (json.dumps(doc),))
    with pytest.raises(AssignmentDownloadUnavailable) as error:
        public_lesson(admin, store, COURSE, RELEASE)
    assert "hidden-answer" not in str(error.value) and "sensitive content" not in str(error.value)


@pytest.mark.parametrize("extra", ["support.py", "instructions.txt"])
def test_additional_files_are_never_silently_omitted(publish, extra):
    admin, store, _ = publish(extra=extra)
    with pytest.raises(AssignmentDownloadUnavailable, match="README.md"):
        public_lesson(admin, store, COURSE, RELEASE)


@pytest.mark.parametrize("length", [12_000, 12_001])
def test_browser_editor_limit_uses_utf16_units(publish, length):
    source = "🐍" * length
    admin, store, _ = publish(starter=source.encode())
    if length == 12_000:
        assert public_lesson(admin, store, COURSE, RELEASE)["starter"] == source
    else:
        with pytest.raises(AssignmentDownloadUnavailable, match="24,000"):
            public_lesson(admin, store, COURSE, RELEASE)
