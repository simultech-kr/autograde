"""Import the real instructor archive, without restoring any classroom state."""
import hashlib
import io
import json
import sqlite3
import stat
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest

from autograde import assignment_admin as service
from autograde.course_admin import CourseAdminService, initialize_course_admin
from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads
from autograde.platform_state import PlatformConflict, PlatformStateStore
from autograde.settings import AppPaths


SOURCE, TARGET = "come2201", "come3105"
KEY = "assignment-reuse-001"
FUTURE = "2099-09-21T18:00:00+09:00"


@pytest.fixture
def admin(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    monkeypatch.setattr(service.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    return service.AssignmentAdminService(
        state, paths, course_status=CourseAdminService(state).get_course, grading_runtime="docker",
        runner_image="registry.example.edu/grading@sha256:" + "a" * 64)


def download(admin, draft):
    return InstructorAssignmentDownloads(admin).download(
        draft["course_key"], "all", draft_id=draft["draft_id"])["path"].read_bytes()


def unpack(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {name: z.read(name) for name in z.namelist()}


def authored(admin, language="python", policy="immediate"):
    draft = admin.create_draft(
        SOURCE, title="새 학기 연습", description="기존 설명", mode="direct", language=language,
        platform="windows" if language == "cpp" else "linux", result_policy=policy,
        opens_at="2024-01-01T00:00:00Z", due_at="2024-01-31T00:00:00Z", negative_score=6,
        tests=[dict(title="일반", input="1\n", output="1\n", weight=6, public=True),
               dict(title="비공개", input="-1\n", output="-1\n", weight=4, public=False,
                    hint="부호를 확인하세요.", evaluation="음수 처리")])
    sources = {"starter": b"pass\r\n", "solution": b"print(int(input()))\n",
               "negative": b"print(abs(int(input())))\n"}
    if language != "python":
        sources = {"starter": b"int main(void){return 0;}\r\n",
                   "solution": b'#include <stdio.h>\nint main(void){int x; if(scanf("%d",&x)==1)printf("%d\\n",x);}\n',
                   "negative": b'#include <stdio.h>\nint main(void){puts("1");}\n'}
    for role, code in sources.items():
        files = {service._source_filename(language): code, "docs/설명.txt": role.encode()}
        if language != "python":
            files["src/helper.h"] = b"// original supplementary file"
        data = service._archive_files(files)
        draft = admin.upload_zip(SOURCE, draft["draft_id"], draft["revision"], role, data)
    return draft


def reuse(admin, content, **kwargs):
    return admin.import_assignment_archive(TARGET, content, creation_key=KEY, **kwargs)


def preview(admin, content):
    return admin.preview_assignment_archive(TARGET, content)


@pytest.mark.parametrize("policy,requires_deadline", [
    ("immediate", False), ("score_only", False), ("after_deadline", True),
])
def test_preview_returns_only_review_fields_without_writing_or_reusing_old_dates(
        admin, monkeypatch, policy, requires_deadline):
    original = authored(admin, policy=policy)
    tests = [dict(original["tests"][0], practice=True),
             dict(title="공개 채점 전용", weight=2, public=True),
             dict(title="PRIVATE-CASE", input="SECRET-IN", output="SECRET-OUT", weight=4.5,
                  hint="PRIVATE-HINT", evaluation="PRIVATE-EVALUATION")]  # public defaults to false.
    original = admin.update_draft(SOURCE, original["draft_id"], original["revision"], tests=tests)
    content = download(admin, original)
    with monkeypatch.context() as guard:
        guard.setattr(admin.state, "_write", lambda: pytest.fail("preview must not persist a draft or queue a job"))
        result = preview(admin, content)

    # A strict allowlist excludes descriptions, source IDs, dates, code and individual case data.
    assert result == {
        "title": "새 학기 연습", "language": "python", "platform": "linux",
        "test_count": 3, "public_count": 2, "practice_count": 1, "max_score": 12.5, "negative_score": 6,
        "result_policy": policy, "requires_deadline": requires_deadline,
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    assert not admin.list_drafts(TARGET)
    assert admin.get_draft(SOURCE, original["draft_id"]) == original
    if requires_deadline:
        with pytest.raises(ValueError, match="마감"):
            reuse(admin, content, review_sha256=result["sha256"])
    draft = reuse(admin, content, review_sha256=result["sha256"], due_at=FUTURE if requires_deadline else None)
    assert draft["visibility"] == "draft" and draft["latest_check"] is None
    assert not draft["tests"][-1]["public"]
    assert draft["due_at"] == ("2099-09-21T09:00:00.000000Z" if requires_deadline else None)


def test_preview_keeps_zero_scores_and_all_cases_private_without_opt_in(admin):
    draft = authored(admin)
    draft = admin.update_draft(SOURCE, draft["draft_id"], draft["revision"],
                               tests=[dict(title="비공개 단일 사례", input="-1\n", output="-1\n")],
                               negative_score=0)
    result = preview(admin, download(admin, draft))
    assert result["test_count"] == 1
    assert result["public_count"] == result["practice_count"] == 0
    assert result["negative_score"] == 0 and result["max_score"] == 1


def test_preview_digest_binds_exact_file_and_rejected_imports_leave_key_available(admin):
    content = download(admin, authored(admin))
    digest = preview(admin, content)["sha256"]
    files = unpack(content)
    files["document.json"] += b"\n"  # Same document and summary, different ZIP bytes.
    repacked = service._archive_files(files)
    assert preview(admin, repacked)["sha256"] != digest
    for invalid in ("", digest[:-1], "g" * 64, "0" * 64, "DO-NOT-ECHO", digest.encode()):
        with pytest.raises(ValueError, match="확인") as caught:
            reuse(admin, content, review_sha256=invalid)
        assert "DO-NOT-ECHO" not in str(caught.value)
    with pytest.raises(ValueError, match="확인"):
        reuse(admin, repacked, review_sha256=digest)
    assert not admin.list_drafts(TARGET)
    draft = reuse(admin, content, review_sha256=digest)
    assert reuse(admin, content, review_sha256=digest) == draft
    assert len(admin.list_drafts(TARGET)) == 1


@pytest.mark.parametrize("language", ["python", "cpp", "c"])
def test_registered_materials_round_trip_across_courses_without_publication(admin, language):
    original = authored(admin, language, policy="score_only")
    source = download(admin, original)
    draft = reuse(admin, source)
    assert draft["course_key"] == TARGET and draft["draft_id"] != original["draft_id"]
    assert draft["revision"] == 1 and draft["visibility"] == "draft"
    assert draft["latest_check"] is draft["published_assignment_id"] is None
    assert not draft["can_publish"] and draft["accepted_count"] == draft["submission_count"] == 0
    assert draft["opens_at"] is draft["due_at"] is None
    for field in service.DOCUMENT_FIELDS - {"opens_at", "due_at"}:
        assert draft[field] == original[field]
    after, before = unpack(download(admin, draft)), unpack(source)
    for name in ("starter.zip", "negative.zip", "solution.zip", "grading.zip"):
        assert after[name] == before[name]
    assert original["draft_id"].encode() not in after["download-info.json"]
    assert admin.get_draft(SOURCE, original["draft_id"]) == original


def publish_fixture(admin, original):
    release = admin.state.register_bundle_assignment_release(
        assignment_id="basn_original", course_key=SOURCE, assignment_key="original", release_id="a",
        title=original["title"], runner_image="pilot-local:v1", rubric_version="v1",
        max_score=10, result_policy=original["result_policy"], due_at=original["due_at"],
        ready=True, starter_path="/not-read",
        starter_digest="a" * 64, starter_size_bytes=10, assessment_path="/not-read", assessment_digest="b" * 64)
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                   (release.assignment_id, original["draft_id"]))
    admin.update_assignment_document(SOURCE, release.assignment_id, 0, "최신 강의 안내", "설명 정정")
    return release


def test_latest_explanation_from_published_archive_survives_without_old_release_identity(admin):
    release = publish_fixture(admin, authored(admin))
    source = InstructorAssignmentDownloads(admin).download(
        SOURCE, "all", assignment_id=release.assignment_id)["path"].read_bytes()
    draft = reuse(admin, source)
    assert draft["description"] == "최신 강의 안내"
    with admin.state._connection() as db:
        assert not db.execute("SELECT 1 FROM instructor_assignment_origins WHERE draft_id=?",
                              (draft["draft_id"],)).fetchone()
        events = db.execute("SELECT action,assignment_id FROM instructor_assignment_events WHERE draft_id=? ORDER BY id",
                            (draft["draft_id"],)).fetchall()
        assert list(map(tuple, events)) == [("created", None), ("imported_assignment_archive", None)]


def test_independent_python_copy_preserves_tests_grading_and_private_files_only_once(admin):
    original = authored(admin, policy="after_deadline")
    original["tests"][0]["practice"] = True
    original = admin.update_draft(SOURCE, original["draft_id"], original["revision"], tests=original["tests"])
    release = publish_fixture(admin, original)
    before = admin.get_draft(SOURCE, original["draft_id"])
    for due in (None, "2023-10-02T00:00:00Z"):
        with pytest.raises(ValueError, match="마감"):
            admin.reuse_release(SOURCE, release.assignment_id, creation_key=KEY, due_at=due)
    with ThreadPoolExecutor(max_workers=3) as pool:
        copies = list(pool.map(lambda _: admin.reuse_release(
            SOURCE, release.assignment_id, creation_key=KEY, due_at=FUTURE), range(3)))
    draft = copies[0]
    assert len({entry["draft_id"] for entry in copies}) == 1
    assert draft["draft_id"] != original["draft_id"] and len(admin.list_drafts(SOURCE)) == 2
    assert draft["revision"] == 1 and draft["description"] == "최신 강의 안내"
    assert draft["published_assignment_id"] is None and draft["latest_check"] is None
    assert draft["opens_at"] is None and draft["due_at"] == "2099-09-21T09:00:00.000000Z"
    assert draft["result_policy"] == "after_deadline" and draft["tests"] == original["tests"]
    assert draft["tests"][0]["practice"] and not draft["tests"][1]["public"]
    assert draft["uploads"] == original["uploads"] and draft["negative_score"] == original["negative_score"]
    copied_files, original_files = unpack(download(admin, draft)), unpack(download(admin, before))
    for role in ("starter.zip", "solution.zip", "negative.zip", "grading.zip"):
        assert copied_files[role] == original_files[role]
    with pytest.raises(PlatformConflict):
        admin.reuse_release(SOURCE, release.assignment_id, creation_key=KEY, due_at="2099-12-20T00:00:00Z")
    assert admin.get_draft(SOURCE, original["draft_id"]) == before


def test_independent_copy_rolls_back_with_all_files_and_request_key(admin):
    release = publish_fixture(admin, authored(admin))
    with admin.state._write() as db:
        db.execute("""CREATE TRIGGER interrupt_copy BEFORE INSERT ON instructor_assignment_uploads
                      WHEN NEW.role='negative' BEGIN SELECT RAISE(ABORT,'test rollback'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        admin.reuse_release(SOURCE, release.assignment_id, creation_key=KEY)
    with admin.state._write() as db:
        assert not db.execute("SELECT 1 FROM instructor_assignment_create_requests").fetchone()
        assert not db.execute("SELECT 1 FROM instructor_assignment_origins").fetchone()
        assert db.execute("SELECT count(*) FROM instructor_assignment_drafts").fetchone()[0] == 1
        db.execute("DROP TRIGGER interrupt_copy")
    draft = admin.reuse_release(SOURCE, release.assignment_id, creation_key=KEY)
    assert draft["opens_at"] is draft["due_at"] is None
    assert len(draft["uploads"]) == 3


def test_delayed_results_require_a_new_future_deadline_and_remain_delayed(admin):
    content = download(admin, authored(admin, policy="after_deadline"))
    for due_at in (None, "Private timestamp", "2099-09-21", "2024-01-31T00:00:00Z"):
        with pytest.raises(ValueError, match="마감") as caught:
            reuse(admin, content, due_at=due_at)
        assert "Private" not in str(caught.value)
    assert not admin.list_drafts(TARGET)
    draft = reuse(admin, content, due_at=FUTURE)
    assert draft["result_policy"] == "after_deadline" and draft["opens_at"] is None
    assert draft["due_at"] == "2099-09-21T09:00:00.000000Z"
    assert reuse(admin, content, due_at=draft["due_at"]) == draft
    with pytest.raises(PlatformConflict):
        reuse(admin, content, due_at="2099-10-01T00:00:00Z")


def test_duplicate_requests_use_archive_bytes_even_when_old_schedule_is_discarded(admin):
    content = download(admin, admin.create_python_workshop(SOURCE, creation_key=KEY))
    with ThreadPoolExecutor(max_workers=3) as pool:
        ids = list(pool.map(lambda _: reuse(admin, content)["draft_id"], range(3)))
    assert len(set(ids)) == len(admin.list_drafts(TARGET)) == 1
    files = unpack(content)
    files["document.json"] += b"\n"
    with pytest.raises(PlatformConflict):
        reuse(admin, service._archive_files(files))
    assert len(admin.list_drafts(TARGET)) == 1


def test_import_rollback_does_not_consume_the_key_or_keep_partial_data(admin):
    content = download(admin, authored(admin))
    with admin.state._write() as db:
        db.execute("""CREATE TRIGGER interrupt_import BEFORE INSERT ON instructor_assignment_uploads
                      WHEN NEW.role='negative' BEGIN SELECT RAISE(ABORT,'test rollback'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        reuse(admin, content)
    assert not admin.list_drafts(TARGET)
    with admin.state._write() as db:
        assert not db.execute("SELECT 1 FROM instructor_assignment_create_requests WHERE course_key=?", (TARGET,)).fetchone()
        db.execute("DROP TRIGGER interrupt_import")
    assert len(reuse(admin, content)["uploads"]) == 3


def test_import_respects_runtime_course_and_request_boundaries(admin):
    content = download(admin, authored(admin))
    local = service.AssignmentAdminService(admin.state, admin.paths)
    for operation in (preview, reuse):
        with pytest.raises(service.AssignmentLanguageUnavailable):
            operation(local, content)
    for key in (None, "", "short", "a" * 150):
        with pytest.raises(ValueError):
            admin.import_assignment_archive(TARGET, content, creation_key=key)
    CourseAdminService(admin.state).set_status(TARGET, "archived")
    for operation in (preview, reuse):
        with pytest.raises(PlatformConflict):
            operation(admin, content)
    assert not admin.list_drafts(TARGET)


@pytest.mark.parametrize("operation", [preview, reuse])
def test_partial_and_template_exports_cannot_be_mistaken_for_complete_lessons(admin, operation):
    for invalid in (None, b"", b"DO-NOT-ECHO", "DO-NOT-ECHO"):
        with pytest.raises(ValueError) as caught:
            operation(admin, invalid)
        assert "DO-NOT-ECHO" not in str(caught.value)
    for mode in ("direct", "template"):
        draft = admin.create_draft(SOURCE, language="python", mode=mode)
        with pytest.raises(ValueError):
            operation(admin, download(admin, draft))
    assert not admin.list_drafts(TARGET)


@pytest.mark.parametrize("operation", [preview, reuse])
def test_mixed_or_malformed_exports_never_reveal_values_or_commit(admin, operation):
    original = unpack(download(admin, authored(admin)))
    document = json.loads(original["document.json"])
    info = json.loads(original["download-info.json"])
    grading = unpack(original["grading.zip"])
    def encode(obj):
        return json.dumps(obj).encode()

    private = "DO-NOT-ECHO"
    for change in (
        {"download-info.json": encode(info | {"origin": "cli"})},
        {"download-info.json": encode(info | {"unavailable": {"grading": private}})},
        {"download-info.json": encode(info | {"draft_id": "../" + private})},
        {"document.json": encode(document | {"course_key": private})},
        {"document.json": encode(document | {"mode": "template"})},
        {"document.json": encode(document | {"negative_score": 0})},
        {"document.json": encode(document | {"tests": [{private: "bad field"}]})},
        {"document.json": b'{"title":"DO-NOT-ECHO",' + original["document.json"][1:]},
        {"document.json": b'{"a":' + b'[' * 2000 + b']' * 2000 + b'}'},
        {"document.json": b"A" * (2 * 1024 * 1024 + 1)},
        {"grading.zip": service._archive_files(grading | {"negative/main.py": b"pass"})},
        {"grading.zip": service._archive_files(grading | {"solution/main.py": b"pass"})},
        {"grading.zip": service._archive_files(grading | {"README.md": b"extra"})},
        {"grading.zip": service._archive_files(grading | {"tests.json": grading["tests.json"].replace(b"true", b"1")})},
        {"starter.zip": service._archive_files({"main.py": b"\xef\xbb\xbf\r\nprint(int(input()))\r\n"})},
        {"starter.zip": service._archive_files({"main.py": b"\x00"})},
        {"starter.zip": service._archive_files({"main.py": b"\xff"})},
        {"starter.zip": service._archive_files({"main.py": b"X" * (512 * 1024 + 1)})},
        {"starter.zip": service._archive_files({"main.py": b"pass", "helper.py": private.encode()})},
        {"starter.zip": service._archive_files({"main.py": b"pass", "../DO-NOT-ECHO.txt": b"secret"})},
        {"starter.zip": service._archive_files({"main.py": b"pass", "A.md": b"first", "a.md": b"alias"})},
        {"starter.zip": b"A" * (service.MAX_ZIP_BYTES + 1)},
        {"../DO-NOT-ECHO.txt": b"secret"},
    ):
        with pytest.raises(ValueError) as caught:
            operation(admin, service._archive_files(original | change))
        assert private not in str(caught.value)
    assert not admin.list_drafts(TARGET)


@pytest.mark.parametrize("operation", [preview, reuse])
def test_unsafe_zip_headers_and_size_limits(admin, monkeypatch, operation):
    content = download(admin, authored(admin))
    original = unpack(content)
    for name in ("starter.zip", "main.py", "solution/main.py"):
        container = {"main.py": "starter.zip", "solution/main.py": "grading.zip"}.get(name)
        archive = unpack(original[container]) if container else original
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as z:
            for path, data in archive.items():
                info = zipfile.ZipInfo(path)
                if name == path:
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(info, data)
        bad = raw.getvalue() if not container else service._archive_files(original | {container: raw.getvalue()})
        with pytest.raises(ValueError):
            operation(admin, bad)
    with pytest.raises(ValueError):
        operation(admin, content + b"hidden bytes")
    duplicate = io.BytesIO(content)
    with zipfile.ZipFile(duplicate, "a") as z, pytest.warns(UserWarning, match="Duplicate name"):
        z.writestr("document.json", original["document.json"])
    with pytest.raises(ValueError):
        operation(admin, duplicate.getvalue())
    monkeypatch.setattr(service, "MAX_DRAFT_BYTES", 32)
    with pytest.raises(ValueError, match="초안 전체"):
        operation(admin, content)
    monkeypatch.setattr(service, "MAX_ASSIGNMENT_ARCHIVE_BYTES", len(content) - 1)
    with pytest.raises(ValueError, match="25 MiB"):
        operation(admin, content)
    assert not admin.list_drafts(TARGET)
