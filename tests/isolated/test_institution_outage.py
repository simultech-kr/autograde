"""Disposable Python class. Lose the real supervisor during a resubmission wave.

This is NOT a host power-loss or disk-loss simulation. No signal is sent to
a PID from a file, socket or command line. Only the test's own child is killed.
"""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

import pytest


N = 20
WORKERS = 4


def _wait(condition, message, timeout=120):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if condition():
            return
        time.sleep(.25)
    raise RuntimeError(message)


def _loopback(root, ports):
    config = root / "config/nginx.conf"
    text = re.sub(r"^user [^\n]+;\n", "", config.read_text(), flags=re.M)
    for port in ports:
        text = text.replace(f"listen {port} ssl;", f"listen 127.0.0.1:{port} ssl;")
    assert re.findall(r"^\s*listen\s+([^;]+);", text, flags=re.M) == [f"127.0.0.1:{p} ssl" for p in ports]
    config.write_text(text)
    return config


@contextmanager
def _owned_supervisor(root, env, run):
    # Normal preflight, including listener checks. Do not run two supervisors.
    assert run("start")["running"]
    assert run("stop")["portal_shutdown"] == "clean"
    argv = [root / ".venv/bin/python", root / "source/scripts/deploy/supervisor.py", "--root", root]
    with (root / "logs/supervisor.log").open("ab") as log:
        child = subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=log, start_new_session=True)

    def ready():
        assert child.poll() is None
        status = run("status")
        if status.get("control_unavailable") or not status["running"]:
            return False
        for port in (18080, 18081, 18082):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)):
                    return False
        return True

    try:
        _wait(ready, "supervisor not ready")
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=150)
        _wait(lambda: not run("status")["running"], "workers did not drain", 180)


def _check(run):
    health = run("check")
    for key in ("internal", "https"):
        assert len(health[key]) == 8 and all(health[key].values())


def _submit_again(seats, sources):
    from institution_web_capacity import _post
    barrier = threading.Barrier(N, timeout=30)

    def submit(index, seat):
        answer = sources[int(index % 2 == 0)] + b"\n# " + secrets.token_hex(8).encode() + b"\n"
        form = dict(csrf=seat.course_csrf, revision=seat.revision, request_id=secrets.token_hex(16),
                    source=base64.urlsafe_b64encode(answer).decode("ascii").rstrip("="))
        barrier.wait()
        receipt = _post(seat, form)
        assert receipt["replayed"] is False
        return form, receipt, answer

    with ThreadPoolExecutor(max_workers=N) as pool:
        return list(pool.map(submit, range(N), seats))


def _pending(state, trial):
    with state._connection() as db:
        count, pending = db.execute("""
            SELECT count(*), count(*) - count(g.published_at)
            FROM bundle_submission_receipts t LEFT JOIN bundle_submission_results g USING(submission_id,student_id)
            WHERE t.assignment_id=? AND t.course_key=?""", (trial.assignment, trial.course)).fetchone()
    assert count == 2 * (N + 1)
    return pending


def _check_students(demo, web, trial, pins, roster, posts, previous):
    from institution_capacity import _login
    from institution_web_capacity import WebSeat, _overview, _post, _private_results, _restore_wave, _visible

    def confirm(i, student):
        old = previous[i]
        invalid = old.portal.request(old.scope, expected=(401, 403))
        assert "result" not in invalid
        portal, csrf = _login(demo, web, student, pins[student])
        _, token, revision = _overview(portal, old.scope, trial.course, student, trial.assignment)
        seat = WebSeat(portal, csrf, old.scope, token, revision)
        form, receipt, answer = posts[i]
        assert revision == form["revision"]
        url = seat.scope + "/submissions"
        lookup = dict(action="lookup", csrf=token, request_id=form["request_id"])
        replayed = dict(receipt, replayed=True)
        assert portal.request(url, form=lookup)["result"] == replayed
        assert _post(seat, dict(form, csrf=token)) == replayed
        other, other_receipt, _ = posts[(i + 1) % N]
        for foreign in (dict(lookup, request_id=other["request_id"]),
                        dict(action="restore", csrf=token, submission_id=other_receipt["submission_id"],
                             revision=revision)):
            denied = portal.request(url, form=foreign, expected=(404,))
            assert "result" not in denied
        prior, latest = roster[student]
        assert latest[3] == answer
        _visible(seat, trial, student, latest, prior)
        return seat

    with ThreadPoolExecutor(max_workers=6) as pool:
        seats = list(pool.map(confirm, range(N), pins))
    _restore_wave(seats, trial, {key: roster[key] for key in pins})
    _private_results(seats, trial, roster[next(iter(pins))][-1])
    return seats


def _exercise(stage, source, web, api, ports, image, run, env, password):
    import test_python_institution_install as suite
    from classroom_https import ROOT
    from institution_capacity import _enroll, _guard, _reconcile, _roster
    from institution_capacity_export import verify_exports
    from institution_web_capacity import _connect, _grant, _wave
    from recovered_python_class import _teacher

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    root = stage / "server"
    conf = _loopback(root, ports)
    files = source / "src/autograde/workshops/python_bicycle/instructor"
    sources = [(files / name).read_bytes() for name in ("partial.py", "solution.py")]
    with _owned_supervisor(root, env, run) as child, suite._proxy(root, conf, env, web):
        _check(run)
        trial = suite._course(source, root, env, web, api, password, image)
        teacher, _ = _teacher(demo, trial, web)
        trial = replace(trial, counter=int(time.time()) // 30)
        admin = suite._assignment_admin(root, image)
        _guard(web, api, admin.paths.root, N)
        pins = _roster(N, trial.pin)
        roster = {key: [] for key in pins}
        _enroll(demo, teacher, web, trial.course, pins)
        detail = f"/courses/{trial.course}/instructor/assignments/{trial.assignment}"
        for action in ("practice-sharing", "web-submission"):
            _grant(demo, teacher, detail, action)
        seats = [_connect(demo, web, api, trial.course, key, pin, trial.assignment) for key, pin in pins.items()]
        print("20 students ready, grading first wave", flush=True)
        _wave(admin, trial, seats, roster, sources, False)
        posts = _submit_again(seats, sources)
        started = time.monotonic()
        child.kill()
        assert child.wait(timeout=10) < 0
        pending = _pending(admin.state, trial)
        assert pending > 0, "The grading wave finished before interruption"
        print("Supervisor lost, unpublished submissions", pending, flush=True)

    drained = round(time.monotonic() - started, 2)
    for log in ("portal.log", "web.log"):
        assert b'"event":"supervisor_lost"' in (root / "logs" / log).read_bytes()
    leftover = _pending(admin.state, trial)
    assert 0 < leftover <= pending, "The restart must process queued answers"
    for i, (key, (_, receipt, answer)) in enumerate(zip(pins, posts, strict=True)):
        sid = receipt["submission_id"]
        assert receipt["student_key"] == key and receipt["assignment_id"] == trial.assignment
        record = admin.state.get_bundle_receipt(sid)
        assert record.received_at == receipt["received_at"] and record.runner_image == image
        roster[key].append((sid, 100 if i % 2 == 0 else 60, record.source_digest, answer))
    roster["990001"] = [(trial.first, 60, trial.first_digest, sources[0]),
                        (trial.final, 100, trial.final_digest, sources[1])]
    for phase in ("restart", "restore"):
        try:
            assert all(run("start")["checks"].values())
            with suite._proxy(root, conf, env, web):
                _check(run)
                print(phase, "routes ready, checking answers and grade exports", flush=True)
                seats = _check_students(demo, web, trial, pins, roster, posts, seats)
                teacher, _ = _teacher(demo, trial, web)
                trial = replace(trial, counter=int(time.time()) // 30)
                _reconcile(suite._assignment_admin(root, image).state, trial, roster, web_users=pins)
                verify_exports(teacher, trial.course, trial.assignment, roster)
        finally:
            assert run("stop")["portal_shutdown"] == "clean"
        if phase == "restart":
            vault = stage / "transfer"
            vault.mkdir(mode=0o700)
            snapshot = run("backup", "--destination", vault)
            archive = Path(snapshot["archive"])
            assert archive.parent == vault and sha256(archive.read_bytes()).hexdigest() == snapshot["sha256"]
            # Production paths in receipts must match. Set aside the whole
            # stopped test install, then install an empty target at that path.
            prior = stage / "offline"
            root.rename(prior)
            assert run("install")["status"] == "installed"
            restored = run("restore", "--archive", archive, "--sha256", snapshot["sha256"],
                           "--compare-data-root", prior / "data")
            assert restored["restored"] and not restored["started"] and restored["restored_course_count"] == 1
            assert restored["checks"]["seat_history_compared"] and not run("status")["running"]
            conf = _loopback(root, ports)
    return dict(workers=WORKERS, web_students=N, additional_ide_student=1, receipts=2*(N+1), results=2*(N+1),
                unpublished_at_interruption=pending, unpublished_after_drain=leftover, drain_seconds=drained,
                restart_and_fresh_restore=True, latest_and_best_exports=True, old_web_sessions_rejected=True,
                private_answers_verified=N, same_request_replays_per_phase=N, foreign_lookups_denied_per_phase=N,
                foreign_restores_denied_per_phase=N, routes_per_phase=dict(internal=8, https=8))


def test_institution_outage(request, isolated_image, tmp_path):
    option = request.config.getoption
    if not (option("--rehearse-institution-install") and option("--candidate-archive")
            and option("--candidate-sha256") and option("--isolated-grading-runtime") == "docker"
            and os.name == "posix" and sys.version_info >= (3, 12) and __debug__):
        pytest.skip("Opt in with an isolated Docker runtime and a pinned institutional archive")
    import test_python_institution_install as suite
    from classroom_https import LOOPBACK, _certificate, _ports

    pin = option("--candidate-sha256")
    with tempfile.TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as tmp:
        stage = Path(tmp).resolve()
        source = suite._extract_release(Path(option("--candidate-archive")), pin, stage / "kit")
        root, profile = stage / "server", stage / "local.json"
        tls, ports = _certificate(stage), _ports(2)
        web, api = (SimpleNamespace(public_base_url=f"https://{LOOPBACK}:{p}", demo_tls_context=tls) for p in ports)
        host = "macos" if sys.platform == "darwin" else "ubuntu"
        values = json.loads((source / f"config/deployment/institution-{host}.example.json").read_text())
        assert values["http_server"] == "uvicorn-asgi"
        values.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                      runner_image=isolated_image, web_url=web.public_base_url, api_url=api.public_base_url,
                      allowed_cidrs=["127.0.0.1/32"], worker_count=WORKERS)
        profile.write_text(json.dumps(values))
        env = dict(os.environ, NEXT_TELEMETRY_DISABLED="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
                   SSL_CERT_FILE=str(stage / "ca.pem"))
        env.pop("PYTHONPATH", None)
        env.pop("VIRTUAL_ENV", None)

        def command(action, *args):
            return [sys.executable, "-B", source / "scripts/deploy/deploy.py", action, "--profile", profile, *args]

        def run(action, *args):
            result = subprocess.run(command(action, *args), cwd=source, env=env, capture_output=True, timeout=500)
            assert result.returncode == 0, result.stderr[-800:]
            return json.loads(result.stdout.decode().strip().splitlines()[-1])["result"]

        assert run("install")["status"] == "installed"
        password = secrets.token_urlsafe(28)
        suite._init_account(command("init-admin", "--username", "owner", "--name", "시험 관리자"), env, password)
        metrics = _exercise(stage, source, web, api, ports, isolated_image, run, env, password)
    (tmp_path / "outage.json").write_text(json.dumps(dict(kit_sha256=pin, **metrics), indent=2) + "\n")
