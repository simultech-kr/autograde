"""Verify a stopped, synthetic 40-seat class after a same-host replacement."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
from types import SimpleNamespace

import check_rubric_installation as kit
from gradebook_class_load import _guard
import institution_capacity as ide
from institution_capacity_export import verify_exports
from institution_web_capacity import WebSeat
from mixed_class import _result
from restore_class import _download, _replace


def _restore(app, archive):
    # Observe the actual handoff, including the refusal and offline checks in
    # _replace. Do not change the installation or the other rehearsal drivers.
    observed = []

    def invoke(verb, *args, **kwargs):
        reply = app.invoke(verb, *args, **kwargs)
        if verb in ("verify-backup", "rehearse-restore"):
            checks = reply["checks"]
            assert checks["submission_receipts"] == 80 and checks["report_revisions"] == 6
            if verb == "rehearse-restore":
                assert checks["report_history_compared"] is True
            observed.append(verb)
        return reply

    previous = app.stage / "previous"
    original = app.stage / "offline"
    assert not any(os.path.lexists(path) for path in (previous, original, app.stage / "rehearsal.html"))
    initial = app.root.lstat()
    probe = SimpleNamespace(stage=app.stage, root=app.root, source=app.source, env=app.env,
                            release=app.release, python=app.python, vault=app.vault, invoke=invoke)
    _replace(probe, archive, 80)
    assert observed == ["verify-backup", "rehearse-restore"]
    # Mac cleanup recognizes only server/ and previous/ as grading mounts.
    assert os.path.samestat(initial, original.lstat()) and not os.path.lexists(previous)
    original.rename(previous)
    assert os.path.samestat(initial, previous.lstat())


def _students(app, demo, task, pins, roster, seats, publications):
    course = "/student/api/course/" + task.course
    scope = course + "/assignments/" + task.assignment
    keys = list(pins)

    def confirm(index, key, old):
        assert "result" not in old.portal.request(scope, expected=(401, 403))
        if isinstance(old, ide.Seat):
            old.client.request("/v1/accepted-assignments", expected=(401,))
        portal, csrf = ide._login(demo, app.web, key, pins[key])
        seat = WebSeat(portal, csrf, scope, "", "")
        prior, latest = roster[key]
        _result(task, seat, key, index, latest, prior)
        _download(seat, task, prior)
        _download(seat, task, latest)
        _download(seat, task, roster[keys[(index + 1) % len(keys)]][0], denied=True)
        view = portal.request(course)["result"]
        assert view["student_key"] == key and view["course"]["course_key"] == task.course
        assert view["gradebook"] == publications[key] and view["gradebook"]["version"] == 1
        assert view["gradebook"]["items"] == [dict(key="column_3", label="총점", value=latest[1])]
        ide._logout_portal(seat)

    # The source endpoint admits two simultaneous archive writers.
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(confirm, range(len(keys)), keys, seats))


def replace(app, demo, task, pins, roster, seats, teacher, password, reports, publications):
    """Preserve the original tree until both the new HTTPS class and second backup agree."""
    _guard(app)
    assert app.invoke("status")["running"] is False
    assert len(seats) == len(pins) == 40 and list(pins) == list(roster)
    assert set(pins) == set(publications) and all(len(records) == 2 for records in roster.values())
    web_users = {key for key, seat in zip(pins, seats, strict=True) if isinstance(seat, WebSeat)}
    assert len(web_users) == sum(isinstance(seat, ide.Seat) for seat in seats) == 20
    archive = app.backup(0, receipts=80)
    _restore(app, archive)
    fresh = kit._assignment_admin(app.root, app.log["image"])
    with app.serving():
        teacher.request("/instructor/api/v1/bootstrap", expected=(401,))
        _students(app, demo, task, pins, roster, seats, publications)
        instructor, _ = kit._login(demo, app.web, "faculty", password)
        ide._reconcile(fresh.state, task, roster, web_users=web_users)
        verify_exports(instructor, task.course, task.assignment, roster)
        reports.review(instructor)
    replacement = app.backup(0, receipts=80)
    assert replacement[0] != archive[0] and sha256(archive[0].read_bytes()).hexdigest() == archive[-1]
    assert app.invoke("verify-backup", *replacement, ops=True)["checks"]["report_revisions"] == 6
    app.log["replacement_restore"] = True
    print("Restored 80 submissions, 40 gradebook views and six report revisions", flush=True)
