"""Real loopback server + freshly compiled extension. No IDE install, VM or graded code."""
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess

import pytest

from test_course_portal import claim, connect, portal


ROOT = Path(__file__).resolve().parents[2]
EXTENSION = ROOT / "extensions/vscode"
CLIENT = ROOT / "tests/isolated/ide_receipt85/client.cjs"
COURSE = "come3105"
ASSIGNMENT = "asn_come3105"
KEY = "lost-response-transport-85"


@pytest.fixture(scope="module")
def compiled(tmp_path_factory):
    node = shutil.which("node")
    modules = EXTENSION / "node_modules"
    compiler = modules / "typescript/bin/tsc"
    if not node or not compiler.is_file():
        pytest.skip("Needs Node and the installed VS Code extension dependencies. No download is attempted.")
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "TEMP", "TMP", "TMPDIR") if k in os.environ}
    env["NODE_PATH"] = str(modules)
    major = subprocess.check_output([node, "-p", "process.versions.node.split('.')[0]"], env=env, timeout=10)
    if int(major) < 22:
        pytest.skip("Requires Node 22+ for the IDE HTTP client")
    staging = tmp_path_factory.mktemp("ide-receipt")
    config = staging / "tsconfig.json"
    output = staging / "js"
    # Only the imported graph, always compiled from this tree. Do not read or update the shared out/.
    config.write_text(json.dumps({
        "extends": str(EXTENSION / "tsconfig.json"),
        "include": [str(EXTENSION / f"src/{name}.ts") for name in ("api", "bundle", "receiptCheck")],
        "compilerOptions": {"outDir": str(output), "noEmitOnError": True, "sourceMap": False,
                            "typeRoots": [str(modules / "@types")]},
    }), encoding="utf-8")
    subprocess.run([node, compiler, "--project", config], env=env, cwd=staging, timeout=90, check=True)
    assert (output / "receiptCheck.js").is_file()
    return node, output, env


def receipts(path):
    """Compare against the immutable server-side key mapping, not just the latest code hash."""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""
            SELECT r.idempotency_key, r.submission_id, t.receipt_id, t.source_digest, t.source_size_bytes,
                   r.received_at, t.received_at
            FROM bundle_submission_requests r
            JOIN bundle_submission_idempotency_keys k USING
                (student_id, assignment_id, endpoint, idempotency_key, submission_id, request_hash)
            JOIN bundle_submission_receipts t USING
                (student_id, assignment_id, submission_id, source_digest, source_size_bytes)
            ORDER BY r.rowid""").fetchall()
        for table in ("bundle_submission_requests", "bundle_submission_idempotency_keys", "bundle_submission_receipts"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (len(rows),)
        assert db.execute("SELECT COALESCE(SUM(attempts),0) FROM bundle_submission_admission_counters").fetchone() == (len(rows),)
        assert all(row[5] == row[6] for row in rows)
        return rows


@pytest.mark.parametrize("prior", [False, True], ids=["first", "same-archive-and-timestamp"])
def test_lost_ack_read_only_candidate_then_explicit_exact_replay(compiled, portal, tmp_path, prior):
    node, output, env = compiled
    web, api, services, _, _ = portal
    host, port = api.server_address[:2]
    assert host == "127.0.0.1"
    service = services[COURSE]
    fixed = datetime.now(timezone.utc)
    service._now = lambda: fixed  # Same payload and timestamp cannot identify the second attempt.
    notifications = []
    service.notify_bundle_submission = notifications.append
    _, session = connect(api, claim(web, COURSE))
    answer = tmp_path / "solution"
    answer.mkdir()
    (answer / "answer.txt").write_text("my solution", encoding="utf-8")

    def run(action, *, prior_id=None, key=KEY):
        args = dict(port=port, session=session, action=action, assignmentId=ASSIGNMENT, priorId=prior_id)
        if action != "check":
            args["key"] = key
        child = subprocess.run([node, CLIENT, output], env=env, cwd=answer, timeout=25, text=True,
                               input=json.dumps(args), capture_output=True)
        if child.returncode:
            safe = re.search(r"receipt test assertion failed at (\d+|unknown)", child.stderr)
            pytest.fail(f"{action} failed at client.cjs line {safe[1] if safe else 'unknown'}", pytrace=False)
        return json.loads(child.stdout)

    database = service.state.database
    prior_id = run("prior", key="intentional-prior-85")["id"] if prior else None
    before = receipts(database)
    assert len(before) == int(prior)
    # A lost upload that never reached the API cannot be inferred from an old, identical receipt.
    missing = run("check", prior_id=prior_id)
    assert missing["id"] is None and missing["requests"] == 1
    assert receipts(database) == before
    lost = run("lose", prior_id=prior_id)
    assert lost["lost"] == 3
    accepted = receipts(database)
    assert accepted[:-1] == before
    assert accepted[-1][0] == KEY and accepted[-1][3:5] == (lost["digest"], lost["size"])
    if prior:
        assert before[0][1] == prior_id and prior_id != accepted[-1][1]
        assert before[0][2] != accepted[-1][2] and before[0][3:] == accepted[-1][3:]
        # With no baseline, the two identical uploads cannot safely be distinguished.
        ambiguous = run("check")
        assert ambiguous["id"] is None and ambiguous["requests"] == 1

    # A fresh process receives only the pre-upload baseline and the local bundle, not the lost ID.
    found = run("check", prior_id=prior_id)
    assert found["requests"] == 2 and found["id"] == accepted[-1][1]
    assert receipts(database) == accepted
    assert notifications == [row[1] for row in accepted]
    # A candidate alone cannot prove which key the server accepted. Separately authorize
    # an exact retransmission and verify the replay flag, receipt and notification count.
    replayed = run("replay", prior_id=prior_id)
    assert replayed["id"] == found["id"] and replayed["digest"] == lost["digest"]
    assert receipts(database) == accepted
    assert notifications == [row[1] for row in accepted]
