'use strict';

// The official-grading pytest supplies a disposable loopback course and a one-time fixture code on stdin.
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { setTimeout: wait } = require('node:timers/promises');

async function publishedResult(client, id) {
  const signal = AbortSignal.timeout(45_000);
  while (!signal.aborted) {
    const { state } = await client.getSubmission(id, signal);
    if (state === 'published') return client.getResult(id, signal);
    assert.ok(!['rejected', 'infra_failed', 'assessment_failed', 'cancelled'].includes(state),
      'Official grading ended in state ' + state);
    await wait(250);
  }
  throw new Error('Official grader did not publish the submitted version within 45 seconds');
}

async function main() {
  assert.equal(process.platform, 'linux');
  assert.notEqual(process.getuid(), 0, 'Run the student package as an ordinary Linux user');
  const root = await fs.realpath(process.argv[2]);
  const manifest = JSON.parse(await fs.readFile(path.join(root, 'linux-package.json'), 'utf8'));
  assert.equal(manifest.arch, process.arch);
  assert.equal(await fs.realpath(process.execPath), await fs.realpath(path.join(root, manifest.node)));
  const extension = path.join(root, manifest.editorRoot, 'extensions/autograde');
  const { AutogradeClient, HttpTransport, TokenManager } = require(path.join(extension, 'out/api.js'));
  const { createSubmissionBundle, extractStarterBundle, sha256Hex, writeWorkspaceMarker } = require(path.join(extension, 'out/bundle.js'));
  const { runLocalPractice } = require(path.join(extension, 'out/localPractice.js'));

  let settings = '';
  for await (const data of process.stdin) settings += data;
  const { origin, claim } = JSON.parse(settings);
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
  const assignmentId = 'qa_py312';
  let requests = 0;
  const transport = new HttpTransport(() => origin, (...args) => {
    requests++;
    return fetch(...args);
  });
  const tokens = new TokenManager(transport);
  const client = new AutogradeClient(transport, tokens);
  const signal = AbortSignal.timeout(90000);
  const device = await client.createDeviceAuthorization('Ubuntu package QA', manifest.extensionVersion, signal, origin, claim);
  const accepted = await client.redeemAssignmentClaim(claim, device.device_code, signal, origin);
  assert.equal(accepted.assignmentId, assignmentId);
  await tokens.storeSession(await client.exchangeDeviceCode(device.device_code, signal, origin), origin);

  const temporary = await fs.mkdtemp(path.join(os.tmpdir(), 'autograde-linux-student-'));
  try {
    const selected = (await client.getAssignments()).find(item => item.id === assignmentId);
    assert.equal(selected?.environmentPackage, 'python-3.12');
    assert.equal(selected.remotePracticeEnabled, false);
    const starter = await client.getStarter(assignmentId, selected.starterUrl);
    assert.equal(sha256Hex(starter), selected.starterSha256);
    const folder = path.join(temporary, 'assignment');
    await extractStarterBundle(starter, folder);
    await writeWorkspaceMarker(folder, { schemaVersion: 1, serviceBaseUrl: origin, assignmentId });
    const mainPath = path.join(folder, 'main.py');
    const submissions = [];
    for (const [expectedOutput, expectedScore] of [['21\n', 2], ['42\n', 10]]) {
      if (submissions.length) {
        await fs.writeFile(mainPath, 'import sys\nassert sys.version_info[:2] == (3, 12)\nprint(int(input()) * 2)\n');
      }
      const before = requests;
      const local = await runLocalPractice({ entrypoint: 'main.py', stdin: '21\n',
        files: [{ path: 'main.py', content: await fs.readFile(mainPath, 'utf8') }] });
      assert.equal(local.status, 'completed', local.stderr);
      assert.equal(local.stdout, expectedOutput);
      assert.equal(requests, before, 'Local practice issued a server request');
      assert.equal((await client.getSubmissionHistory(assignmentId)).submissions.length, submissions.length);
      const source = await createSubmissionBundle(folder);
      const receipt = await client.submitBundle(assignmentId, source.archive, randomUUID());
      const result = await publishedResult(client, receipt.id);
      assert.equal(result.score, expectedScore);
      assert.equal(result.maxScore, 10);
      if (submissions.length) {
        assert.equal(result.previousBest?.submissionId, submissions[0].id);
        assert.equal(result.previousBest?.score, submissions[0].score);
      }
      submissions.push({ id: receipt.id, score: result.score });
    }
    return { version: manifest.extensionVersion, submissions };
  } finally {
    try { await client.revokeCurrentSession(); }
    finally { await fs.rm(temporary, { recursive: true, force: true }); }
  }
}

main().then(result => console.log(JSON.stringify(result))).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
