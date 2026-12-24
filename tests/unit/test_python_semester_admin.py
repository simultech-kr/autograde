"""Semester drafts share one transaction but keep each course and handoff independent."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from autograde import assignment_admin as service, python_semester as semester
from autograde.course_admin import CourseAdminService, initialize_course_admin
from autograde.platform_state import PlatformConflict, PlatformNotFound, PlatformStateStore
from autograde.settings import AppPaths


COURSE, OTHER = "come2201", "come3105"
KEY = "semester-request-001"
IMAGE = "registry.example.edu/grading@sha256:" + "a" * 64
PAIR = ("02-signal", "09-undo")
WEEK = ("2032-02-23T00:10", "2032-02-27T23:59")


def test_weekly_dates_follow_selected_order_and_allow_a_break(admin):
    dates = semester.weekly_plan(PAIR[::-1], *WEEK)
    assert dates == {PAIR[0]: WEEK, PAIR[1]: ("2032-03-01T00:10", "2032-03-05T23:59")}
    dates[PAIR[1]] = ("2032-03-08T00:10", "2032-03-12T23:59")
    token = semester.create(admin, COURSE, KEY, PAIR, schedule=dates)
    first, last = semester.receipt(admin, COURSE, token, with_dates=True)
    assert first["opens_at"] == "2032-02-22T15:10:00.000000Z"
    assert first["due_at"] == "2032-02-27T14:59:00.000000Z"
    assert last["opens_at"] == "2032-03-07T15:10:00.000000Z"
    assert last["due_at"] == "2032-03-12T14:59:00.000000Z"
    assert all(d["visibility"] == "draft" and not d["can_publish"] for d in admin.list_drafts(COURSE))
    assert counts(admin)["jobs"] == 0


@pytest.mark.parametrize("start,due", [
    ("", WEEK[1]), (WEEK[0], ""), (WEEK[1], WEEK[0]), (WEEK[0], WEEK[0]),
    ("2032-02-30T00:10", WEEK[1]), (WEEK[0] + "Z", WEEK[1]), (WEEK[0], WEEK[1] + "+09:00"),
    ("2000-01-01T14:00", "2000-01-02T15:00"), ("9999-12-30T14:00", "9999-12-31T14:00"),
])
def test_preview_rejects_invalid_or_unusable_week(start, due):
    with pytest.raises(ValueError):
        semester.weekly_plan(PAIR, start, due)


def test_all_or_none_for_invalid_schedule_and_idempotency_after_deadline(admin, monkeypatch):
    dates = semester.weekly_plan(PAIR, *WEEK)
    for bad in ({}, {PAIR[0]: WEEK}, dates | {"08-grid": WEEK}, dates | {PAIR[1]: WEEK},
                dates | {PAIR[1]: ("2032-03-11T15:00", "")}, dates | {PAIR[1]: None},
                dates | {PAIR[0]: ("2000-01-01T12:00", "2000-01-02T13:00")}):
        with pytest.raises(ValueError):
            semester.create(admin, COURSE, KEY, PAIR, schedule=bad)
        assert not admin.list_drafts(COURSE) and not used(admin)
    token = semester.create(admin, COURSE, KEY, PAIR, schedule=dates)
    first = semester.receipt(admin, COURSE, token)[0]
    updated = admin.update_draft(COURSE, first["draft_id"], 1, title="수정된 제목")
    original = semester.utc_iso
    monkeypatch.setattr(semester, "utc_iso", lambda value=None: original(value or "2032-03-13T10:00:00Z"))
    assert semester.create(admin, COURSE, KEY, PAIR[::-1], schedule=dates) == token
    for other in (None, dates | {PAIR[1]: ("2032-03-07T11:00", "2032-03-08T11:00")}):
        with pytest.raises(PlatformConflict):
            semester.create(admin, COURSE, KEY, PAIR, schedule=other)
    assert admin.get_draft(COURSE, first["draft_id"]) == updated
    assert len(admin.list_drafts(COURSE)) == 2


@pytest.fixture
def admin(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    monkeypatch.setattr(service.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    return service.AssignmentAdminService(
        state, paths, course_status=CourseAdminService(state).get_course,
        grading_runtime="docker", runner_image=IMAGE, languages=("python",))


def used(admin, course=COURSE):
    return [row["name"] for row in semester.choices(admin, course) if row["used"]]


def counts(admin):
    tables = ("drafts", "uploads", "create_requests", "events", "jobs")
    with admin.state._connection() as db:
        return {k: db.execute(f"SELECT count(*) FROM instructor_assignment_{k}").fetchone()[0] for k in tables}


def test_all_ten_create_complete_private_drafts_without_running_grader(admin):
    choices = semester.choices(admin, COURSE)
    assert len(choices) == 10 and not used(admin)
    assert all(set(row) == {"name", "topic", "title", "used"} for row in choices)
    token = semester.create(admin, COURSE, KEY, list(reversed(semester.STEPS)))
    assert used(admin) == list(semester.STEPS)
    rows = semester.receipt(admin, COURSE, token)
    assert len(rows) == 10 and len({r["draft_id"] for r in rows}) == 10
    for choice, row in zip(choices, rows, strict=True):
        draft = admin.get_draft(COURSE, row["draft_id"])
        assert row == dict(number=choice["name"][:2], title=choice["title"], draft_id=draft["draft_id"], published=None)
        assert draft["title"] == row["title"] and draft["language"] == "python"
        assert draft["visibility"] == "draft" and not draft["can_publish"]
        assert draft["published_assignment_id"] is draft["latest_check"] is None
        assert draft["opens_at"] is draft["due_at"] is None
        assert {item["role"] for item in draft["uploads"]} == {"starter", "solution", "negative"}
        assert len(draft["tests"]) == 5 and len(service.practice_examples(draft)) == 2
    assert counts(admin)["jobs"] == 0
    with admin.state._connection() as db:
        assert not db.execute("SELECT 1 FROM bundle_assignment_releases").fetchone()


def test_one_off_presets_are_recognized_but_a_matching_title_alone_is_not(admin):
    admin.create_python_workshop(COURSE, creation_key="a" * 32, preset="python-02-signal")
    admin.create_draft(COURSE, language="python", mode="direct", title=semester.public_lab("09-undo")["title"])
    assert used(admin) == ["02-signal"]
    assert not used(admin, OTHER)
    with pytest.raises(PlatformConflict):
        semester.create(admin, COURSE, KEY, PAIR)
    assert used(admin) == ["02-signal"]
    token = semester.create(admin, COURSE, KEY, ["09-undo"])
    assert len(semester.receipt(admin, COURSE, token)) == 1


def test_retry_keeps_edits_but_rejects_changed_selection_even_when_same_length(admin):
    token = semester.create(admin, COURSE, KEY, PAIR)
    first, _ = semester.receipt(admin, COURSE, token)
    edited = admin.update_draft(COURSE, first["draft_id"], 1, title="분반에서 변경한 제목")
    before = counts(admin)
    assert semester.create(admin, COURSE, KEY, PAIR[::-1]) == token
    assert semester.receipt(admin, COURSE, token)[0]["title"] == edited["title"]
    assert admin.get_draft(COURSE, first["draft_id"]) == edited
    for selection in [(PAIR[0], "10-summary"), ("01-studio",), (*PAIR, "10-summary")]:
        with pytest.raises(PlatformConflict):
            semester.create(admin, COURSE, KEY, selection)
    assert counts(admin) == before


def test_receipts_and_used_flags_are_course_scoped_even_with_same_creation_key(admin):
    first = semester.create(admin, COURSE, KEY, PAIR)
    assert semester.receipt(admin, OTHER, first) == [] and not used(admin, OTHER)
    second = semester.create(admin, OTHER, KEY, [PAIR[0]])
    assert used(admin, OTHER) == [PAIR[0]] and used(admin) == list(PAIR)
    other, = semester.receipt(admin, OTHER, second)
    assert other["draft_id"] not in {r["draft_id"] for r in semester.receipt(admin, COURSE, first)}
    for bogus in (None, 0, "*", KEY, first[:63], first + "\n", "?" * 64, "0" * 64):
        assert semester.receipt(admin, COURSE, bogus) == []


def test_deleted_draft_can_be_selected_anew_but_old_retry_never_recreates_it(admin):
    token = semester.create(admin, COURSE, KEY, PAIR)
    first, second = semester.receipt(admin, COURSE, token)
    admin.delete_draft(COURSE, first["draft_id"], 1)
    assert semester.receipt(admin, COURSE, token) == [second]
    assert used(admin) == [PAIR[1]]
    with pytest.raises(PlatformConflict):
        semester.create(admin, COURSE, KEY, PAIR)
    with pytest.raises(PlatformConflict):
        semester.create(admin, COURSE, KEY + "-new", PAIR)
    assert used(admin) == [PAIR[1]]
    new = semester.create(admin, COURSE, KEY + "-new", [PAIR[0]])
    assert semester.receipt(admin, COURSE, new)[0]["draft_id"] != first["draft_id"]
    assert semester.receipt(admin, COURSE, token) == [second]


def test_published_and_archived_are_used_until_release_is_deleted(admin):
    token = semester.create(admin, COURSE, KEY, [PAIR[0]])
    row, = semester.receipt(admin, COURSE, token)
    release = admin.state.register_bundle_assignment_release(
        assignment_id="basn_semester", course_key=COURSE, assignment_key="semester", release_id="v1",
        title=row["title"], runner_image=IMAGE, rubric_version="v1", max_score=100, result_policy="immediate",
        ready=True, starter_path="/not-read", starter_digest="a" * 64, starter_size_bytes=10,
        assessment_path="/not-read", assessment_digest="b" * 64)
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                   (release.assignment_id, row["draft_id"]))
    assert semester.receipt(admin, COURSE, token) == [row | {"published": release.assignment_id}]
    assert used(admin) == [PAIR[0]]
    admin.archive_release(COURSE, release.assignment_id)
    assert used(admin) == [PAIR[0]]
    with pytest.raises(PlatformConflict):
        semester.create(admin, COURSE, KEY + "-fresh", PAIR)
    admin.delete_release(COURSE, release.assignment_id)
    assert not semester.receipt(admin, COURSE, token) and not used(admin)
    with pytest.raises(PlatformConflict):
        semester.create(admin, COURSE, KEY, [PAIR[0]])
    semester.create(admin, COURSE, KEY + "-fresh", PAIR)
    assert used(admin) == list(PAIR)


def test_course_limit_rolls_back_whole_batch_and_retries_even_when_full(admin):
    # 99 unrelated drafts leave exactly one place. Failure on draft 100+1 must undo draft 100.
    last = None
    for _ in range(99):
        last = admin.create_draft(COURSE, title="기존 과제")
    before = counts(admin)
    with pytest.raises(PlatformConflict, match="한도"):
        semester.create(admin, COURSE, KEY, PAIR)
    assert counts(admin) == before and not used(admin)
    admin.delete_draft(COURSE, last["draft_id"], last["revision"])
    token = semester.create(admin, COURSE, KEY, PAIR)
    assert len(admin.list_drafts(COURSE)) == 100
    assert semester.create(admin, COURSE, KEY, PAIR) == token


def test_failure_after_last_upload_leaves_no_partial_drafts_or_receipts(admin, monkeypatch):
    insert = admin._insert_draft
    calls = []

    def failing(*args, **kwargs):
        insert(*args, **kwargs)
        calls.append(1)
        if len(calls) == len(PAIR):
            raise OSError("simulated storage failure")

    before = counts(admin)
    with monkeypatch.context() as patch:
        patch.setattr(admin, "_insert_draft", failing)
        with pytest.raises(OSError, match="simulated"):
            semester.create(admin, COURSE, KEY, PAIR)
    assert counts(admin) == before and not used(admin)
    assert len(semester.receipt(admin, COURSE, semester.create(admin, COURSE, KEY, PAIR))) == 2


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_retries_or_overlapping_selection_do_not_duplicate_drafts(admin, same_key):
    gate = Barrier(2)

    def submit(request):
        gate.wait(timeout=10)
        try:
            return semester.create(admin, COURSE, *request)
        except PlatformConflict:
            return None

    second = (KEY, PAIR[::-1]) if same_key else (KEY + "-other", (PAIR[1], "10-summary"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        tokens = list(pool.map(submit, [(KEY, PAIR), second]))
    assert tokens.count(None) == (0 if same_key else 1)
    assert len(set(tokens) - {None}) == 1
    assert used(admin) == list(PAIR if tokens[0] else second[1])
    assert len(admin.list_drafts(COURSE)) == 2
    assert counts(admin)["uploads"] == 6


def test_course_archived_after_initial_status_read_is_rechecked_under_write_lock(admin, monkeypatch):
    cached = admin.course_status(COURSE)
    CourseAdminService(admin.state).set_status(COURSE, "archived")
    with pytest.raises(PlatformConflict):
        semester.create(admin, COURSE, KEY, PAIR)
    monkeypatch.setattr(admin, "course_status", lambda _: cached)
    with pytest.raises(PlatformConflict):
        semester.create(admin, COURSE, KEY, PAIR)
    with pytest.raises(PlatformNotFound):
        semester.create(admin, "not-present", KEY, PAIR)
    assert not used(admin)


def test_unsupported_language_and_unisolated_server_create_nothing(admin):
    for options in ({}, dict(grading_runtime="docker", runner_image=IMAGE, languages=("c", "cpp"))):
        unavailable = service.AssignmentAdminService(admin.state, admin.paths, **options)
        with pytest.raises(service.AssignmentLanguageUnavailable):
            semester.create(unavailable, COURSE, KEY, PAIR)
    assert not any(counts(admin).values())


@pytest.mark.parametrize("key", [None, "", "short", KEY + ":*", "a" * 129])
def test_invalid_creation_key_rejected_before_writes(admin, key):
    with pytest.raises(ValueError):
        semester.create(admin, COURSE, key, PAIR)
    assert not any(counts(admin).values())


@pytest.mark.parametrize("selection", [None, [], "02-signal", ["../02-signal"], ["unknown"], [1],
                                       [PAIR[0]] * 2, list(semester.STEPS) + [PAIR[0]]])
def test_invalid_selection_rejected_before_writes(admin, selection):
    with pytest.raises(ValueError):
        semester.create(admin, COURSE, KEY, selection)
    assert not any(counts(admin).values())
