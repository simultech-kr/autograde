"use strict";

// Run the compiled client and its real polling timer, without the VS Code UI.
// Single-use synthetic credentials arrive on stdin. Never log the server body.
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const out = path.resolve(process.argv[2]);
const { AutogradeClient, HttpTransport, TokenManager } = require(path.join(out, "api.js"));
const { SubmissionResultMonitor } = require(path.join(out, "submissionResultMonitor.js"));

async function exercise(input) {
  const { origin, assignment, digest, prior } = input;
  assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/);
  assert.match(assignment, /^[a-zA-Z0-9_-]+$/);
  const endpoint = "/v1/assignments/" + assignment + "/submissions";
  const posts = [], details = [], polls = [];
  let receiptPath;
  const transport = new HttpTransport(() => origin, async (url, init) => {
    const target = new URL(url);
    assert.equal(target.origin, origin);
    assert.equal(target.search, "");
    if (init.method === "POST") {
      assert.equal(target.pathname, endpoint);
      assert.equal(posts.length, 0);
      posts.push(Date.now());
    } else {
      assert.equal(init.method, "GET");
      assert(init.body == null && receiptPath);
      if (target.pathname === receiptPath) polls.push(performance.now());
      else {
        assert.equal(target.pathname, receiptPath + "/result");
        details.push(performance.now());
      }
    }
    const response = await fetch(target, {...init, redirect: "error"});
    assert.equal(response.status, init.method === "POST" ? 202 : 200);
    return response;
  });
  const tokens = new TokenManager(transport);
  await tokens.storeSession({ access_token: input.access, expires_in: 600, refresh_token: "unused" }, origin);
  const client = new AutogradeClient(transport, tokens, async () => {});
  const receipt = await client.submitBundle(assignment, Buffer.from(input.archive, "base64"), input.key);
  assert.equal(receipt.replayed, false);
  assert.equal(receipt.sourceDigest, digest);
  assert.match(receipt.id, /^bsub_[a-zA-Z0-9_-]+$/);
  assert.notEqual(receipt.id, prior);
  receiptPath = "/v1/submissions/" + receipt.id;
  console.log(JSON.stringify({submission_id: receipt.id}));
  const monitor = new SubmissionResultMonitor(client);
  let slow = false, queued = false;
  try {
    await new Promise((resolve, reject) => {
      monitor.start(monitor.begin(), {
        submission: receipt, isSessionCurrent: () => true, onAuthenticationRequired: () => reject(),
        onUpdate: ({result, watching, notice}) => {
          try {
            assert.equal(result.sourceDigest, digest);
            if (result.state === "published") {
              assert(!watching && queued && slow);
              assert.equal(result.score, 100);
              assert.equal(result.previousBest?.score, 60);
              assert.equal(result.previousBest?.submissionId, prior);
              resolve();
            } else {
              assert(watching && result.score === undefined);
              assert(["received", "accepted", "queued", "running"].includes(result.state));
              if (result.previousBest) {
                assert.equal(result.previousBest.score, 60);
                assert.equal(result.previousBest.submissionId, prior);
              }
              queued ||= result.state === "queued";
              slow ||= notice.includes("15초");
            }
          } catch (error) { reject(error); }
        }
      });
    });
  } finally {
    monitor.cancel();
    await tokens.clear();
  }
  const longGaps = polls.slice(1).filter((t, i) => t - polls[i] >= 14900).length;
  assert(longGaps >= 3 && polls.length <= 40 && details.length === 1 && posts.length === 1);
  console.log(JSON.stringify({posts: posts.length, polls: polls.length, result_reads: details.length,
    slow_intervals: longGaps, current: 100, previous: 60}));
}

const deadline = setTimeout(() => process.exit(2), 220000);
exercise(JSON.parse(fs.readFileSync(0, "utf8"))).then(() => clearTimeout(deadline),
  () => { process.stderr.write("Isolated extension receipt check failed.\n"); process.exit(1); });
