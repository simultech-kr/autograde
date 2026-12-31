import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, AutogradeClient, receiptMayExist } from "../api";
import { ReceiptChecks, findReceiptCandidate, matchesReceipt, matchingPendingReceipt, reviewableInterruption, sameBundle } from "../receiptCheck";
import { normalizeAssignments, normalizeSubmission } from "../helpers";
import { EphemeralStudentState } from "../studentSessionState";
import type { SubmissionVersion } from "../submissionHistory";
import { resultHtml } from "../resultSummary";

const origin = "https://class.example";
const bundle = {sha256: "d".repeat(64), archive: new Uint8Array(42)};
const target = {assignmentId: "task", bundleSha256: bundle.sha256, archiveBytes: 42, priorId: "bsub_previous"};
const row: SubmissionVersion = {
  id: "bsub_new", assignmentId: "task", state: "queued", receivedAt: "2026-09-19T01:00:02.000000Z",
  sourceDigest: bundle.sha256, sourceSize: 42,
};
const previous = {...row, id: target.priorId};
const receipt = normalizeSubmission({submission: {
  assignment_id: "task", submission_id: row.id, received_at: row.receivedAt, source_size_bytes: 42,
  source_sha256: "sha256:" + bundle.sha256, state: "published",
}})!;

test("a lost reply is scoped to its assignment and session, not the assignment list or shared profile", () => {
  const state = new EphemeralStudentState();
  const index = state.receipts;
  const before = index.snapshot();
  const upload = index.start(origin, "task", target.priorId, bundle, undefined);
  assert.equal(before(), false);
  const assignments = [{id: "task", title: "A"}, {id: "other", title: "B"}];
  const sending = index.project(origin, assignments);
  assert.equal(sending[0]?.receiptCheck, "sending");
  assert.equal(sending[1]?.receiptCheck, undefined);
  assert.throws(() => index.start(origin, "task", null, bundle, upload), /접수 상태/);
  index.finish(upload, "uncertain");
  assert.equal(index.project(origin, assignments)[0]?.receiptCheck, "uncertain");
  assert.equal(index.project("https://another.example", sending)[0]?.receiptCheck, undefined);
  assert(!JSON.stringify(index.project(origin, assignments)).includes(upload.key));
  assert(!JSON.stringify(index.project(origin, assignments)).includes(bundle.sha256));
  state.clear();
  index.finish(upload, "uncertain");
  assert.equal(index.get(origin, "task"), undefined);
  assert.deepEqual(index.project(origin, sending), assignments);
});

test("same bytes keep the first key and baseline; a changed answer needs its own request", () => {
  const index = new ReceiptChecks();
  const first = index.start(origin, "task", target.priorId, bundle, undefined);
  index.finish(first, "uncertain");
  const pending = index.get(origin, "task")!;
  assert.throws(() => index.start(origin, "task", null, bundle, undefined), /접수 상태/);
  assert(sameBundle(pending, bundle));
  assert(!sameBundle(pending, {...bundle, archive: new Uint8Array(43)}));
  const again = index.start(origin, "task", row.id, bundle, pending);
  assert.equal(again.key, first.key);
  assert.equal(again.priorId, first.priorId);
  index.finish(again, "rejected", pending);
  assert.equal(index.get(origin, "task"), pending);
  const changed = index.start(origin, "task", row.id, {...bundle, sha256: "e".repeat(64)}, pending);
  assert.notEqual(changed.key, first.key);
  assert.equal(changed.priorId, row.id);
  index.finish(again, "confirmed");
  assert.equal(index.get(origin, "task"), changed);
  index.finish(changed, "confirmed");
  assert.equal(index.get(origin, "task"), undefined);
  assert.notEqual(index.start(origin, "task", row.id, bundle, undefined).key, first.key);
});

test("only the current matching pending bundle can suggest opening an existing receipt", () => {
  const latestSubmission = {...receipt, state: "queued"};
  const assignment = {id: "task", title: "Task", latestSubmission};
  for (const state of ["received", "queued", "running", "graded", "result_pending"]) {
    const pending = {...latestSubmission, state};
    assert.equal(matchingPendingReceipt({...assignment, latestSubmission: pending}, bundle), pending);
  }
  for (const state of ["published", "infra_failed", "failed", "rejected"]) {
    assert.equal(matchingPendingReceipt({...assignment, latestSubmission: {...latestSubmission, state}}, bundle), undefined);
    assert.equal(matchingPendingReceipt({...assignment, latestSubmission: {...latestSubmission, state}}, bundle,
      {includePublished: true})?.id, state === "published" ? latestSubmission.id : undefined);
  }
  assert.equal(matchingPendingReceipt({...assignment, id: "other"}, bundle), undefined);
  assert.equal(matchingPendingReceipt({...assignment, receiptCheck: "uncertain"}, bundle), undefined);
  assert.equal(matchingPendingReceipt({...assignment, receiptCheck: "sending"}, bundle), undefined);
  assert.equal(matchingPendingReceipt(assignment, {...bundle, sha256: "e".repeat(64)}), undefined);
  assert.equal(matchingPendingReceipt(assignment, {...bundle, archive: new Uint8Array(43)}), undefined);
});

test("an interrupted receipt is reusable only for the acknowledged, identical answer", () => {
  const latestSubmission = {...receipt, state: "infra_failed", gradingInterrupted: true};
  const assignment = {id: "task", title: "Task", latestSubmission};
  assert.equal(matchingPendingReceipt(assignment, bundle), latestSubmission);
  assert.equal(matchingPendingReceipt({...assignment, receiptCheck: "uncertain"}, bundle), undefined);
  assert.equal(matchingPendingReceipt({...assignment, id: "another"}, bundle), undefined);
  assert.equal(matchingPendingReceipt(assignment, {...bundle, sha256: "f".repeat(64)}), undefined);
  assert.equal(matchingPendingReceipt(assignment, {...bundle, archive: new Uint8Array(43)}), undefined);
  assert.equal(matchingPendingReceipt({...assignment, latestSubmission: {...latestSubmission, state: "rejected"}}, bundle), undefined);
});

test("a fresh accepted list offers an interrupted receipt without inferring equal files across web and IDE", () => {
  const remote = {assignment_id: "task", submission_id: row.id, received_at: row.receivedAt,
    state: "infra_failed", delivery_mode: "bundle", failure: {code: "worker_interrupted"}};
  const read = (change: object) => normalizeAssignments({assignments: [{assignment_id: "task", delivery_mode: "bundle",
    latest_submission: {...remote, ...change}}]})[0]!;
  for (const metadata of [{}, {source_sha256: "sha256:" + "f".repeat(64), source_size_bytes: 42},
    {source_sha256: "sha256:" + bundle.sha256, source_size_bytes: 43}]) {
    const assignment = read(metadata);
    assert.equal(reviewableInterruption(assignment)?.id, row.id);
    assert.equal(matchingPendingReceipt(assignment, bundle), undefined);
    for (const receiptCheck of ["sending", "uncertain"] as const) {
      assert.equal(reviewableInterruption({...assignment, receiptCheck}), undefined);
    }
  }
  for (const change of [{assignment_id: "other"}, {assignment_id: undefined}, {submission_id: "bad"},
    {received_at: undefined}, {received_at: "bad"}, {delivery_mode: "repository"},
    {state: "running"}, {failure: {code: "unknown"}}, {failure: undefined}]) {
    assert.equal(reviewableInterruption(read(change)), undefined);
  }
});

test("a receipt must match the entire uploaded archive and current assignment", () => {
  assert(matchesReceipt(receipt, target));
  for (const change of [
    {id: target.priorId}, {id: "req_1"}, {assignmentId: "other"}, {sourceSize: undefined},
    {sourceSize: 41}, {sourceDigest: bundle.sha256}, {sourceDigest: "sha256:"+"e".repeat(64)}, {receivedAt: undefined},
  ]) assert(!matchesReceipt({...receipt, ...change}, target));
});

for (const [caseName, rows, hasMore, priorId, expected] of [
  ["a unique new receipt", [row, previous], false, previous.id, true],
  ["a new receipt with an anchor in the last 100", [row, previous], true, previous.id, true],
  ["no prior submission", [row], false, null, true],
  ["a previously graded answer only", [previous], false, previous.id, false],
  ["history after truncation", [row], true, null, false],
  ["missing anchor", [row], false, previous.id, false],
  ["two matching new answers", [row, {...row, id: "bsub_other"}, previous], false, previous.id, false],
  ["an older identical answer", [previous, row], false, previous.id, false],
  ["unrelated digest", [{...row, sourceDigest: "0".repeat(64)}, previous], false, previous.id, false],
  ["different file size", [{...row, sourceSize: 1}, previous], false, previous.id, false],
] as const) {
  test("GET-only confirmation with "+caseName, async () => {
    const calls: string[] = [];
    const candidate = await findReceiptCandidate({
      async getSubmissionHistory(id) { calls.push(id); return {submissions: [...rows], hasMore}; },
      async getSubmission(id) { calls.push(id); return receipt; },
    }, {...target, priorId}, () => true);
    assert.deepEqual(calls, expected ? ["task", row.id] : ["task"]);
    assert.equal(candidate, expected ? receipt : undefined);
  });
}

test("only verified history entries survive receipt changes and session replacement", async () => {
  for (const stage of ["before", "list", "receipt", "time", "size", "id"]) {
    let active = stage !== "before";
    const value = await findReceiptCandidate({
      async getSubmissionHistory() {
        assert(active);
        if (stage === "list") active = false;
        return {submissions: [row, previous], hasMore: false};
      },
      async getSubmission() {
        assert(active);
        if (stage === "receipt") active = false;
        return {...receipt, ...(stage === "time" ? {receivedAt: "now"} : stage === "size" ? {sourceSize: 43} :
          stage === "id" ? {id: "bsub_other"} : {})};
      },
    }, target, () => active);
    assert.equal(value, undefined);
  }
});

test("a history panel never labels the selected grade as this upload", () => {
  const history = resultHtml({id: "task", title: "Lab"}, {
    state: "published", score: 4, maxScore: 10, diagnostics: [], rubric: [],
    previousBest: {submissionId: previous.id, receivedAt: previous.receivedAt, score: 9, maxScore: 10},
  }, receipt.id, "동일 파일의 접수 기록 · 이번 전송 확인 필요", {history: true});
  assert.match(history, /선택한 접수 점수/);
  assert.match(history, /선택한 접수 이전 최고점/);
  assert.doesNotMatch(history, /이번 제출 점수|이번 제출 이전 최고점/);
});

test("lost acceptance followed by a definite refusal is still uncertain", async () => {
  for (const initial of [0, 429, 503]) {
    let count = 0;
    const client = new AutogradeClient({
      getBaseUrl: () => origin,
      async request() {
        if (count++ === 0) throw new ApiError("retry", initial, "network_error");
        throw new ApiError("past deadline", 403, "closed");
      },
      requestBytes: async () => new Uint8Array(),
    } as ConstructorParameters<typeof AutogradeClient>[0], {
      hasSession: async () => true, storeSession: async () => {}, clear: async () => {}, getAccessToken: async () => "test",
    }, async () => {});
    await assert.rejects(client.submitBundle("task", bundle.archive, "same-key"),
      error => error instanceof ApiError && receiptMayExist(error) === (initial !== 429));
    assert.equal(count, 2);
  }
  for (const status of [0, 408, 500, 502, 504]) assert(receiptMayExist(new ApiError("error", status)));
  for (const status of [400, 403, 413, 422, 429]) assert(!receiptMayExist(new ApiError("error", status)));
});
