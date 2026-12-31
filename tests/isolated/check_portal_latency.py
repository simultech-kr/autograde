"""Compare two student result polling policies on the same disposable checkout.

Manual development diagnostic only. Run with python3.12 -IB, the prebuilt web/
project, native Nginx, Node and the pinned local Docker image. No installation,
package signing, remote host or existing classroom is used. Pass --lab pointing
to the reviewed Autograde-Python-Lab.zip inside this checkout. Stdout contains
aggregate JSON only. This is not an installed release acceptance test.

Run each policy separately with the same hardware, worker count and browser ZIP:

    python3.12 -IB tests/isolated/check_portal_latency.py --students 40 --workers 1 \
        --policy baseline --lab build/path/to/Autograde-Python-Lab.zip

Repeat with --policy candidate. One worker exercises a constrained classroom
without artificial delays. Four workers represent the regular rehearsal.
The client makes real HTTPS requests on the portal's cadence, without rendering
a browser. "visible" ends on receipt of the first matching scored overview.
The first 60 seconds and the candidate's 120-second window start at received_at.
Only the 20/40/48 web seats count toward latencies, excluding the IDE warm-up.
The optional 48-seat run can cross a minute on faster hosts without a delay stub.

For a local worker comparison, add --compare-workers 8 to a candidate run with
--workers 4. Four fresh classes run in order 4, 8, 8, 4. No configuration is saved.
"""
import argparse
from hashlib import sha256
import json
import os
import runpy
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from collections import Counter
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from statistics import median
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_capacity_release as capacity
import institution_web_capacity as clients
from autograde import python_lab_browser as lab
from autograde.fixed_stdio_grader import RECIPE
from autograde.course_admin import CourseAdminService
from autograde.instructor_identity import InstructorIdentityStore
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from classroom_https import ClassroomHTTPS, check_portal
from institution_capacity import enroll_one
from test_python_https_classroom import _login


def delay_seconds(policy, state, age, publication_wait=None):
    """Only called for pending results, including a published row without a score."""
    if policy == "baseline" or state is None:
        return capacity.interval(state, age)
    if publication_wait:
        return 15
    return (1 if state == "running" else 3) if 0 <= age < 120 else 15


def verify_candidate():
    """Check simulated waits against the actual TypeScript module before starting servers."""
    cases = [(state, ms, wait) for state, wait in (
        (None, None), ("received", None), ("accepted", None), ("queued", None),
        ("running", None), ("graded", None), ("published", None),
        ("graded", "manual"), ("graded", "after_deadline"),
    ) for ms in (-1, 0, 59_999, 60_000, 60_001, 119_999, 120_000, 120_001)]
    source = """
        import {readFileSync} from 'node:fs';
        import {scoreRefreshSeconds} from './web/src/features/student/scoreboard.ts';
        const receipt = new Date(0).toISOString();
        const waits = JSON.parse(readFileSync(0,'utf8')).map(([state, ms, publication_wait]) =>
          scoreRefreshSeconds(ms, state ? {state, publication_wait, score:null, published_at:null} : undefined, receipt));
        console.log(JSON.stringify(waits));
    """
    result = subprocess.run(["node", "--input-type=module", "-e", source], cwd=ROOT, check=True,
                            capture_output=True, input=json.dumps(cases), timeout=15, text=True)
    expected = [delay_seconds("candidate", state, ms / 1000, wait) for state, ms, wait in cases]
    if json.loads(result.stdout) != expected:
        raise ValueError("Development polling model does not match the portal")
    return len(cases)


class Polls(capacity.Monitor):
    """Time actual HTTPS reads and publication-to-display lag per receipt."""

    def __init__(self, policy):
        super().__init__()
        self.policy = policy
        self.pauses, self.lags = Counter(), []
        self.after_minute = Counter()
        self.late_lags = []

    def visible(self, seat, trial, student, record, prior):
        sid, score, digest, _ = record
        started, previous, receipt = time.monotonic(), None, None
        while time.monotonic() - started < 360:
            sent = time.monotonic()
            overview, _, revision = clients._overview(
                seat.portal, seat.scope, trial.course, student, trial.assignment
            )
            received, now = time.monotonic(), time.time()
            assert revision == seat.revision
            (latest,) = overview["latest"]
            assert (latest["assignment_id"], latest["submission_id"], latest["code_version"]) == (
                trial.assignment, sid, digest)
            assert (latest["previous_best_id"], latest["previous_best_score"]) == (
                prior[:2] if prior else (None, None))
            state = latest["state"]
            with self.lock:
                self.states[state] += 1
                self.reads.append(received - sent)
            if state in ("infra_failed", "assessment_failed"):
                raise clients._GradeInterrupted("Grading stopped after receipt")
            if state == "published" and latest["published_at"] is not None:
                assert (latest["score"], latest["max_score"]) == (score, 100)
                assert [(r["submission_id"], r["score"], r["code_version"]) for r in overview["history"]] == (
                    [record[:3]] + ([prior[:3]] if prior else []))
                published = clients._timestamp(latest["published_at"])
                accepted = clients._timestamp(latest["received_at"])
                assert receipt is None or latest["received_at"] == receipt
                lag = now - published.timestamp()
                assert accepted <= published and lag >= 0
                with self.lock:
                    self.lags.append(lag)
                    if (published - accepted).total_seconds() >= 60:
                        self.late_lags.append(lag)
                return latest["published_at"]
            assert state in ("received", "accepted", "queued", "running", "graded", "published")
            assert latest["score"] is None and latest["published_at"] is None
            if receipt is None:
                receipt = latest["received_at"]
            assert receipt == latest["received_at"]
            age = (int(now * 1000) - int(clients._timestamp(receipt).timestamp() * 1000)) / 1000
            delay = delay_seconds(self.policy, state, age, latest.get("publication_wait"))
            with self.lock:
                self.pauses[delay] += 1
                if age >= 60:
                    self.after_minute[delay] += 1
            time.sleep(delay if delay != previous else delay - (received - sent) % delay)
            previous = delay
        raise clients._GradeVisibilityTimeout("Portal result timeout")

    def summary(self, students):
        (queue,) = self.waves
        assert len(self.lags) == students and len(self.reads) == sum(self.pauses.values()) + students
        return dict(**queue, requests=len(self.reads), states=dict(self.states), pauses=dict(self.pauses),
                    pauses_after_minute=dict(self.after_minute),
                    published_after_minute=len(self.late_lags),
                    late_publication_to_visible_seconds=clients._seconds(self.late_lags) if self.late_lags else None,
                    read_seconds=clients._seconds(self.reads),
                    publication_to_visible_seconds=clients._seconds(self.lags))


def prepare(root, package):
    paths = AppPaths(root / "data").ensure()
    # The development server loads a verified HTML template from the private
    # course directory. The ZIP checker also needs the original public files.
    labdir = paths.root / "python-lab"
    labdir.mkdir()
    (labdir / lab.PAGE).write_bytes(lab.read_template(package, packaged=True))
    for src, dst in ((package, "release/" + lab.PACKAGE), (Path(lab.__file__), "src/autograde/python_lab_browser.py")):
        target = root / "source" / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
    courses = CourseAdminService(PlatformStateStore(paths.database))
    course = courses.create_course(code="py101", name="합성 수업", year=date.today().year, semester="1")["course_key"]
    courses.set_status(course, "active")
    accounts = InstructorIdentityStore(root / "teacher.sqlite3", browser_auth=True)
    accounts.initialize()
    password = secrets.token_urlsafe(24)
    accounts.create("owner", "합성 관리자", "admin", secrets.token_urlsafe(24))
    accounts.create("faculty", "합성 교수자", "instructor", password)
    accounts.set_grant("faculty", course, allowed=True)
    accounts.check_ready()
    return paths, accounts, password, course


def exercise(stage, options, image):
    from autograde.asgi_server import create_asgi_server

    started = time.monotonic()
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    paths, accounts, password, course = prepare(stage / "server", options.lab)
    proxy = ClassroomHTTPS(image, "native", ROOT / "web", http_server="uvicorn-asgi", worker_count=options.workers)
    stream, monitors = capacity.Metrics(), {}
    wave = clients._wave

    def timed_wave(*args, **kwargs):
        name = "final" if monitors else "first"
        monitor = monitors[name] = Polls(options.policy)
        with patch.object(clients, "_observe", monitor.queued), patch.object(clients, "_visible", monitor.visible):
            return wave(*args, **kwargs)

    with demo["_serve_demo"](paths, image, "docker", proxy=proxy, identities=accounts, server_factory=create_asgi_server,
                             restored=(course, {})) as session:
        web, api, _, _, _, admin, bundles = session
        assert proxy.configured_factory is create_asgi_server and proxy.configured_workers == options.workers
        pool = web.readiness_check.workers[0]
        assert pool.worker_count == options.workers and pool.grading_slots is admin.grading_slots
        limit = pool.grading_slots.snapshot()["limit"]
        assert 1 <= limit <= options.workers
        check_portal(web, api)
        teacher, target = _login(demo, web, "faculty", password)
        assert target == "/instructor"
        print("Warm-up", file=sys.stderr, flush=True)
        pin = enroll_one(demo, teacher, course, "990001")
        assignment = demo["publish"](teacher, f"/courses/{course}/instructor", course, admin)
        code = ROOT / "src/autograde/workshops/python_bicycle/instructor"
        client = demo["connect"](web, api, course, "990001", pin, assignment)
        trial = SimpleNamespace(course=course, pin=pin, assignment=assignment)
        for name, filename, expected in (("first", "partial.py", 60), ("final", "solution.py", 100)):
            sid, result = demo["submit"](client, assignment, bundles, (code / filename).read_bytes())
            assert result["score"] == expected
            setattr(trial, name, sid)
            setattr(trial, name + "_digest", result["source_sha256"])
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))
        with redirect_stdout(stream), patch.object(clients, "_wave", timed_wave):
            metrics = clients.exercise_web_capacity(
                demo, teacher, web, api, admin, trial, code, options.students,
                capacity.institution._check_practice_zip, workers=options.workers, check_restore=True, check_guidance=True)
    waves = {name: dict(**m.summary(options.students), **stream.record("WEB_CLASS_TIMING " + name))
             for name, m in monitors.items()}
    return dict(schema="autograde.checkout-portal-latency.v1", policy=options.policy, checkout=True,
                installed_release=False, production_approved=False, synthetic=True, loopback=True,
                grading_limit=limit, recipe_sha256=sha256(RECIPE).hexdigest(), runner_image=image,
                https=True, docker=True, http_server="uvicorn-asgi", workers=options.workers, students=options.students,
                elapsed_seconds=round(time.monotonic() - started, 1), metrics=metrics, waves=waves,
                restore=stream.record("WEB_RESTORE_METRICS"), guidance=stream.record("WEB_GUIDANCE_METRICS"))


WORKER_COUNTS = (1, 2, 4, 6, 8)


def _trial(base, target, env, options):
    with tempfile.TemporaryDirectory(prefix="ag-setup-", dir=base) as tmp, redirect_stdout(sys.stderr), (
        patch.dict(os.environ, dict(env, TMPDIR=tmp, HOME=tmp), clear=True)
    ), patch.object(tempfile, "tempdir", tmp):
        stage = Path(tmp)
        cases = verify_candidate() if options.policy == "candidate" else 0
        capacity.install.verify_grader(target, os.environ, stage)
        report = exercise(stage, options, capacity.install.grader_for(target))
        report["typescript_candidate_checks"] = cases
    return report


def _comparison(options, run):
    """Compare only complete trials with the same students, image and polling policy."""
    a, b = options.workers, options.compare_workers
    if a == b or options.policy != "candidate":
        raise ValueError("Compare distinct worker counts on the current portal policy")
    trials = []
    for index, count in enumerate((a, b, b, a), 1):
        print(f"[{index}/4] 모의 학생 {options.students}명 · 작업자 {count}개", file=sys.stderr, flush=True)
        report = run(argparse.Namespace(**(vars(options) | {"workers": count})))
        metrics = report["metrics"]
        assert report["workers"] == metrics["workers"] == count
        assert report["students"] == metrics["students"] == options.students
        assert metrics["portal_results"] == metrics["submissions"] == 2 * options.students
        assert metrics["previous_verified"] == metrics["verified_logouts"] == options.students
        assert report["restore"]["verified_latest"] == report["guidance"]["acknowledged"] == options.students
        assert report["policy"] == "candidate" and report["typescript_candidate_checks"] > 0
        if trials:
            assert all(report[key] == trials[0][key] for key in ("recipe_sha256", "runner_image"))
        trials.append(report)

    rows = []
    for count in (a, b):
        group = [r for r in trials if r["workers"] == count]
        limit, = {r["grading_limit"] for r in group}
        for wave, title in (("first", "첫 제출"), ("final", "재제출")):
            values = {field: round(median(r["waves"][wave][field]["p95"] for r in group), 3)
                      for field in ("receipt_to_running_seconds", "running_to_graded_seconds",
                                    "receipt_to_publication_seconds")}
            for field in ("receipt", "visible"):
                values[field + "_seconds"] = round(median(
                    r["metrics"][wave + "_" + field + "_seconds"]["p95"] for r in group), 3)
            rows.append(dict(workers=count, grading_limit=limit, wave=wave, median_of_p95=values))
            print(f"작업자 {count}개 · 동시 채점 상한 {limit}개 · {title} · 접수 {values['receipt_seconds']:.3f}초"
                  f" · 대기 {values['receipt_to_running_seconds']:.3f}초 · 채점 {values['running_to_graded_seconds']:.3f}초"
                  f" · 점수 응답 {values['visible_seconds']:.3f}초 (회차별 p95의 중앙값)", file=sys.stderr)
    different = rows[0]["grading_limit"] != rows[-1]["grading_limit"]
    if not different:
        print("두 설정의 실제 동시 채점 상한이 같습니다. CPU 할당을 먼저 확인하세요.", file=sys.stderr)
    return dict(schema="autograde.checkout-worker-comparison.v1", checkout=True, synthetic=True,
                installed_release=False, production_approved=False, configuration_changed=False,
                different_grading_limits=different, summary=rows, trials=trials)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lab", required=True, type=Path)
    parser.add_argument("--students", type=int, required=True, choices=(20, 40, 48))
    parser.add_argument("--workers", type=int, choices=WORKER_COUNTS, default=4)
    parser.add_argument("--compare-workers", type=int, choices=WORKER_COUNTS)
    parser.add_argument("--policy", required=True, choices=("baseline", "candidate"))
    options = parser.parse_args()
    if options.compare_workers and (options.compare_workers == options.workers or options.policy != "candidate"):
        parser.error("Choose two distinct worker counts and --policy candidate")
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and
            sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Run as a regular user with python3.12 -IB")
    os.umask(0o077)
    base = ROOT / "build" / "latency59"
    options.lab = options.lab.resolve(strict=True)
    if not options.lab.is_relative_to(ROOT) or base.resolve() != base:
        parser.error("Use only the checkout, with a real build directory")
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = capacity.install.host()
    env = dict(PATH=os.environ["PATH"], DOCKER_HOST=capacity.install.local_docker(),
               AUTOGRADE_CAPACITY_TIMING="1", LANG="en_US.UTF-8", NEXT_TELEMETRY_DISABLED="1")

    def run(settings):
        return _trial(base, target, env, settings)

    report = _comparison(options, run) if options.compare_workers else run(options)
    print(json.dumps(report, allow_nan=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # Never print synthetic credentials or students' work.
        trace = [(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)]
        print(json.dumps(dict(ok=False, error=type(exc).__name__, locations=trace)), file=sys.stderr)
        raise SystemExit(1)
