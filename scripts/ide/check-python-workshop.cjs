'use strict';

// Exercise the installed extension modules in a disposable course. The claim
// travels only over stdin and never appears in the command line or report.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const { randomUUID } = require('node:crypto');
const { setTimeout: wait } = require('node:timers/promises');

async function grade(client, sid) {
  const signal = AbortSignal.timeout(150000);
  while (!signal.aborted) {
    const { state } = await client.getSubmission(sid, signal);
    if (state === 'published') return client.getResult(sid, signal);
    assert.ok(['accepted', 'received', 'queued', 'running', 'graded'].includes(state), state);
    await wait(300);
  }
  throw new Error('No published result within 150 s');
}

async function main() {
  const extension = await fs.realpath(process.argv[2]);
  const version = JSON.parse(await fs.readFile(path.join(extension, 'package.json'), 'utf8')).version;
  const { AutogradeClient, HttpTransport, TokenManager } = require(path.join(extension, 'out/api.js'));
  const { createSubmissionBundle, extractStarterBundle, sha256Hex, writeWorkspaceMarker } = require(path.join(extension, 'out/bundle.js'));
  const { runLocalPractice } = require(path.join(extension, 'out/localPractice.js'));
  const { summarizeResult, resultHtml, feedbackLocation } = require(path.join(extension, 'out/resultSummary.js'));
  let raw = '';
  for await (const data of process.stdin) raw += data;
  const { origin, claim, assignment } = JSON.parse(raw);
  assert.match(origin, /^https?:\/\/127\.0\.0\.1:\d+$/);
  let requests = 0;
  const transport = new HttpTransport(() => origin, (...args) => { requests++; return fetch(...args); });
  const tokens = new TokenManager(transport);
  const client = new AutogradeClient(transport, tokens);
  const signal = AbortSignal.timeout(30000);
  const device = await client.createDeviceAuthorization('Python workshop', version, signal, origin, claim);
  const accepted = await client.redeemAssignmentClaim(claim, device.device_code, signal, origin);
  assert.equal(accepted.assignmentId, assignment);
  await tokens.storeSession(await client.exchangeDeviceCode(device.device_code, signal, origin), origin);
  const scratch = await fs.mkdtemp(path.join(os.tmpdir(), 'autograde-lesson-'));
  try {
    const item = (await client.getAssignments()).find(a => a.id === assignment);
    assert.equal(item?.environmentPackage, 'python-3.12');
    assert.equal(item.remotePracticeEnabled, false);
    const checksExamples = /^0\.5\.\d+$/.test(version) && Number(version.split('.')[2]) >= 34;
    if (checksExamples) {
      assert.deepEqual(item.practiceExamples.map(x => [x.input, x.output]),
        [['30\n', '0\n'], ['50\n', '1000\n'], ['31\n', '500\n']]);
      for (const example of item.practiceExamples)
        assert.deepEqual(Object.keys(example).sort(), ['input', 'output', 'title']);
    }
    const starter = await client.getStarter(assignment, item.starterUrl);
    assert.equal(sha256Hex(starter), item.starterSha256);
    const folder = path.join(scratch, 'assignment');
    await extractStarterBundle(starter, folder);
    assert.deepEqual((await fs.readdir(folder)).sort(), ['README.md', 'main.py']);
    await writeWorkspaceMarker(folder, { schemaVersion: 1, serviceBaseUrl: origin, assignmentId: assignment });
    let material;
    const { validContentPath, syncContent } = require(path.join(extension, 'out/contentSync.js'));
    if (validContentPath('division.py')) {
      const { ContentApi } = require(path.join(extension, 'out/contentApi.js'));
      const api = new ContentApi(client);
      const context = await api.context(signal);
      const { collections } = await api.catalog(context, signal);
      assert.equal(collections.length, 1);
      const reference = await api.manifest(collections[0].release_id, context, signal);
      assert.deepEqual(reference.files.map(f => f.path), ['division.py']);
      const options = { origin, context, root: path.join(scratch, 'materials'), assignmentDirectories: [folder],
        signal, assertCurrent: () => assert.equal(client.getBaseUrl(), origin) };
      const first = await syncContent(api, reference, options);
      const second = await syncContent(api, reference, options);
      assert.equal(first.downloadedFiles, 1);
      assert.equal(second.downloadedFiles, 0);
      assert.equal(second.reusedFiles, 1);
      assert(!(await fs.readdir(folder)).includes('division.py'));
      material = { downloaded: first.downloadedFiles, reused: second.reusedFiles };
    }
    const mainPath = path.join(folder, 'main.py');
    const submit = async () => {
      const source = await createSubmissionBundle(folder);
      const receipt = await client.submitBundle(assignment, source.archive, randomUUID());
      const result = await grade(client, receipt.id);
      return { receipt, result, summary: summarizeResult(result) };
    };
    // Exercise the packaged parser and actual result renderer before the two
    // scored attempts. All three public cases repeat a single runtime error.
    const checks = [
      ['if True\n    print(0)\n', 'main.py:1:8', '콜론', 1],
      ['minutes = int(input())\nif minutes in (30, 50, 31):\n    print(minute)\nelse:\n    raise KeyError("PRIVATE_TEST")\n',
        'main.py:3', '대소문자', 3],
    ];
    const feedback = [];
    for (const [code, location, hint, affected] of checks) {
      await fs.writeFile(mainPath, code);
      const { receipt, result, summary } = await submit();
      assert.equal(result.score, 0);
      assert.deepEqual(result.diagnostics.map(feedbackLocation), [location]);
      assert.equal(summary.items.filter(i => i.needsWork && i.hint?.includes(hint)).length, affected);
      const html = resultHtml(item, result, receipt.id, 'Python');
      assert.ok(html.includes(location) && html.includes(hint));
      assert.doesNotMatch(html, /PRIVATE_TEST|KeyError|Traceback|세 구간을 채운 뒤 남은 시간/);
      feedback.push(location);
    }
    const scores = [];
    let previous, previousBest, localRequests = 0;
    for (const [file, output, expected] of [['partial.py', '0\n', 60], ['solution.py', '500\n', 100]]) {
      const content = await fs.readFile(path.join(__dirname, '../../src/autograde/workshops/python_bicycle/instructor', file), 'utf8');
      await fs.writeFile(mainPath, content);
      const before = requests;
      const stdin = checksExamples ? item.practiceExamples[2].input : '31\n';
      const local = await runLocalPractice({ entrypoint: 'main.py', stdin, files: [{ path: 'main.py', content }] });
      assert.equal(local.status, 'completed', local.stderr);
      assert.equal(local.stdout, output);
      if (checksExamples) {
        const { comparePracticeOutput } = require(path.join(extension, 'out/practiceExamples.js'));
        assert.equal(comparePracticeOutput(local.stdout, item.practiceExamples[2].output).match, expected === 100);
      }
      localRequests += requests - before;
      const { receipt, result, summary } = await submit();
      assert.equal(result.score, expected);
      assert.equal(result.maxScore, 100);
      assert.deepEqual(result.diagnostics, []);
      assert.equal(summary.percent, expected);
      if (!previous) {
        assert.equal(summary.items.filter(i => i.needsWork && i.hint).length, 2);
      } else {
        assert.equal(result.previousBest?.submissionId, previous);
        assert.equal(result.previousBest?.score, 60);
        previousBest = result.previousBest.score;
        assert.equal(summary.items.filter(i => i.needsWork).length, 0);
      }
      previous = receipt.id;
      scores.push(result.score);
    }
    assert.equal(localRequests, 0);
    return { version, scores, previousBest, localRequests, material, feedback, practiceExamples: checksExamples };
  } finally {
    try { await client.revokeCurrentSession(); }
    finally { await fs.rm(scratch, { recursive: true, force: true }); }
  }
}

main().then(report => console.log(JSON.stringify(report))).catch(error => {
  console.error(error.name, error.code || 'workshop-check-failed', error.stack?.split('\n').find(s => s.includes('check-python-workshop.cjs:')));
  process.exitCode = 1;
});
