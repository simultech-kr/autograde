"use strict";

// Run one phase per process. The synthetic credentials are never on the command line.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { AutogradeClient, HttpTransport, TokenManager, ApiError } = require(path.join(process.argv[2], "api.js"));
const { createSubmissionBundle } = require(path.join(process.argv[2], "bundle.js"));
const { findReceiptCandidate } = require(path.join(process.argv[2], "receiptCheck.js"));

async function run({port, session, action, assignmentId, priorId, key}) {
  assert(Number.isSafeInteger(port) && port > 0 && port <= 65535);
  const origin = "http://127.0.0.1:" + port;
  const target = "/v1/assignments/" + encodeURIComponent(assignmentId);
  const history = target + "/history";
  const requests = [];
  const delivered = [];
  const bundle = await createSubmissionBundle(process.cwd());
  const checking = action === "check";

  async function exchange(url, init) {
    const {origin: server, pathname, search} = new URL(url);
    assert.equal(server, origin);
    assert.equal(search, "");
    requests.push([init.method, pathname]);
    if (checking) {
      // No retry, token refresh or implicit submit is allowed in this isolated phase.
      assert.equal(init.method, "GET");
      assert(init.body == null);
      assert(pathname === history || /^\/v1\/submissions\/bsub_[A-Za-z0-9_-]+$/.test(pathname));
      return fetch(url, init);
    }
    assert(["prior", "lose", "replay"].includes(action));
    assert.equal(init.method, "POST");
    assert.equal(pathname, target + "/submissions");
    assert.equal(init.headers.get("Idempotency-Key"), key);
    assert(Buffer.from(init.body).equals(Buffer.from(bundle.archive)));
    const response = await fetch(url, init);
    assert.equal(response.status, 202);
    if (action === "lose") {
      // The actual service has accepted the request. Never give its response
      // body, status, replay flag or submission identifier to the client.
      assert((await response.arrayBuffer()).byteLength > 0);
      delivered.push(202);
      throw new TypeError("synthetic lost response");
    }
    const audit = await response.clone().json();
    assert.equal(audit.replayed, action === "replay");
    delivered.push(202);
    return response;
  }

  const transport = new HttpTransport(() => origin, exchange);
  const tokens = new TokenManager(transport);
  await tokens.storeSession(session, origin);
  const client = new AutogradeClient(transport, tokens, async () => {});
  const info = {assignmentId, bundleSha256: bundle.sha256, archiveBytes: bundle.archive.byteLength, priorId};
  const result = {digest: "sha256:" + bundle.sha256, size: info.archiveBytes};
  if (checking) {
    assert.equal(key, undefined);
    const receipt = await findReceiptCandidate(client, info, () => true);
    const expected = [["GET", history]];
    if (receipt) {
      assert.notEqual(receipt.id, priorId);
      assert.equal(receipt.sourceDigest, result.digest);
      expected.push(["GET", "/v1/submissions/" + receipt.id]);
    }
    assert.deepEqual(requests, expected);
    return {...result, id: receipt?.id ?? null, requests: requests.length};
  }
  if (action === "lose") {
    await assert.rejects(client.submitBundle(assignmentId, bundle.archive, key),
      error => error instanceof ApiError && error.status === 0 && error.code === "network_error");
    assert.deepEqual(delivered, [202, 202, 202]);
    assert.equal(requests.length, 3);
    return {...result, lost: delivered.length};
  }
  const receipt = await client.submitBundle(assignmentId, bundle.archive, key);
  assert.equal(receipt.sourceDigest, result.digest);
  assert.deepEqual(delivered, [202]);
  assert.equal(requests.length, 1);
  return {...result, id: receipt.id};
}

run(JSON.parse(fs.readFileSync(0, "utf8"))).then(value => {
  process.stdout.write(JSON.stringify(value));
}).catch(error => {
  // Only a line number for this helper may escape, never real request headers or response bodies.
  const line = /client\.cjs:(\d+)/.exec(error?.stack)?.[1] ?? "unknown";
  process.stderr.write("receipt test assertion failed at " + line + "\n");
  process.exitCode = 1;
});
