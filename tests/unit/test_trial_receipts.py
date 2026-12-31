"""Mac guide evidence from real synthetic SQLite receipts and signed semester downloads."""
from datetime import timedelta
from pathlib import Path
import sys
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit

import pytest

from autograde import instructor_semester_web as semester
from autograde.platform_auth import sign_browser_value
from autograde.platform_state import utc_iso
from autograde.semester_results import semester_report
from test_bundle_platform_state import COURSE, NOW
from test_instructor_submission_downloads import downloads

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial.trial_receipts import ReceiptPairs
finally:
    sys.path.pop(0)


ASSIGNMENT = "bundle_asn_01"
COOKIES = {"session": "private-session"}
BASE = f"https://127.0.0.1:18081/courses/{COURSE}/instructor"
CSV, ZIP = "grades.csv", "submissions.zip"
SNAPSHOT = NOW + timedelta(days=2)


@pytest.fixture
def desk(downloads, tmp_path, monkeypatch):
    service, submit, fixture = downloads
    state = service.state
    with state._write() as db:
        db.execute("""INSERT INTO admin_courses(course_key,code,status,created_at,updated_at)
                      VALUES(?,?,'active',?,?)""", (COURSE, "cse101", NOW.isoformat(), NOW.isoformat()))
    monkeypatch.setattr("autograde.semester_results.utc_iso", lambda: utc_iso(SNAPSHOT))
    course = dict(course_key=COURSE, status="active")
    ui = SimpleNamespace(secret=b"e" * 32, principal=SimpleNamespace(role="instructor"),
                         assignments=SimpleNamespace(state=state, paths=SimpleNamespace(cache=tmp_path)),
                         bundle_store=service.store, _base=lambda c: urlsplit(BASE).path)
    calls = []

    def request(method, path, query, cookies):
        assert method == "GET" and path.startswith(ui._base(course) + "/semester-results/")
        calls.append(path)
        if cookies != COOKIES:
            raise ValueError("private teacher error")
        return semester.request(ui, method, course, path.removeprefix(ui._base(course) + "/"), query,
                                reauthorize=lambda: course)

    room = dict(base=BASE, course=COURSE, instructor=SimpleNamespace(request=request))
    pairs = ReceiptPairs()
    key = fixture.student.student_key

    def publish(points=10, code=b"print('synthetic answer')\n", filename="main.py", *,
                published_at=NOW + timedelta(minutes=4)):
        sid, artifact = submit({filename: code})
        state.transition_bundle_submission(sid, "queued", at=NOW + timedelta(minutes=1))
        state.transition_bundle_submission(sid, "running", at=NOW + timedelta(minutes=2))
        state.record_bundle_graded_result(sid, result_id="result-" + sid, score=points, max_score=10,
                                          at=NOW + timedelta(minutes=3))
        state.publish_bundle_result(sid, at=published_at)
        return sid, artifact

    def preview(policy="latest", **extra):
        report = semester_report(state, COURSE, policy=policy)
        ticket = sign_browser_value(ui.secret, semester._PURPOSE,
            {k: report[k] for k in ("course_key", "policy", "snapshot_id", "as_of")}, lifetime_seconds=3600)
        return dict(policy=policy, snapshot=ticket, scope="all") | extra

    def download(name, query):
        path = tmp_path / f"download-{len(calls)}-{name}"
        url = BASE + "/semester-results/" + name + "?" + urlencode(query)
        response = request("GET", urlsplit(url).path, query, COOKIES)
        assert response.status == 200
        path.write_bytes(response.body if name == CSV else response.path.read_bytes())
        return url, path

    def remember(query, names=(CSV, ZIP)):
        saved = {}
        for name in names:
            url, path = download(name, query)
            count = len(calls)
            pairs.observe(room, COOKIES, url, path)
            assert len(calls) == count
            saved[name] = path
        return saved

    def matched(sid, assignment=ASSIGNMENT, student=key, cookies=COOKIES):
        return pairs.matched(room, cookies, assignment, student, sid)

    return SimpleNamespace(publish=publish, preview=preview, remember=remember, matched=matched, download=download,
                           pairs=pairs, room=room, ui=ui, calls=calls, student_id=fixture.student.id)


def test_each_policy_proves_only_its_selected_receipt_even_with_identical_code(desk):
    high, _ = desk.publish()
    last, _ = desk.publish(0)
    desk.remember(desk.preview("best"), (ZIP, CSV))
    query = desk.preview()
    desk.remember(query, (CSV,))
    assert desk.matched(high) == ("best",)
    assert desk.matched(last) == ()
    desk.remember(dict(reversed(list(query.items()))), (ZIP,))
    assert desk.matched(last) == ("latest",)
    assert desk.matched(high) == ("best",)
    assert desk.matched(last, student="another") == desk.matched(last, assignment="other") == ()
    assert desk.matched("") == ()
    assert "private-session" not in repr(vars(desk.pairs))
    assert "synthetic answer" not in repr(vars(desk.pairs))


@pytest.mark.parametrize("delta,expected", [(0, ("latest", "best")), (1, ())])
def test_only_scores_published_by_the_snapshot_are_receipts(desk, delta, expected):
    sid, _ = desk.publish(published_at=SNAPSHOT + timedelta(microseconds=delta))
    desk.remember(desk.preview("best"))
    desk.remember(desk.preview("latest"))
    assert desk.matched(sid) == expected


def test_rechecks_session_role_and_live_snapshot_before_every_match(desk):
    sid, _ = desk.publish()
    desk.remember(desk.preview("best"))
    desk.remember(desk.preview())
    assert desk.matched(sid) == ("latest", "best")
    assert desk.matched(sid, cookies={"session": "expired"}) == ()
    assert desk.matched(sid, cookies={}) == ()
    desk.ui.principal.role = "assistant"
    assert desk.matched(sid) == ()
    desk.ui.principal.role = "instructor"
    assert desk.matched(sid) == ("latest", "best")
    desk.publish(6)
    assert desk.matched(sid) == ()  # even the best preview must be refreshed


def test_student_and_page_exports_do_not_count_even_when_they_cover_the_same_roster(desk):
    sid, _ = desk.publish()
    query = desk.preview()
    desk.remember(query, (CSV,))
    desk.remember(query | dict(scope="student", student=str(desk.student_id)))
    desk.remember(query | dict(scope="page", page="1", q=""))
    before = len(desk.calls)
    assert desk.matched(sid) == ()
    assert len(desk.calls) == before
    desk.remember(query, (ZIP,))
    assert desk.matched(sid) == ("latest",)


def test_url_and_selection_are_verified_and_snapshots_never_mix(desk):
    sid, _ = desk.publish()
    query = desk.preview()
    desk.remember(query, (CSV,))
    url, path = desk.download(ZIP, query)
    before = len(desk.calls)
    for bad in (url.replace("127.0.0.1", "external.invalid"), url.replace(COURSE, "other"),
                url + "&policy=latest", url.replace("/submissions.zip", "/other.zip"),
                url.replace("snapshot=", "snapshot=another")):
        desk.pairs.observe(desk.room, COOKIES, bad, path)
    assert desk.matched(sid) == ()
    assert len(desk.calls) == before
    # Even authentic file bytes must not bypass the selection signature.
    for name in (CSV, ZIP):
        url, path = desk.download(name, query)
        desk.pairs.observe(desk.room, COOKIES, url + "&selection=forged", path)
    assert desk.matched(sid) == ()


@pytest.mark.parametrize("change", ["edit", "replace", "link", "remove", "server", "wrong-csv", "wrong-zip"])
def test_missing_or_substituted_evidence_is_never_accepted(desk, change, tmp_path):
    if change == "wrong-csv":
        # Different policies may produce byte-identical score-only sheets.
        desk.publish(10)
    sid, artifact = desk.publish(6)
    query = desk.preview()
    saved = desk.remember(query)
    assert desk.matched(sid) == ("latest",)
    path = saved[CSV] if change == "edit" else saved[ZIP]
    if change == "edit":
        path.write_bytes(path.read_bytes().replace(b"s001", b"s002"))
    elif change in ("replace", "link"):
        copy = tmp_path / "other"
        copy.write_bytes(path.read_bytes())
        path.unlink()
        if change == "link":
            path.symlink_to(copy)
        else:
            copy.rename(path)
    elif change == "remove":
        path.unlink()
    elif change == "server":
        artifact.path.parent.chmod(0o700)
        artifact.path.unlink()
    else:
        name = CSV if change == "wrong-csv" else ZIP
        url, alternative = desk.download(name, desk.preview("best"))
        desk.pairs.observe(desk.room, COOKIES, url.split("?")[0]
                           + "?" + urlencode(query), alternative)
    assert desk.matched(sid) == ()


def test_original_main_py_must_exist_in_the_selected_students_folder(desk):
    sid, _ = desk.publish(filename="other/main.py")
    desk.remember(desk.preview())
    assert desk.matched(sid) == ()


def test_signed_assignment_selection_must_be_identical_for_both_files(desk):
    sid, _ = desk.publish()
    query = desk.preview()
    report = semester_report(desk.ui.assignments.state, COURSE)
    selection = semester._Selection(desk.ui, report, query)
    token = sign_browser_value(desk.ui.secret, semester._SELECTION_PURPOSE,
                               dict(catalog=selection.catalog, mask="1", page=1), lifetime_seconds=3600)
    desk.remember(query, (ZIP,))
    desk.remember(query | {"selection": token}, (CSV,))
    assert desk.matched(sid) == ()
    desk.remember(query | {"selection": token}, (ZIP,))
    assert desk.matched(sid) == ("latest",)


def test_preview_retention_is_bounded_and_observing_links_does_not_query_the_server(desk):
    sid, _ = desk.publish()
    query = desk.preview()
    desk.remember(query)
    url, path = desk.download(CSV, query)
    before = len(desk.calls)
    for n in range(40):
        desk.pairs.observe(desk.room, COOKIES, url.replace("snapshot=", f"snapshot={n}-"), path)
    assert desk.matched(sid) == ()
    assert len(desk.calls) == before
