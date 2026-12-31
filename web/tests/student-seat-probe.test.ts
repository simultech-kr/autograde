import assert from "node:assert/strict";
import test from "node:test";
import { checkStudentSeat } from "../src/features/student/seat.ts";

const scope = "a".repeat(64), other = "b".repeat(64);
const current = {ok: true, result: {navigation_scope: scope, expires_in: 600}};
const login = {ok: false, error: {code: "login_required", message: "로그인이 만료되었습니다."}};
const probe = (response: Response) => checkStudentSeat(scope, new AbortController().signal, async () => response);

test("the seat check is a single cookie-only read, without a course, scope, body or login renewal", async () => {
  const {signal} = new AbortController();
  const requests: [string, RequestInit | undefined][] = [];
  const state = await checkStudentSeat(scope, signal, async (input, init) => {
    requests.push([String(input), init]);
    return Response.json(current, {headers: {"Content-Type": "Application/JSON; charset=utf-8"}});
  });
  assert.equal(state, "current");
  assert.deepEqual(requests, [["/student/api/session", {
    method: "GET", mode: "same-origin", credentials: "same-origin", cache: "no-store", redirect: "error",
    headers: {Accept: "application/json"}, signal,
  }]]);
});

test("only a valid replacement scope or the membership API's typed 401 ends a seat", async () => {
  assert.equal(await probe(Response.json({...current, result: {...current.result, expires_in: 1}})), "current");
  assert.equal(await probe(Response.json({...current, result: {...current.result, navigation_scope: other}})), "ended");
  assert.equal(await probe(Response.json(login, {status: 401})), "ended");
  assert.equal(await probe(Response.json({ok: false, error: {code: "login_required"}}, {status: 401})), "ended");
  for (const status of [200, 201, 403, 429, 502, 503])
    assert.equal(await probe(Response.json(login, {status})), "unavailable");
  for (const body of [current, {...login, ok: true}, {...login, result: current.result}, {error: login.error},
    {ok: false, error: {code: "login_required", message: 1}}, {ok: false, error: {code: "access_denied"}}])
    assert.equal(await probe(Response.json(body, {status: 401})), "unavailable");
});

test("ambiguous responses never establish identity or discard work", async () => {
  for (const value of [null, {}, [], current.result, {...current, error: login.error},
    {...current, result: {...current.result, course_scope: other}}, {...current, ok: 1}])
    assert.equal(await probe(Response.json(value)), "unavailable");
  for (const expires_in of [0, -1, 1.5, 601, "600", null, true, undefined])
    assert.equal(await probe(Response.json({ok: true, result: {navigation_scope: other, expires_in}})), "unavailable");
  for (const navigation_scope of ["", "g".repeat(64), other.slice(1), scope + "a", [scope], 42, null])
    assert.equal(await probe(Response.json({ok: true, result: {navigation_scope, expires_in: 300}})), "unavailable");
  for (const status of [201, 206, 401, 403, 502])
    assert.equal(await probe(Response.json(current, {status})), "unavailable");
});

test("a proxy login, malformed content or network failure cannot confirm or end a seat", async () => {
  assert.equal(await probe(new Response(JSON.stringify(login), {status: 401})), "unavailable");
  assert.equal(await probe(new Response("<html>login</html>", {status: 401,
    headers: {"Content-Type": "application/json"}})), "unavailable");
  assert.equal(await probe(new Response(JSON.stringify(current), {
    headers: {"Content-Type": "application/jsonp"}})), "unavailable");
  const redirected = Response.json(current);
  Object.defineProperty(redirected, "redirected", {value: true});
  assert.equal(await probe(redirected), "unavailable");
  let attempts = 0;
  assert.equal(await checkStudentSeat(scope, new AbortController().signal, async () => {
    attempts++;
    throw new TypeError("offline");
  }), "unavailable");
  assert.equal(attempts, 1);
});

test("cap the response even for chunked data and incorrect content lengths", async () => {
  const bytes = new TextEncoder().encode(JSON.stringify(current));
  const headers = {"content-type": "application/json"};
  for (const length of ["4097", "unknown"])
    assert.equal(await probe(Response.json(current, {headers: {"content-length": length}})), "unavailable");
  for (const length of [null, "1"]) {
    let cancelled = false;
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(bytes);
        controller.enqueue(new Uint8Array(4096).fill(32));
      },
      cancel() { cancelled = true; },
    });
    const response = new Response(stream, {headers: length ? {...headers, "content-length": length} : headers});
    assert.equal(await probe(response), "unavailable");
    assert.equal(cancelled, true);
  }
});

test("a stale grant is never confirmed when its remaining lifetime elapsed during the read", async t => {
  let elapsed = 0;
  t.mock.method(performance, "now", () => elapsed);
  assert.equal(await checkStudentSeat(scope, new AbortController().signal, async () => {
    elapsed = 1000;
    return Response.json({...current, result: {...current.result, expires_in: 1}});
  }), "unavailable");
});

test("skip invalid or cancelled visits and ignore late and partially read responses", async () => {
  let calls = 0;
  const fetched = async () => { calls++; return Response.json(current); };
  assert.equal(await checkStudentSeat("bad", new AbortController().signal, fetched), "unavailable");
  assert.equal(await checkStudentSeat(scope, AbortSignal.abort(), fetched), "unavailable");
  assert.equal(calls, 0);
  const first = new AbortController();
  assert.equal(await checkStudentSeat(scope, first.signal, async () => {
    first.abort();
    return Response.json(login, {status: 401});
  }), "unavailable");
  const next = new AbortController();
  let cancelled = false;
  const stream = new ReadableStream({
    start(controller) { controller.enqueue(new TextEncoder().encode(JSON.stringify(current))); },
    pull() { next.abort(); },
    cancel() { cancelled = true; },
  });
  const status = await checkStudentSeat(scope, next.signal, async () =>
    new Response(stream, {headers: {"content-type": "application/json"}}));
  assert.equal(status, "unavailable");
  assert.equal(cancelled, true);
});
