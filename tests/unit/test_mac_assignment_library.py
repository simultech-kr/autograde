"""Recover the teacher's Python work across separate SQLite classrooms, without seat data."""
from datetime import timedelta
import importlib.util
import json
from pathlib import Path
import stat
from threading import Event
from types import SimpleNamespace
import zipfile

import pytest

from autograde import assignment_admin as service, assignment_documents, python_semester as semester
from autograde.course_admin import CourseAdminService, initialize_course_admin
from autograde.instructor_web import InstructorWeb, _COOKIE
from autograde.platform_state import PlatformConflict, PlatformStateStore
from autograde.settings import AppPaths
from test_assignment_reuse import SOURCE, TARGET, admin, authored, download, publish_fixture, unpack  # noqa: F401
from test_semester_replacements import publish_fixture as publish_semester_release
import test_bundle_platform_state as students


pytest.importorskip("fcntl")
SOURCE_FILE = Path(__file__).resolve().parents[2] / "ide/instructor-mac/Library.py"
spec = importlib.util.spec_from_file_location("mac_assignment_library", SOURCE_FILE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
Library = module.AssignmentLibrary
LibraryError = module.LibraryError
SAMPLE = "basn_demo_builtin"


@pytest.fixture
def path(tmp_path):
    parent = tmp_path.resolve() / "교수자 보관함"
    parent.mkdir(mode=0o700)
    parent.chmod(0o700)
    return parent / "assignments.zip"


@pytest.fixture
def fresh(tmp_path, admin):
    # The runner availability probe alone is stubbed in test_assignment_reuse.admin.
    paths = AppPaths.from_value(tmp_path / "new-class").ensure()
    store = PlatformStateStore(paths.database)
    initialize_course_admin(store)
    return service.AssignmentAdminService(
        store, paths, course_status=CourseAdminService(store).get_course,
        grading_runtime=admin.grading_runtime, runner_image=admin.runner_image)


def private_copy(copy, original, *, keep_dates=False):
    assert copy["draft_id"] != original["draft_id"]
    assert copy["visibility"] == "draft" and copy["latest_check"] is None
    assert copy["published_assignment_id"] is None and not copy["can_publish"]
    assert copy["accepted_count"] == copy["submission_count"] == 0
    assert copy["opens_at"] == (original["opens_at"] if keep_dates else None)
    keep_due = keep_dates or original["result_policy"] == "after_deadline"
    assert copy["due_at"] == (original["due_at"] if keep_due else None)
    for key in service.DOCUMENT_FIELDS - {"opens_at", "due_at"}:
        assert copy[key] == original[key]
    assert copy["uploads"] == original["uploads"]


@pytest.mark.parametrize("policy", ["immediate", "score_only", "after_deadline"])
def test_preserves_settings_and_exact_files_without_reopening_the_old_schedule(path, admin, fresh, policy):
    library = Library(path)
    assert library.restore(admin, SOURCE, SAMPLE) == 0
    assert not library.changed(admin, SOURCE, SAMPLE)
    original = authored(admin, policy=policy)
    original["tests"][0]["practice"] = True
    original = admin.update_draft(SOURCE, original["draft_id"], original["revision"], tests=original["tests"])
    assert library.changed(admin, SOURCE, SAMPLE)
    assert library.save(admin, SOURCE, SAMPLE) == 1
    assert not library.changed(admin, SOURCE, SAMPLE)
    assert json.loads(unpack(path.read_bytes())["manifest.json"])["format"] == "autograde.python.authoring.v1"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not path.is_symlink()

    reopened = Library(path)
    assert reopened.restore(fresh, TARGET, SAMPLE) == 1
    copy, = fresh.list_drafts(TARGET)
    private_copy(copy, original)
    assert not reopened.changed(fresh, TARGET, SAMPLE)
    old, new = unpack(download(admin, original)), unpack(download(fresh, copy))
    for name in ("starter.zip", "solution.zip", "negative.zip", "grading.zip"):
        assert new[name] == old[name]
    fresh.update_draft(TARGET, copy["draft_id"], copy["revision"], title="다음 수업에서 수정")
    assert reopened.changed(fresh, TARGET, SAMPLE)
    assert admin.get_draft(SOURCE, original["draft_id"]) == original


def test_incomplete_work_and_same_titles_survive_but_omitted_courses_and_roles_do_not(path, admin, fresh):
    library = Library(path)
    library.restore(admin, SOURCE, SAMPLE)
    first = admin.create_draft(SOURCE, language="python", mode="direct", title="실습")
    second = admin.create_draft(SOURCE, language="python", mode="direct", title="실습")
    starter = service._archive_files({"main.py": b"# unfinished\n", "notes.txt": b"personal note"})
    second = admin.upload_zip(SOURCE, second["draft_id"], second["revision"], "starter", starter)
    deleted = admin.create_draft(SOURCE, language="python", mode="direct", title="삭제한 내용")
    admin.delete_draft(SOURCE, deleted["draft_id"], deleted["revision"])
    admin.create_draft(TARGET, language="python", mode="direct", title="다른 반")
    admin.create_draft(SOURCE, language="cpp", mode="direct", title="다른 언어")
    assert library.save(admin, SOURCE, SAMPLE) == 2
    assert Library(path).restore(fresh, TARGET, SAMPLE) == 2
    blank, partial = sorted(fresh.list_drafts(TARGET), key=lambda d: len(d["uploads"]))
    private_copy(blank, first)
    private_copy(partial, second)
    assert not blank["tests"] and not partial["tests"]
    assert unpack(download(fresh, partial))["starter.zip"] == starter


def test_sample_is_excluded_by_id_but_identically_named_teacher_copy_is_kept(path, admin, fresh):
    sample = authored(admin)
    release = publish_fixture(admin, sample)
    library = Library(path)
    assert library.restore(admin, SOURCE, release.assignment_id) == 0
    assert not library.changed(admin, SOURCE, release.assignment_id)
    custom = authored(admin)
    assert library.save(admin, SOURCE, release.assignment_id) == 1
    assert Library(path).restore(fresh, TARGET, SAMPLE) == 1
    copy, = fresh.list_drafts(TARGET)
    private_copy(copy, custom)


def test_demo_sample_never_takes_a_private_semester_slot_across_classrooms(path, admin, fresh):
    def seed_demo(service, name):
        assert service.demo_sample_id is None
        draft = service.create_python_workshop(SOURCE, creation_key="sample-for-classroom", preset="python-" + name)
        release = publish_fixture(service, draft)
        assert [item["name"] for item in semester.choices(service, SOURCE) if item["used"]] == [name]
        service.demo_sample_id = release.assignment_id
        assert not any(item["used"] for item in semester.choices(service, SOURCE))
        return release.assignment_id

    sample_id = seed_demo(admin, "02-signal")
    library = Library(path)
    assert library.restore(admin, SOURCE, sample_id) == 0
    token = semester.create(admin, SOURCE, "mac-semester-all", list(semester.STEPS))
    assert len(semester.receipt(admin, SOURCE, token)) == 10
    assert library.save(admin, SOURCE, sample_id) == 10
    assert sample_id.encode() not in path.read_bytes()

    # Changing the default exercise before the next lesson must leave both
    # same-title private copies, each with the teacher's original material.
    next_id = seed_demo(fresh, "01-studio")
    assert Library(path).restore(fresh, SOURCE, next_id) == 10
    assert all(item["used"] for item in semester.choices(fresh, SOURCE))
    copies = [d for d in fresh.list_drafts(SOURCE) if d["published_assignment_id"] is None]
    assert len(copies) == 10
    assert set(d["title"] for d in copies) == {item["title"] for item in semester.choices(fresh, SOURCE)}
    for item in copies:
        assert item["description"] != "최신 강의 안내"  # only the built-in release has this revision
    with pytest.raises(PlatformConflict):
        semester.create(fresh, SOURCE, "same-sample-again", ["01-studio"])


def test_updated_published_instructions_survive_and_deleted_release_disappears(path, admin, fresh):
    library = Library(path)
    library.restore(admin, SOURCE, SAMPLE)
    original = authored(admin)
    release = publish_fixture(admin, original)
    assert library.save(admin, SOURCE, SAMPLE) == 1
    assert not library.changed(admin, SOURCE, SAMPLE)
    admin.update_assignment_document(SOURCE, release.assignment_id, 1, "마지막 문제 설명", "보완")
    assert library.changed(admin, SOURCE, SAMPLE)
    assert library.save(admin, SOURCE, SAMPLE) == 1
    assert Library(path).restore(fresh, TARGET, SAMPLE) == 1
    copy, = fresh.list_drafts(TARGET)
    private_copy(copy, original | {"description": "마지막 문제 설명"})

    admin.archive_release(SOURCE, release.assignment_id)
    assert library.save(admin, SOURCE, SAMPLE) == 1
    admin.delete_release(SOURCE, release.assignment_id)
    assert library.changed(admin, SOURCE, SAMPLE)
    assert library.save(admin, SOURCE, SAMPLE) == 0
    assert Library(path).restore(fresh, SOURCE, SAMPLE) == 0
    assert not fresh.list_drafts(SOURCE)


@pytest.mark.parametrize("original_saved", [True, False], ids=["current-release", "lazy-document-baseline"])
def test_submitting_and_grading_neither_dirty_the_library_nor_copy_students(
        path, admin, fresh, monkeypatch, original_saved):
    library = Library(path)
    library.restore(admin, SOURCE, SAMPLE)
    draft = authored(admin)
    monkeypatch.setattr(students, "COURSE", SOURCE)
    fixture = students.BundleFixture(admin.state, student_key="synthetic-learner-007")
    release = fixture.assignment()
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                   (release.assignment_id, draft["draft_id"]))
        if original_saved:
            assignment_documents.ensure_original(db, SOURCE, release.assignment_id)
    assert library.save(admin, SOURCE, SAMPLE) == 1
    sid = fixture.submit().request.submission_id
    for state in ("queued", "running"):
        admin.state.transition_bundle_submission(sid, state, at=students.NOW)
    admin.state.record_bundle_graded_result(
        sid, result_id="private-grade-id", score=8.5, max_score=10, rubric={"tests": 8.5},
        diagnostics=[{"message": "private-student-diagnostic"}], at=students.NOW + timedelta(minutes=2))
    admin.state.publish_bundle_result(sid, at=students.NOW + timedelta(minutes=3))
    assert not library.changed(admin, SOURCE, SAMPLE)
    assert library.save(admin, SOURCE, SAMPLE) == 1
    with zipfile.ZipFile(path) as archive:
        body = b"".join(entry.filename.encode() + archive.read(entry) for entry in archive.infolist())
    for value in (sid, "private-grade-id", "private-student-diagnostic", "synthetic-learner-007", fixture.token,
                  release.assignment_id, draft["draft_id"], "/immutable/submissions", "ses_bundle_1"):
        assert value.encode() not in body
    assert Library(path).restore(fresh, TARGET, SAMPLE) == 1
    copy, = fresh.list_drafts(TARGET)
    private_copy(copy, draft)
    with fresh.state._connection() as db:
        for table in ("platform_students", "platform_enrollments", "bundle_submission_requests",
                      "bundle_submission_results", "bundle_assignment_releases", "instructor_assignment_jobs"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


@pytest.mark.parametrize("damage", ["source", "published-instructions"])
def test_damage_to_source_material_cannot_replace_a_good_save(path, admin, fresh, monkeypatch, damage):
    library = Library(path)
    library.restore(admin, SOURCE, SAMPLE)
    draft = authored(admin)
    if damage == "published-instructions":
        publish_fixture(admin, draft)
    assert library.save(admin, SOURCE, SAMPLE) == 1
    before = path.read_bytes()
    if damage == "source":
        with admin.state._write() as db:
            db.execute("UPDATE instructor_assignment_uploads SET archive=? WHERE draft_id=? AND role='solution'",
                       (b"invalid private solution", draft["draft_id"]))
    else:
        current = assignment_documents.current
        monkeypatch.setattr(assignment_documents, "current", lambda *a, **kw:
                            dict(current(*a, **kw), content="invalid private solution"))
    with pytest.raises(LibraryError) as caught:
        library.save(admin, SOURCE, SAMPLE)
    assert "invalid private solution" not in str(caught.value)
    assert path.read_bytes() == before
    assert Library(path).restore(fresh, TARGET, SAMPLE) == 1


@pytest.mark.parametrize("damage", ["truncated", "changed-upload", "extra-file"])
def test_damaged_archive_is_not_an_empty_lesson_and_leaves_no_drafts(path, admin, fresh, damage):
    library = Library(path)
    library.restore(admin, SOURCE, SAMPLE)
    authored(admin)
    authored(admin)
    assert library.save(admin, SOURCE, SAMPLE) == 2
    if damage == "truncated":
        path.write_bytes(path.read_bytes()[:-21])
    else:
        files = unpack(path.read_bytes())
        if damage == "extra-file":
            files["../student.txt"] = b"unexpected"
        else:
            # A valid ZIP and CRC on the last item must not bypass its manifest checksum.
            files["1/solution.zip"] = service._archive_files({"main.py": b"print(42)"})
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
    damaged = path.read_bytes()
    with pytest.raises(LibraryError):
        Library(path).restore(fresh, TARGET, SAMPLE)
    assert path.read_bytes() == damaged
    assert not fresh.list_drafts(TARGET)
    assert not (path.parent.parent / "student.txt").exists()


def test_changed_destination_is_not_overwritten_by_a_stale_classroom(path, admin):
    library = Library(path)
    assert library.restore(admin, SOURCE, SAMPLE) == 0
    authored(admin)
    assert library.save(admin, SOURCE, SAMPLE) == 1
    authored(admin)
    replacement = path.with_name("other.zip")
    replacement.write_bytes(path.read_bytes())
    replacement.chmod(0o600)
    before = replacement.read_bytes()
    replacement.replace(path)
    with pytest.raises(LibraryError):
        library.save(admin, SOURCE, SAMPLE)
    assert path.read_bytes() == before
    assert list(path.parent.iterdir()) == [path]


def test_interrupted_write_retains_previous_archive_and_retry_saves_new_work(path, admin, fresh, monkeypatch):
    library = Library(path)
    library.restore(admin, SOURCE, SAMPLE)
    first = authored(admin)
    library.save(admin, SOURCE, SAMPLE)
    before = path.read_bytes()
    admin.update_draft(SOURCE, first["draft_id"], first["revision"], title="수정한 제목")

    def interrupted(*_):
        raise OSError("temporary volume error")

    with monkeypatch.context() as fault:
        fault.setattr(module.os, "replace", interrupted)
        with pytest.raises(LibraryError):
            library.save(admin, SOURCE, SAMPLE)
    assert path.read_bytes() == before
    assert list(path.parent.iterdir()) == [path]
    assert library.changed(admin, SOURCE, SAMPLE)
    assert library.save(admin, SOURCE, SAMPLE) == 1
    assert Library(path).restore(fresh, TARGET, SAMPLE) == 1
    copy, = fresh.list_drafts(TARGET)
    assert copy["title"] == "수정한 제목"


@pytest.mark.parametrize("danger", ["shared-parent", "symlink", "shared-file", "hardlink"])
def test_untrusted_file_locations_are_rejected_without_touching_content(path, admin, fresh, danger):
    library = Library(path)
    library.restore(admin, SOURCE, SAMPLE)
    authored(admin)
    assert library.save(admin, SOURCE, SAMPLE) == 1
    before = path.read_bytes()
    other = path.with_name("unrelated.zip")
    if danger == "shared-parent":
        path.parent.chmod(0o755)
    elif danger == "shared-file":
        path.chmod(0o644)
    elif danger == "symlink":
        path.rename(other)
        path.symlink_to(other)
    else:
        other.hardlink_to(path)
    with pytest.raises(LibraryError):
        Library(path).restore(fresh, TARGET, SAMPLE)
    assert not fresh.list_drafts(TARGET)
    assert path.read_bytes() == before
    if other.exists():
        assert other.read_bytes() == before


def classroom(path, admin):
    """Use the real web authoring route with synthetic, in-process lesson controls."""
    web = InstructorWeb(CourseAdminService(admin.state), None, admin, authorize=lambda _: None,
                        secret=b"x" * 32, web_url="http://127.0.0.1:12345")
    session, cookie = web._session({}, required=False)
    lesson = SimpleNamespace(course=SOURCE, assignment=SAMPLE, seat=SimpleNamespace(status="ready"),
                             ended=Event(), web=SimpleNamespace(facade=SimpleNamespace(instructor=web)))

    def invoke(action, *_):
        if action == "/finish":
            if lesson.seat.status in {"starting", "running"}:
                return 409, {}
            lesson.ended.set()
            return 200, {}
        return 200, {"students": []}

    def create(lessons=None):
        fields = {"csrf": session["csrf"], "creation_key": "synthetic-mac-class-exercise"}
        if lessons is None:
            endpoint = "drafts"
            fields["preset"] = "python-addition"
        else:
            endpoint = "assignments/semester"
            fields.update({"lesson_" + key[:2]: key for key in lessons})
        return web.request("POST", f"/courses/{SOURCE}/instructor/{endpoint}", fields,
                           {_COOKIE: cookie}, origin=web.web_url)

    lesson.invoke = invoke
    messages = []
    channel = SimpleNamespace(send=lambda event, **fields: messages.append((event, fields)))
    guard = module.LibrarySession(path, channel, admin, lesson)
    return guard, lesson, create, messages


def test_ten_lesson_checkpoint_keeps_edits_without_private_receipts_or_student_state(
        path, admin, fresh, monkeypatch):
    _, lesson, create, messages = classroom(path, admin)
    result = create(semester.STEPS)
    assert result.status == 303
    token = result.headers["Location"].split("plan=")[1]
    assert create(semester.STEPS).headers["Location"] == result.headers["Location"]
    assert messages == [("library", {"count": 0}), ("library", {"count": 10})]
    rows = semester.receipt(admin, SOURCE, token)
    assert len(rows) == 10
    admin.update_draft(SOURCE, rows[-1]["draft_id"], 1, title="교수자가 직접 바꾼 종합 실습")
    original = {d["title"]: d for d in admin.list_drafts(SOURCE)}
    monkeypatch.setattr(students, "COURSE", SOURCE)
    fixture = students.BundleFixture(admin.state, student_key="synthetic-semester-learner")
    release = fixture.assignment()
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                   (release.assignment_id, rows[0]["draft_id"]))
    sid = fixture.submit().request.submission_id
    assert lesson.invoke("/finish")[0] == 200
    saved = path.read_bytes()
    for value in (token, "synthetic-mac-class-exercise", sid, release.assignment_id, fixture.token,
                  "synthetic-semester-learner", *(r["draft_id"] for r in rows)):
        assert value.encode() not in saved

    reopened = Library(path)
    assert reopened.restore(fresh, TARGET, SAMPLE) == 10
    assert not reopened.changed(fresh, TARGET, SAMPLE)
    assert not semester.receipt(fresh, TARGET, token)
    assert all(option["used"] for option in semester.choices(fresh, TARGET))
    with pytest.raises(PlatformConflict):
        semester.create(fresh, TARGET, "new-session-repeat", ["10-summary"])
    copies = fresh.list_drafts(TARGET)
    assert len(copies) == 10
    for copy in copies:
        private_copy(copy, original[copy["title"]])
    with fresh.state._connection() as db:
        for table in ("platform_students", "bundle_submission_requests", "bundle_assignment_releases",
                      "instructor_assignment_jobs"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone()

    deleted = next(d for d in copies if d["title"] == "교수자가 직접 바꾼 종합 실습")
    fresh.delete_draft(TARGET, deleted["draft_id"], deleted["revision"])
    assert reopened.save(fresh, TARGET, SAMPLE) == 9
    assert deleted["title"].encode() not in path.read_bytes()
    assert Library(path).restore(fresh, SOURCE, SAMPLE) == 9
    assert [o["name"] for o in semester.choices(fresh, SOURCE) if not o["used"]] == ["10-summary"]
    semester.create(fresh, SOURCE, "replace-deleted-lesson", ["10-summary"])
    assert len(fresh.list_drafts(SOURCE)) == 10


def test_failed_last_insertion_rolls_back_entire_library_and_can_retry(path, admin, fresh, monkeypatch):
    library = Library(path)
    assert library.restore(admin, SOURCE, SAMPLE) == 0
    authored(admin)
    semester.create(admin, SOURCE, "semester-problems", ["01-studio", "07-ranking"])
    assert library.save(admin, SOURCE, SAMPLE) == 3
    before = path.read_bytes()
    insert = fresh._insert_draft
    calls = []

    def fail_after_last(*args, **kwargs):
        insert(*args, **kwargs)
        calls.append(1)
        if len(calls) == 3:
            raise OSError("out of storage")

    restored = Library(path)
    with monkeypatch.context() as fault:
        fault.setattr(fresh, "_insert_draft", fail_after_last)
        with pytest.raises(LibraryError):
            restored.restore(fresh, TARGET, SAMPLE)
    assert len(calls) == 3 and path.read_bytes() == before
    with fresh.state._connection() as db:
        for table in ("drafts", "uploads", "create_requests", "events"):
            assert not db.execute(f"SELECT 1 FROM instructor_assignment_{table}").fetchone()
    assert restored.restore(fresh, TARGET, SAMPLE) == 3


@pytest.mark.parametrize("policy", ["immediate", "score_only", "after_deadline"])
def test_v3_keeps_only_private_lesson_dates_and_required_feedback_deadlines(path, admin, fresh, policy):
    shelf = Library(path)
    assert shelf.restore(admin, SOURCE, SAMPLE) == 0
    manual = authored(admin, policy=policy)
    schedule = {"02-signal": ("2099-03-02T09:05", "2099-03-02T13:50"),
                "10-summary": ("2099-03-16T00:10", "2099-03-16T14:15")}
    token = semester.create(admin, SOURCE, "scheduled-mac-pair", list(schedule), schedule=schedule)
    first, last = semester.receipt(admin, SOURCE, token)
    public = admin.update_draft(SOURCE, first["draft_id"], 1, result_policy=policy)
    private = admin.update_draft(SOURCE, last["draft_id"], 1, title="휴강 이후의 종합 실습")
    release = publish_fixture(admin, public)
    extended = admin.extend_deadline(SOURCE, release.assignment_id, "2099-03-03T17:00:00+09:00", "수업 변경")
    assert shelf.save(admin, SOURCE, SAMPLE) == 3
    contents = unpack(path.read_bytes())
    manifest = json.loads(contents["manifest.json"])
    assert manifest["format"] == "autograde.python.authoring.v3"
    assert {item.get("lesson") for item in manifest["items"]} == {None, *schedule}
    assert not any(value.encode() in path.read_bytes() for value in
                   (token, release.assignment_id, private["draft_id"], public["draft_id"]))
    reopened = Library(path)
    assert reopened.restore(fresh, TARGET, SAMPLE) == 3
    assert not reopened.changed(fresh, TARGET, SAMPLE)
    assert not semester.receipt(fresh, TARGET, token)
    copies = {row["title"]: row for row in fresh.list_drafts(TARGET)}
    private_copy(copies[manual["title"]], manual)
    private_copy(copies[public["title"]], public | {"due_at": extended.due_at, "description": "최신 강의 안내"})
    restored = copies[private["title"]]
    private_copy(restored, private, keep_dates=True)
    assert restored["opens_at"] == "2099-03-15T15:10:00.000000Z"
    assert restored["due_at"] == "2099-03-16T05:15:00.000000Z"
    assert {row["name"] for row in semester.choices(fresh, TARGET) if row["used"]} == set(schedule)


def saved_semester_material(path):
    files = unpack(path.read_bytes())
    manifest = json.loads(files["manifest.json"])
    selected, materials = [], {}
    for i, item in enumerate(manifest["items"]):
        doc = json.loads(files[f"{i}/problem.json"])
        materials[doc["title"]] = doc
        if "lesson" in item:
            selected.append((item["lesson"], doc["title"]))
    assert len(manifest["items"]) == len(materials) and len(selected) == 1
    assert selected[0][0] == "02-signal"
    return selected[0][1], materials


@pytest.mark.parametrize("remove_root", [False, True])
def test_newest_private_replacement_keeps_dates_across_two_restores_and_independent_copy_stays_separate(
        path, admin, fresh, remove_root):
    shelf = Library(path)
    shelf.restore(admin, SOURCE, SAMPLE)
    token = semester.create(admin, SOURCE, "mac-replacement-plan", ["02-signal"])
    first, = semester.receipt(admin, SOURCE, token)
    published = publish_semester_release(admin, first["draft_id"], "basn_original_lesson")
    pending = []
    for number in (1, 2):
        copy = admin.copy_release(SOURCE, published.assignment_id)
        pending.append(admin.update_draft(
            SOURCE, copy["draft_id"], copy["revision"], title=f"교체 초안 {number}",
            opens_at=f"2099-03-1{number}T00:10:00+09:00", due_at=f"2099-03-1{number}T14:15:00+09:00"))
    newest = pending[-1]
    admin.queue_check(SOURCE, newest["draft_id"], newest["revision"], trusted_code_confirmed=True)
    independent = admin.reuse_release(SOURCE, published.assignment_id, creation_key="separate-copy-001",
                                      due_at="2099-04-11T19:00:00+09:00")
    if remove_root:
        admin.archive_release(SOURCE, published.assignment_id)
        admin.delete_release(SOURCE, published.assignment_id)
    expected = {copy["title"]: copy for copy in [*pending, independent]}
    if not remove_root:
        expected[first["title"]] = admin.get_draft(SOURCE, first["draft_id"])

    assert shelf.save(admin, SOURCE, SAMPLE) == len(expected)
    assert not shelf.changed(admin, SOURCE, SAMPLE)
    assert all(key.encode() not in path.read_bytes() for key in (
        token, published.assignment_id, first["draft_id"], newest["draft_id"], "separate-copy-001"))
    for course in (TARGET, SOURCE):
        selected, materials = saved_semester_material(path)
        assert selected == newest["title"] and materials.keys() == expected.keys()
        reopened = Library(path)
        assert reopened.restore(fresh, course, SAMPLE) == len(expected)
        assert not reopened.changed(fresh, course, SAMPLE)
        restored = fresh.list_drafts(course)
        for item in restored:
            private_copy(item, expected[item["title"]], keep_dates=item["title"] == selected)
        with fresh.state._connection() as db:
            representative, = semester.semester_members(db, course)
        assert representative["title"] == selected
        assert representative["opens_at"] == "2099-03-11T15:10:00.000000Z"
        assert representative["due_at"] == "2099-03-12T05:15:00.000000Z"
        assert not semester.receipt(fresh, course, token)
        assert reopened.save(fresh, course, SAMPLE) == len(expected)


def test_reassigned_public_version_changes_checkpoint_even_when_draft_revisions_stay_the_same(path, admin):
    shelf = Library(path)
    shelf.restore(admin, SOURCE, SAMPLE)
    token = semester.create(admin, SOURCE, "version-library-plan", ["02-signal"])
    first, = semester.receipt(admin, SOURCE, token)
    original = publish_semester_release(admin, first["draft_id"], "basn_previous")
    replacement = admin.copy_release(SOURCE, original.assignment_id)
    admin.hide_release(SOURCE, original.assignment_id)
    latest = publish_semester_release(admin, replacement["draft_id"], "basn_replacement")
    admin.hide_release(SOURCE, latest.assignment_id)
    assert shelf.save(admin, SOURCE, SAMPLE) == 2
    assert saved_semester_material(path)[0] == replacement["title"]
    assert not shelf.changed(admin, SOURCE, SAMPLE)
    # Model a rollback in which only the previously preferred release becomes ready.
    with admin.state._write() as db:
        db.execute("UPDATE bundle_assignment_releases SET ready=1 WHERE assignment_id=?", (original.assignment_id,))
    assert shelf.changed(admin, SOURCE, SAMPLE)
    assert shelf.save(admin, SOURCE, SAMPLE) == 2
    selected, materials = saved_semester_material(path)
    assert selected == first["title"] and replacement["title"] in materials
    assert not shelf.changed(admin, SOURCE, SAMPLE)


def test_restoring_an_older_archive_does_not_duplicate_the_new_lesson_key(path, admin, fresh):
    shelf = Library(path)
    shelf.restore(admin, SOURCE, SAMPLE)
    token = semester.create(admin, SOURCE, "old-semester-root", ["02-signal"])
    first, = semester.receipt(admin, SOURCE, token)
    original = publish_semester_release(admin, first["draft_id"], "basn_removed")
    admin.archive_release(SOURCE, original.assignment_id)
    admin.delete_release(SOURCE, original.assignment_id)
    second_token = semester.create(admin, SOURCE, "new-semester-root", ["02-signal"])
    new, = semester.receipt(admin, SOURCE, second_token)
    admin.update_draft(SOURCE, new["draft_id"], 1, title="다시 구성한 실습")
    admin.restore_release(SOURCE, original.assignment_id)
    assert shelf.save(admin, SOURCE, SAMPLE) == 2
    assert saved_semester_material(path)[0] == "다시 구성한 실습"
    assert Library(path).restore(fresh, TARGET, SAMPLE) == 2
    with fresh.state._connection() as db:
        selected, = semester.semester_members(db, TARGET)
        assert selected["title"] == "다시 구성한 실습"


def test_unscheduled_v2_can_be_rescheduled_then_saved_without_dates_again(path, admin, fresh):
    shelf = Library(path)
    assert shelf.restore(admin, SOURCE, SAMPLE) == 0
    semester.create(admin, SOURCE, "legacy-mac-semester", ["06-attendance"])
    assert shelf.save(admin, SOURCE, SAMPLE) == 1
    assert json.loads(unpack(path.read_bytes())["manifest.json"])["format"] == "autograde.python.authoring.v2"
    reopened = Library(path)
    assert reopened.restore(fresh, TARGET, SAMPLE) == 1
    draft, = fresh.list_drafts(TARGET)
    assert draft["opens_at"] is draft["due_at"] is None
    assigned = fresh.update_draft(TARGET, draft["draft_id"], draft["revision"],
                                  opens_at="2099-06-01T10:00:00+09:00", due_at="2099-06-01T13:00:00+09:00")
    assert reopened.changed(fresh, TARGET, SAMPLE)
    assert reopened.save(fresh, TARGET, SAMPLE) == 1
    assert json.loads(unpack(path.read_bytes())["manifest.json"])["format"] == "autograde.python.authoring.v3"
    assert Library(path).restore(fresh, SOURCE, SAMPLE) == 1
    copy, = fresh.list_drafts(SOURCE)
    private_copy(copy, assigned, keep_dates=True)
    fresh.update_draft(TARGET, draft["draft_id"], assigned["revision"], opens_at=None, due_at=None)
    assert reopened.save(fresh, TARGET, SAMPLE) == 1
    files = unpack(path.read_bytes())
    assert json.loads(files["manifest.json"])["format"] == "autograde.python.authoring.v2"
    assert json.loads(files["0/problem.json"])["due_at"] is None


@pytest.mark.parametrize("damage", ["downgrade", "manual", "no-lessons"])
def test_schedule_metadata_cannot_be_stripped_or_applied_to_manual_drafts(path, admin, fresh, damage):
    shelf = Library(path)
    shelf.restore(admin, SOURCE, SAMPLE)
    names = ["02-signal", "10-summary"]
    plan = semester.weekly_plan(names, "2099-03-02T09:00", "2099-03-02T13:50")
    semester.create(admin, SOURCE, "test-schedule-format", names, schedule=plan)
    assert shelf.save(admin, SOURCE, SAMPLE) == 2
    files = unpack(path.read_bytes())
    manifest = json.loads(files["manifest.json"])
    if damage == "downgrade":
        manifest["format"] = "autograde.python.authoring.v2"
    elif damage == "manual":
        del manifest["items"][-1]["lesson"]
    else:
        manifest["items"].clear()
        files.clear()
    files["manifest.json"] = module._encoded(manifest)
    with zipfile.ZipFile(path, "w") as archive:
        for name, contents in files.items():
            archive.writestr(name, contents)
    with pytest.raises(LibraryError):
        Library(path).restore(fresh, TARGET, SAMPLE)
    assert not fresh.list_drafts(TARGET)


@pytest.mark.parametrize("invalid", ["unknown", "duplicate", "legacy"])
def test_library_rejects_invalid_lesson_associations_before_restore(path, admin, fresh, invalid):
    library = Library(path)
    library.restore(admin, SOURCE, SAMPLE)
    semester.create(admin, SOURCE, "semester-problems", ["01-studio", "07-ranking"])
    assert library.save(admin, SOURCE, SAMPLE) == 2
    files = unpack(path.read_bytes())
    data = json.loads(files["manifest.json"])
    if invalid == "legacy":
        data["format"] = module.FORMAT
    else:
        data["items"][1]["lesson"] = data["items"][0]["lesson"] if invalid == "duplicate" else "other-student"
    files["manifest.json"] = module._encoded(data)
    with zipfile.ZipFile(path, "w") as archive:
        for name, contents in files.items():
            archive.writestr(name, contents)
    with pytest.raises(LibraryError):
        Library(path).restore(fresh, TARGET, SAMPLE)
    assert not fresh.list_drafts(TARGET)


def test_save_on_authoring_commit_even_when_browser_loses_acknowledgment(path, admin, fresh, monkeypatch):
    _, lesson, create, messages = classroom(path, admin)
    assert messages == [("library", {"count": 0})]

    def lost_response(*_):
        raise ConnectionError("synthetic lost response")

    monkeypatch.setattr(lesson.web.facade.instructor, "_redirect", lost_response)
    with pytest.raises(ConnectionError):
        create()
    assert messages[-1] == ("library", {"count": 1})
    assert not lesson.ended.is_set()
    assert Library(path).restore(fresh, TARGET, SAMPLE) == 1
    original, = admin.list_drafts(SOURCE)
    copy, = fresh.list_drafts(TARGET)
    private_copy(copy, original)


def test_exit_is_blocked_until_unsaved_work_is_written_and_seat_is_closed(path, admin, fresh, monkeypatch):
    _, lesson, create, messages = classroom(path, admin)

    def unavailable(*_):
        raise OSError("synthetic disk full")

    with monkeypatch.context() as fault:
        fault.setattr(module.os, "replace", unavailable)
        assert create().status == 303
        assert messages[-1] == ("libraryProblem", {})
        assert lesson.invoke("/status")[1]["library"]["problem"] is True
        assert not path.exists()
        lesson.seat.status = "running"
        assert lesson.invoke("/finish")[0] == 409
        lesson.seat.status = "cleaned"
        assert lesson.invoke("/finish")[0] == 507
        assert messages[-1] == ("libraryBlocked", {})
        assert not lesson.ended.is_set()
    assert lesson.invoke("/finish")[0] == 200
    assert lesson.ended.is_set()
    assert messages[-1] == ("library", {"count": 1})
    assert create().status == 410
    assert Library(path).restore(fresh, TARGET, SAMPLE) == 1


def test_disconnect_captures_committed_work_and_fences_late_browser_writes(path, admin, fresh):
    guard, lesson, create, _ = classroom(path, admin)
    original = authored(admin)
    guard.disconnect()
    assert create().status == 410
    assert len(admin.list_drafts(SOURCE)) == 1
    assert Library(path).restore(fresh, TARGET, SAMPLE) == 1
    copy, = fresh.list_drafts(TARGET)
    private_copy(copy, original)
