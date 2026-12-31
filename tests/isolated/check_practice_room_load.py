"""Opt-in concurrent draft collision test on private installations from R10.49.41.

Run with the QA Python (-IB), a clean installed --python venv and --web with
the reviewed semver override, as for check_python_classroom_candidate.py.
The HTTP scenario takes no host or student credentials. It always starts
a new local classroom and publishes a synthetic assignment using Docker.
"""
from argparse import ArgumentParser
import base64
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
from threading import Barrier
from time import monotonic, sleep
from urllib.parse import urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[2]
COUNT = 20
EXTRAS = ("check_practice_room_load", "check_python_classroom_candidate", "institution_capacity",
          "institution_capacity_export", "institution_web_capacity", "test_python_practice_draft_load")
OUTPUT = "practice-concurrency.json"

if __name__ != "__main__" and __name__ != "<run_path>":
    from test_python_https_classroom import classroom_tls, faculty  # noqa: F401


def _post(seat, student, action, version=None, code=None):
    """No retry, redirect, or response logging. Each request gets its own TLS connection."""
    server = seat.portal.server
    url = urlsplit(server.public_base_url)
    assert url.scheme == "https" and url.hostname == "127.0.0.1" and url.port
    form = dict(csrf=seat.course_csrf, revision=seat.revision, action=action)
    if version is not None:
        form["version"] = version
    if code is not None:
        form["source"] = code
    conn = http.client.HTTPSConnection(url.hostname, url.port, timeout=25, context=server.demo_tls_context)
    start = monotonic()
    try:
        conn.request("POST", seat.scope + "/practice-draft", urlencode(form).encode(),
                     {"Cookie": seat.portal.cookie, "Content-Type": "application/x-www-form-urlencoded",
                      "Origin": server.public_base_url})
        response = conn.getresponse()
        raw = response.read()
        if response.status not in (200, 409):
            raise RuntimeError(f"Draft {action} returned HTTP {response.status}")
        body = json.loads(raw)
        delay = monotonic() - start
        assert "no-store" in response.getheader("Cache-Control", "")
    finally:
        conn.close()
    if response.status == 409:
        assert set(body) == {"ok", "error"} and not body["ok"]
        assert set(body["error"]) == {"code", "message"}
        assert body["error"]["code"] == "draft_changed"
        assert version is not None
        assert body["error"]["message"] == (
            "임시본이 변경되었거나 삭제되었습니다. 지금 작성한 코드는 그대로 두고 저장 상태를 다시 확인하세요.")
        return None, delay
    assert response.status == 200 and set(body) == {"ok", "result"} and body["ok"]
    result = body["result"]
    fields = {"schema_version", "student_key", "course_key", "assignment_id", "revision", "practice_draft"}
    assert set(result) == (fields | {"source"} if action == "restore" else fields)
    assert result["student_key"] == student and result["revision"] == seat.revision
    assert seat.scope == f"/student/api/course/{result['course_key']}/assignments/{result['assignment_id']}"
    meta = result["practice_draft"]
    if meta is not None:
        assert set(meta) == {"version", "saved_at"}
        assert re.fullmatch("[0-9a-f]{32}", meta["version"]) and len(meta["saved_at"]) == 27
    return result, delay


def _wave(items, exercise):
    """Force one real simultaneous wave with one fresh connection per tab."""
    ready = Barrier(len(items), timeout=25)

    def send(item):
        ready.wait()
        return exercise(item)

    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        return list(pool.map(send, items))


def _content():
    raw = ("# synthetic " + secrets.token_hex(24) + "\n#").encode().ljust(32768, b"x")
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def test_concurrent_private_editors(classroom_tls, tmp_path):
    from institution_capacity import _logout_portal
    from institution_web_capacity import WebSeat, _connect, _overview
    from python_class_load import _seconds
    from test_python_practice_draft_load import _prepare

    demo, _, (web, api, course, _, _, admin, _), _, _ = classroom_tls
    pins, assignment = _prepare(classroom_tls, COUNT, tmp_path)
    students = list(pins)
    assert len(students) == COUNT

    def check_rows(count):
        with admin.state._connection() as db:
            for table, wanted in (("python_practice_drafts", count), ("bundle_submission_requests", 0),
                                  ("bundle_submission_receipts", 0)):
                assert db.execute(f"SELECT count(*) FROM {table} WHERE assignment_id=?", (assignment,)).fetchone()[0] == wanted

    def connect(key):
        return _connect(demo, web, api, course, key, pins[key], assignment)

    def parallel(keys, fn):
        with ThreadPoolExecutor(max_workers=5) as pool:
            return dict(zip(keys, pool.map(fn, keys), strict=True))

    check_rows(0)
    seats = parallel(students, connect)
    assert len({s.portal.cookie for s in seats.values()}) == COUNT
    initial = _wave(students, lambda key: _post(seats[key], key, "save", "none", _content()))
    seed = {key: reply["practice_draft"]["version"] for key, (reply, _) in zip(students, initial, strict=True)}
    assert len(set(seed.values())) == COUNT
    check_rows(COUNT)

    # Two tabs of the same authenticated session read the same version.
    # Competing writes carry distinct code. The winner is not predetermined.
    candidates = {(key, tab): _content() for key in students for tab in (0, 1)}
    assert len(set(candidates.values())) == 2 * COUNT

    def save(pair):
        key, _ = pair
        return _post(seats[key], key, "save", seed[key], candidates[pair])

    replies = _wave(list(candidates), save)
    results = dict(zip(candidates, replies, strict=True))
    winners = {}
    for key in students:
        (winner,) = [t for t in (0, 1) if results[key, t][0] is not None]
        meta = results[key, winner][0]["practice_draft"]
        assert meta["version"] != seed[key]
        winners[key] = (meta, candidates[key, winner])
    assert len({meta["version"] for meta, _ in winners.values()}) == COUNT
    check_rows(COUNT)

    def reset(key):
        _logout_portal(seats[key])
        assert not seats[key].portal.retries_429

    old_cookies = {seat.portal.cookie for seat in seats.values()}
    parallel(students, reset)

    # Rotate seats. The new user signs in through the preceding user's
    # client after logout. Verify a new cookie and the correct private metadata.
    # An obsolete tab and the neighboring account's draft token must not
    # disclose code, timestamp or version and must not erase the winner.
    neighbors = dict(zip(students, students[1:] + students[:1], strict=True))

    def swap(key):
        reused = seats[neighbors[key]]
        client, scope = reused.portal, reused.scope
        bootstrap = client.request("/student/api/bootstrap")["result"]
        assert not bootstrap["authenticated"]
        credentials = dict(student_key=key, password=pins[key], csrf=bootstrap["csrf"])
        auth = client.request("/student/api/login", form=credentials)["result"]
        assert auth["student"] == {"student_key": key, "verified": True}
        assert client.cookie and client.cookie not in old_cookies
        overview, csrf, revision = _overview(client, scope, course, key, assignment)
        assert not overview["latest"] and not overview["history"]
        assert overview["assignments"][0]["practice_draft"] == winners[key][0]
        public = json.dumps(overview)
        assert "# synthetic " not in public
        for student, (meta, source) in winners.items():
            assert source[:52] not in public
            if student != key:
                assert meta["version"] not in public
        return WebSeat(client, auth["csrf"], scope, csrf, revision)

    renewed = parallel(students, swap)
    assert len({s.portal.cookie for s in renewed.values()}) == COUNT

    def restore(key):
        seat = renewed[key]
        meta, expected = winners[key]
        peer = winners[neighbors[key]][0]["version"]
        own = _post(seat, key, "status")[0]
        assert own["practice_draft"] == meta
        assert _post(seat, key, "restore", peer)[0] is None
        assert _post(seat, key, "delete", seed[key])[0] is None
        result, seconds = _post(seat, key, "restore", meta["version"])
        assert result["practice_draft"] == meta and result["source"] == expected
        return seconds

    restored = _wave(students, restore)
    check_rows(COUNT)

    # R10.49.41 counted 140 draft POSTs and 60 subsequent cleanup requests
    # against its course budget. Repeat the same test with no artificial
    # break for the isolated draft budget on R10.49.42.
    cleanup_delay = 0 if os.environ.get("AUTOGRADE_QA_DRAFT_BURST") == "1" else 6
    print(f"20 draft collisions and restores verified. Cleanup delay {cleanup_delay}s.", flush=True)
    sleep(cleanup_delay)

    def clear(key):
        seat = renewed[key]
        token = winners[key][0]["version"]
        assert _post(seat, key, "delete", token)[0]["practice_draft"] is None
        assert _post(seat, key, "status")[0]["practice_draft"] is None
        assert _post(seat, key, "restore", token)[0] is None
        _logout_portal(seat)
        assert not seat.portal.retries_429

    parallel(students, clear)
    check_rows(0)
    report = dict(students=COUNT, source_bytes=32768, collisions=COUNT, concurrent_writers=COUNT * 2,
                  initial_saves=COUNT, winning_updates=COUNT, rejected_stale_saves=COUNT,
                  rejected_stale_deletes=COUNT, rotated_clients=COUNT, private_overviews=COUNT,
                  denied_peer_versions=COUNT, restored_exact_winners=COUNT, rejected_after_delete=COUNT,
                  logouts_verified=COUNT * 2, drafts_remaining=0, submission_requests=0, receipts=0,
                  cleanup_delay_seconds=cleanup_delay, workload_draft_requests=140, cleanup_draft_requests=60,
                  cache_control_no_store=True, no_retries=True, loopback_https=True, synthetic=True,
                  production_approved=False,
                  seconds=dict(first_save=_seconds([t for _, t in initial]),
                               collision=_seconds([t for _, t in replies]), restore=_seconds(restored)))
    with (ROOT / OUTPUT).open("x") as file:
        json.dump(report, file, sort_keys=True)


def test_official_during_drafts(classroom_tls, request, tmp_path):
    from test_python_practice_draft_load import _roundtrip

    # The concurrent readers use separate connections and no automatic retries.
    # Read-only status checks must not disclose code or advance a saved version.
    def status_burst(seat, student, head):
        for _ in range(9):
            row, _ = _post(seat, student, "status")
            assert row["practice_draft"] == head

    result = _roundtrip(classroom_tls, request, tmp_path, pressure=status_burst)
    assert result["students"] == result["exported"] == result["previous_best_verified"] == COUNT
    assert result["receipts"] == COUNT * 2
    result.update(parallel_status_requests=COUNT * 2 * 9)
    (ROOT / "mixed.json").write_text(json.dumps(result, sort_keys=True))


def _run(qa_site):
    if not __debug__ or not sys.flags.isolated or sys.prefix == sys.base_prefix:
        raise ValueError("Use a clean, isolated venv")
    sys.path.append(str(ROOT / "tests/isolated"))
    import check_python_classroom_candidate as candidate
    site = Path(sysconfig.get_path("purelib")).resolve()
    count = candidate.verify_install(site, ROOT / candidate.WHEEL)
    import autograde
    from autograde.python_lab_browser import read_template, PAGE
    sys.path.append(qa_site)
    import pytest
    from check_first_course import IMAGE

    def imports():
        for name, mod in tuple(sys.modules.items()):
            if name == "autograde" or name.startswith("autograde."):
                assert Path(mod.__file__).resolve().is_relative_to(site / "autograde")

    imports()
    template = ROOT / PAGE
    template.write_bytes(read_template(ROOT / candidate.LAB, packaged=True))
    os.environ["AUTOGRADE_PYTHON_LAB_HTML"] = str(template)
    args = candidate.autosave_args(ROOT, IMAGE)
    module = "tests/isolated/check_practice_room_load.py"
    args[0] = module + "::test_concurrent_private_editors"
    gradebook = os.environ.get("AUTOGRADE_QA_MIXED_GRADES") == "1"
    if gradebook:
        args.insert(1, module + "::test_official_during_drafts")
    # Avoid printing request payloads or client state if a check fails.
    args.extend(["--assert=plain", "--show-capture=no", "-s"])
    if pytest.main(args):
        raise RuntimeError("Private draft concurrency check failed")
    imports()
    assert not any((ROOT / "build").glob("tls-class-*"))
    result = json.loads((ROOT / OUTPUT).read_bytes())
    if gradebook:
        result["separate_gradebook_trial"] = json.loads((ROOT / "mixed.json").read_bytes())
    result.update(installed_package_files=count, wheel_sha256=candidate.digest(ROOT / candidate.WHEEL),
                  exercise_lab_sha256=candidate.digest(ROOT / candidate.LAB), native_nginx=True,
                  http_server="uvicorn-asgi", check="PASSED",
                  next_build_id=(ROOT / "web/.next/BUILD_ID").read_text().strip(), image=IMAGE,
                  installed_imports_checked=True, temporary_classroom_removed=True)
    (ROOT / OUTPUT).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


def prepare(root, archive, expected, web):
    sys.path.insert(0, str(ROOT / "tests/isolated"))
    import check_python_classroom_candidate as candidate
    candidate.stage(root, archive, expected, web)
    for name in EXTRAS:
        path = "tests/isolated/" + name + ".py"
        shutil.copyfile(ROOT / path, root / path)
    return candidate.build_web(root, _environment())


def _environment():
    env = {key: os.environ[key] for key in ("PATH", "HOME", "DOCKER_CONTEXT", "DOCKER_CONFIG", "TMPDIR", "LANG",
                                           "AUTOGRADE_QA_DRAFT_BURST", "AUTOGRADE_QA_MIXED_GRADES")
           if key in os.environ}
    env.update(NEXT_TELEMETRY_DISABLED="1", PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    return env


def run(root, python, evidence, archive_sha256, semver):
    if os.path.lexists(evidence):
        raise FileExistsError(evidence)
    command = 'import runpy,sys;runpy.run_path(sys.argv[1])["_run"](sys.argv[2])'
    subprocess.run([python.absolute(), "-IB", "-c", command, root / "tests/isolated/check_practice_room_load.py",
                    sysconfig.get_path("purelib")], env=_environment(), cwd=root, timeout=300, check=True)
    result = json.loads((root / OUTPUT).read_bytes())
    result.update(archive_sha256=archive_sha256, **semver)
    with evidence.open("x") as report:
        report.write(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or os.geteuid() == 0 or os.environ.get("DOCKER_HOST"):
        raise ValueError("Use isolated Python with a local grading engine as a regular user")
    parser = ArgumentParser(description=__doc__)
    for key in ("archive", "web", "python", "evidence"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--immediate-cleanup", action="store_true",
                        help="Stress the same source IP with 200 requests including immediate cleanup. Fail on any 429.")
    parser.add_argument("--with-gradebook", action="store_true",
                        help="Also run a fresh class with 20 students submitting twice while their drafts are read.")
    args = parser.parse_args()
    os.environ["AUTOGRADE_QA_DRAFT_BURST"] = "1" if args.immediate_cleanup else "0"
    os.environ["AUTOGRADE_QA_MIXED_GRADES"] = "1" if args.with_gradebook else "0"
    if os.path.lexists(args.evidence):
        raise FileExistsError(args.evidence)
    with TemporaryDirectory(prefix="ag-practice-", dir="/tmp") as scratch:
        stage = Path(scratch).resolve()
        verified = prepare(stage, args.archive, args.sha256, args.web)
        run(stage, args.python, args.evidence, args.sha256, verified)
