import test from "node:test";
import assert from "node:assert/strict";
import { ApiError, bootstrap, entryURL, results, resultsURL, terminalError } from "../src/lib/api/client.ts";
import { ContractError, parseResults, parseProgress } from "../src/lib/contracts/instructor.ts";
import { defaultQuery, filterKey, pageURL, parseQuery, pollDelay } from "../src/features/results/query.ts";
import { availableModules } from "../src/features/registry.ts";
import { sampleBootstrap, sampleResults } from "./fixtures.ts";

test("a grading snapshot must agree with the list and the count of unfinished submissions", () => {
  const grading_progress = {assignment_id: "", submitted: 3, completed: 1, running: 0, waiting: 1,
    awaiting_publication: 1, oldest_pending_at: sampleResults.server_time};
  assert.deepEqual(parseResults({...sampleResults, grading_progress}).grading_progress, grading_progress);
  assert.deepEqual(parseProgress({...sampleResults, grading_progress}).grading_progress, grading_progress);
  for (const bad of [{waiting: -1}, {waiting: 3}, {running: .5}, {submitted: 1}, {oldest_pending_at: null},
    {oldest_pending_at: "never"}, {awaiting_publication: 2}, {waiting: 0}]) {
    assert.throws(() => parseProgress({...sampleResults, grading_progress: {...grading_progress, ...bad}}), ContractError);
  }
  for (const bad of [{running: 1}, {submitted: 4}, {assignment_id: "other"}]) {
    assert.throws(() => parseResults({...sampleResults, grading_progress: {...grading_progress, ...bad}}), ContractError);
  }
});

test("entry stays in the instructor authentication routes and never accepts a return URL", () => {
  assert.equal(entryURL("come2201"), "/instructor/api/v1/entry?screen=results&course_key=come2201");
  assert.equal(entryURL("come2201", "lab-01"), "/instructor/api/v1/entry?screen=results&course_key=come2201&assignment_id=lab-01");
  assert.equal(entryURL("", "lab-01"), entryURL());
  assert.equal(entryURL("come2201", "//other"), entryURL("come2201"));
});
test("results query pins snapshot for paging and omits it only on explicit refresh", () => {
  const url = resultsURL("come2201", { ...defaultQuery, page: 2, student: "가상 & 학생" }, "a".repeat(64));
  const p = new URL(url, "https://example.test").searchParams;
  assert.equal(p.get("version"), "a".repeat(64)); assert.equal(p.get("student"), "가상 & 학생"); assert.equal(p.get("page"), "2");
  assert.ok(!resultsURL("come2201", defaultQuery).includes("version="));
});
test("test-result filters round trip only with one assignment and a supported outcome and case number", () => {
  const assigned = { ...defaultQuery, assignment: "observer" };
  const params = (url: string) => new URL(url, "https://example.test").searchParams;
  for (const caseFilter of ["precheck", "failed:1", "blocked:9", "failed:10", "blocked:49", "failed:50",
    "resolved:1", "repeated:13", "regressed:50"]) {
    const q = { ...assigned, caseFilter };
    assert.deepEqual(parseQuery(params(pageURL("come2201", q))), q);
    assert.equal(params(resultsURL("come2201", q)).get("case_filter"), caseFilter);
    assert.equal(params(entryURL("come2201", "observer", caseFilter)).get("case_filter"), caseFilter);
    assert.notEqual(filterKey(q), filterKey(assigned));
    assert.equal(filterKey(q), filterKey({ ...q, page: 3 }));
    assert.equal(parseQuery(new URLSearchParams({ case_filter: caseFilter })).caseFilter, "");
    assert.equal(params(entryURL("come2201", "", caseFilter)).has("case_filter"), false);
    assert.equal(params(resultsURL("come2201", { ...defaultQuery, caseFilter })).has("case_filter"), false);
  }
  for (const value of ["precheck:1", "precheck\n", "failed:0", "blocked:51", "failed:02", "passed:1", "failed:1\n", "blocked:2&version=bad",
    "resolved:0", "regressed:51", "repeated:01", "compared:3", "constructor:1", "repeated:1\n"]) {
    const q = parseQuery(new URLSearchParams({ assignment_id: assigned.assignment, case_filter: value }));
    assert.equal(q.caseFilter, "");
    assert.equal(params(pageURL("come2201", q)).has("case_filter"), false);
    assert.equal(params(entryURL("come2201", "observer", value)).has("case_filter"), false);
  }
});

test("an unavailable test group never renders unfiltered, pending or cross-assignment results", async () => {
  const original = globalThis.fetch;
  const q = { ...defaultQuery, assignment: "observer", caseFilter: "failed:1" };
  const payload = { ...sampleResults, total: 1, summary: { ...sampleResults.summary, scope: "assignment" } };
  const row = { ...sampleResults.rows[0], state: "published" };
  const counts = { total: 1, perfect: 0, improved: 0, cases: [{ index: 1, evaluation: "", failed: 1, passed: 0, blocked: 0 }] };
  const load = (patch: object) => {
    globalThis.fetch = async () => Response.json({ ...payload, rows: [row], case_insights: counts, ...patch });
    return results("come2201", q, new AbortController().signal);
  };
  try {
    assert.deepEqual((await load({})).case_insights, counts);
    assert.deepEqual((await load({ case_insights: undefined, total: 0, rows: [] })).rows, []);
    await assert.rejects(load({ case_insights: undefined }), ContractError);
    await assert.rejects(load({ total: 2 }), ContractError);
    await assert.rejects(load({ rows: [{ ...row, state: "queued" }] }), ContractError);
    await assert.rejects(load({ rows: [{ ...row, assignment_id: "other" }] }), ContractError);
  } finally { globalThis.fetch = original; }
});
test("precheck filter never widens to all blocked students when the cause is unavailable", async () => {
  const original = globalThis.fetch;
  const q = { ...defaultQuery, assignment: "observer", caseFilter: "precheck" };
  const row = { ...sampleResults.rows[0], state: "published" };
  const payload = { ...sampleResults, rows: [row], total: 1, summary: { ...sampleResults.summary, scope: "assignment" } };
  const counts = { total: 2, perfect: 0, improved: 0, cases: [{ index: 1, evaluation: "", failed: 0, passed: 0, blocked: 2 }] };
  const failures = { ...counts, precheck_failed: 1, precheck_language: "python" };
  const load = (case_insights: object, total: number) => {
    globalThis.fetch = async () => Response.json({ ...payload, case_insights, total });
    return results("come2201", q, new AbortController().signal);
  };
  try {
    assert.deepEqual((await load(failures, 1)).case_insights, failures);
    await assert.rejects(load(failures, 2), ContractError);
    await assert.rejects(load(counts, 1), ContractError);
  } finally { globalThis.fetch = original; }
});
test("comparison filters require the exact outcome, matching cohort size, and at least two attempts", async () => {
  const original = globalThis.fetch;
  const payload = { ...sampleResults, total: 1, summary: { ...sampleResults.summary, scope: "assignment" } };
  const row = { ...sampleResults.rows[0], state: "published" };
  const counts = { index: 1, evaluation: "", failed: 2, passed: 1, blocked: 0 };
  const entry = { ...counts, compared: 3, resolved: 1, repeated: 1, regressed: 1 };
  try {
    for (const kind of ["resolved", "repeated", "regressed"]) {
      const q = { ...defaultQuery, assignment: "observer", caseFilter: kind + ":1" };
      const load = (item: object, patch = {}) => {
        globalThis.fetch = async () => Response.json({ ...payload, rows: [row],
          case_insights: { total: 3, perfect: 1, improved: 0, cases: [item] }, ...patch });
        return results("come2201", q, new AbortController().signal);
      };
      assert.equal((await load(entry)).total, 1);
      await assert.rejects(load(counts), ContractError);
      await assert.rejects(load({ ...entry, compared: 2, [kind]: 0 }), ContractError);
      await assert.rejects(load(entry, { total: 2 }), ContractError);
      await assert.rejects(load(entry, { rows: [{ ...row, submission_count: 1 }] }), ContractError);
      assert.equal((await load(counts, { rows: [], total: 0 })).total, 0);
    }
  } finally { globalThis.fetch = original; }
});

test("URL filter parsing is bounded and page changes share a scope", () => {
  const q = parseQuery(new URLSearchParams({ student: "x".repeat(101), page: "NaN", status: "bad", sort: "bad", assignment_id: "gone" }));
  assert.equal(q.student.length, 100); assert.equal(q.page, 1); assert.equal(q.assignment, "gone"); assert.equal(q.status, "all");
  assert.equal(filterKey(q), filterKey({ ...q, page: 2 }));
  assert.ok(pageURL("come2201", q).includes("assignment_id=gone"));
});
test("terminal authorization errors stop; transient errors back off without busy retries", () => {
  for (const status of [401, 403, 404]) assert.equal(terminalError(new ApiError(status, "denied", "denied")), true);
  for (const status of [409, 429, 503]) assert.equal(terminalError(new ApiError(status, "retry", "retry")), false);
  assert.equal(pollDelay(0, 0), 5000); assert.equal(pollDelay(1, 0), 10000); assert.equal(pollDelay(8, 1), 60500);
});
test("API fetch uses same origin, no-store, abort signal and no Authorization", async () => {
  const original = globalThis.fetch; const signal = new AbortController().signal;
  globalThis.fetch = async (input, init) => {
    assert.equal(input, "/instructor/api/v1/bootstrap"); assert.equal(init?.credentials, "same-origin");
    assert.equal(init?.cache, "no-store"); assert.equal(init?.redirect, "error"); assert.equal(init?.signal, signal);
    assert.deepEqual(init?.headers, { Accept: "application/json" }); return Response.json(sampleBootstrap);
  };
  try { assert.deepEqual(await bootstrap(signal), sampleBootstrap); } finally { globalThis.fetch = original; }
});
test("invalid JSON failure never falls back to fixture or empty success", async () => {
  const original = globalThis.fetch; globalThis.fetch = async () => new Response("<html>proxy error</html>", { status: 503 });
  try { await assert.rejects(() => bootstrap(new AbortController().signal), e => e instanceof ApiError && e.status === 503); } finally { globalThis.fetch = original; }
});
test("trusted registry exposes only implemented, permitted features", () => {
  assert.deepEqual(availableModules([]), []);
  assert.deepEqual(availableModules(["results.read", "arbitrary-remote-plugin"]).map(m => m.id), ["results"]);
  assert.deepEqual(availableModules(["classroom.read"]).map(m => m.id), ["classroom"]);
});

test("student and instructor receipt clocks agree across the Korean New Year", async () => {
  const {formatTime} = await import("../src/features/results/query.ts");
  const {timeText} = await import("../src/features/student/model.ts");
  const at = "2026-12-31T15:00:02Z";
  assert.equal(timeText(at, "second"), formatTime(at));
  assert.match(formatTime(at), /2027.*01.*01.*00:00:02/);
  assert.equal(timeText("bad date"), "—");
});
