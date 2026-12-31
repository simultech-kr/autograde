"""Upgrade and roll back a disposable 40-seat installation, including a batch retry.

Only the new portal's temporary Docker socket alias is interrupted. Neither
the Docker daemon nor any host endpoint, context or service is modified.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys
import tarfile
from threading import Barrier
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_progress_upgrade as update
from check_login_upgrade import (N, _answers, _history, _installed, _metrics, _owner, _owner_enrollment,
                                 _setup_seats, ide, kit, verify_exports, verify_sources)
from scripts.portal_update import retry_release as release


def _docker(app, *args):
    return subprocess.check_output(["docker", *args], cwd=app.stage, env=app.env, timeout=20,
                                   stderr=subprocess.PIPE, text=True).strip()


@contextmanager
def _endpoint(app):
    """Only the synthetic installation's child processes see this temporary path."""
    assert app.stage.resolve(strict=True) == app.stage and app.stage.stat().st_uid == os.getuid() != 0
    assert app.stage.name.startswith("ag-setup-") and app.root == app.stage / "server"
    assert not any(key.startswith("DOCKER_") for key in app.env)
    address = _docker(app, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    assert address.startswith("unix:///") and not any(c.isspace() for c in address)
    socket = Path(address.removeprefix("unix://")).resolve(strict=True)
    assert socket.is_socket()
    identity = socket.stat()
    info = ["info", "--format", "{{.ID}}"]
    original = _docker(app, *info)
    link = app.stage / "grade.sock"
    assert original and len(os.fsencode(link)) <= 100 and not os.path.lexists(link)
    link.symlink_to(socket)
    app.env["DOCKER_HOST"] = "unix://" + str(link)
    try:
        assert _docker(app, *info) == original
        yield link, socket, identity, original
    finally:
        del app.env["DOCKER_HOST"]
        if os.path.lexists(link):
            assert link.is_symlink() and link.readlink() == socket
            link.unlink()


def _audits(admin, trial):
    with admin.state._connection() as db:
        return [tuple(row) for row in db.execute(
            "SELECT * FROM bundle_grading_retries WHERE course_key=? ORDER BY retry_id", (trial.course,))]


def _submitted(trial, seats, sources):
    gate = Barrier(N, timeout=30)
    path = f"/v1/assignments/{trial.assignment}/submissions"

    def submit(i):
        good = i % 2 == 0
        bundle, digest, key = sources[int(good)][i]
        assert "sha256:" + sha256(bundle).hexdigest() == digest
        with tarfile.open(fileobj=BytesIO(bundle), mode="r:gz") as archive:
            content = archive.extractfile("main.py").read()
        gate.wait()
        client = seats[i].client
        response = client.request(path, archive=bundle, idempotency_key=key, expected=(202,))
        row = response["submission"]
        assert not response["replayed"] and row["source_sha256"] == digest
        if i % 5 == 0:
            again = client.request(path, archive=bundle, idempotency_key=key, expected=(202,))
            assert again["replayed"] and again["submission"]["submission_id"] == row["submission_id"]
        return row["submission_id"], 100 if good else 60, digest, content

    with ThreadPoolExecutor(max_workers=N) as pool:
        return list(pool.map(submit, range(N)))


def _recover(app, demo, teacher, admin, trial, seats, roster, sources, endpoint):
    link, socket, identity, original = endpoint
    assert link == app.stage / "grade.sock" and link.is_symlink() and link.readlink() == socket
    assert not _audits(admin, trial)
    link.unlink()
    try:
        attempts = _submitted(trial, seats, sources)
        ids = {row[0] for row in attempts}
        assert len(ids) == N
        deadline = time.monotonic() + 120
        while True:
            with admin.state._connection() as db:
                rows = {row[0]: tuple(row[1:]) for row in db.execute(
                    "SELECT submission_id,state,failure_code,updated_at FROM bundle_submission_requests "
                    "WHERE assignment_id=?", (trial.assignment,)) if row[0] in ids}
            assert len(rows) == N and all(r[0] in {"accepted", "queued", "running", "infra_failed"}
                                          for r in rows.values())
            if all(r[:2] == ("infra_failed", "sandbox_execution_failed") for r in rows.values()):
                break
            if time.monotonic() >= deadline:
                raise TimeoutError("Not all synthetic cases reached the interruption state")
            time.sleep(.5)
    finally:
        assert os.path.samestat(identity, socket.stat())
        link.symlink_to(socket)
    assert _docker(app, "info", "--format", "{{.ID}}") == original
    originals = {sid: admin.state.get_bundle_receipt(sid) for sid in ids}
    path = f"/courses/{trial.course}/instructor/submissions/interrupted"
    page = teacher.request(path)
    selected = dict(re.findall(r'name="(retry_bsub_[^"]+)" value="([^"]+)"', page.decode()))
    assert selected == {"retry_" + sid: row[2] for sid, row in rows.items()}
    form = dict(csrf=demo["field"](page, "csrf"), confirm="yes", **selected)
    stale = {**form, next(iter(selected)): "stale"}
    teacher.request(path, form=stale, expected=(409,))
    assert not _audits(admin, trial)
    receipt = teacher.request(path, form=form, expected=(303,))
    assert re.fullmatch(re.escape(path) + r"/requests/[0-9]{20}-[0-9a-f]{32}", receipt)
    token = receipt.rsplit("/", 1)[1]
    teacher.request(path, form=form, expected=(409,))
    audit = _audits(admin, trial)
    assert len(audit) == N and {r[1] for r in audit} == ids and len({r[6] for r in audit}) == 1
    assert all(r[3] == rows[r[1]][2] and r[4] == "sandbox_execution_failed"
               and r[5] and r[5] != "shared-instructor" for r in audit)
    print("All 40 interruptions recovered on the original receipts, monitoring grades", flush=True)
    snapshots = 0
    completed = 0
    deadline = time.monotonic() + 360
    while True:
        view = teacher.request(receipt + "/status")
        snapshots += 1
        assert view["token"] == token and len(view["rows"]) == N and completed <= view["completed"] <= N
        completed = view["completed"]
        assert view["pending"] == N - completed
        held = view["metrics"]["held"]
        assert 0 <= held <= completed
        assert view["metrics"] == dict(pending=N - completed, published=completed - held, held=held,
                                      attention=0, superseded=0)
        assert all(set(r) == {"label", "tone", "newer"} and not r["newer"] for r in view["rows"])
        if completed == N and not held:
            break
        if time.monotonic() >= deadline:
            raise TimeoutError("Recovery request still pending")
        time.sleep(3)
    assert receipt.encode() in teacher.request(path)
    html = teacher.request(receipt)
    assert all((f"/submissions/{sid}").encode() in html for sid in ids)

    def verify(i, key):
        sid, score, digest, _ = attempts[i]
        seat = seats[i]
        result = seat.client.request(f"/v1/submissions/{sid}/result")["result"]
        ide._verify(seat, trial.course, trial.assignment, sid, digest, score, roster[key][0], result, key)
        assert admin.state.get_bundle_receipt(sid) == originals[sid]

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(verify, range(N), roster))
    for history, attempt in zip(roster.values(), attempts, strict=True):
        history.append(attempt)
    return dict(interrupted=N, published=completed, receipt_checks=N, snapshots=snapshots,
                stale_rejected=True, duplicate_rejected=True, rollback_audits=N,
                fault="temporary_local_socket_alias_unavailable"), audit


def exercise(app, args):
    if (not __debug__ or os.getuid() == 0 or app.root != app.stage / "server"
            or not app.stage.name.startswith("ag-setup-") or app.stage.resolve(strict=True) != app.stage
            or os.path.lexists(app.root) or not all(p.is_absolute() for p in (args.updater, args.target))
            or [app.web.public_base_url, app.api.public_base_url] != [f"https://127.0.0.1:{p}" for p in app.ports]):
        raise ValueError("Expected a fresh loopback-only installation")
    ide._guard(app.web, app.api, app.root / "data", N)
    help_text = subprocess.check_output([sys.executable, "-ISB", args.updater, "--help"], timeout=30,
                                        cwd=app.stage, env=app.env).decode()
    assert release.COMMITS[2][:12] in help_text and "recover-upgrade" in help_text
    original = app.manifest
    assert app.log["archive_sha256"] == release.INSTALLERS[args.operator, 1]
    target = update._manifest(args.target, args.operator, installers=release.INSTALLERS)
    assert original != target
    demo = runpy.run_path(str(kit.ROOT / "scripts/demo_python_class.py"))
    owner, password = (secrets.token_urlsafe(26) for _ in range(2))
    app.install()
    app.accounts(owner, password)
    assert _installed(app, original) == app.log["wheel_sha256"]
    starter = {"main.py": (app.source / "src/autograde/workshops/python_bicycle/starter/main.py").read_bytes()}
    pins = ide._roster(N, None)
    sources = _answers(N)
    roster = {key: [] for key in pins}
    assert app.log['source_commit'] == release.COMMITS[1]
    logins = []

    def enter(teacher, operator, *, rolled_back=False):
        def connect(web, api, course, student, pin, assignment):
            if not rolled_back:
                return ide._connect(demo, starter, web, api, course, student, pin, assignment)
            portal, csrf = ide._login(demo, web, student, pin)
            return SimpleNamespace(portal=portal, csrf=csrf)
        seats, _ = _setup_seats(connect, app.web, app.api, trial.course, trial.assignment, pins, True)
        assert len(seats) == N
        logins.append(len(seats))
        _metrics(operator, teacher, upgraded=True)
        print('Verified concurrent logins and operations panel', len(seats), flush=True)
        return seats

    with app.serving():
        teacher, base, course, seed = _owner_enrollment(app, demo, owner, password)
        last = int(time.time()) // 30
        admin = kit._assignment_admin(app.root, args.image)
        ide._enroll(demo, teacher, app.web, course, pins)
        assignment = demo["publish"](teacher, base, course, admin)
        trial = SimpleNamespace(course=course, assignment=assignment)
        operator, last = _owner(demo, app.web, owner, seed, last)
        seats = enter(teacher, operator)
        ide._wave(admin, trial, seats, roster, sources, False)
        for seat in seats:
            ide._logout(seat)
    print("Original scores verified", flush=True)
    upgrade = update._switch(app, args, target, students=N)
    target_wheel = _installed(app, target)
    assert target_wheel != app.log["wheel_sha256"]
    with _endpoint(app) as link, app.serving():
        teacher, _ = kit._login(demo, app.web, "faculty", password)
        operator, last = _owner(demo, app.web, owner, seed, last)
        seats = enter(teacher, operator)
        _history(trial, seats, roster)
        admin = kit._assignment_admin(app.root, args.image)
        progress, audit = _recover(app, demo, teacher, admin, trial, seats, roster, sources, link)
        verify_exports(teacher, course, assignment, roster)
        for seat in seats:
            ide._logout(seat)
    before = verify_sources(admin, trial, roster)
    assert before["receipts"] == before["published"] == before["archives"] == 2 * N
    print("Updated class, resubmissions, histories and exports verified", flush=True)
    rollback = update._switch(app, args, original, rollback=True, students=N)
    assert _installed(app, original) == app.log["wheel_sha256"]
    restored = kit._assignment_admin(app.root, args.image)
    assert verify_sources(restored, trial, roster) == before and _audits(restored, trial) == audit
    with app.serving():
        teacher, _ = kit._login(demo, app.web, "faculty", password)
        operator, _ = _owner(demo, app.web, owner, seed, last)
        seats = enter(teacher, operator, rolled_back=True)
        _history(trial, seats, roster, rolled_back=True)
        assert _audits(restored, trial) == audit
        verify_exports(teacher, course, assignment, roster)
        for seat in seats:
            ide._logout_portal(seat)
    app.backup(0, receipts=2 * N)
    assert app.invoke("status")["running"] is False
    kit.check_ports()
    improved = sum(first[1] < second[1] for first, second in roster.values())
    assert improved == N // 2
    print("Restored program, latest and best scores, originals and exports verified", flush=True)
    result = dict(synthetic=True, students=N, submissions=2 * N, improved=improved, regressed=N - improved,
                  upgrade=upgrade, rollback=rollback, student_source_downloads=3 * N, originals_matched=True,
                  instructor_exports=["latest", "best"], stale_backup_rejected=True, up_to_date_verified=True,
                  final_backup_receipts=2 * N, stopped=True, cross_student_denials=N, login_successes=logins,
                  login_panel=[True] * 3, recovery=progress, target_wheel_sha256=target_wheel, cli_help=True)
    return result


if __name__ == "__main__":
    # The offline guest consumes the verified updater and needs no build tools.
    from scripts import build_retry_update

    os.umask(0o077)
    update.run_rehearsal(__doc__, release.INSTALLERS, build_retry_update.package, exercise)
