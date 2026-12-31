"""The optional cohort check must fail closed without contacting a classroom."""
from functools import partial
import io
import json
from pathlib import Path
import re
import threading
from types import SimpleNamespace
import zipfile

import pytest


@pytest.fixture
def web(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "isolated"))
    import institution_web_capacity
    return institution_web_capacity


def field(page, name):
    return re.search(f'name="{name}" value="([^"]+)"', page.decode())[1]


def metadata(note):
    return {k: note[k] for k in ("revision", "updated_at", "acknowledged_at")}


class Classroom:
    """Independent simulated transports, one session per student and a single instructor."""
    trial = SimpleNamespace(course="py101", assignment="fees")
    detail = "/courses/py101/instructor/submissions/"
    scope = "/student/api/course/py101/assignments/fees"

    def __init__(self, web, fault=None):
        self.web = web
        self.fault = fault
        self.notes = {}
        self.roster = {f"seat{i}": [(f"bsub_first_{i}", 60, f"digest{i}", b"source")] for i in range(20)}
        self.owners = {r[0][0]: student for student, r in self.roster.items()}
        self.gate = threading.Barrier(len(self.roster), timeout=5)
        self.seats = [
            web.WebSeat(SimpleNamespace(request=partial(self.request, key)), "login", self.scope, key + "-csrf", "v")
            for key in self.roster]
        self.teacher = SimpleNamespace(request=self.review)
        self.denials = []
        self.replays = []

    def review(self, path, *, form=None, expected=(200,)):
        if path.endswith("/downloads/practice.zip"):
            return b"practice"
        if path.endswith("/assignments/fees"):
            return "전체 제출 21명 · IDE 수락 1명 · 접수 42건".encode()
        if path.startswith("/instructor/api/v1/courses/py101/results?"):
            assert "status=guidance_pending" in path and "assignment_id=fees" in path
            rows = [dict(student_key=self.owners[sid], submission_id=sid, instructor_guidance=metadata(note))
                    for sid, note in self.notes.items() if not note["acknowledged_at"]]
            if self.fault == "pending-leak":
                rows[0]["body"] = next(iter(self.notes.values()))["message"]
            return dict(rows=rows, total=len(rows))
        assert path.startswith(self.detail)
        sid = path.removeprefix(self.detail).removesuffix("/guidance")
        note = self.notes.get(sid, {})
        revision = note.get("revision", 0)
        if form is not None:
            assert expected == (303,) and path == self.detail + sid + "/guidance"
            assert form == dict(submission_id=sid, revision=str(revision), csrf="csrf-" + sid,
                                action="publish", message=form["message"])
            self.notes[sid] = dict(version=1, revision=revision + 1, message=form["message"],
                                   acknowledged_at=None, updated_at="2026-01-01T01:00:00Z")
            return self.detail + sid + "#submission-guidance"
        assert path == self.detail + sid
        if note.get("acknowledged_at"):
            return (f'<p class="guidance-message">{note["message"]}</p>'
                    f'학생 확인 <time datetime="{note["acknowledged_at"]}"></time>').encode()
        owner = "wrong" if self.fault == "form-owner" else self.owners[sid]
        return (f'<form action="{path}/guidance" data-form-kind="guidance">'
                f'<input name="csrf" value="csrf-{sid}"><input name="submission_id" value="{sid}">'
                f'<input name="action" value="publish"><input name="revision" value="{revision}">'
                f'<strong>{owner} · 요금</strong></form>').encode()

    def request(self, student, path, *, form=None, expected=(200,)):
        prior, *later = self.roster[student]
        if path == self.scope:
            latest = dict(submission_id=later[0][0])
            earlier = dict(submission_id=prior[0], instructor_guidance=metadata(self.notes[prior[0]]))
            if self.fault == "history":
                earlier["instructor_guidance"]["acknowledged_at"] = None
            assignment = dict(assignment_id="fees", practice_zip=True, web_submission_revision="a" * 64)
            overview = dict(latest=[latest], history=[latest, earlier], assignments=[assignment])
            return dict(result=dict(overview=overview, course=dict(course_key="py101"), student_key=student,
                                    assignment_scope="fees", csrf=student + "-csrf"))
        sid = path.removeprefix("/student/api/course/py101/submissions/").removesuffix("/guidance/acknowledge")
        if form is not None:
            assert path.endswith("/guidance/acknowledge") and form["csrf"] == student + "-csrf"
        note = self.notes.get(sid)
        if self.owners[sid] != student or (form and int(form["revision"]) != note["revision"]):
            stale = self.owners[sid] == student
            assert expected == ((409,) if stale else (404,))
            code = "guidance_changed" if stale else ("guidance_unavailable" if form else "result_not_available")
            self.denials.append(code)
            return dict(error=dict(code=code, message=note["message"] if self.fault == code else "denied"))
        assert expected == (200,)
        response = dict(student_key=student, course_key="py101", assignment_id="fees", submission_id=sid)
        if form:
            if note["acknowledged_at"] is None:
                # A serial implementation cannot pass this gate.
                self.gate.wait()
                note["acknowledged_at"] = "2026-01-01T01:01:00Z"
            else:
                self.replays.append(sid)
                if self.fault == "replay":
                    note["acknowledged_at"] = "2026-01-01T01:02:00Z"
        else:
            record = prior if sid == prior[0] else later[0]
            response["feedback_available"] = True
            response["result"] = dict(submission_id=sid, score=record[1], source_sha256=record[2])
            if self.fault == "new-note" and sid != prior[0]:
                note = self.notes[prior[0]]
        if note:
            response["instructor_guidance"] = note.copy()
        return dict(result=response)

    def confirm(self):
        return self.web._guidance_wave(dict(field=field), self.teacher, self.seats, self.trial, self.roster)

    def resubmit(self, confirmed):
        self.second_wave()
        return self.web._retained_guidance(self.teacher, self.seats, self.trial, self.roster, confirmed)

    def second_wave(self):
        for student, records in self.roster.items():
            sid = "bsub_second_" + student
            records.append((sid, 100, "revised-" + student, b"revised"))
            self.owners[sid] = student


def test_concurrent_confirmations_report_only_counts_and_retain_exact_receipt(web, capsys):
    school = Classroom(web)
    confirmed = school.confirm()
    assert school.denials == ["guidance_changed", "result_not_available", "guidance_unavailable"]
    assert school.replays == ["bsub_first_0"]
    assert len({note["message"] for note in confirmed.values()}) == 20
    assert school.resubmit(confirmed) == dict(messages=20, acknowledged=20, retained=20,
                                              other_student_denied=1, stale_denied=1, replay_verified=1)
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("fault", ["form-owner", "guidance_changed", "result_not_available",
                                   "guidance_unavailable", "pending-leak", "replay"])
def test_invalid_recipient_private_text_or_non_idempotent_reply_cannot_pass(web, fault):
    with pytest.raises(AssertionError):
        Classroom(web, fault).confirm()


@pytest.mark.parametrize("fault", ["history", "new-note", "old-comment", "old-time"])
def test_resubmission_cannot_erase_move_or_rewrite_acknowledged_feedback(web, fault):
    school = Classroom(web, fault)
    confirmed = school.confirm()
    if fault == "old-comment":
        school.notes["bsub_first_9"]["message"] = school.notes["bsub_first_2"]["message"]
    if fault == "old-time":
        school.notes["bsub_first_9"]["acknowledged_at"] = "2026-01-01T03:00:00Z"
    with pytest.raises(AssertionError):
        school.resubmit(confirmed)


@pytest.mark.parametrize("name", ["grades.csv", "manifest.json", "students/seat/main.py"])
def test_scans_actual_csv_and_compressed_exports_without_extra_downloads(web, name):
    data = {}
    calls = []

    def request(path):
        calls.append(path)
        return data[path]

    reader = web._PrivateExports(SimpleNamespace(server=object(), request=request))
    for text in ("safe", web._PRIVATE + "never-report-this"):
        data["/grades.csv?policy=best"] = text.encode()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(name, json.dumps(dict(text=text)))
        data["/submissions.zip?policy=latest"] = buf.getvalue()
        for path in data:
            if text == "safe":
                assert reader.request(path) == data[path]
            else:
                with pytest.raises(AssertionError):
                    reader.request(path)
    assert calls == list(data) * 2


def test_guidance_cannot_run_against_existing_installation(web, tmp_path):
    admin = SimpleNamespace(paths=SimpleNamespace(root=tmp_path / "server/data"))
    with pytest.raises(ValueError, match="fresh loopback"):
        web.exercise_web_capacity({}, None, None, None, admin, None, None, 20, None, check_guidance=True)


@pytest.mark.parametrize("elapsed", [209.99, 210])
@pytest.mark.parametrize("enabled", [False, True])
def test_optional_probe_and_marker_order_preserve_existing_cohort_metrics(web, monkeypatch, capsys, tmp_path, enabled, elapsed):
    school = Classroom(web)
    server = SimpleNamespace(public_base_url="https://127.0.0.1:18081")
    api = SimpleNamespace(public_base_url="https://127.0.0.1:18080")
    admin = SimpleNamespace(paths=SimpleNamespace(root=tmp_path / "ag-setup-qa/server/data"),
                            grading_runtime="docker", state=None)
    trial = SimpleNamespace(**vars(school.trial), pin="private", first="first", final="final",
                            first_digest="digest1", final_digest="digest2")
    teacher = SimpleNamespace(server=server, request=school.review)
    for seat in school.seats:
        seat.portal.retries_busy = seat.portal.retries_429 = 0
    timing = dict(p95=1, max=2)
    ticks = iter([50, 50 + elapsed])
    monkeypatch.setattr(web, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    renewals = []

    def renew(seats, pins, selected, roster):
        assert seats is school.seats and pins is school.roster and selected is trial
        assert all(len(history) == 1 for history in roster.values())
        renewals.append(len(seats))
    monkeypatch.setattr(web, "_renew_class", renew)

    def wave(_admin, _trial, seats, roster, sources, second, **kwargs):
        if second:
            school.second_wave()
        else:
            roster.update(school.roster)
        return timing, timing, timing

    def ignore(*args, **kwargs):
        pass

    monkeypatch.setattr(web, "_setup_seats", lambda *args: (school.seats, timing))
    monkeypatch.setattr(web, "_roster", lambda *args: school.roster)
    monkeypatch.setattr(web, "_practice", lambda *args: timing)
    monkeypatch.setattr(web, "_wave", wave)
    for action in ("_enroll", "_grant", "_web_only", "_reconcile", "_logout_portal", "verify_exports"):
        monkeypatch.setattr(web, action, ignore)
    code = Path(__file__).resolve().parents[2] / "src/autograde/workshops/python_bicycle/instructor"
    options = dict(check_guidance=True) if enabled else {}
    metrics = web.exercise_web_capacity(dict(field=field), teacher, server, api, admin, trial, code, 20, ignore,
                                        **options)
    assert metrics["submissions"] == 40 and metrics["verified_logouts"] == 20 and "guidance" not in metrics
    assert list(metrics["retry_stages"]) == ["login", "practice", "first", "final", "export", "logout"]
    lines = capsys.readouterr().out.splitlines()
    assert all(s not in str(lines) + json.dumps(metrics) for s in ("seat0", "bsub_", "private", "csrf"))
    stages = [line.split()[-1] for line in lines if line.startswith("WEB_CLASS_STAGE ")]
    middle = ["first", "guidance", "final", "guidance"] if enabled else ["first", "final"]
    if elapsed >= 210:
        middle.insert(middle.index("final"), "renewed")
    assert renewals == ([20] if elapsed >= 210 else [])
    assert stages == ["enroll", "login", "practice", *middle, "export", "logout"]
    if enabled:
        marker, = [line for line in lines if line.startswith("WEB_GUIDANCE_METRICS ")]
        assert lines.index(marker) + 1 == lines.index("WEB_CLASS_STAGE export")
        assert json.loads(marker.split(" ", 1)[1]) == dict(messages=20, acknowledged=20, retained=20,
                                                         other_student_denied=1, stale_denied=1, replay_verified=1)
    else:
        assert not school.notes and len(lines) == len(stages)


@pytest.mark.parametrize("fault", [None, "student", "cookie", "csrf", "course", "revision", "score", "digest", "receipt"])
def test_recheck_before_resubmission_requires_rotated_session_and_original_result(web, fault, capsys):
    trial = SimpleNamespace(course="lab", assignment="fees")
    history = {"member": [("prior", 60, "version", b"private")]}
    calls = []

    def request(path, *, form=None):
        calls.append(path)
        if path == "/student/api/login":
            assert form == dict(student_key="member", password="secret", csrf="old")
            if fault != "cookie":
                browser.cookie = "new-session"
            return {"result": dict(student=dict(student_key="other" if fault == "student" else "member", verified=True),
                                   csrf="old" if fault == "csrf" else "new")}
        assert path == "/course" and form is None
        latest = dict(submission_id="other" if fault == "receipt" else "prior",
                      score=100 if fault == "score" else 60, code_version="other" if fault == "digest" else "version")
        item = dict(assignment_id="fees", practice_zip=True, web_submission_revision=("b" if fault == "revision" else "a")*64)
        return {"result": dict(student_key="member", course={"course_key":"lab"}, assignment_scope="fees",
                               overview=dict(assignments=[item], latest=[latest]),
                               csrf="old-course" if fault == "course" else "new-course")}

    browser = SimpleNamespace(cookie="old-session", request=request)
    seat = web.WebSeat(browser, "old", "/course", "old-course", "a"*64)
    if fault:
        with pytest.raises(AssertionError):
            web._renew_class([seat], {"member":"secret"}, trial, history)
        assert (seat.csrf, seat.course_csrf) == ("old", "old-course")
    else:
        web._renew_class([seat], {"member":"secret"}, trial, history)
        assert (seat.csrf, seat.course_csrf) == ("new", "new-course")
        assert calls == ["/student/api/login", "/course"]
    assert calls.count("/student/api/login") == 1
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("second", [False, True])
@pytest.mark.parametrize("fault,marker", [
    ("queued", "visibility_timeout"), ("running", "visibility_timeout"),
    ("graded", "visibility_timeout"), ("infra_failed", "interrupted"),
    ("assessment_failed", "interrupted"), ("network", None), ("wrong_submission", None),
])
def test_web_receipt_diagnostic_never_reports_a_student_identifier(web, monkeypatch, capsys, second, fault, marker):
    import itertools

    key = "student-private"
    seat = web.WebSeat(None, "login-private", "/course", "csrf-private", "revision")
    roster = {key: [("prior", 60, "before", b"source")] if second else []}
    reply = dict(student_key=key, course_key="py101", assignment_id="fees",
                 submission_id="private-receipt", received_at="now")
    answers = iter((dict(**reply, replayed=False), dict(**reply, replayed=True)))
    monkeypatch.setattr(web, "_post", lambda *_: next(answers))
    receipt = SimpleNamespace(source_digest="private-digest", runner_image="pinned", accepted_at="now")
    admin = SimpleNamespace(state=SimpleNamespace(get_bundle_receipt=lambda sid: receipt), runner_image="pinned")
    ticks = itertools.count()
    monkeypatch.setattr(web, "time", SimpleNamespace(monotonic=lambda: next(ticks) * 120, sleep=lambda _: None))

    def overview(*_):
        if fault == "network":
            raise TimeoutError("connection timed out")
        latest = dict(assignment_id="fees", submission_id="other" if fault == "wrong_submission" else "private-receipt",
                      code_version="private-digest", previous_best_id="prior" if second else None,
                      previous_best_score=60 if second else None, state=fault, score=None, published_at=None)
        return {"latest": [latest]}, "csrf", seat.revision

    monkeypatch.setattr(web, "_overview", overview)
    error = (web._GradeInterrupted if marker == "interrupted"
             else AssertionError if fault == "wrong_submission" else TimeoutError)
    with pytest.raises(error):
        web._wave(admin, Classroom.trial, [seat], roster, [b"source", b"solution"], second)
    wave = "final" if second else "first"
    assert capsys.readouterr().out == (f"WEB_CLASS_STAGE {wave}_{marker}\n" if marker else "")
    assert len(roster[key]) == int(second)
