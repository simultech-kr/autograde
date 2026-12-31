import assert from "node:assert/strict";
import test from "node:test";
import { allowedStudentPath, StudentApiError, studentRequest } from "../src/features/student/client.ts";
import { parseIdeConnection } from "../src/features/student/ideConnection.ts";
import { coursePath, StudentContractError } from "../src/features/student/model.ts";

const course = "come2201_a", student = "20260001", path = coursePath(course) + "/ide-connection";
const review = "1798605600." + "a1".repeat(32);
const empty = {
  schema_version: 1, course_key: course, student_key: student, disconnected: false,
  session_count: 0, approval_count: 0, claim_count: 0, connected_at: null, last_seen_at: null, review: null,
};
const active = {
  ...empty, session_count: 2, approval_count: 1, claim_count: 1,
  connected_at: "2026-12-30T00:01:02.123456Z", last_seen_at: "2026-12-30T00:02:03Z", review,
};
const closed = {...empty, disconnected: true};
const response = (result: unknown) => ({ok: true, result});

test("a review distinguishes IDE sessions from pending approvals, unused codes and an empty account", () => {
  for (const row of [empty, active, {...active, last_seen_at: null}, {...empty, approval_count: 1, review},
    {...empty, claim_count: 2, review}]) {
    assert.deepEqual(parseIdeConnection(response(row), course, student, false), row);
  }
  assert.deepEqual(parseIdeConnection(response(closed), course, student, true), closed);
});

test("a response cannot change the student, course, schema or requested operation", () => {
  for (const value of [null, {}, active, {ok: false, result: active}, response(null), response([]),
    response({...active, schema_version: "1"}), response({...active, student_key: "20260002"}),
    response({...active, course_key: "come2201_b"}), response({...empty, disconnected: 0}), response(closed)]) {
    assert.throws(() => parseIdeConnection(value, course, student, false), StudentContractError);
  }
  for (const field of Object.keys(empty)) {
    const partial: Record<string, unknown> = {...empty};
    delete partial[field];
    assert.throws(() => parseIdeConnection(response(partial), course, student, false), StudentContractError);
  }
});

test("malformed counts, invalid UTC dates and inconsistent review tokens cannot reach confirmation", () => {
  for (const field of ["session_count", "approval_count", "claim_count"]) {
    for (const bad of [-1, 1.5, "1", false, null, Number.MAX_SAFE_INTEGER + 1]) {
      assert.throws(() => parseIdeConnection(response({...active, [field]: bad}), course, student, false), StudentContractError);
    }
  }
  for (const row of [
    {...active, connected_at: null}, {...active, last_seen_at: "2026-12-30T00:02:03"},
    {...active, connected_at: "2026-02-30T00:00:00Z"}, {...active, last_seen_at: "yesterday"},
    {...empty, connected_at: active.connected_at}, {...empty, last_seen_at: active.last_seen_at},
    {...empty, review}, {...empty, claim_count: 1}, {...empty, approval_count: 1},
    ...[null, "", review.slice(1).replace(".", "/"), review.slice(0, -1), review + "f", "x." + "a".repeat(64)]
      .map(review => ({...active, review})),
  ]) assert.throws(() => parseIdeConnection(response(row), course, student, false), StudentContractError);
});

test("disconnect must be explicitly confirmed by the server with no residual access", () => {
  for (const row of [empty, active, {...active, disconnected: true}, {...closed, review},
    {...closed, claim_count: 1, review}, {...closed, approval_count: 1, review},
    {...closed, last_seen_at: active.last_seen_at}]) {
    assert.throws(() => parseIdeConnection(response(row), course, student, true), StudentContractError);
  }
});

test("IDE connection management permits only same-origin, course-scoped POSTs", async () => {
  let calls = 0;
  const fetcher: typeof fetch = async () => { calls++; return Response.json(response(active)); };
  assert.equal(allowedStudentPath(path), true);
  await assert.rejects(studentRequest(path, undefined, undefined, fetcher), StudentContractError);
  for (const bad of [path + "?student_key=20260002", path + "/disconnect", path.replace(course, "../course"),
    path.replace(course, "a%2Fb"), path.replace(course, "a".repeat(97)), "//other.invalid" + path]) {
    await assert.rejects(studentRequest(bad, {csrf: "proof", action: "review"}, undefined, fetcher), StudentContractError);
  }
  assert.equal(calls, 0);
  const fields = {csrf: "proof", action: "disconnect", review, confirm: "disconnect"};
  const result = await studentRequest(path, fields, undefined, async (url, options) => {
    assert.equal(url, path);
    assert.equal(options?.method, "POST");
    assert.equal(options.mode, "same-origin");
    assert.equal(options.credentials, "same-origin");
    assert.equal(options.cache, "no-store");
    assert.equal(options.redirect, "error");
    assert.deepEqual(Object.fromEntries(new URLSearchParams(String(options.body))), fields);
    return Response.json(response(closed));
  });
  assert.deepEqual(parseIdeConnection(result, course, student, true), closed);
  await assert.rejects(studentRequest(path, fields, undefined, async () =>
    Response.json(response(closed), {status: 202})), StudentContractError);
});

test("an expired review, rate limit, server outage or lost reply never triggers an automatic replay", async () => {
  for (const action of ["review", "disconnect"]) {
    const fields: Record<string, string> = {csrf: "proof", action};
    if (action === "disconnect") Object.assign(fields, {review, confirm: "disconnect"});
    for (const [status, code] of [[409, "ide_connection_changed"], [429, "busy"], [503, "temporarily_unavailable"],
      [0, "network_error"]] as const) {
      let calls = 0;
      await assert.rejects(studentRequest(path, fields, undefined, async () => {
        calls++;
        if (!status) throw new Error("offline");
        return Response.json({ok: false, error: {code}}, {status, headers: {"Retry-After": "1"}});
      }), (error: unknown) => error instanceof StudentApiError && error.status === status && error.code === code);
      assert.equal(calls, 1);
    }
  }
});
