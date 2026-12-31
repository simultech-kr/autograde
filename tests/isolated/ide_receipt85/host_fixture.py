"""Loopback-only synthetic course for the IDE lost-receipt rehearsal.

One fresh directory per invocation. The caller owns the disposable parent.
Like test_course_portal and test_submission_timeline, use real admission, SQLite,
and public result routes. Fixture grades do not run student code or start Docker.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import secrets
import sqlite3
import tempfile
import threading

from autograde.platform_bundle import BundleStore
from autograde.platform_http import PlatformHTTPError, PlatformRequestHandler, create_server
from autograde.platform_portal import CourseAPI
from autograde.platform_service import StudentPlatformService
from autograde.platform_state import PlatformStateStore
from autograde.student_registration import StudentRegistration
from autograde.workspace import WorkspaceBuilder


COURSE = "come3105"
ASSIGNMENT = "asn_come3105"
STUDENT = "99008501"


def _need(condition, stage):
    if not condition:
        raise AssertionError("IDE receipt fixture · " + stage)


class _Classroom:
    def __init__(self, state):
        self.api = self.code = ""
        self._state = state
        self._lock = threading.RLock()
        self._attempts = self._hidden = self._reads = 0
        self._responses = []
        self._notified = []

    def _publish(self, sid):
        with self._lock:
            self._notified.append(sid)
            score = 100 if len(self._notified) == 1 else 60
            self._state.transition_bundle_submission(sid, "queued")
            self._state.transition_bundle_submission(sid, "running")
            self._state.record_bundle_graded_result(sid, result_id="bres_" + sid, score=score, max_score=100)
            self._state.publish_bundle_result(sid)

    def _handler(self):
        room = self

        class LostResponse(PlatformRequestHandler):
            def _invoke(self, route, parameters, query):
                if route == "bundle_history":
                    with room._lock:
                        room._reads += 1
                if route != "bundle_submit":
                    return super()._invoke(route, parameters, query)
                with room._lock:
                    room._attempts += 1
                    # Do not simulate a pre-admission error. First let the unmodified
                    # request handler authenticate, ingest and commit the receipt.
                    value, status = super()._invoke(route, parameters, query)
                    _need(status == 202, "transport")
                    room._responses.append((value["submission"]["submission_id"], value["replayed"]))
                    if 2 <= room._attempts <= 4:
                        room._hidden += 1
                        raise PlatformHTTPError(503, "temporarily_unavailable", "Synthetic lost acknowledgement",
                                                headers={"Retry-After": "0"})
                    return value, status

        return LostResponse

    def _read(self):
        return closing(sqlite3.connect(self._state.database.as_uri() + "?mode=ro", uri=True))

    def snapshot(self):
        with self._lock, self._read() as db:
            count, = db.execute("SELECT COUNT(*) FROM bundle_submission_receipts").fetchone()
            return dict(attempts=self._attempts, hidden=self._hidden, submissions=count,
                        notifications=len(self._notified), history_reads=self._reads)

    def check(self):
        with self._lock, self._read() as db:
            counts = self.snapshot()
            _need(counts["attempts"] == 5 and counts["hidden"] == 3 and counts["history_reads"] >= 1, "request counts")
            _need(counts["submissions"] == counts["notifications"] == 2, "admission")
            first, second = self._notified
            _need(first != second and self._responses == [(first, False), (second, False)] + [(second, True)] * 3,
                  "same receipt replay")
            rows = db.execute("""
                SELECT r.submission_id, r.state, g.score, g.max_score, g.published_at IS NOT NULL
                FROM bundle_submission_requests r
                JOIN bundle_submission_idempotency_keys k USING
                    (student_id, endpoint, assignment_id, idempotency_key, request_hash, submission_id)
                JOIN bundle_submission_receipts t USING
                    (student_id, assignment_id, submission_id, received_at, source_digest, source_size_bytes)
                JOIN bundle_submission_results g USING (submission_id, student_id, source_digest)
                ORDER BY r.rowid
            """).fetchall()
            _need(rows == [(first, "published", 100, 100, 1), (second, "published", 60, 100, 1)], "published grades")
            _need(db.execute("SELECT COUNT(*) FROM bundle_submission_idempotency_keys").fetchone() == (2,),
                  "one key per receipt")
            _need(db.execute("SELECT SUM(attempts) FROM bundle_submission_admission_counters").fetchone() == (2,),
                  "student quota")
            best = self._state.get_bundle_previous_best(second)
            _need(best and best["submission_id"] == first and best["score"] == 100, "previous best")


def _setup(root, state, store):
    members = StudentRegistration(state)
    account = members.register(STUDENT, "Aa4-" + secrets.token_urlsafe(18))
    members.upload_eligibility(COURSE, f"student_key\n{STUDENT}\n".encode("ascii"))
    members.request_course(account, COURSE)
    ticket = members.issue_token(COURSE, STUDENT, "activate", actor="teacher", reason="Synthetic IDE rehearsal")
    members.activate_token(account, ticket["token"])
    starter = root / "starter"
    starter.mkdir()
    (starter / "answer.txt").write_text("answer", encoding="utf-8")
    source = store.create_from_directory(starter, kind="starter")
    assessment = root / "assessment"
    assessment.mkdir()
    (assessment / "README.txt").write_text("Synthetic grades only.", encoding="utf-8")
    digest = WorkspaceBuilder(root / "workspaces").digest_instructor_tree(assessment).sha256
    now = datetime.now(timezone.utc)
    state.register_bundle_assignment_release(
        assignment_id=ASSIGNMENT, course_key=COURSE, assignment_key="lab01", release_id="v1", title="Lab",
        starter_path=str(source.path), starter_digest=source.digest, starter_size_bytes=source.compressed_bytes,
        assessment_path=str(assessment), assessment_digest=digest, runner_image="pilot-local:v1",
        rubric_version="v1", max_score=100, result_policy="immediate", ready=True,
        opens_at=now - timedelta(days=1), due_at=now + timedelta(days=1))
    return state.get_student_password_credential(course_key=COURSE, student_key=STUDENT)


@contextmanager
def classroom(path: Path):
    path = Path(path).absolute()
    _need(".." not in path.parts and not path.is_symlink(), "private directory")
    if not path.exists():
        path.mkdir(mode=0o700)
    _need(path.is_dir() and not any(path.iterdir()), "empty directory")
    if hasattr(os, "getuid"):
        _need(path.stat().st_uid == os.getuid(), "directory owner")
    root = Path(tempfile.mkdtemp(prefix="receipt-", dir=path.resolve(strict=True)))
    state = PlatformStateStore(root / "state.sqlite3")
    store = BundleStore(root / "bundles")
    credential = _setup(root, state, store)
    secret = secrets.token_bytes(32)
    room = _Classroom(state)
    service = StudentPlatformService(state=state, course_key=COURSE, server_secret=secret, bundle_store=store,
                                     public_base_url="http://127.0.0.1", notify_bundle_submission=room._publish)
    with create_server(("127.0.0.1", 0), CourseAPI({COURSE: service}, secret)) as server:
        room.api = service.public_base_url = server.public_base_url
        server.RequestHandlerClass = room._handler()
        _, room.code = service.create_authenticated_assignment_claim(credential, ASSIGNMENT)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .025}, daemon=True)
        thread.start()
        try:
            yield room
        finally:
            room.code = ""
            server.shutdown()
            thread.join(5)
            _need(not thread.is_alive(), "listener shutdown")
