"""Loopback-only 0.5.39 rehearsal. Keep the 0.5.38 admission and lost responses intact."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import secrets
import tempfile
import threading

from ide_receipt85 import host_fixture as base
from ide_receipt85.host_fixture import ASSIGNMENT, COURSE, _need


class _Classroom(base._Classroom):
    def __init__(self, state, legacy):
        super().__init__(state)
        self._legacy = legacy
        self._lookups = self._keys = self._matches = self._unsupported = 0

    def _handler(self):
        room = self

        class Lookup(super()._handler()):
            def _match_route(self, path):
                result = super()._match_route(path)
                if path != f"/v1/assignments/{ASSIGNMENT}/submission-receipt":
                    return result
                with room._lock:
                    room._lookups += 1
                    _need(self.command == "GET" and self.path == path, "read-only route")
                    _need(room._attempts == 4 and room._hidden == 3 and len(room._notified) == 2
                          and room._reads == 0, "lookup before fallback")
                    expected = room._notified[1]
                    key = self._idempotency_key()
                    with room._read() as db:
                        rows = db.execute("""
                            SELECT submission_id FROM bundle_submission_idempotency_keys
                            WHERE assignment_id=? AND idempotency_key=?
                        """, (ASSIGNMENT, key)).fetchall()
                    _need(rows == [(expected,)], "original request key")
                    room._keys += 1
                    if room._legacy:
                        _need(result[0] is None, "original .62 has no lookup route")
                        room._unsupported += 1
                    else:
                        _need(result[0] == "bundle_receipt", "exact route")
                return result

            def _invoke(self, route, parameters, query):
                if route != "bundle_receipt":
                    return super()._invoke(route, parameters, query)
                with room._lock:
                    expected = room._notified[1]
                    key = self._idempotency_key()
                    value, status = super()._invoke(route, parameters, query)
                    _need(status == 200 and value["lookup"] == "bundle-receipt-v1"
                          and value["key_sha256"] == sha256(key.encode("ascii")).hexdigest()
                          and value["submission"]["assignment_id"] == ASSIGNMENT
                          and value["submission"]["submission_id"] == value["latest_submission_id"] == expected,
                          "current receipt")
                    room._matches += 1
                    return value, status

        return Lookup

    def snapshot(self):
        with self._lock:
            return dict(super().snapshot(), receipt_reads=self._lookups, lookup_key_matches=self._keys,
                        receipt_matches=self._matches, unsupported_reads=self._unsupported)

    def check_display(self, home_id, detail_line):
        # IDs are compared only in memory. Evidence contains counts and booleans.
        with self._lock:
            _need(home_id == self._notified[1] and detail_line.endswith("접수번호 " + home_id), "displayed receipt")

    def check(self):
        with self._lock:
            _need(self._lookups == self._keys == 1 and self._unsupported == int(self._legacy)
                  and self._matches == int(not self._legacy), "one lookup")
            if self._legacy:
                super().check()  # Original fifth POST, replay, publications, quota and previous best.
                return
            counts = self.snapshot()
            _need(self._attempts == 4 and self._hidden == 3 and self._reads == 0, "no further upload or history")
            _need(counts["submissions"] == counts["notifications"] == 2, "admission")
            first, second = self._notified
            _need(first != second and self._responses == [(first, False), (second, False)] + [(second, True)] * 2,
                  "two automatic replays")
            with self._read() as db:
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
                _need(rows == [(first, "published", 100, 100, 1), (second, "published", 60, 100, 1)], "grades")
                _need(db.execute("SELECT COUNT(*) FROM bundle_submission_idempotency_keys").fetchone() == (2,),
                      "one key per receipt")
                _need(db.execute("SELECT SUM(attempts) FROM bundle_submission_admission_counters").fetchone() == (2,),
                      "student quota")
            best = self._state.get_bundle_previous_best(second)
            _need(best and best["submission_id"] == first and best["score"] == 100, "previous best")


@contextmanager
def classroom(path: Path, *, legacy=False):
    _need(path.is_absolute() and path.resolve() == path and path.parent.is_dir(), "private path")
    path.mkdir(mode=0o700)
    _need(path.stat().st_uid == os.getuid() and not any(path.iterdir()), "private workspace")
    root = Path(tempfile.mkdtemp(prefix="receipt-", dir=path))
    state = base.PlatformStateStore(root / "state.sqlite3")
    store = base.BundleStore(root / "bundles")
    credential = base._setup(root, state, store)
    secret = secrets.token_bytes(32)
    room = _Classroom(state, legacy)
    service = base.StudentPlatformService(state=state, course_key=COURSE, server_secret=secret, bundle_store=store,
                                          public_base_url="http://127.0.0.1", notify_bundle_submission=room._publish)
    with base.create_server(("127.0.0.1", 0), base.CourseAPI({COURSE: service}, secret)) as server:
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
