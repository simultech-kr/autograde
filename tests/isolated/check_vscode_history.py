"""Restore an old submission over HTTP with the compiled VS Code extension.

From the project root, use Python 3.12, Node and an extension checkout with
its npm dependencies installed. Supply --output NEW_DIRECTORY. Only an
isolated loopback CourseAPI and synthetic students are used. No live grader,
IDE window or production credentials are required.
"""
import argparse
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
EXTENSION = ROOT / "extensions/vscode"
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "src")]
import check_nextjs_pilot as pilot
from check_student_portal_fixture import accept_assignment
from autograde.platform_service import StudentPlatformService, SubmissionPolicy
from scripts.maintenance import qa_run


# This driver uses the extension's normal HTTP transport, session manager,
# parser, download integrity checks and bundle code. No interface is mocked.
CLIENT = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {HttpTransport, TokenManager, AutogradeClient, ApiError} = require("./out/api.js");
const {createSubmissionBundle, extractSubmissionBundle, sha256Hex} = require("./out/bundle.js");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const {origin, assignment, codes, ids, sourceHash, extensionVersion} = input;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const transport = new HttpTransport(() => origin);
const tokens = new TokenManager(transport);
const client = new AutogradeClient(transport, tokens);

async function enter(code, studentKey) {
  const device = await client.createDeviceAuthorization("Synthetic test", extensionVersion, undefined, origin, code);
  const claim = await client.redeemAssignmentClaim(code, device.device_code, undefined, origin);
  assert.equal(claim.assignmentId, assignment);
  await tokens.storeSession(await client.exchangeDeviceCode(device.device_code, undefined, origin), origin);
  assert.equal(await client.getAuthenticatedStudentKey(), studentKey);
}

async function verify() {
  await enter(codes[0], "20260001");
  const first = await client.getSubmissionHistory(assignment);
  assert.equal(first.pagination.total, 101);
  assert.equal(first.hasMore, true);
  assert.deepEqual(first.submissions.map(r => r.id), ids.slice(1).reverse());
  const cursor = {...first.pagination, page:2};
  const last = await client.getSubmissionHistory(assignment, cursor);
  assert.equal(last.hasMore, false);
  assert.equal(last.submissions.length, 1);
  const oldest = last.submissions[0];
  assert.equal(oldest.ordinal, 1);
  assert.equal(oldest.id, ids[0]);
  const original = "print('current work')\n";
  fs.mkdirSync("workspace");
  fs.writeFileSync("workspace/main.py", original, {flag:"wx"});
  const bytes = await client.getSubmissionSource(oldest);
  assert.equal(sha256Hex(bytes), sourceHash);
  await extractSubmissionBundle(bytes, "restored");
  assert.equal(fs.readFileSync("restored/main.py","utf8"), "print(1)\n");
  await assert.rejects(extractSubmissionBundle(bytes, "workspace"));
  assert.equal(fs.readFileSync("workspace/main.py","utf8"), original);

  const changed = error => error instanceof ApiError && error.status === 409 && error.code === "history_changed";
  const outgoing = await createSubmissionBundle("workspace");
  const next = await client.submitBundle(assignment, outgoing.archive, "synthetic-history-new");
  assert.ok(!ids.includes(next.id));
  await assert.rejects(client.getSubmissionHistory(assignment, cursor), changed);
  const updated = await client.getSubmissionHistory(assignment);
  assert.equal(updated.pagination.total, 102);
  assert.equal(updated.submissions[0].id, next.id);
  assert.equal(updated.submissions[0].ordinal, 102);
  const refreshed = {...updated.pagination,page:2};
  const final = await client.getSubmissionHistory(assignment, refreshed);
  assert.deepEqual(final.submissions.map(row=>row.id), [ids[1], ids[0]]);
  assert.equal(final.submissions[1].ordinal, 1);
  assert.equal(sha256Hex(await client.getSubmissionSource(final.submissions[1])), sourceHash);

  await client.revokeCurrentSession();
  assert.equal(await tokens.hasSession(), false);
  await enter(codes[1], "20260002");
  await assert.rejects(client.getSubmissionHistory(assignment, refreshed), changed);
  assert.equal((await client.getSubmissionHistory(assignment)).submissions.length, 0);
  await assert.rejects(client.getSubmissionSource(oldest),
    error => error instanceof ApiError && error.status === 404);
  await client.revokeCurrentSession();
  process.stdout.write(JSON.stringify({first:101, latest:102, restored:1,
    original_preserved:true, submission_changed:409, seat_changed:409, other_student_source:404,
    source_sha256:sourceHash, node:process.version}));
}
verify().catch(error => {
  // Never print request credentials, response bodies or the full exception.
  console.error(error.name, error.code, error.status, error.stack?.split("\n").find(x=>x.includes("verify.cjs:")));
  process.exitCode = 1;
});
"""


def inputs():
    paths = [Path(__file__).resolve(), ROOT / "scripts/check_nextjs_pilot.py",
             ROOT / "scripts/check_student_portal_fixture.py",
             *sorted((ROOT / "src/autograde").rglob("*.py")),
             *sorted((EXTENSION / "src").rglob("*.ts")),
             *(EXTENSION / name for name in ("package.json", "package-lock.json", "tsconfig.json"))]
    return sha256(json.dumps([(str(p.relative_to(ROOT)), sha256(p.read_bytes()).hexdigest())
                              for p in paths]).encode()).hexdigest()


def seed(fixture):
    assignment = fixture.assignment(0)
    users = [fixture.state.get_student_password_credential(
        student_key=key, course_key=pilot.COURSE) for key in ("20260001", "20260002")]
    # Put all 101 earlier submissions at exactly the same instant. This forces
    # the receipt order to break ties both before and after the new upload.
    now = fixture.now - timedelta(minutes=1)
    kwargs = dict(state=fixture.state, course_key=pilot.COURSE, server_secret=pilot.SECRET,
                  public_base_url=pilot.API_ORIGIN, bundle_store=fixture.bundles,
                  submission_policy=SubmissionPolicy(max_daily_per_student=110))
    seeder = StudentPlatformService(**kwargs, now=lambda: now)
    token = accept_assignment(seeder, users[0], assignment)
    source = fixture.root / "solutions"
    source.mkdir()
    ids = []
    for version in range(1, 102):
        (source / "main.py").write_text(f"print({version})\n", encoding="utf-8")
        artifact = fixture.bundles.create_from_directory(source, kind="submission")
        if version == 1:
            source_hash = sha256(artifact.path.read_bytes()).hexdigest()
        key = f"history-{version:03d}"
        with artifact.path.open("rb") as stream:
            response = seeder.submit_bundle(token, key, assignment, stream, artifact.compressed_bytes)
        sid = response["submission"]["submission_id"]
        ids.append(sid)
        for status in ("queued", "running"):
            fixture.state.transition_bundle_submission(sid, status, at=now)
        fixture.state.record_bundle_graded_result(sid, result_id=key, score=60, max_score=100, at=now)
        fixture.state.publish_bundle_result(sid, at=now)
    service = StudentPlatformService(**kwargs)
    claims = [service.create_authenticated_assignment_claim(user, assignment)[1] for user in users]
    return (pilot.CourseAPI({pilot.COURSE: service}, pilot.SECRET, courses=fixture.courses),
            dict(assignment=assignment, codes=claims, ids=ids, sourceHash=source_hash,
                 extensionVersion=json.loads((EXTENSION / "package.json").read_bytes())["version"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without Python optimization")
    output = args.output.absolute()
    with qa_run.attempt(output, ROOT.parent / "output") as (work, report):
        before = inputs()
        env = dict(PATH=os.environ["PATH"], NODE_PATH=str(EXTENSION / "node_modules"),
                   TMPDIR=str(work), HOME=str(work), NO_PROXY="127.0.0.1")
        with (work / "compile.log").open("xb") as log:
            subprocess.run(["node", "node_modules/typescript/bin/tsc", "-p", ".", "--sourceMap", "false",
                            "--outDir", work / "out"], cwd=EXTENSION, env=env, check=True,
                           stdout=log, stderr=subprocess.STDOUT, timeout=120)
        (work / "verify.cjs").write_text(CLIENT, encoding="utf-8")
        pilot.STUDENTS = 2
        classroom = work / "classroom"
        classroom.mkdir()
        fixture = pilot.PilotFixture(classroom)
        api, payload = seed(fixture)
        with pilot.serving(api, pilot.API_ORIGIN) as server:
            payload["origin"] = f"http://127.0.0.1:{server.server_address[1]}"
            result = subprocess.run(["node", "verify.cjs"], cwd=work, env=env, check=True, timeout=90,
                                    input=json.dumps(payload).encode(), stdout=subprocess.PIPE)
        summary = json.loads(result.stdout)
        assert summary["source_sha256"] == payload["sourceHash"]
        assert (work / "workspace/main.py").read_bytes() == b"print('current work')\n"
        assert (work / "restored/main.py").read_bytes() == b"print(1)\n"
        with fixture.state._connection() as db:
            rows = db.execute("SELECT student_id, COUNT(*) FROM bundle_submission_receipts GROUP BY student_id").fetchall()
            assert len(rows) == 1 and tuple(rows[0]) == (fixture.students[0][1].id, 102)
        assert inputs() == before
        size = sum(p.lstat().st_size for p in work.rglob("*") if stat.S_ISREG(p.lstat().st_mode))
        report.update(passed=True, production_approved=False, synthetic=True, gui=False, loopback=True,
                      inputs_sha256=before, temporary_file_bytes=size, client=summary)
    print(json.dumps(json.loads((output / "summary.json").read_bytes()), sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
