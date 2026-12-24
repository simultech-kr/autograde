"""Round trips between disposable classes using the same library as the installed app."""
from importlib import util
from pathlib import Path
import json
from zipfile import ZipFile

import pytest

from autograde import assignment_admin, assignment_documents, python_semester
from autograde.platform_state import PlatformStateStore, utc_iso
from autograde.settings import AppPaths


ROOT = Path(__file__).resolve().parents[2]
spec = util.spec_from_file_location("trial_storage", ROOT / "scripts/portal_trial/trial_storage.py")
storage = util.module_from_spec(spec)
spec.loader.exec_module(storage)
Library = storage.AssignmentLibrary
Error = storage.LibraryError
FIRST, NEXT, SAMPLE = "trial-a", "trial-b", "sample"


@pytest.fixture
def files(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    private = root / "private"
    private.mkdir(mode=0o700)
    paths = AppPaths.from_value(root / "server").ensure()
    monkeypatch.setattr(assignment_admin.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    admin = assignment_admin.AssignmentAdminService(
        PlatformStateStore(paths.database), paths, grading_runtime="docker", languages=("python",),
        runner_image="registry.example.edu/autograde/python@sha256:" + "b" * 64)
    with admin.state._write() as db:
        db.executemany("INSERT INTO admin_courses(course_key,code,status,created_at,updated_at) "
                       "VALUES(?,?,'active',?,?)", [(course, course, utc_iso(), utc_iso())
                                                    for course in (FIRST, NEXT, "another")])
    return admin, private / "course.zip"


def save(admin, path):
    keys = storage.catalog(admin, FIRST, SAMPLE)
    library = Library(path)
    assert library.restore(admin, FIRST, SAMPLE) == 0
    assert library.save(admin, FIRST, SAMPLE, expected_keys=keys) == len(keys)
    assert not library.changed(admin, FIRST, SAMPLE)
    return library


def publish_fixture(admin, course, draft, assignment):
    admin.state.register_bundle_assignment_release(
        assignment_id=assignment, course_key=course, assignment_key=assignment, release_id="v1",
        title=draft["title"], runner_image=admin.runner_image, rubric_version="v1", max_score=100,
        result_policy="immediate", ready=True, starter_path="starter", starter_digest="a" * 64,
        starter_size_bytes=10, assessment_path="grader", assessment_digest="b" * 64)
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                   (assignment, draft["draft_id"]))


def test_restores_ten_lesson_schedule_and_independent_incomplete_work_as_private(files):
    admin, path = files
    publish_fixture(admin, FIRST, admin.create_draft(FIRST, title="sample-only"), SAMPLE)
    deleted = admin.create_draft(FIRST, title="deleted-only")
    admin.delete_draft(FIRST, deleted["draft_id"], 1)
    admin.create_draft("another", title="other-course")
    steps = list(python_semester.STEPS)
    dates = python_semester.weekly_plan(steps, "2090-03-01T09:00", "2090-03-07T13:50")
    token = python_semester.create(admin, FIRST, "teaching-library-1", steps, schedule=dates)
    receipt = python_semester.receipt(admin, FIRST, token, with_dates=True)
    admin.update_draft(FIRST, receipt[0]["draft_id"], 1, description="강의실에서 바꾼 설명")
    admin.create_draft(FIRST, mode="direct", title="아직 코드가 없는 초안")
    before = storage.catalog(admin, FIRST, SAMPLE)
    assert isinstance(before, tuple) and len(before) == 11
    assert all(isinstance(key, tuple) for key in before)
    save(admin, path)
    assert storage.inspect_archive(path) == (11, 10, 10)
    assert not admin.list_drafts(NEXT)
    raw = path.read_bytes()
    for value in ["deleted-only", "other-course", "sample-only", token, FIRST, *(row[0] for row in before)]:
        assert value.encode() not in raw
    assert path.stat().st_mode & 0o077 == 0
    assert Library(path).restore(admin, NEXT, SAMPLE, require_empty=True) == 11
    restored = admin.list_drafts(NEXT)
    assert len(restored) == 11 and all(r["visibility"] == "draft" and r["revision"] == 1
                                      and not r["latest_check"] and not r["can_publish"] for r in restored)
    assert any(r["description"] == "강의실에서 바꾼 설명" for r in restored)
    assert any(r["title"] == "아직 코드가 없는 초안" and not r["uploads"] for r in restored)
    with admin.state._connection() as db:
        lessons = python_semester.semester_members(db, NEXT)
    assert {(r["lesson"][:2], r["opens_at"], r["due_at"]) for r in lessons} == {
        (r["number"], r["opens_at"], r["due_at"]) for r in receipt}
    assert {r["name"] for r in python_semester.validation_options(admin, NEXT)} == set(steps[1:])
    snapshot = storage.catalog(admin, NEXT, SAMPLE)
    with pytest.raises(Error):
        Library(path).restore(admin, NEXT, SAMPLE, require_empty=True)
    assert storage.catalog(admin, NEXT, SAMPLE) == snapshot


def test_released_exercise_is_restored_without_schedule_or_previous_permissions(files):
    admin, path = files
    dates = {"02-signal": ("2090-03-01T09:00", "2090-03-01T13:50")}
    python_semester.create(admin, FIRST, "teaching-library-2", list(dates), schedule=dates)
    draft, = admin.list_drafts(FIRST)
    publish_fixture(admin, FIRST, draft, "published")
    save(admin, path)
    assert storage.inspect_archive(path) == (1, 0, 1)
    assert Library(path).restore(admin, NEXT, SAMPLE, require_empty=True) == 1
    item, = admin.list_drafts(NEXT)
    assert item["visibility"] == "draft" and item["title"] == draft["title"]
    assert not item["opens_at"] and not item["due_at"]
    assert item["uploads"] == draft["uploads"] and item["tests"] == draft["tests"]


def test_published_exit_keys_match_export_and_follow_readme_changes_and_deletion(files):
    admin, _ = files
    publish_fixture(admin, FIRST, admin.create_draft(FIRST, title="sample"), SAMPLE)
    publish_fixture(admin, NEXT, admin.create_draft(NEXT, title="other"), "other-course")
    python_semester.create(admin, FIRST, "teaching-library-5", ["02-signal", "10-summary"])
    draft = next(item for item in admin.list_drafts(FIRST) if item["visibility"] == "draft")
    assert not storage.published_keys(admin, FIRST, SAMPLE)
    publish_fixture(admin, FIRST, draft, "published")

    def checked():
        keys = storage.published_keys(admin, FIRST, SAMPLE)
        assert keys == frozenset(k for k in storage.catalog(admin, FIRST, SAMPLE) if k[2])
        key, = keys
        assert key[2] == "published" and key[5]
        return key

    old = checked()
    with admin.state._write() as db:
        assignment_documents.revise(db, FIRST, "published", 0, "새 버전 안내", "설명 변경", at=utc_iso())
    revised = checked()
    assert revised != old and revised[3] == 1
    admin.archive_release(FIRST, "published")
    assert checked() == revised
    admin.delete_release(FIRST, "published")
    assert not storage.published_keys(admin, FIRST, SAMPLE)


def test_stale_or_empty_export_never_replaces_staged_file(files, monkeypatch):
    admin, path = files
    writer = Library(path)
    writer.restore(admin, FIRST, SAMPLE)
    with pytest.raises(Error):
        writer.save(admin, FIRST, SAMPLE, expected_keys=())
    assert not path.exists()
    row = admin.create_draft(FIRST)
    keys = storage.catalog(admin, FIRST, SAMPLE)
    writer.save(admin, FIRST, SAMPLE, expected_keys=keys)
    original = path.read_bytes()
    admin.update_draft(FIRST, row["draft_id"], 1, title="new")
    with pytest.raises(Error):
        writer.save(admin, FIRST, SAMPLE, expected_keys=keys)
    assert path.read_bytes() == original
    previous = storage.inspect_archive

    def edit_between_snapshot_and_export(p):
        counts = previous(p)
        admin.update_draft(FIRST, row["draft_id"], 2, title="changed again")
        return counts

    monkeypatch.setattr(storage, "inspect_archive", edit_between_snapshot_and_export)
    with pytest.raises(Error):
        writer.save(admin, FIRST, SAMPLE, expected_keys=storage.catalog(admin, FIRST, SAMPLE))
    assert path.read_bytes() == original and list(path.parent.iterdir()) == [path]


def test_restore_rechecks_empty_after_inspection_and_rolls_back_any_failure(files, monkeypatch):
    admin, path = files
    python_semester.create(admin, FIRST, "teaching-library-3", ["02-signal", "10-summary"])
    save(admin, path)
    assert storage.inspect_archive(path) == (2, 0, 2)
    inserted = admin.create_draft(NEXT)
    with pytest.raises(Error):
        Library(path).restore(admin, NEXT, SAMPLE, require_empty=True)
    assert [d["draft_id"] for d in admin.list_drafts(NEXT)] == [inserted["draft_id"]]
    admin.delete_draft(NEXT, inserted["draft_id"], 1)
    original = admin._insert_draft
    calls = []

    def fail_second(*args, **kwargs):
        calls.append(None)
        if len(calls) == 2:
            raise RuntimeError("internal details")
        return original(*args, **kwargs)

    monkeypatch.setattr(admin, "_insert_draft", fail_second)
    with pytest.raises(Error) as raised:
        Library(path).restore(admin, NEXT, SAMPLE, require_empty=True)
    assert "internal" not in str(raised.value)
    assert len(calls) == 2 and not admin.list_drafts(NEXT)
    with admin.state._connection() as db:
        assert not python_semester.semester_members(db, NEXT)


@pytest.mark.parametrize("mode", ["missing", "empty", "corrupt", "permissions", "directory", "hard-link",
                                  "symlink", "unlisted", "wrong-hash", "large", "compressed"])
def test_invalid_transfers_are_rejected_before_import(files, mode):
    admin, path = files
    if mode == "empty":
        # Native compatibility still permits clearing a personal library.
        lib = Library(path)
        assert lib.restore(admin, FIRST, SAMPLE) == lib.save(admin, FIRST, SAMPLE) == 0
    elif mode != "missing":
        admin.create_python_workshop(FIRST, creation_key="teaching-library-4", preset="python-addition")
        save(admin, path)
        if mode == "corrupt":
            path.write_bytes(path.read_bytes()[:-1])
        elif mode == "permissions":
            path.chmod(0o644)
        elif mode == "directory":
            path.parent.chmod(0o755)
        elif mode == "hard-link":
            path.with_suffix(".alias").hardlink_to(path)
        elif mode == "symlink":
            path.symlink_to(path.rename(path.with_suffix(".copy")))
        elif mode == "large":
            with path.open("ab") as stream:
                stream.truncate(storage.MAX_FILE + 1)
        elif mode == "unlisted":
            with ZipFile(path, "a") as archive:
                archive.writestr("extra", b"unlisted")
        else:
            with ZipFile(path) as archive:
                contents = {name: archive.read(name) for name in archive.namelist()}
            if mode == "wrong-hash":
                assert json.loads(contents["manifest.json"])["items"]
                contents["0/starter.zip"] = contents["0/solution.zip"]
            with ZipFile(path, "w", compression=8 if mode == "compressed" else 0) as archive:
                for name, raw in contents.items():
                    archive.writestr(name, raw)
    with pytest.raises(Error):
        storage.inspect_archive(path)
    with pytest.raises(Error):
        Library(path).restore(admin, NEXT, SAMPLE, require_empty=True)
    assert admin.list_drafts(NEXT) == []
