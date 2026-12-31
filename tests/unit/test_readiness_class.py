"""Exercise the class adapter offline. No installation, Docker, browser, or network requests."""
from concurrent.futures import Future
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("The Mac classroom trial needs POSIX.", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "tests/isolated"
old_path = sys.path[:]
try:
    sys.path.insert(0, str(HERE))
    import check_readiness_class as check
finally:
    sys.path[:] = old_path


def _example(edition="standard"):
    # In-memory fixture only. Its timings come from the former class; the
    # identity and readiness fields come from the fresh installation.
    row = json.loads((ROOT / f"docs/testing/assets/grade177/{edition}.json").read_bytes())
    fresh = json.loads((ROOT / f"docs/testing/assets/grade178/{edition}.json").read_bytes())
    for key in ("source_commit", "archive_sha256", "image", "source_files", "release_id", "wheel_sha256",
                "mfa", "privileged_status_denied", "teacher_scoped", "worker_card", "ttl_present",
                "python_validation", "external_certificate_warning"):
        row[key] = fresh[key]
    row["trial_sha256"] = "a" * 64
    row["overlap"] = dict(wave="second", checking_at_first_poll=True, receipts=80, ungraded=36,
                          validation="busy", passed_after_drain=True)
    return row


def test_real_installers_are_checked_without_installing(monkeypatch):
    folder = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not folder:
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the folder holding the reviewed ZIPs.")
    monkeypatch.setattr(check.previous, "run", lambda *_: pytest.fail("must not start a class"))
    media = Path(folder).resolve()
    source = check.checked(media)
    assert source["source_commit"] == "e0d6c0c18db4c14b065286a0d9cf7e67683846bb"
    for edition in check.EDITION:
        assert source["editions"][edition]["installer_sha256"] == _example(edition)["archive_sha256"]
        assert check.field.location(media).name == "candidate"
    assert check.previous.release.PROFILE.revision == check.field.PAIR.COMMITS[1]


@pytest.mark.parametrize("wrong", ["standard", "google", "commit", "missing"])
def test_release_rejects_old_or_incomplete_pair(monkeypatch, wrong):
    source = dict(source_commit=check.fresh.REVISION, editions={
        ed: dict(installer_sha256=_example(ed)["archive_sha256"]) for ed in check.EDITION})
    if wrong == "commit":
        source["source_commit"] = check.field.PAIR.COMMITS[1]
    elif wrong == "missing":
        del source["editions"]["google"]
    else:
        source["editions"][wrong]["installer_sha256"] = check.field.PAIR.INSTALLERS[wrong, 1]
    monkeypatch.setattr(check.field, "_check", lambda _: source)
    with pytest.raises(ValueError):
        check.checked(ROOT)


@pytest.mark.parametrize("edition", check.EDITION)
def test_only_correct_mac_install_matches(edition):
    row = _example(edition)
    assert check.validate(row, edition) == row
    with pytest.raises(ValueError):
        check.validate(row, "google" if edition == "standard" else "standard")
    row["archive_sha256"] = check.field.PAIR.INSTALLERS[edition, 1]
    with pytest.raises(ValueError):
        check.validate(row, edition)


@pytest.mark.parametrize("path,value", [
    ("overlap.checking_at_first_poll", 1), ("overlap.validation", "failed"),
    ("overlap.passed_after_drain", False), ("overlap.validation", "passed"), ("overlap.wave", "first"), ("overlap.receipts", 79),
    ("overlap.ungraded", 0), ("overlap.ungraded", 41), ("overlap.ungraded", True),
    ("overlap.student", "hidden"), ("first.replays", 0), ("second.replays", 8),
    ("setup_seconds.p95", False), ("second.receipt_seconds.max", 600), ("first.visible_seconds.max", -1),
    ("second.visible_seconds.path", "private"), ("first.receipt_seconds.max", float("inf")),
    ("trial_sha256", ""), ("production_approved", 0), ("hardware_seats", 40),
    ("scratch_removed", True), ("retained_empty_directories", 3), ("bytes", True),
    ("privileged_status_denied", False), ("teacher_scoped", False), ("python_validation", [100, 60]),
    ("verified_backup_receipts", 79), ("gradebook_students", 39), ("published", 79),
    ("exports", ["latest"]), ("routes", []), ("account", "private"),
])
def test_incomplete_or_nonaggregate_evidence_rejected(path, value):
    row = _example()
    parts = path.split(".")
    child = row
    for key in parts[:-1]:
        child = child[key]
    child[parts[-1]] = value
    with pytest.raises(ValueError):
        check.validate(row, "standard")


def test_only_rows_without_a_grading_result_in_this_assignment_are_counted():
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE bundle_submission_receipts(submission_id, student_id, assignment_id, course_key);
            CREATE TABLE bundle_submission_results(submission_id, student_id, result_id, published_at);
            INSERT INTO bundle_submission_receipts VALUES
                (1,10,'a','one'),(2,20,'a','one'),(3,30,'a','one'),(4,40,'b','one'),(5,50,'a','two');
            INSERT INTO bundle_submission_results VALUES (1,10,111,'published'), (2,20,222,NULL);
        """)
        store = SimpleNamespace(_connection=lambda: db)
        assert check._ungraded(store, SimpleNamespace(course="one", assignment="a")) == (3, 1)


@pytest.mark.parametrize("case", ["live", "busy", "still_busy", "missed", "done", "drained", "zero",
                                  "increasing", "missing", "partial"])
def test_observation_requires_real_time_intersection(monkeypatch, case):
    task = SimpleNamespace(course="one", assignment="a")
    section = (None, None, "", "one")
    ungraded = [(80, 0 if case == "zero" else 40),
                (80, {"drained": 0, "increasing": 41}.get(case, 33)),
                (80, int(case == "partial"))]
    if case in ("missing", "live"):
        ungraded.insert(0, (78, 38))
    future = Future()
    if case in ("missing", "done"):
        future.set_result(True)
    calls = []

    def probe(demo, section, last, sample=None):
        calls.append(last)
        if sample and case != "missed":
            sample(case != "busy")
            future.set_result("done")
        if case == "still_busy" or case == "busy" and sample:
            return "busy"
        return "passed"

    monkeypatch.setattr(check.time, "sleep", lambda _: None)
    monkeypatch.setattr(check, "_ungraded", lambda *_: ungraded.pop(0))
    monkeypatch.setattr(check, "_probe", probe)
    monkeypatch.setattr(check, "_ready", lambda *_: "retry")
    app = SimpleNamespace(log={})
    if case in ("live", "busy"):
        assert check._observe(app, None, section, None, task, future, "last") == "done"
        assert app.log["overlap"] == dict(wave="second", receipts=80, checking_at_first_poll=case == "live",
                                           ungraded=33, validation="busy" if case == "busy" else "passed",
                                           passed_after_drain=case == "busy")
        assert calls == (["last", "retry"] if case == "busy" else ["last"])
    else:
        with pytest.raises(ValueError):
            check._observe(app, None, section, None, task, future, "last")
        assert app.log == {}


@pytest.mark.parametrize("case", ["busy", "passed", "stale", "earlier", "error", "rejected", "other_warning"])
def test_real_status_is_required_and_only_the_busy_warning_is_recoverable(monkeypatch, case):
    busy = dict(state="warning", summary="채점이나 과제 검증이 진행 중이어서 Python 예제 점검을 시작하지 못했습니다.",
                actions=["동시 채점에 여유가 생기면 ‘Python 3.12 예제 채점 포함’을 선택해 다시 시도하세요."])
    validation = {"passed": dict(state="ok", summary="정답 100점, 오답 0점"),
                  "error": dict(busy, state="error"), "other_warning": dict(busy, summary="other")}.get(case, busy)
    checks = [dict(id=name, state="ok") for name in ("workers", "next", "portal", "exports")]
    checks += [dict(id="external", state="warning", summary="14일 이내"), dict(id="validation", **validation)]
    status = dict(checking=False, checked_at="before" if case == "earlier" else "after",
                  checks=checks, stale=case == "stale")
    reports = [dict(checking=True), status]

    def request(path, **kwargs):
        if path == check.fresh.STATUS:
            assert kwargs == dict(form=dict(csrf="token", python_check="yes"), expected=(303,))
            return "/instructor/operations#" + ("readiness-not-started" if case == "rejected" else "classroom-readiness")
        if path == check.fresh.STATUS + "/status":
            return reports.pop(0)
        assert path == "/instructor/operations"
        return b""

    samples = []
    section = (SimpleNamespace(request=request), None, "", "one")
    monkeypatch.setattr(check.fresh, "_notice", lambda *_: "확인 필요 외부 접속·제출 경로")
    monkeypatch.setattr(check.time, "sleep", lambda *_: None)
    args = ({"field": lambda *_: "token"}, section, "before", samples.append)
    if case in ("busy", "passed"):
        assert check._probe(*args) == case and samples == [True] and not reports
    else:
        with pytest.raises(ValueError):
            check._probe(*args)


def _fixture(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    monkeypatch.setattr(check.trial, "LAB_ROOT", tmp_path)
    home = tmp_path / "aglab.12345678"
    for name in (home, tmp_path / "offline", tmp_path / "media"):
        name.mkdir(mode=0o700)
    args = SimpleNamespace(operator="standard", output=home / "test",
                           media=tmp_path / "media", offline=tmp_path / "offline")
    monkeypatch.setattr(check, "_stamp", lambda args: "a" * 64)
    return args


def _write(folder, *, removed):
    folder.mkdir(mode=0o700)
    row = _example()
    if removed:
        row["scratch_removed"] = True
        del row["retained_empty_directories"]
    else:
        (folder / "work-abc_1234/server/data/workspaces").mkdir(parents=True)
    (folder / "summary.json").write_bytes(check._encoded(row))
    for name in ("scratch_removed", "retained_empty_directories"):
        row.pop(name, None)
    (folder / "verified.json").write_bytes(check._encoded(row))


@pytest.mark.parametrize("removed", [True, False])
def test_only_valid_success_reused_with_no_installation(tmp_path, monkeypatch, removed):
    args = _fixture(tmp_path, monkeypatch)
    _write(args.output, removed=removed)
    monkeypatch.setattr(check, "_private", lambda *_: pytest.fail("tried to start a new trial"))
    check.run(args)
    monkeypatch.setattr(check, "_stamp", lambda _: "b" * 64)
    with pytest.raises(ValueError):
        check.run(args)


@pytest.mark.parametrize("bad", ["mismatch", "partial", "link", "residual", "extra"])
def test_invalid_existing_path_never_overwritten(tmp_path, monkeypatch, bad):
    args = _fixture(tmp_path, monkeypatch)
    _write(args.output, removed=False)
    file = args.output / "verified.json"
    if bad == "mismatch":
        file.write_text("{}")
    elif bad == "partial":
        file.unlink()
    elif bad == "link":
        file.unlink()
        file.symlink_to(args.output / "summary.json")
    elif bad == "residual":
        (args.output / "work-abc_1234/server/data/workspaces/untouched").write_text("preserve")
    else:
        (args.output / "other").touch()
    before = list(args.output.rglob("*"))
    monkeypatch.setattr(check, "_private", lambda *_: pytest.fail("tried to start a new trial"))
    with pytest.raises((ValueError, FileNotFoundError)):
        check.run(args)
    assert list(args.output.rglob("*")) == before


def test_private_class_hooks_only_observe_second_wave_and_join_it(monkeypatch):
    from threading import Event, current_thread

    original = check.previous.gradebook_class_load
    hooks = original._course, original._wave
    worker_started, checked = Event(), Event()
    main_thread = current_thread()
    app, demo = SimpleNamespace(log={}), {"field": object()}
    teacher, supervisor, state = object(), object(), object()
    section = (supervisor, teacher, "base", "one")
    order = []

    def _wave(admin, task, *, second):
        order.append(second)
        if second:
            worker_started.set()
            assert current_thread() is not main_thread and checked.wait(3)
        else:
            assert current_thread() is main_thread
        return second

    def _observe(running, browser, opened, db, task, future, last):
        assert worker_started.wait(3) and not future.done()
        assert (running, browser, opened, db, task) == (app, demo, section, state, "assignment")
        assert last == "before"
        checked.set()
        return future.result(timeout=3)

    def _private(module, pin):
        private = real_private(module, pin)
        assert module is original and private is not module

        def exercise(*args):
            assert private._course(*args) == (teacher, "base", "one")
            for second in (False, True):
                assert private._wave(SimpleNamespace(state=state), "assignment", second=second) is second

        private._wave, private.exercise = _wave, exercise
        return private

    real_private = check._private
    monkeypatch.setattr(check, "_private", _private)
    monkeypatch.setattr(check.fresh, "_section", lambda *args: section)
    monkeypatch.setattr(check.fresh, "_check", lambda *args: None)
    monkeypatch.setattr(check, "_ready", lambda *_: "before")
    monkeypatch.setattr(check.previous.kit, "_check_results_settings", lambda *args: None)
    monkeypatch.setattr(check, "_observe", _observe)
    check._exercise(app, demo, "owner", "faculty")
    assert order == [False, True] and hooks == (original._course, original._wave)
