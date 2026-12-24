"""Run inside the pinned acceptance environment, on a disposable host only."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import signal
import sqlite3
import subprocess
import tempfile

from autograde.backup_integrity import SnapshotCheckError
from autograde.content_store import ContentService
from autograde.deployment_backup import rehearse_restore
from autograde.platform_auth import secret_digest
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from classroom_https import ROOT
import institution_handover as handover
import semester_recovery


LESSON = b"# Python 3.12\nprint(sum([2, 3]))\n"
SCOPE = hashlib.sha256(b"synthetic classroom").hexdigest()


def _materials(data):
    store = PlatformStateStore(data / "state.sqlite3")
    return ContentService(store, data / "content"), store.get_student_by_key("990001").id


def _publish(data, course):
    service, student = _materials(data)
    draft = service.create(course, title="두 수의 합 · 수업 예제", student_ids=[student], actor="owner")
    key = draft["collection_id"]
    draft = service.upload(course, key, revision=draft["revision"], path="sum.py", data=LESSON, actor="owner")
    release = service.publish(course, key, revision=draft["revision"],
                              idempotency_key="synthetic_recovery_1", actor="owner")
    return release["git_commit"]


def _check_material(data, course, commit):
    service, student = _materials(data)
    one, = service.list_for_student(course, student, subject_scope=SCOPE)
    release = one["release_id"]
    published, = service.history(course, one["collection_id"])
    assert published["release_id"] == release and published["git_commit"] == commit
    assert published["student_ids"] == [student]
    view = service.get_student_manifest(course, student, release, subject_scope=SCOPE)
    item, = view["files"]
    assert item["path"] == "sum.py" and item["sha256"] == hashlib.sha256(LESSON).hexdigest()
    pins = {k: view[k] for k in ("subject_scope", "manifest_id", "manifest_sha256", "generation", "policy_revision")}
    assert service.get_student_object(course, student, release, sha256=item["sha256"], **pins) == LESSON
    assert len(commit) == 40 and all(c in "0123456789abcdef" for c in commit)
    repo = service.git_repository_path(course)
    assert subprocess.check_output(["git", "--git-dir", repo, "show", commit + ":content/sum.py"],
                                   timeout=10) == LESSON


def _device_binding(data, course, authorization, *, revoked):
    """A delayed transfer can outlast a token. Verify revocation independently of expiry."""
    paths = AppPaths(data)
    assert authorization.startswith("Bearer ")
    digest = secret_digest(paths.platform_auth_secret.read_bytes(), "access", authorization.removeprefix("Bearer "))
    # The synthetic service is live. A normal read-only connection sees its committed WAL.
    with closing(sqlite3.connect(paths.database.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        row, = db.execute("""
            SELECT s.session_id, s.token_family_id, s.revoked_at, f.revoked_at, t.state
            FROM platform_sessions AS s
            JOIN platform_students AS p ON p.id=s.student_id
            JOIN platform_token_families AS f ON f.token_family_id=s.token_family_id AND f.student_id=s.student_id
            JOIN platform_refresh_tokens AS t ON t.token_family_id=f.token_family_id
                                             AND t.refresh_token_hash=f.current_refresh_token_hash
            WHERE s.access_token_hash=? AND s.course_key=? AND p.student_key='990001'
        """, (digest, course))
    if revoked:
        assert row[2] and row[3] and row[4] == "revoked"
    else:
        assert row[2:] == (None, None, "active")
    return hashlib.sha256(json.dumps(row[:2]).encode()).hexdigest()


def _reject_withdrawn(transfer, course):
    # Withdraw only in an independent copy. The unchanged reference is used for
    # the real restore. The negative check must fail for this specific reason.
    with tempfile.TemporaryDirectory() as tmp:
        changed = Path(tmp).resolve() / "changed"
        shutil.copytree(transfer / "latest", changed)
        service, student = _materials(changed)
        one, = service.list_for_student(course, student, subject_scope=SCOPE)
        current = service.get(course, one["collection_id"])
        service.withdraw(course, current["collection_id"], revision=current["revision"], actor="owner")
        assert service.list_for_student(course, student, subject_scope=SCOPE) == []
        archive = transfer / "backup.tar.gz"
        pin = json.loads((transfer / "expected.json").read_bytes())["backup"]
        try:
            rehearse_restore(archive, sha256=pin, compare_data_root=changed)
        except SnapshotCheckError as error:
            if error.code == "student_publication_mismatch":
                print("Recovery withdrawal refused", flush=True)
                return
            raise
        raise AssertionError("Stale published collection accepted")


def run(args):
    if not __debug__ or os.geteuid() == 0:
        raise RuntimeError("Use a non-root trial account with assertions enabled")
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    transfer = args.handover
    evidence = transfer / "lesson.json"
    original_course = handover._course
    original_verify = handover.verify_recovered

    def start(source, root, env, web, api, password, image):
        state = original_course(source, root, env, web, api, password, image)
        state = semester_recovery.capture(state, web, transfer)
        commit = _publish(root / "data", state.course)
        _check_material(root / "data", state.course, commit)
        # Leave a live, synthetic device session for the replacement to reject.
        client = demo["connect"](web, api, state.course, "990001", state.pin, state.assignment)
        assert client.authorization and client.request("/v1/accepted-assignments")["assignments"]
        binding = _device_binding(root / "data", state.course, client.authorization, revoked=False)
        with evidence.open("x") as out:
            json.dump(dict(course=state.course, git=commit, device=client.authorization, binding=binding), out)
        print("Recovery lesson and device prepared", flush=True)
        return state

    def resume(state, web, api):
        details = json.loads(evidence.read_bytes())
        evidence.unlink()
        assert state.course == details["course"] and details["device"].startswith("Bearer ")
        demo["Browser"](api, details["device"]).request("/v1/accepted-assignments", expected=(401,))
        print("Recovery prior device denied", flush=True)
        binding = _device_binding(args.site / "server/data", state.course, details["device"], revoked=True)
        assert binding == details["binding"]
        print("Recovery session revocation verified", flush=True)
        _check_material(args.site / "server/data", state.course, details["git"])
        print("Recovery lesson verified", flush=True)
        semester_recovery.verify_recovered(state, web, api, transfer)

    if args.role == "recover" and args.latest:
        _reject_withdrawn(transfer, json.loads(evidence.read_bytes())["course"])
    # Reuse the existing installation, TLS, rotation and restore sequence.
    # Only extend its two classroom callbacks. All clients hit the real services.
    handover._course, handover.verify_recovered = start, resume
    try:
        handover.run_trial(args)
    finally:
        handover._course, handover.verify_recovered = original_course, original_verify


def _terminate(signum, _frame):
    # Let the proxy and supervisor context managers stop their own children.
    # A repeated termination request must not interrupt their finally blocks.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _terminate)
    signal.signal(signal.SIGINT, _terminate)
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("role", choices=("source", "recover"))
    for option in ("kit", "site", "handover"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--latest", action="store_true")
    run(parser.parse_args())
