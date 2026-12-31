import assert from "node:assert/strict";
import test from "node:test";
import { setImmediate as flush } from "node:timers/promises";
import { StudentApiError, studentRequest } from "../src/features/student/client.ts";
import { StudentContractError } from "../src/features/student/model.ts";

const now = Date.UTC(2026, 11, 15, 5, 0);
const home = "/student/api/home";
const course = "/student/api/course/come2201";
const overloaded = (status: number, retryAfter: string, code = "temporarily_unavailable") =>
  Response.json({ error: { code, message: "잠시 후 다시 시도하세요." } },
    { status, headers: { "Retry-After": retryAfter } });

test("overloaded reads honor seconds and HTTP-date Retry-After without ever changing origin or method", async t => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"], now });
  t.mock.method(Math, "random", () => .5);
  const calls: number[] = [];
  const request = studentRequest(home, undefined, undefined, async (url, options) => {
    assert.equal(url, home);
    assert.equal(options?.method, "GET");
    assert.equal(options?.mode, "same-origin");
    assert.equal(options?.credentials, "same-origin");
    assert.equal(options?.redirect, "error");
    assert.equal(options?.cache, "no-store");
    assert.equal(options?.body, undefined);
    assert.equal(new Headers(options?.headers).has("Authorization"), false);
    calls.push(Date.now() - now);
    if (calls.length === 1) return overloaded(503, "2");
    if (calls.length === 2) return overloaded(429, new Date(now + 5000).toUTCString(), "rate_limited");
    return Response.json({ ready: true });
  });
  await flush();
  t.mock.timers.tick(2249); await flush(); assert.deepEqual(calls, [0]);
  t.mock.timers.tick(1); await flush(); assert.deepEqual(calls, [0, 2250]);
  t.mock.timers.tick(2999); await flush(); assert.deepEqual(calls, [0, 2250]);
  t.mock.timers.tick(1); assert.deepEqual(await request, { ready: true });
  assert.deepEqual(calls, [0, 2250, 5250]);
});

test("a bare Nginx 429 or malformed delay is spread across the class and bounded to three attempts", async t => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"], now });
  t.mock.method(Math, "random", () => .5);
  const calls: number[] = [];
  const failure = assert.rejects(studentRequest("/student/api/bootstrap", undefined, undefined, async () => {
    calls.push(Date.now() - now);
    return calls.length === 1 ? new Response("<html>Too many requests</html>", { status: 429 })
      : overloaded(503, "invalid", "busy");
  }), (error: unknown) => error instanceof StudentApiError && error.code === "busy");
  await flush(); t.mock.timers.tick(750); await flush(); t.mock.timers.tick(1250);
  await failure;
  t.mock.timers.tick(20000); await flush();
  assert.deepEqual(calls, [0, 750, 2000]);
});

test("course, activity, grades and consent reads recover once while login and claim routes never replay", async t => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"], now });
  for (const path of [course, course + "/assignments/one", course + "/submissions/123", "/student/api/privacy", course + "/privacy"]) {
    let calls = 0;
    const reply = studentRequest(path, undefined, undefined, async () => ++calls === 1 ?
      new Response("unavailable", { status: 503 }) : Response.json({ ok: true }));
    await flush(); t.mock.timers.tick(1000);
    assert.deepEqual(await reply, { ok: true });
    assert.equal(calls, 2);
  }
  for (const path of ["/student/api/login", "/student/api/logout", course + "/claims", course + "/materials/search"]) {
    for (const fields of [undefined, { csrf: "example" }]) {
      let calls = 0;
      await assert.rejects(studentRequest(path, fields, undefined, async () => {
        calls++; return overloaded(503, "1");
      }), StudentApiError);
      assert.equal(calls, 1);
    }
  }
  // Even a path that supports reads must not replay a POST.
  let saves = 0;
  await assert.rejects(studentRequest(course + "/privacy", { csrf: "example" }, undefined, async () => {
    saves++; return overloaded(429, "1", "rate_limited");
  }), StudentApiError);
  assert.equal(saves, 1);
});

test("password sign-in exposes bounded retry times without resending a password or masking credential errors", async t => {
  t.mock.timers.enable({apis:["Date","setTimeout"], now});
  t.mock.method(Math, "random", () => .5);
  for (const [response, expected] of [
    [overloaded(503, "2", "student_auth_busy"), 2250],
    [overloaded(503, "invalid", "invalid_request"), 2250],
    [overloaded(503, new Date(now + 7000).toUTCString(), "storage_busy"), 7250],
    [overloaded(503, "99999"), 120000],
    [new Response("busy", {status:429}), 2250],
    [new Response("busy", {status:503, headers:{"Retry-After":"5"}}), 5250],
    [overloaded(429,"900","rate_limited"), 900000],
    [overloaded(429,"9".repeat(350),"rate_limited"), 900000],
    [overloaded(429,"900","temporarily_unavailable"), 120000],
    [overloaded(403,"120","invalid_request"), null],
    [overloaded(401,"120","login_required"), null],
    [overloaded(503,"10","login_required"), null],
    [overloaded(429,"10","invalid_csrf"), null],
  ] as const) {
    const calls: string[] = [];
    const started = Date.now();
    await assert.rejects(studentRequest("/student/api/login", {password:"synthetic"}, undefined, async (_, options) => {
      calls.push(options!.method!);
      return response;
    }), (error: unknown) => error instanceof StudentApiError && error.status === response.status &&
      error.retryAt === (expected === null ? undefined : started + expected));
    assert.deepEqual(calls, ["POST"]);
  }
});

test("authentication, permission, semantic errors, malformed responses and network failures are final", async () => {
  for (const [status, code] of [[401, "login_required"], [403, "course_denied"], [404, "not_found"],
    [409, "conflict"], [500, "busy"], [502, "busy"], [503, "login_required"], [503, "result_unavailable"]] as const) {
    let calls = 0;
    await assert.rejects(studentRequest(home, undefined, undefined, async () => {
      calls++; return overloaded(status, "0", code);
    }), (error: unknown) => error instanceof StudentApiError && error.status === status && error.code === code);
    assert.equal(calls, 1);
  }
  let calls = 0;
  for (const status of [200, 401, 403]) {
    await assert.rejects(studentRequest(home, undefined, undefined, async () => {
      calls++; return new Response("{", { status, headers: { "Content-Type": "application/json" } });
    }), StudentContractError);
  }
  await assert.rejects(studentRequest(home, undefined, undefined, async () => {
    calls++; throw new Error("offline");
  }), (error: unknown) => error instanceof StudentApiError && error.code === "network_error");
  await assert.rejects(studentRequest("//other.invalid" + home, undefined, undefined, async () => {
    calls++; return Response.json({});
  }), StudentContractError);
  assert.equal(calls, 4);
});

test("unreadable overload replies remain temporary, including gateway timeouts", async t => {
  t.mock.timers.enable({ apis:["Date"], now });
  for (const status of [408, 429, 500, 502, 503, 504]) {
    for (const type of ["application/json", "text/html"]) {
      let calls = 0;
      await assert.rejects(studentRequest(course, undefined, undefined, async () => {
        calls++;
        return new Response(type === "text/html" ? "<html>timeout</html>" : "{", {
          status, headers:{"Content-Type":type, "Retry-After":"30"}});
      }), (error:unknown) => error instanceof StudentApiError && error.status === status &&
        error.code === "temporarily_unavailable" && error.retryAt! >= now + 30000 && error.retryAt! < now + 30500);
      assert.equal(calls,1);
    }
  }
});

test("submission and receipt lookup expose bounded manual retry delays and never replay writes", async t => {
  t.mock.timers.enable({ apis:["Date"], now });
  t.mock.method(Math, "random", () => .5);
  const path = course + "/assignments/one/submissions";
  for (const action of ["submit", "lookup"]) {
    for (const [status, header, delay] of [
      [503, "1", 1250], [429, new Date(now + 5000).toUTCString(), 5250],
      [429, "9".repeat(350), 120000], [503, "bad", 750], [408, "0", 750]
    ] as const) {
      let calls = 0;
      await assert.rejects(studentRequest(path, {action,request_id:"same"}, undefined, async () => {
        calls++; return overloaded(status, header);
      }), (error:unknown) => error instanceof StudentApiError && error.retryAt === now + delay);
      assert.equal(calls,1);
    }
  }
  await assert.rejects(studentRequest(path, {request_id:"one"}, undefined,
    async () => overloaded(429,"90","submission_limit_exceeded")),
    (error:unknown) => error instanceof StudentApiError && error.retryAt === undefined);
});

test("logout or a course switch cancels queued retries and pre-aborted requests make no network calls", async t => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"], now });
  const controller = new AbortController();
  let calls = 0;
  const fetcher = async () => { calls++; return overloaded(503, "3"); };
  const read = studentRequest(home, undefined, controller.signal, fetcher);
  await flush(); controller.abort();
  await assert.rejects(read, { name: "AbortError" });
  t.mock.timers.tick(30000);
  await assert.rejects(studentRequest(home, undefined, controller.signal, fetcher), { name: "AbortError" });
  assert.equal(calls, 1);
});

test("a stalled bootstrap has one fresh GET within the original budget and respects cancellation", async t => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"], now });
  t.mock.method(Math, "random", () => .5);
  for (const outcome of ["cancel", "success", "timeout"]) {
    const controller = new AbortController();
    const calls: AbortSignal[] = [];
    const read = studentRequest("/student/api/bootstrap", undefined, controller.signal, async (url, options) => {
      assert.equal(url, "/student/api/bootstrap");
      assert.equal(options?.method, "GET");
      assert.equal(options.body, undefined);
      calls.push(options.signal!);
      if (outcome === "success" && calls.length === 2) return Response.json({authenticated: false});
      return new Promise<Response>((_, reject) => {
        const signal = options.signal!;
        signal.addEventListener("abort", () => reject(signal.reason), {once: true});
      });
    });
    await flush(); t.mock.timers.tick(8499); await flush();
    assert.equal(calls.length, 1);
    if (outcome === "cancel") {
      controller.abort();
      await assert.rejects(read, {name: "AbortError"});
      t.mock.timers.tick(20000); await flush();
      assert.equal(calls.length, 1);
      continue;
    }
    t.mock.timers.tick(1); await flush();
    assert.equal(calls.length, 2);
    assert.equal(calls[0].aborted, true);
    assert.equal(calls[1].aborted, false);
    if (outcome === "success") assert.deepEqual(await read, {authenticated: false});
    else {
      t.mock.timers.tick(11500);
      await assert.rejects(read, (error: unknown) => error instanceof StudentApiError && error.code === "request_timeout");
      assert.equal(calls[1].aborted, true);
    }
    assert.equal(calls.length, 2);
  }
});

test("the twenty-second deadline covers backoff and every fetch, including a stalled retry", async t => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"], now });
  t.mock.method(Math, "random", () => 0);
  let calls = 0;
  const failure = assert.rejects(studentRequest(home, undefined, undefined, async (_url, options) => {
    if (++calls === 1) return overloaded(503, "18");
    return new Promise<Response>((_, reject) => {
      options!.signal!.addEventListener("abort", () => reject(options!.signal!.reason), { once: true });
    });
  }), (error: unknown) => error instanceof StudentApiError && error.code === "request_timeout");
  await flush(); t.mock.timers.tick(18000); await flush(); assert.equal(calls, 2);
  t.mock.timers.tick(2000); await failure;
  for (const value of ["20", "9999999999999999999999", new Date(Date.now() + 30000).toUTCString()]) {
    let attempts = 0;
    await assert.rejects(studentRequest(home, undefined, undefined, async () => {
      attempts++; return overloaded(429, value, "rate_limited");
    }), (error: unknown) => error instanceof StudentApiError && error.status === 429);
    assert.equal(attempts, 1);
  }
});

test("guidance acknowledgements are scoped POSTs and never auto-retried", async()=>{
  const path = course + "/submissions/bsub_one/guidance/acknowledge";
  let count=0;
  const fetcher:typeof fetch=async()=>{count++;return overloaded(503,"0");};
  const fields = {csrf:"proof",revision:"2"};
  await assert.rejects(studentRequest(path,undefined,undefined,fetcher),StudentContractError);
  for(const invalid of [path+"?id=1",path.replace("bsub_one","../account"),path.replace("bsub_one","one")]){
    await assert.rejects(studentRequest(invalid,fields,undefined,fetcher),StudentContractError);
  }
  await assert.rejects(studentRequest(path,fields,undefined,fetcher),StudentApiError);
  assert.equal(count,1);
});

test("draft POSTs expose a bounded, staggered 429 delay to the editor without replaying any action", async t => {
  t.mock.timers.enable({apis:["Date"],now});
  t.mock.method(Math,"random",() => .5);
  const path=course + "/assignments/one/practice-draft";
  for (const action of ["status","save","restore","delete"]) {
    for (const [reply,expected] of [
      [() => new Response("<html>busy</html>",{status:429}),2250],
      [() => overloaded(429,"0","rate_limited"),2250],
      [() => overloaded(429,"invalid"),2250],
      [() => overloaded(429,"6","busy"),6250],
      [() => overloaded(429,new Date(now+10000).toUTCString()),10250],
      [() => overloaded(429,"9".repeat(350)),120000],
      [() => overloaded(429,"5","invalid_csrf"),null],
      [() => overloaded(429,"5","submission_limit_exceeded"),null],
      [() => overloaded(409,"5","draft_changed"),null],
      [() => overloaded(503,"5"),null],
      [() => new Response("unknown",{status:408}),null],
    ] as const) {
      let calls=0;
      await assert.rejects(studentRequest(path,{action},undefined,async (_,options) => {
        calls++;
        assert.equal(options?.method,"POST");
        return reply();
      }), (error:unknown) => error instanceof StudentApiError &&
        error.retryAt === (expected === null ? undefined : now+expected));
      assert.equal(calls,1);
    }
  }
});
