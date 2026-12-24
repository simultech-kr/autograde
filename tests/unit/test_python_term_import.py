"""End-to-end service checks with a real SQLite store and the Mac semester writer."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from threading import Barrier
from zipfile import ZipFile

import pytest

from autograde import assignment_admin as service, python_semester as semester, python_term_import as transfer
from autograde.course_admin import CourseAdminService, initialize_course_admin
from autograde.platform_state import PlatformConflict, PlatformNotFound, PlatformStateStore
from autograde.settings import AppPaths

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_first_class as cafe
    from scripts.portal_trial import trial_storage as mac
finally:
    sys.path.pop(0)


SOURCE, COURSE = "come2201", "come3105"
KEY = "term-transfer-request-01"
LESSONS = ("01-studio", "02-signal", "10-summary")


@pytest.fixture
def admin(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    monkeypatch.setattr(service.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    instance = service.AssignmentAdminService(
        state, paths, course_status=CourseAdminService(state).get_course, languages=("python",),
        grading_runtime="docker", runner_image="registry.example.edu/grading@sha256:" + "a" * 64)
    yield instance
    with state._connection() as db:
        for table in ("instructor_assignment_jobs", "bundle_assignment_releases", "bundle_submission_requests"):
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone()


@pytest.fixture(scope="module")
def cafe_zip():
    return cafe.collection([cafe.material(key)[:2] for key in cafe.TOPICS])


def _snapshot(admin):
    stream = BytesIO()
    with admin.state._connection() as db:
        db.execute("BEGIN")
        mac._native._snapshot(db, SOURCE, "", stream)
    return stream.getvalue()


def _counts(admin):
    with admin.state._connection() as db:
        return {name: db.execute(f"SELECT COUNT(*) FROM instructor_assignment_{name}").fetchone()[0]
                for name in ("drafts", "uploads", "create_requests", "events")}


def _import(admin, content, selection="0,1,2", *, key=KEY, course=COURSE, **options):
    request = dict(creation_key=key, selection=selection, review_sha256=sha256(content).hexdigest(), confirmed=True)
    return transfer.create(admin, course, content, **(request | options))


def test_hello_world_keeps_virtual_grading_materials(admin):
    admin.create_draft(SOURCE, mode="template", language="python", title="환경 점검")
    archive = _snapshot(admin)
    item, = transfer.preview(admin, COURSE, archive)["items"]
    assert item["template"] and item["complete"] and item["max_score"] == 10
    ref, = transfer.receipt(admin, COURSE, _import(admin, archive, "0"))
    draft = admin.get_draft(COURSE, ref["draft_id"])
    assert draft["mode"] == "template" and draft["max_score"] == 10
    assert len(draft["uploads"]) == 3 and all(f["virtual"] for f in draft["uploads"])


@pytest.mark.parametrize("scheduled", [False, True])
def test_real_mac_semester_slots_survive_but_only_pristine_work_gets_batch_validation(admin, scheduled):
    dates = semester.weekly_plan(LESSONS, "2098-03-01T10:00", "2098-03-05T16:00") if scheduled else None
    source = semester.create(admin, SOURCE, KEY, LESSONS, schedule=dates)
    _, changed_doc, changed_code = semester.receipt(admin, SOURCE, source)
    admin.update_draft(SOURCE, changed_doc["draft_id"], 1, title="분반에 맞게 수정한 제목")
    admin.upload_zip(SOURCE, changed_code["draft_id"], 1, "solution",
                     service._archive_files({"main.py": b"raise RuntimeError('PRIVATE')"}))
    raw = _snapshot(admin)
    with ZipFile(BytesIO(raw)) as archive:
        assert json.loads(archive.read("manifest.json"))["format"] == (
            mac._native.SCHEDULE_FORMAT if scheduled else mac._native.SEMESTER_FORMAT)
    before = _counts(admin)
    projection = transfer.preview(admin, COURSE, raw)
    assert _counts(admin) == before
    assert projection["sha256"] == sha256(raw).hexdigest() and projection["available"] == 100
    assert {item["lesson"] for item in projection["items"]} == set(LESSONS)
    assert all(item["complete"] and item["scheduled"] == scheduled and not item["blocked"]
               for item in projection["items"])
    assert "PRIVATE" not in str(projection)

    token = _import(admin, raw, "2,0,1")
    receipt = transfer.receipt(admin, COURSE, token)
    assert [r["title"] for r in receipt] == [i["title"] for i in projection["items"]]
    assert {r["draft_id"] for r in receipt}.isdisjoint({d["draft_id"] for d in admin.list_drafts(SOURCE)})
    slots = semester.receipt(admin, COURSE, token, with_dates=True)
    assert [s["number"] for s in slots] == ["01", "02", "10"]
    assert slots[1]["title"] == "분반에 맞게 수정한 제목"
    assert all(s["opens_at"] is s["due_at"] is s["published"] is None for s in slots)
    assert [r["name"] for r in semester.choices(admin, COURSE) if r["used"]] == list(LESSONS)
    assert [item["draft_id"] for item in semester.validation_options(admin, COURSE)] == [slots[0]["draft_id"]]
    for row in receipt:
        draft = admin.get_draft(COURSE, row["draft_id"])
        assert draft["revision"] == 1 and draft["visibility"] == "draft"
        assert len(draft["uploads"]) == 3 and not draft["can_publish"] and draft["latest_check"] is None
    assert _counts(admin)["uploads"] - before["uploads"] == 9


def test_delayed_policy_requires_new_deadline_and_preserves_incomplete_work(admin, monkeypatch):
    delayed = admin.create_draft(SOURCE, mode="direct", title="마감 후", result_policy="after_deadline",
                                 due_at="2020-04-10T15:00:00Z")
    admin.upload_zip(SOURCE, delayed["draft_id"], 1, "starter", service._archive_files({"main.py": b"pass"}))
    admin.create_draft(SOURCE, mode="direct", title="미완성", description="PRIVATE")
    raw = _snapshot(admin)
    preview = transfer.preview(admin, COURSE, raw)
    assert "PRIVATE" not in str(preview)
    assert all(not item["complete"] for item in preview["items"])
    delayed_index, = [i["index"] for i in preview["items"] if i["requires_deadline"]]
    deadline = "2099-03-15T13:00:00+09:00"
    before = _counts(admin)
    for bad in (None, "2020-04-10T15:00:00Z", "2020-01-01"):
        with pytest.raises(ValueError):
            _import(admin, raw, "0,1", due_at=bad)
    with pytest.raises(ValueError):
        _import(admin, raw, str(1 - delayed_index), due_at=deadline)
    assert _counts(admin) == before
    token = _import(admin, raw, "0,1", due_at=deadline)
    rows = transfer.receipt(admin, COURSE, token)
    saved = admin.get_draft(COURSE, rows[delayed_index]["draft_id"])
    plain = admin.get_draft(COURSE, rows[1 - delayed_index]["draft_id"])
    assert saved["due_at"] == "2099-03-15T04:00:00.000000Z" and saved["result_policy"] == "after_deadline"
    assert [u["role"] for u in saved["uploads"]] == ["starter"]
    assert plain["due_at"] is None and plain["description"] == "PRIVATE" and not plain["uploads"]
    with pytest.raises(PlatformConflict):
        _import(admin, raw, "0,1", due_at="2099-03-16T04:00:00Z")
    original = transfer.utc_iso
    monkeypatch.setattr(transfer, "utc_iso", lambda value=None: original(value or "2099-04-01T00:00:00Z"))
    assert _import(admin, raw, "1,0", due_at=saved["due_at"]) == token


def test_invalid_selection_or_unconfirmed_review_never_writes(admin, cafe_zip):
    for selection in (None, "", "-1", "00", "1,1", "1, 2", "0,", "1\n", "3", "100", [0]):
        with pytest.raises(ValueError):
            _import(admin, cafe_zip, selection)
    for options in (dict(confirmed=False), dict(confirmed=1), dict(review_sha256="0" * 64), dict(key="short")):
        with pytest.raises(ValueError):
            _import(admin, cafe_zip, **options)
    assert not any(_counts(admin).values())


def test_schedule_uses_kst_and_binds_sparse_indices_and_retries_even_after_opening(admin, cafe_zip, monkeypatch):
    # The first submission window remains open when the next assignment starts.
    slots = "0@2099-04-09T08:15/2099-04-23T13:50,2@2099-04-16T12:00/2099-04-17T13:50"
    token = _import(admin, cafe_zip, "2,0", schedule=slots)
    first, last = transfer.receipt(admin, COURSE, token)
    assert first["opens_at"] == "2099-04-08T23:15:00.000000Z"
    assert first["due_at"] == "2099-04-23T04:50:00.000000Z"
    assert last["opens_at"] == "2099-04-16T03:00:00.000000Z"
    assert last["due_at"] == "2099-04-17T04:50:00.000000Z"
    for row in (first, last):
        draft = admin.get_draft(COURSE, row["draft_id"])
        assert draft["visibility"] == "draft" and draft["latest_check"] is None
        assert (draft["opens_at"], draft["due_at"]) == (row["opens_at"], row["due_at"])
    admin.update_draft(COURSE, first["draft_id"], 1, due_at="2099-04-26T04:50:00Z")
    before = _counts(admin)
    original = transfer.utc_iso
    monkeypatch.setattr(transfer, "utc_iso", lambda value=None: original(value or "2099-05-01T00:00:00Z"))
    assert _import(admin, cafe_zip, "0,2", schedule=slots) == token
    assert transfer.receipt(admin, COURSE, token)[0]["due_at"] == "2099-04-26T04:50:00.000000Z"
    for altered in (None, slots.replace("08:15", "08:16"), slots.replace("17T13:50", "17T13:45")):
        with pytest.raises(PlatformConflict):
            _import(admin, cafe_zip, "0,2", schedule=altered)
    assert _counts(admin) == before


def test_schedule_rejects_ambiguous_or_invalid_input_before_writing(admin, cafe_zip, monkeypatch):
    a = "0@2099-04-09T08:15/2099-04-12T13:50"
    b = "2@2099-04-16T08:15/2099-04-19T13:50"
    pair = a + "," + b
    for bad in (False, [], "", " ", a, a + "," + a, b + "," + a, "0" + pair, pair + ",", pair + "\n",
                pair.replace("2@", "1@"), pair.replace("2@", "２@"), pair.replace("2@", "100@"),
                pair.replace("16T", "09T"), pair.replace("16T", "07T"), pair.replace("19T", "15T"),
                pair.replace("19T13:50", "16T08:15"), pair.replace("19T", "31T"),
                pair.replace("04-16", "02-29"), pair.replace("08:15", "24:00"), pair.replace("08:15", "08:60"),
                pair.replace("08:15", "8:15"), pair.replace("08:15", "08:15:00"), pair.replace("13:50", "13:50Z"),
                pair.replace("2099", "0001"), pair.replace("2099", "2020"), "a" * 3800):
        with pytest.raises(ValueError):
            _import(admin, cafe_zip, "0,2", schedule=bad)
    with pytest.raises(ValueError):
        _import(admin, cafe_zip, "0,2", schedule=pair, due_at="2099-05-01T00:00:00Z")
    original = transfer.utc_iso
    monkeypatch.setattr(transfer, "utc_iso", lambda value=None: original(value or "2099-04-08T23:15:00Z"))
    with pytest.raises(ValueError, match="현재 시각 이후"):
        _import(admin, cafe_zip, "0,2", schedule=pair)
    assert not any(_counts(admin).values())


def test_schedule_handles_all_one_hundred_mac_drafts_and_keeps_last_date(admin):
    slots = []
    for i in range(100):
        admin.create_draft(SOURCE, mode="template", language="python", title=f"환경 점검 {i}")
        start = datetime(2099, 1, 1) + timedelta(weeks=i)
        slots.append(f"{i}@{start:%Y-%m-%d}T09:00/{start:%Y-%m-%d}T13:00")
    archive = _snapshot(admin)
    token = _import(admin, archive, ",".join(map(str, range(100))), schedule=",".join(slots))
    receipt = transfer.receipt(admin, COURSE, token)
    assert len(receipt) == 100
    assert receipt[-1]["opens_at"] == f"{start:%Y-%m-%d}T00:00:00.000000Z"
    assert receipt[-1]["due_at"] == f"{start:%Y-%m-%d}T04:00:00.000000Z"


def test_unisolated_runtime_rejects_even_preview_and_receipt(admin, cafe_zip, monkeypatch):
    unisolated = service.AssignmentAdminService(admin.state, admin.paths)
    monkeypatch.setattr(transfer, "read_archive", lambda *_: pytest.fail("must check runtime before reading"))
    with pytest.raises(service.AssignmentLanguageUnavailable):
        transfer.preview(unisolated, COURSE, cafe_zip)
    with pytest.raises(service.AssignmentLanguageUnavailable):
        _import(unisolated, cafe_zip)
    with pytest.raises(service.AssignmentLanguageUnavailable):
        transfer.receipt(unisolated, COURSE, "a" * 64)
    assert not any(_counts(admin).values())


def test_retry_identity_is_bound_to_course_file_and_selection_and_never_resurrects(admin, cafe_zip):
    token = _import(admin, cafe_zip, "2,0")
    # Existing R10.43 requests must remain replayable after upgrading.
    legacy_digest = sha256(json.dumps([sha256(cafe_zip).hexdigest(), [0, 2], None]).encode()).hexdigest()
    with admin.state._connection() as db:
        digests = db.execute("SELECT document_digest FROM instructor_assignment_create_requests WHERE course_key=?",
                             (COURSE,)).fetchall()
    assert [row[0] for row in digests] == [legacy_digest, legacy_digest]
    first, last = transfer.receipt(admin, COURSE, token)
    assert first["title"].startswith("캠퍼스 카페 01") and last["title"].startswith("캠퍼스 카페 03")
    with pytest.raises(PlatformNotFound):
        transfer.receipt(admin, SOURCE, token)
    other = _import(admin, cafe_zip, course=SOURCE)
    source_id = transfer.receipt(admin, SOURCE, other)[0]["draft_id"]
    assert source_id != first["draft_id"]
    admin.update_draft(SOURCE, source_id, 1, title="다른 수업에서 바꾼 제목")
    changed = _snapshot(admin)
    admin.update_draft(COURSE, first["draft_id"], 1, title="저장 후 수정")
    admin.delete_draft(COURSE, last["draft_id"], 1)
    before = _counts(admin)
    assert _import(admin, cafe_zip, "0,2") == token
    survivor, deleted = transfer.receipt(admin, COURSE, token)
    assert survivor["title"] == "저장 후 수정" and deleted is None
    for content, selection in ((cafe_zip, "0,1"), (cafe_zip, "0"), (changed, "0,2")):
        with pytest.raises(PlatformConflict):
            _import(admin, content, selection)
    assert _counts(admin) == before
    assert [bool(i["blocked"]) for i in transfer.preview(admin, COURSE, cafe_zip)["items"]] == [True, False, False]
    fresh = _import(admin, cafe_zip, "2", key=KEY + "-another")
    assert transfer.receipt(admin, COURSE, fresh)[0]["draft_id"] != last["draft_id"]


def test_capacity_checked_after_preview_and_retries_still_work_at_limit(admin, cafe_zip):
    assert transfer.preview(admin, COURSE, cafe_zip)["available"] == 100
    for _ in range(99):
        admin.create_draft(COURSE, title="기존 초안")
    before = _counts(admin)
    with pytest.raises(PlatformConflict):
        _import(admin, cafe_zip, "1,2")
    assert _counts(admin) == before
    assert transfer.preview(admin, COURSE, cafe_zip)["available"] == 1
    token = _import(admin, cafe_zip, "2")
    assert transfer.preview(admin, COURSE, cafe_zip)["available"] == 0
    assert _import(admin, cafe_zip, "2") == token
    assert len(admin.list_drafts(COURSE)) == 100


def test_mid_import_error_rolls_back_uploads_and_both_receipt_types(admin, monkeypatch):
    semester.create(admin, SOURCE, KEY, LESSONS)
    raw = _snapshot(admin)
    original = admin._insert_draft
    before = _counts(admin)

    def fail_on_second(db, *args, **kwargs):
        original(db, *args, **kwargs)
        saved = db.execute("SELECT COUNT(*) FROM instructor_assignment_drafts WHERE course_key=?", (COURSE,))
        if saved.fetchone()[0] == 2:
            raise OSError("synthetic disk error")

    with monkeypatch.context() as patch:
        patch.setattr(admin, "_insert_draft", fail_on_second)
        with pytest.raises(OSError):
            _import(admin, raw)
    assert _counts(admin) == before
    assert not any(i["blocked"] for i in transfer.preview(admin, COURSE, raw)["items"])
    assert len(transfer.receipt(admin, COURSE, _import(admin, raw))) == 3


def test_used_lesson_and_archived_course_are_rechecked_on_commit(admin, monkeypatch):
    semester.create(admin, SOURCE, KEY, LESSONS)
    raw = _snapshot(admin)
    review = transfer.preview(admin, COURSE, raw)
    assert not any(i["blocked"] for i in review["items"])
    semester.create(admin, COURSE, KEY, [LESSONS[1]])
    before = _counts(admin)
    with pytest.raises(PlatformConflict):
        _import(admin, raw)
    assert _counts(admin) == before
    items = transfer.preview(admin, COURSE, raw)["items"]
    assert [i["lesson"] for i in items if i["blocked"]] == [LESSONS[1]]
    available = ",".join(str(i["index"]) for i in items if not i["blocked"])
    cached = admin.course_status(COURSE)
    CourseAdminService(admin.state).set_status(COURSE, "archived")
    monkeypatch.setattr(admin, "course_status", lambda _: cached)
    with pytest.raises(PlatformConflict):
        _import(admin, raw, available)
    assert _counts(admin) == before


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_retries_or_overlapping_selections_preserve_one_complete_import(admin, cafe_zip, same_key):
    barrier = Barrier(2)

    def submit(request):
        key, selection = request
        barrier.wait(timeout=10)
        try:
            return _import(admin, cafe_zip, selection, key=key)
        except PlatformConflict:
            return None

    second = (KEY, "1,0") if same_key else (KEY + "-another", "1,2")
    with ThreadPoolExecutor(max_workers=2) as pool:
        tokens = list(pool.map(submit, [(KEY, "0,1"), second]))
    assert tokens.count(None) == (0 if same_key else 1)
    token, = set(tokens) - {None}
    assert len(transfer.receipt(admin, COURSE, token)) == 2
    assert _counts(admin)["drafts"] == 2 and _counts(admin)["uploads"] == 6
    assert [i["index"] for i in transfer.preview(admin, COURSE, cafe_zip)["items"] if i["blocked"]] == (
        [0, 1] if tokens[0] else [1, 2])
