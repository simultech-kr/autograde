r"""Disposable mixed-course deadline drill with the checkout and preloaded Docker image.

    python3.12 -IB tests/isolated/check_mixed_course_load.py --image NAME@sha256:DIGEST \
        --output build/mixed.json [--target-seconds 60]

Use a dedicated test computer, pytest and ASGI dependencies, and the local fixed
stdio image. Pass --http-server builtin-pilot only for a pilot listener.
The optional target is a maximum per student, measured from the official receipt
to the first matching HTTP result, including scheduled publication and polling.
Exit 2 on an exceeded target. The aggregate report is still written. This uses
synthetic files and one local HTTP API, without a proxy or browser.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from importlib.resources import files
import json
from math import ceil, isfinite
from pathlib import Path
import platform
import re
from secrets import token_hex
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT / "src"), str(Path(__file__).resolve().parent)]

from autograde.assignment_admin import AssignmentAdminService, initialize_assignment_admin
from autograde.course_admin import CourseAdminService
from autograde.course_runtime import CourseRuntimeRegistry, SharedCourseWorker
from autograde.domain import utc_iso
from autograde.grading_slots import GradingSlots
from autograde.pilot_portal_cli import _asgi_factory
from autograde.platform_bundle import BundleStore
from autograde.platform_bundle_worker import BundleSubmissionProcessor
from autograde.platform_http import DEFAULT_MAX_CONCURRENT_REQUESTS, create_server
from autograde.platform_portal import CourseAPI
from autograde.platform_service import StudentPlatformService
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from autograde.student_registration import StudentRegistration
from autograde.workspace import WorkspaceBuilder
from test_fixed_stdio_capacity import MeasuredGrader, SECRET, request

PYTHON, C = "come2201", "come3105"
SEATS, WORKERS = 20, 4
POLL_SECONDS = .5
ORIGIN = "https://127.0.0.1:18080"


def now():
    return datetime.now(timezone.utc)


def distribution(values):
    values = sorted(values)
    assert values[0] >= 0, "Nonmonotonic event timestamps"
    return dict(min=round(values[0], 6), p95=round(values[ceil(.95 * len(values)) - 1], 6),
                max=round(values[-1], 6))


@dataclass(frozen=True)
class Seat:
    course: str
    number: int
    token: str
    source: bytes
    digest: str
    score: int


def prepare(admin, root, bundles, registry, api):
    attempts = []
    members = StudentRegistration(admin.state)
    roster = [f"99{i:06d}" for i in range(2 * SEATS)]
    for course, group in ((PYTHON, roster[:SEATS]), (C, roster[SEATS:])):
        members.upload_eligibility(course, ("student_key\n" + "\n".join(group)).encode())
    for i in range(2 * SEATS):
        course = PYTHON if i < SEATS else C
        account = members.register(roster[i], token_hex(12))
        members.request_course(account, course)
        proof = members.issue_token(course, roster[i], "activate", actor="synthetic", reason="Synthetic seat")
        activated = members.activate_token(account, proof["token"])
        assert activated["student_id"] is not None
        folder = root / f"synthetic-{i}"
        folder.mkdir()
        if course == PYTHON:
            answer = "partial.py" if i % 2 else "solution.py"
            data = files("autograde").joinpath("workshops", "python_bicycle", "instructor", answer).read_bytes()
            (folder / "main.py").write_bytes(data + f"\n# synthetic example {i}\n".encode())
            score = 60 if i % 2 else 100
        else:
            (folder / "main.c").write_text('#include <stdio.h>\nint main(void){puts("Hello, World!");return 0;}\n'
                                           f'/* synthetic example {i} */\n')
            score = 10
        artifact = bundles.create_from_directory(folder, kind="submission")
        attempts.append((course, i, artifact, score))
    seats = []
    assignments, deadline = publish(admin)
    for course, i, artifact, score in attempts:
        cred = admin.state.get_student_password_credential(student_key=roster[i], course_key=course)
        _, claim = registry[course].create_authenticated_assignment_claim(cred, assignments[course])
        device = api.create_device_authorization({"device_name": "Synthetic lab", "claim_code": claim})["device_code"]
        api.redeem_assignment_claim({"device_code": device, "claim_code": claim})
        token = api.exchange_device_authorization({"device_code": device})["access_token"]
        seats.append(Seat(course, i, token, artifact.path.read_bytes(), artifact.digest, score))
    assert len({seat.digest for seat in seats}) == len(seats)
    return seats, assignments, align_deadlines(admin, assignments, deadline)


def align_deadlines(admin, assignments, deadline):
    minimum = now() + timedelta(seconds=8)
    if minimum > deadline:
        for course, key in assignments.items():
            admin.extend_deadline(course, key, minimum, "Allow time for both synthetic courses")
        return minimum
    return deadline


def publish(admin):
    # Use an actual future deadline and both release policies. If validation is
    # slow, extend both deadlines with the same audited instructor operation.
    deadline = now() + timedelta(seconds=14)
    assignments = {}
    for course in (PYTHON, C):
        if course == PYTHON:
            draft = admin.create_python_workshop(course, creation_key=uuid4().hex)
            draft = admin.update_draft(course, draft["draft_id"], draft["revision"],
                                       due_at=utc_iso(deadline), result_policy="after_deadline")
        else:
            draft = admin.create_draft(course, language="c", title="Synthetic C lab", due_at=utc_iso(deadline))
        job = admin.queue_check(course, draft["draft_id"], draft["revision"], True)
        ran = admin.run_one()
        assert ran
        assert admin.get_check(course, job["job_id"])["status"] == "succeeded"
        assignments[course] = admin.publish(course, draft["draft_id"], draft["revision"]).assignment_id
    return assignments, align_deadlines(admin, assignments, deadline)


class MeteredWorker(SharedCourseWorker):
    """Observe first dispatch only; a deferred grade re-enters for publication."""

    def __init__(self, state, registry):
        super().__init__(state, registry, worker_count=WORKERS, grading_slots=GradingSlots(WORKERS))
        self.first_wave = threading.Event()
        self.dispatch = {}

    def notify(self, sid):
        stamp = now()
        accepted = super().notify(sid)
        if accepted:
            self.dispatch.setdefault(sid, stamp)
            if len(self.dispatch) >= WORKERS:
                self.first_wave.set()
        return accepted


class MeteredStore(PlatformStateStore):
    def __init__(self, database):
        super().__init__(database)
        self.started = {}

    def transition_bundle_submission(self, submission_id, state, **kwargs):
        row = super().transition_bundle_submission(submission_id, state, **kwargs)
        if row.state.value == "running":
            self.started.setdefault(submission_id, []).append(datetime.fromisoformat(row.updated_at))
        return row


@contextmanager
def serving(api, http_server):
    # Mirror the portal listener, including its bounded overflow queue.
    factory = _asgi_factory() if http_server == "uvicorn-asgi" else create_server
    with factory(("127.0.0.1", 0), api, public_base_url=ORIGIN,
                 max_pending_requests=DEFAULT_MAX_CONCURRENT_REQUESTS) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            if http_server == "uvicorn-asgi":
                started = server.wait_started(10)
                assert started
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=10)


def exercise(server, worker, assignments, deadline, seats):
    def submit(seat, *, late=False):
        key = ("new-after-deadline" if late else "same-attempt") + f"-{seat.number:02d}"
        return request(server, "POST", f"/v1/assignments/{assignments[seat.course]}/submissions",
                       seat.token, seat.source, {"Content-Type": "application/gzip", "Idempotency-Key": key})

    stop = threading.Event()
    arrive = {key: threading.Barrier(SEATS, timeout=30) for key in assignments}
    receipts = {key: threading.Barrier(SEATS + 1, timeout=30) for key in assignments}

    def client(seat):
        try:
            return participate(seat)
        except Exception:
            receipts[seat.course].abort()
            raise

    def participate(seat):
        arrive[seat.course].wait()
        begin = now()
        status, body = submit(seat)
        ack = now()
        assert status == 202, (status, body.get("error", {}).get("code"))
        sid = body["submission"]["submission_id"]
        receipts[seat.course].wait()
        limit = time.monotonic() + 240
        polls = 0
        while time.monotonic() < limit and not stop.wait(POLL_SECONDS):
            status, body = request(server, "GET", f"/v1/submissions/{sid}/result", seat.token)
            visible = now()
            polls += 1
            if status == 404 and body["error"]["code"] == "result_not_available":
                continue
            assert status == 200, (status, body.get("error", {}).get("code"))
            result = body["result"]
            assert result["submission_id"] == sid and result["source_sha256"] == seat.digest
            assert result["score"] == seat.score and result["state"] == "published"
            assert result["max_score"] == (100 if seat.course == PYTHON else 10)
            return sid, begin, ack, visible, polls
        raise TimeoutError("No published result within the drill window")

    with ThreadPoolExecutor(max_workers=len(seats)) as pool:
        try:
            futures = [pool.submit(client, seat) for seat in seats[:SEATS]]
            receipts[PYTHON].wait()
            started = worker.first_wave.wait(10)
            assert started
            # Let the first course run freely. No delays inserted in the worker.
            futures.extend(pool.submit(client, seat) for seat in seats[SEATS:])
            receipts[C].wait()
            while now() < deadline:
                time.sleep(.05)
            for seat in (seats[0], seats[SEATS]):
                status, body = submit(seat, late=True)
                assert status == 403 and body["error"]["code"] == "assignment_closed"
            results = [future.result() for future in futures]
            replays = list(pool.map(submit, seats))
            for (status, body), (sid, *_) in zip(replays, results, strict=True):
                assert status == 202, (status, body.get("error", {}).get("code"))
                assert body["submission"]["submission_id"] == sid and body["replayed"] is True
            for first in (0, SEATS):
                sid = results[first][0]
                status, body = request(server, "GET", f"/v1/submissions/{sid}/result", seats[first + 1].token)
                assert status in (403, 404) and "result" not in body
            return results
        except threading.BrokenBarrierError:
            for pending in futures:
                if pending.done() and (error := pending.exception()) and not isinstance(error, threading.BrokenBarrierError):
                    raise error
            raise
        finally:
            stop.set()


def summarize(rows, target):
    stages = ("received", "dispatch", "running", "graded", "published", "visible")
    pairs = list(zip(stages, stages[1:])) + [("begin", "ack"), ("received", "visible")]
    metrics = {f"{a}_to_{b}": distribution((row[b] - row[a]).total_seconds() for row in rows) for a, b in pairs}
    over = None if target is None else sum((r["visible"] - r["received"]).total_seconds() > target for r in rows)
    return dict(students=len(rows), score_counts=dict(Counter(r["score"] for r in rows)),
                first_dispatch_position=min(r["position"] for r in rows),
                last_dispatch_position=max(r["position"] for r in rows),
                graded_before_cutoff=sum(r["graded"] < r["due"] for r in rows),
                published_before_cutoff=sum(r["published"] < r["due"] for r in rows),
                seconds_before_cutoff_at_receipt=distribution((r["due"] - r["received"]).total_seconds() for r in rows),
                result_polls=sum(r["polls"] for r in rows), durations_seconds=metrics, over_target=over)


def report(state, worker, seats, results, deadline, admin, target):
    ids = [r[0] for r in results]
    assert len(set(ids)) == len(seats) and set(worker.dispatch) == set(ids)
    with state._connection() as db:
        grades = {r["submission_id"]: dict(r) for r in db.execute(
            "SELECT submission_id,created_at,published_at,score FROM bundle_submission_results")}
        assert len(grades) == len(seats)
        for table in ("bundle_submission_receipts", "bundle_submission_requests", "bundle_submission_results"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == len(seats)
    order = {sid: i for i, sid in enumerate(worker.dispatch, start=1)}
    grouped = {PYTHON: [], C: []}
    expected = {PYTHON: {}, C: {}}
    for seat, (sid, begin, ack, visible, polls) in zip(seats, results, strict=True):
        expected[seat.course][sid] = seat.score
        receipt = state.get_bundle_receipt(sid)
        assert receipt.source_digest == seat.digest and receipt.runner_image == admin.runner_image
        assert receipt.course_key == seat.course and datetime.fromisoformat(receipt.due_at) == deadline
        assert receipt.received_at < receipt.due_at
        assert receipt.result_policy.value == ("after_deadline" if seat.course == PYTHON else "immediate")
        assert state.get_bundle_submission(sid).state.value == "published"
        assert grades[sid]["score"] == seat.score
        assert len(state.started[sid]) == 1
        grouped[seat.course].append(dict(begin=begin, ack=ack, received=datetime.fromisoformat(receipt.received_at),
            dispatch=worker.dispatch[sid], running=state.started[sid][0], position=order[sid],
            graded=datetime.fromisoformat(grades[sid]["created_at"]), due=deadline, score=seat.score,
            published=datetime.fromisoformat(grades[sid]["published_at"]), visible=visible, polls=polls))
    for course in grouped:
        dashboard = state.list_bundle_dashboard_rows(course_key=course)
        assert {r.latest_submission_id: r.latest_score for r in dashboard} == expected[course]
        assert len(dashboard) == SEATS and all(r.submission_count == 1 for r in dashboard)
    workshops, short = summarize(grouped[PYTHON], target), summarize(grouped[C], target)
    assert WORKERS < short["first_dispatch_position"] < workshops["last_dispatch_position"]
    assert workshops["published_before_cutoff"] == 0
    exceeded = None if target is None else workshops["over_target"] + short["over_target"]
    return dict(python_after_deadline=workshops, c_immediate=short, target_seconds=target,
                over_target=exceeded, met_target=None if target is None else exceeded == 0,
                unique_receipts=len(ids), dashboard_matches=len(ids), published=len(ids),
                replay_matches=len(ids), new_attempts_refused_after_deadline=2, other_student_denied=2,
                submission_window_seconds=round((max(r[1] for r in results) - min(r[1] for r in results)).total_seconds(), 6))


def run(root, image, target, http_server):
    paths = AppPaths.from_value(root / "data").ensure()
    state = MeteredStore(paths.database)
    initialize_assignment_admin(state)
    courses = CourseAdminService(state)
    admin = AssignmentAdminService(state, paths, grading_runtime="docker", runner_image=image)
    bundles = BundleStore(paths.bundles)
    instance = "deadline-" + uuid4().hex
    grader = MeasuredGrader(runtime="docker", instance_label=instance)

    def factory(course):
        service = StudentPlatformService(state=state, server_secret=SECRET, course_key=course,
            public_base_url=ORIGIN, bundle_store=bundles,
            notify_bundle_submission=worker.submission_available,
            instructor_token="synthetic-mixed-instructor-123456")
        return service, BundleSubmissionProcessor(state=state, course_key=course,
            workspace_builder=WorkspaceBuilder(paths.workspaces), grader=grader)

    registry = CourseRuntimeRegistry(courses, factory)
    worker = MeteredWorker(state, registry)
    try:
        api = CourseAPI(registry, SECRET, courses=courses)
        seats, assignments, deadline = prepare(admin, root, bundles, registry, api)
        with serving(api, http_server) as server:
            worker.start()
            try:
                results = exercise(server, worker, assignments, deadline, seats)
            finally:
                stopped = worker.stop(timeout=30)
                assert stopped
    finally:
        grader.close()
        admin.stop()
    inventory = subprocess.check_output(["docker", "ps", "-aq", "--filter", "label=io.autograde.managed=true",
        "--filter", "label=io.autograde.instance=" + instance], text=True, timeout=15)
    assert not inventory.strip() and not grader.active_container_names
    assert grader.grade_calls == len(seats) and 1 <= grader.peak_jobs <= WORKERS
    assert Counter(x[2] for x in grader.job_counts) == {5: SEATS, 3: SEATS}
    activity = server.http_activity.snapshot()
    assert activity["timeouts"] == activity["rejected"] == 0
    summary = report(state, worker, seats, results, deadline, admin, target)
    return dict(schema="autograde.mixed-deadline.v1", checkout=True, production_approved=False,
                synthetic=True, transport="loopback-http", grading_digest=image.rsplit("@", 1)[1], workers=WORKERS,
                http_server=http_server, http_activity=activity, completed_at=utc_iso(),
                result_poll_seconds=POLL_SECONDS, grade_calls=grader.grade_calls, peak_jobs=grader.peak_jobs,
                remaining_containers=0, **summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", required=True)
    parser.add_argument("--http-server", choices=("uvicorn-asgi", "builtin-pilot"), default="uvicorn-asgi")
    parser.add_argument("--target-seconds", type=float)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--html", type=Path, help="Optional new offline operator report (.html)")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without Python optimization so all calibration checks execute")
    if not re.fullmatch(r"[a-z0-9][a-z0-9./:_-]+@sha256:[0-9a-f]{64}", args.image):
        parser.error("Preloaded immutable fixed stdio image required")
    if args.target_seconds is not None and not (isfinite(args.target_seconds) and args.target_seconds > 0):
        parser.error("Target seconds must be finite and positive")
    if args.output and (not args.output.parent.is_dir() or args.output.exists() or args.output.is_symlink()):
        parser.error("Choose a new output file under an existing directory")
    if args.html and (args.html.suffix.lower() != ".html" or not args.html.parent.is_dir()
                      or args.html.exists() or args.html.is_symlink()
                      or (args.output and args.output.resolve() == args.html.resolve())):
        parser.error("Choose a separate new .html file under an existing directory")
    subprocess.run(["docker", "image", "inspect", args.image], check=True, stdout=subprocess.DEVNULL, timeout=15)
    info = json.loads(subprocess.check_output(["docker", "info", "--format",
        '{"version":"{{.ServerVersion}}","cpus":{{.NCPU}},"memory_bytes":{{.MemTotal}}}'], timeout=15))
    with TemporaryDirectory(prefix="autograde-deadline-") as temp:
        summary = run(Path(temp).resolve(), args.image, args.target_seconds, args.http_server)
    summary.update(docker=info, host=platform.system(), arch=platform.machine())
    content = json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as output:
            output.write(content)
    if args.html:
        from mixed_course_view import render
        page = render(summary)
        with args.html.open("x", encoding="utf-8") as output:
            output.write(page)
    sys.stdout.write(content)
    return 2 if summary["met_target"] is False else 0


if __name__ == "__main__":
    sys.exit(main())
