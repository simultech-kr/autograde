"""Opt-in synthetic HTTPS class with heterogeneous Python failures and corrections.

This complements the two-answer institution throughput trial. Results include
deliberate time limits, so timings must be compared only to the same workload.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from importlib.resources import files
import json
import re
import secrets
import subprocess
import threading
import time

from autograde.platform_bundle import BundleStore
from institution_capacity import _connect, _logout, _verify, _wait
from python_class_load import _enroll, _observe, _seconds, _setup_seats, wave_timing
from test_python_https_classroom import _export, classroom_tls, faculty  # noqa: F401


LESSON = files("autograde").joinpath("workshops", "python_bicycle")
SCORES = {"syntax": 0, "partial": 60, "correct": 100, "execution": 0,
          "private": 80, "output": 80, "timeout": 80, "wrong": 0}
# Each set of ten contains both ordinary errors and a single slow execution.
MIX = ("syntax", "correct", "partial", "execution", "private",
       "partial", "output", "timeout", "wrong", "correct")


def _answer(kind, sequence):
    """Only generate inputs for the isolated runner, never run student code here."""
    solution = LESSON.joinpath("instructor", "solution.py").read_bytes()
    if kind == "syntax":
        code = b"if True\n    print('PRIVATE_STUDENT')\n"
    elif kind == "execution":
        code = (b"minutes = int(input())\nif minutes == 30:\n    print(PRIVATE_STUDENT)\n"
                b"else:\n    raise KeyError('PRIVATE_STUDENT' + str(minutes))\n")
    elif kind == "partial":
        code = LESSON.joinpath("instructor", "partial.py").read_bytes()
    elif kind == "correct":
        code = solution
    elif kind == "wrong":
        code = b"print('PRIVATE_STUDENT')\n"
    else:
        # Only the fourth case fails. A later passing case must still run.
        action = {"private": b"raise KeyError('PRIVATE_STUDENT' + str(minutes))",
                  "output": b"print('x' * 70000)",
                  "timeout": b"import time; time.sleep(4)"}[kind]
        code = solution.split(b"if __name__")[0] + (
            b"minutes = int(input())\nif minutes == 63:\n    " + action
            + b"\nelse:\n    print(rental_fee(minutes))\n")
    # The same path is used by every test and student. Reusing a writable
    # sandbox across cases, seats or submissions would change the score.
    return code + (f"\nfrom pathlib import Path\n"
                   f"Path('/tmp/mixed-class').touch(exist_ok=False)\n"
                   f"# synthetic attempt {sequence}\n").encode()


def _feedback(kind, result):
    rubric = result["rubric"]
    diagnostics = result["diagnostics"]
    cases = [rubric[f"case_{n}"] for n in range(1, 6)]
    visible = json.dumps([rubric, diagnostics], ensure_ascii=False)
    assert not re.search(r"\b(?:63|125)\b|PRIVATE_STUDENT|Traceback|/workspace|세 구간을 채운 뒤 남은 시간", visible)
    for hidden in cases[3:]:
        assert not {"input", "output", "expected_output", "path", "line", "column"} & hidden.keys()
    assert result["score"] == SCORES[kind] == sum(row["score"] for row in cases)
    if kind == "syntax":
        assert rubric["compile"]["status"] == "failed"
        assert all(row["status"] == "blocked" for row in cases)
        assert [(d["code"], d["line"]) for d in diagnostics] == [("python_SyntaxError", 1)]
    else:
        assert rubric["compile"]["status"] == "passed"
        assert all(row["status"] in {"passed", "failed"} for row in cases)
    if kind == "execution":
        assert any(d["code"] == "python_NameError" and d["line"] == 3 for d in diagnostics)
    if kind in {"private", "output", "timeout"}:
        phrase = {"private": "비정상 종료", "output": "output_limit", "timeout": "time_limit"}[kind]
        assert not diagnostics and phrase in cases[3]["feedback"]
        assert [i for i, item in enumerate(cases) if item["status"] == "failed"] == [3]
    if kind == "correct":
        assert not diagnostics


def _wave(demo, store, admin, seats, pins, course, assignment, previous):
    count = len(seats)
    barrier = threading.Barrier(count, timeout=30)
    route = f"/v1/assignments/{assignment}/submissions"
    kinds = ["correct" if previous else MIX[i % len(MIX)] for i in range(count)]
    artifacts = [demo["_submission_bundle"](store, _answer(kind, i + (count if previous else 0)))
                 for i, kind in enumerate(kinds)]
    assert len({a.digest for a in artifacts}) == count

    def submit(i, student, seat):
        artifact = artifacts[i]
        data, key = artifact.path.read_bytes(), secrets.token_hex(16)
        barrier.wait()
        start = time.monotonic()
        reply = seat.client.request(route, archive=data, idempotency_key=key, expected=(202,))
        elapsed = time.monotonic() - start
        sid = reply["submission"]["submission_id"]
        assert not reply["replayed"] and reply["submission"]["source_sha256"] == artifact.digest
        if i % 5 == 0:
            retry = seat.client.request(route, archive=data, idempotency_key=key, expected=(202,))
            assert retry["replayed"] and retry["submission"]["submission_id"] == sid
            assert retry["submission"]["source_sha256"] == artifact.digest
        result = _wait(seat.client, sid, i / count)
        prior = previous[i] if previous else None
        _verify(seat, course, assignment, sid, artifact.digest, SCORES[kinds[i]], prior, result, student)
        _feedback(kinds[i], result)
        if prior:
            earlier = seat.client.request(f"/v1/submissions/{prior[0]}/result")["result"]
            assert (earlier["submission_id"], earlier["score"], earlier["source_sha256"]) == prior[:3]
            assert earlier["diagnostics"] == prior[3] and earlier["rubric"] == prior[4]
        return sid, result["score"], artifact.digest, result["diagnostics"], result["rubric"], elapsed

    with ThreadPoolExecutor(max_workers=count) as pool:
        tasks = [pool.submit(submit, i, student, seat)
                 for i, (student, seat) in enumerate(zip(pins, seats, strict=True))]
        running = _observe(admin.state, assignment, {row[0] for row in previous}, tasks)
        rows = [task.result() for task in tasks]
    report = wave_timing(admin.state, assignment, running, [row[0] for row in rows])
    report.update(https_receipt_seconds=_seconds([row[-1] for row in rows]),
                  cases={kind: kinds.count(kind) for kind in sorted(set(kinds))},
                  verified_replays=len(range(0, count, 5)))
    print("MIXED_TIMING", "corrected" if previous else "first", json.dumps(report, sort_keys=True), flush=True)
    return rows


def test_mixed_python_class_corrects_errors_and_keeps_prior_feedback(classroom_tls, request, tmp_path):
    demo, _, session, teacher, base = classroom_tls
    web, api, course, _, existing, admin, _ = session
    count = request.config.getoption("--classroom-size")
    assert 20 <= count <= 60
    deadline = datetime.now(timezone.utc) + timedelta(minutes=15)
    assignment = demo["publish"](teacher, base, course, admin, due_at=deadline.isoformat())
    pins = _enroll(web.facade.instructor.students, course, count, existing)
    starter = {"main.py": LESSON.joinpath("starter", "main.py").read_bytes()}
    seats, _ = _setup_seats(lambda *args: _connect(demo, starter, *args), web, api, course, assignment, pins, True)
    store = BundleStore(tmp_path / "client-bundles")
    first = _wave(demo, store, admin, seats, pins, course, assignment, ())
    final = _wave(demo, store, admin, seats, pins, course, assignment, first)
    for field in (0, 2):
        assert len({row[field] for row in first + final}) == 2 * count
    seats[1].client.request(f"/v1/submissions/{first[0][0]}/result", expected=(403, 404))
    rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=assignment)
    ids = {entry.student_key: entry.latest_submission_id for entry in rows if entry.student_key in pins}
    assert ids == dict(zip(pins, (item[0] for item in final), strict=True))
    assert all(r.submission_count == 2 and r.latest_score == 100 and r.download_count == 1
               for r in rows if r.student_key in pins)
    _export(teacher, base, submitted=count, missing=len(existing))
    for seat in seats:
        _logout(seat)
    pool = web.readiness_check.workers[0]
    grader = pool.registry.processor(course).grader
    assert pool.healthy and not grader.active_container_names
    remaining = subprocess.check_output([admin.grading_runtime, "ps", "-aq",
        "--filter", f"label={grader.MANAGED_LABEL}=true",
        "--filter", f"label={grader.INSTANCE_LABEL}={grader.instance_label}"], timeout=15)
    assert not remaining.strip()
    print("MIXED_VERIFIED", dict(students=count, submissions=count * 2, workers=pool.worker_count,
                               previous=count, remaining_containers=0), flush=True)
