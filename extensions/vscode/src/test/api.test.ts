import assert from "node:assert/strict";
import test from "node:test";

import {
  ApiError,
  type ApiTransport,
  AutogradeClient,
  clearLegacyPersistedTokens,
  HttpTransport,
  type LegacySecretStore,
  receiptMayExist,
  type RequestOptions,
  type SessionTokenStore,
  SubmissionProtectionError,
  SUBMISSION_REQUEST_TIMEOUT_MS,
  TokenManager,
} from "../api";
import type { TokenResponse } from "../types";
import { sha256Hex } from "../bundle";
import type { ClassroomEvent } from "../classroomActivity";
import { historyReceipt } from "../submissionHistory";
import { matchingPendingReceipt } from "../receiptCheck";
import { SubmissionResultMonitor, type ResultUpdate } from "../submissionResultMonitor";

test("classroom activity is authenticated, bounded, origin-bound and projects only approved metadata", async () => {
  const transport = new FakeTransport([{ accepted: true }]);
  const tokens = new TokenManager(transport);
  await tokens.storeSession({ access_token: "access", refresh_token: "refresh", expires_in: 3600 }, transport.baseUrl);
  const client = new AutogradeClient(transport, tokens);
  const event = { client_session_id: "session", sequence: 1, kind: "workspace_opened", assignment_id: "a1",
    environment: { os: "macos", ide: "autograde", hostname: "private-host" }, path: "/private/student.cpp", code: "private" } as unknown as ClassroomEvent;
  const scope = { baseUrl: transport.baseUrl, generation: tokens.getSessionGeneration(), assignmentId: "a1" };
  const controller = new AbortController();
  await client.reportClassroomEvent(event, scope, controller.signal);
  const call = transport.calls[0]!;
  assert.equal(call.endpoint, "/v1/classroom/events"); assert.equal(call.init.method, "POST");
  assert.equal(call.bearerToken, "access"); assert.equal(call.options?.expectedBaseUrl, transport.baseUrl);
  assert.equal(call.options?.signal, controller.signal); assert.equal(call.options?.timeoutMs, 5_000);
  assert.deepEqual(JSON.parse(String(call.init.body)), { client_session_id: "session", sequence: 1, kind: "workspace_opened",
    assignment_id: "a1", environment: { os: "macos", ide: "autograde" } });
  await tokens.clear();
  await assert.rejects(client.reportClassroomEvent(event, scope, controller.signal), error => error instanceof ApiError && error.code === "login_required");
  assert.equal(transport.calls.length, 1);
});

test("classroom commands use the registered session and actual server acknowledgement contract", async () => {
  const command = {command_id: "cmd_" + "a".repeat(32), kind: "notice", assignment_id: "a1", message: "hello", status: "received",
    created_by: "teacher", expires_at: "2026-10-25T15:30:00Z"};
  const transport = new FakeTransport([{commands: [command], server_time: "2026-10-25T15:25:00Z"}, {command: {...command, status: "accepted"}, duplicate: false},
    {command: {...command, status: "completed", result_code: "notice_acknowledged"}, duplicate: true}]);
  const tokens = new TokenManager(transport); await tokens.storeSession({access_token: "access", refresh_token: "refresh", expires_in: 3600}, transport.baseUrl);
  const client = new AutogradeClient(transport, tokens), signal = new AbortController().signal;
  const scope = {baseUrl: transport.baseUrl, generation: tokens.getSessionGeneration(), assignmentId: "a1", clientSessionId: "client-test001", workspaceKey: "/private/local"};
  const batch = await client.pollClassroomCommands(scope, signal);
  assert.equal(batch.commands[0]?.command_id, command.command_id);
  assert.equal(batch.screenShare, "legacy");
  await client.respondClassroomCommand(command.command_id, {status: "accepted"}, scope, signal);
  await client.respondClassroomCommand(command.command_id, {status: "completed", result_code: "notice_acknowledged"}, scope, signal);
  assert.deepEqual(JSON.parse(String(transport.calls[0]?.init.body)), {client_session_id: "client-test001"});
  assert.deepEqual(JSON.parse(String(transport.calls[1]?.init.body)), {client_session_id: "client-test001", status: "accepted"});
  assert.ok(transport.calls.every(call => call.bearerToken === "access" && call.options?.signal === signal && call.options?.timeoutMs === 5000));
  assert.ok(transport.calls.every(call => !String(call.init.body).includes("private")));
});

test("classroom response rejects unrelated or malformed acknowledgement and projects approved checks only", async () => {
  const transport = new FakeTransport([{accepted: true}, {command: {command_id: "wrong", status: "completed"}, duplicate: false}]);
  const tokens = new TokenManager(transport); await tokens.storeSession({access_token: "access", refresh_token: "refresh", expires_in: 3600}, transport.baseUrl);
  const client = new AutogradeClient(transport, tokens);
  const scope = {baseUrl: transport.baseUrl, generation: tokens.getSessionGeneration(), assignmentId: "a1", clientSessionId: "client-test001"};
  const checks = {server: "ok", workspace: "ok", compiler: "not_checked", os: "macos", remote: "none", path: "/private/source"} as const;
  for (let n = 0; n < 2; n++) await assert.rejects(client.respondClassroomCommand("cmd_test", {
    status: "completed", result_code: "environment_checked", result: {checks},
  }, scope, new AbortController().signal), /확인하지 못했습니다/);
  assert.deepEqual(JSON.parse(String(transport.calls[0]?.init.body)).result.checks,
    {server: "ok", workspace: "ok", compiler: "not_checked", os: "macos", remote: "none"});
  await tokens.clear();
  await assert.rejects(client.pollClassroomCommands(scope, new AbortController().signal), /세션이 변경/);
  assert.equal(transport.calls.length, 2);
});

test("command network latency reduces rather than extends the local action deadline", async () => {
  let now = Date.parse("2026-10-25T15:00:00Z"); const began = now, original = Date.now;
  Date.now = () => now;
  try {
    class SlowTransport extends FakeTransport {
      public override async request<T>(endpoint: string, init: RequestInit, token?: string, options?: RequestOptions): Promise<T> {
        const result = await super.request<T>(endpoint, init, token, options); now += 4000; return result;
      }
    }
    const transport = new SlowTransport([{commands: [{command_id: "cmd_test", kind: "notice", assignment_id: "a1", message: "hello",
      status: "received", created_by: "teacher", expires_at: new Date(began + 10000).toISOString()}], server_time: new Date(began).toISOString()}]);
    const tokens = new TokenManager(transport); await tokens.storeSession({access_token: "access", refresh_token: "refresh", expires_in: 3600}, transport.baseUrl);
    const client = new AutogradeClient(transport, tokens);
    const {commands} = await client.pollClassroomCommands({baseUrl: transport.baseUrl, generation: tokens.getSessionGeneration(), assignmentId: "a1", clientSessionId: "client-test001"}, new AbortController().signal);
    assert.equal(now, began + 4000); assert.equal(commands[0]?.localDeadline, began + 10000);
    assert.equal(commands[0]!.localDeadline! - now, 6000);
  } finally {Date.now = original;}
});

test("classroom request waiting for access token cannot cross an account or service change", async () => {
  let release: ((value: string) => void) | undefined;
  class RacingTokens extends FakeTokens {
    public generation = 1;
    public getSessionGeneration(): number { return this.generation; }
    public override async getAccessToken(): Promise<string> { return new Promise(resolve => { release = resolve; }); }
  }
  for (const change of ["account", "service"]) {
    const transport = new FakeTransport([]); const tokens = new RacingTokens();
    const client = new AutogradeClient(transport, tokens);
    const event: ClassroomEvent = { client_session_id: "session", sequence: 1, kind: "heartbeat", assignment_id: "a1", environment: { os: "macos", ide: "vscode" } };
    const operation = client.reportClassroomEvent(event, { baseUrl: transport.baseUrl, generation: 1, assignmentId: "a1" }, new AbortController().signal);
    if (change === "account") tokens.generation += 1; else transport.baseUrl = "https://different.example.edu";
    release?.("old-token");
    await assert.rejects(operation, error => error instanceof ApiError && error.code === "login_required");
    assert.equal(transport.calls.length, 0);
  }
});

test("cancelled classroom requests do not ask for tokens or send a request", async () => {
  const transport = new FakeTransport([]); const tokens = new TokenManager(transport);
  const client = new AutogradeClient(transport, tokens); const controller = new AbortController(); controller.abort();
  await assert.rejects(client.reportClassroomEvent({ client_session_id: "session", sequence: 1, kind: "heartbeat", assignment_id: "a1",
    environment: { os: "linux", ide: "vscode" } }, { baseUrl: transport.baseUrl, generation: 0, assignmentId: "a1" }, controller.signal), /취소/);
  assert.equal(transport.calls.length, 0);
});

test("classroom token rotation preserves client identity and retries the exact event only once", async () => {
  const transport = new FakeTransport([new ApiError("expired", 401),
    { access_token: "replacement-access", refresh_token: "replacement-refresh", expires_in: 3600 }, { accepted: true }]);
  const tokens = new TokenManager(transport);
  await tokens.storeSession({ access_token: "old-access", refresh_token: "old-refresh", expires_in: 3600 }, transport.baseUrl);
  const identity = tokens.getSessionGeneration();
  const client = new AutogradeClient(transport, tokens);
  await client.reportClassroomEvent({ client_session_id: "same-client-session", sequence: 8, kind: "heartbeat", assignment_id: "a1",
    environment: { os: "macos", ide: "autograde" } }, { baseUrl: transport.baseUrl, generation: identity, assignmentId: "a1" }, new AbortController().signal);
  assert.deepEqual(transport.calls.map(call => call.endpoint), ["/v1/classroom/events", "/v1/tokens/refresh", "/v1/classroom/events"]);
  assert.equal(transport.calls[0]?.init.body, transport.calls[2]?.init.body);
  assert.equal(transport.calls[2]?.bearerToken, "replacement-access");
  assert.equal(tokens.getSessionGeneration(), identity);
});

test("student assignment list uses accepted-only endpoint and never falls back to catalog", async () => {
  const transport = new FakeTransport([{ assignments: [] }, new ApiError("Missing endpoint", 404, "not_found")]);
  const client = new AutogradeClient(transport, new FakeTokens());
  assert.deepEqual(await client.getAssignments(), []);
  await assert.rejects(client.getAssignments(), (error: unknown) => error instanceof ApiError && error.status === 404
    && error.code === "server_upgrade_required");
  assert.equal(transport.calls.length, 2);
  for (const call of transport.calls) {
    assert.equal(call.endpoint, "/v1/accepted-assignments");
    assert.equal(call.bearerToken, "access-token");
  }
});

test("optional accepted history uses its own endpoint and old servers do not break current assignments", async () => {
  const transport = new FakeTransport([{ assignments: [{ assignment_id: "a", title: "A", course_key: "course", accepted_at: "2026-09-29T00:00:00Z",
    current_session_authorized: true, can_reconnect: true, can_submit: true, status: "available" }] }, new ApiError("Missing endpoint", 404), { assignments: [] }]);
  const client = new AutogradeClient(transport, new FakeTokens());
  assert.equal((await client.getAcceptedAssignmentCatalog())[0]?.assignmentId, "a");
  await assert.rejects(client.getAcceptedAssignmentCatalog(), /현재 과제의 열기/);
  assert.deepEqual(await client.getAssignments(), []);
  assert.deepEqual(transport.calls.map(call => call.endpoint), ["/v1/accepted-assignments/catalog", "/v1/accepted-assignments/catalog", "/v1/accepted-assignments"]);
  assert.ok(transport.calls.every(call => call.init.method === "GET" && call.bearerToken === "access-token" && call.options?.expectedBaseUrl === transport.baseUrl));
});

for (const [method, endpoint] of [["getAssignments", "/v1/accepted-assignments"],
  ["getAcceptedAssignmentCatalog", "/v1/accepted-assignments/catalog"]] as const) {
  test(`${method} retries only a lost read once with the original token and origin`, async () => {
    for (const code of ["request_timeout", "network_error"]) {
      const error = new ApiError("lost read", 0, code);
      for (const recover of [true, false]) {
        const transport = new FakeTransport([error, recover ? {assignments:[]} : error]);
        const waits: number[] = [];
        const client = new AutogradeClient(transport, new FakeTokens(), async ms => { waits.push(ms); });
        if (recover) assert.deepEqual(await client[method](), []);
        else await assert.rejects(client[method](), cause => cause === error);
        assert.equal(waits.length, 1);
        assert.ok(waits[0]! >= 300 && waits[0]! <= 750);
        assert.equal(transport.calls.length, 2);
        for (const call of transport.calls) {
          assert.equal(call.endpoint, endpoint);
          assert.equal(call.init.method, "GET");
          assert.equal(call.init.body, undefined);
          assert.equal(call.options?.expectedBaseUrl, transport.baseUrl);
          assert.equal(call.bearerToken, "access-token");
        }
      }
    }
  });

  test(`${method} never retries malformed responses, server errors or a cancelled request`, async () => {
    for (const error of [new ApiError("bad JSON", 0, "invalid_response"), new ApiError("busy", 429),
      new ApiError("unavailable", 503, "network_error"), new ApiError("denied", 403), new Error("cancelled")]) {
      const transport = new FakeTransport([error]);
      const client = new AutogradeClient(transport, new FakeTokens(), async () => assert.fail("unexpected retry"));
      await assert.rejects(client[method](), cause => cause === error);
      assert.equal(transport.calls.length, 1);
    }
  });

  test(`${method} discards the pending retry on logout, login switch or service change`, async () => {
    for (const change of ["logout", "login", "service"]) {
      const transport = new FakeTransport([new ApiError("lost read", 0, "request_timeout")]);
      const tokens = new TokenManager(transport);
      await tokens.storeSession({access_token:"a",refresh_token:"r",expires_in:3600}, transport.baseUrl);
      const client = new AutogradeClient(transport, tokens, async () => {
        if (change === "logout") await tokens.clear();
        if (change === "login") await tokens.storeSession({access_token:"new",refresh_token:"new-r",expires_in:3600}, transport.baseUrl);
        if (change === "service") transport.baseUrl = "https://new-school.example";
      });
      await assert.rejects(client[method](), error => error instanceof ApiError && error.code === "login_required");
      assert.equal(transport.calls.length, 1);
    }
  });

  test(`${method} never retries a failed refresh before a read or after a 401`, async () => {
    for (const expired of [true, false]) {
      const lost = new ApiError("lost refresh", 0, "network_error");
      const transport = new FakeTransport(expired ? [lost] : [new ApiError("expired", 401), lost]);
      const tokens = new TokenManager(transport);
      await tokens.storeSession({access_token:"a",refresh_token:"r",expires_in:expired ? 5 : 3600}, transport.baseUrl);
      const client = new AutogradeClient(transport, tokens, async () => assert.fail("unexpected retry"));
      await assert.rejects(client[method](), error => error === lost);
      assert.deepEqual(transport.calls.map(call => call.endpoint),
        expired ? ["/v1/tokens/refresh"] : [endpoint, "/v1/tokens/refresh"]);
    }
  });
}

test("one read retry budget spans a normal 401 token rotation, and unrelated GET requests never spend it", async () => {
  const lost = new ApiError("lost read", 0, "request_timeout");
  const transport = new FakeTransport([lost, new ApiError("expired", 401),
    {access_token:"b",refresh_token:"rr",expires_in:3600}, lost, lost]);
  const tokens = new TokenManager(transport);
  await tokens.storeSession({access_token:"a",refresh_token:"r",expires_in:3600}, transport.baseUrl);
  let waits = 0;
  const client = new AutogradeClient(transport, tokens, async () => {waits++;});
  await assert.rejects(client.getAssignments(), error => error === lost);
  await assert.rejects(client.getAuthenticatedStudentKey(), error => error === lost);
  assert.equal(waits, 1);
  assert.deepEqual(transport.calls.map(call => call.endpoint), ["/v1/accepted-assignments",
    "/v1/accepted-assignments", "/v1/tokens/refresh", "/v1/accepted-assignments", "/v1/me"]);
  assert.deepEqual(transport.calls.map(call => call.bearerToken), ["a", "a", undefined, "b", "b"]);
});

test("assignment reads distinguish a reset after response headers from invalid JSON", async () => {
  for (const reset of [true, false]) {
    let calls = 0;
    const transport = new HttpTransport(() => "https://grade.example.edu", async () => {
      if (++calls > 1) return Response.json({assignments:[]});
      if (!reset) return new Response("{");
      return new Response(new ReadableStream<Uint8Array>({start(controller) {
        controller.enqueue(new TextEncoder().encode('{"assignments":'));
        controller.error(new TypeError("terminated", {cause:{code:"UND_ERR_SOCKET"}}));
      }}));
    });
    const client = new AutogradeClient(transport, new FakeTokens(), async () => {});
    if (reset) assert.deepEqual(await client.getAssignments(), []);
    else await assert.rejects(client.getAssignments(), error => error instanceof ApiError && error.code === "invalid_response");
    assert.equal(calls, reset ? 2 : 1);
  }
});

test("routine refresh keeps the UI session identity, while new login and logout invalidate it", async () => {
  const transport = new FakeTransport([{ access_token: "rotated-access", refresh_token: "rotated-refresh", expires_in: 3600 }]);
  const tokens = new TokenManager(transport);
  await tokens.storeSession({ access_token: "a", refresh_token: "r", expires_in: 1 }, transport.baseUrl);
  const identity = tokens.getSessionGeneration();
  assert.equal(await tokens.getAccessToken(), "rotated-access");
  assert.equal(tokens.getSessionGeneration(), identity);
  await tokens.storeSession({ access_token: "new-a", refresh_token: "new-r", expires_in: 3600 }, transport.baseUrl);
  assert.notEqual(tokens.getSessionGeneration(), identity);
  const replacement = tokens.getSessionGeneration();
  await tokens.clear();
  assert.notEqual(tokens.getSessionGeneration(), replacement);
});

test("history and source use authenticated same-origin endpoints and verify source hash", async () => {
  const bytes = Buffer.from("archived source");
  const transport = new FakeTransport([{ submissions: [{ submission_id: "bsub_1", assignment_id: "asn_1",
    state: "queued", received_at: "2026-09-10T00:00:00Z", source_sha256: `sha256:${sha256Hex(bytes)}`,
    source_size_bytes: bytes.length }], has_more: false }, bytes, Buffer.alloc(bytes.length)]);
  const client = new AutogradeClient(transport, new FakeTokens());
  const version = (await client.getSubmissionHistory("asn_1")).submissions[0];
  assert.ok(version);
  assert.deepEqual(await client.getSubmissionSource(version), bytes);
  assert.equal(transport.calls[0]?.endpoint, "/v1/assignments/asn_1/history");
  assert.equal(transport.calls[1]?.endpoint, "/v1/submissions/bsub_1/source");
  for (const call of transport.calls) {
    assert.equal(call.bearerToken, "access-token");
    assert.equal(call.options?.expectedBaseUrl, transport.baseUrl);
  }
  assert.equal(transport.calls[1]?.options?.maxResponseBytes, 25 * 1024 * 1024);
  await assert.rejects(client.getSubmissionSource(version), /SHA-256/);
});

test("a selected older page and source are authenticated, scoped and never refetched on 409", async () => {
  const bytes = Buffer.from("first submission");
  const row = {submission_id:"bsub_1", assignment_id:"asn_1", state:"published",
    received_at:"2026-09-10T00:00:00Z", source_sha256:`sha256:${sha256Hex(bytes)}`, source_size_bytes:bytes.length};
  const cursor = {page:2,total:101,version:"a".repeat(64)};
  const conflict = new ApiError("changed",409,"history_changed");
  const transport = new FakeTransport([{...cursor,limit:100,has_more:false,submissions:[row]},bytes,conflict]);
  const client = new AutogradeClient(transport, new FakeTokens());
  const controller = new AbortController();
  const first = (await client.getSubmissionHistory("asn_1",cursor,controller.signal)).submissions[0]!;
  assert.equal(first.ordinal,1);
  assert.deepEqual(await client.getSubmissionSource(first,controller.signal),bytes);
  await assert.rejects(client.getSubmissionHistory("asn_1",cursor,controller.signal),conflict);
  const older = "/v1/assignments/asn_1/history?page=2&version="+cursor.version;
  assert.deepEqual(transport.calls.map(item=>item.endpoint),[older,"/v1/submissions/bsub_1/source",older]);
  assert.ok(transport.calls.every(call=>call.bearerToken === "access-token" && call.init.method==="GET" &&
    call.options?.expectedBaseUrl === transport.baseUrl && call.options?.signal===controller.signal));
});

test("matching files reopen a pending receipt with GET only through network loss, delayed release and a lower final score", async t => {
  t.mock.timers.enable({apis:["Date", "setTimeout"], now: 1_800_000_000_000});
  const archive = Buffer.from("same answer");
  const bundle = {archive, sha256: sha256Hex(archive)};
  const summary = {assignment_id:"asn_1", submission_id:"bsub_2", state:"queued", source_sha256:"sha256:" + bundle.sha256,
    received_at:"2026-10-10T09:00:00Z", source_size_bytes: archive.length};
  const previous_best = {submission_id:"bsub_1", received_at:"2026-10-09T09:00:00Z", score:100, max_score:100};
  const transport = new FakeTransport([
    {assignments:[{assignment_id:"asn_1", title:"A", delivery_mode:"bundle", latest_submission:summary}]},
    {submission:{...summary, previous_best}},
    new ApiError("lost", 0, "network_error"),
    {submission:{...summary, previous_best, state:"graded"}},
    new ApiError("not public", 404, "result_not_available"),
    {submission:{...summary, previous_best, state:"published"}},
    {result:{...summary, previous_best, state:"published", score:60, max_score:100}},
  ]);
  const client = new AutogradeClient(transport, new FakeTokens());
  const duplicate = matchingPendingReceipt((await client.getAssignments())[0]!, bundle);
  assert.ok(duplicate);
  const updates: ResultUpdate[] = [];
  const monitor = new SubmissionResultMonitor(client);
  t.after(() => monitor.cancel());
  monitor.start(monitor.begin(), {submission:duplicate, isSessionCurrent:()=>true,
    onUpdate:update=>updates.push(update), onAuthenticationRequired:()=>assert.fail()});
  const tick = async (ms: number) => {t.mock.timers.tick(ms); await new Promise(resolve=>setImmediate(resolve));};
  await tick(0);
  await tick(3_000);
  assert.match(updates.at(-1)!.notice, /접수는 유지/);
  await tick(6_000);
  assert.equal(updates.at(-1)?.result.state, "graded");
  assert.equal(updates.at(-1)?.watching, false);
  assert.ok(updates.every(update => update.result.score === undefined));
  assert.equal(updates.at(-1)?.result.previousBest?.score, 100);
  await tick(600_000);
  assert.equal(transport.calls.length, 5);
  await monitor.refresh();
  assert.equal(updates.at(-1)?.result.score, 60);
  assert.equal(updates.at(-1)?.result.previousBest?.score, 100);
  assert.equal(transport.calls.length, 7);
  assert.ok(transport.calls.every(call=>call.init.method==="GET" && call.init.body == null));
  assert.ok(transport.calls.slice(1).every(call=>/^\/v1\/submissions\/bsub_2(?:\/result)?$/.test(call.endpoint)));
});

test("an interrupted duplicate reopens without upload and follows the same requeued receipt to publication", async t => {
  t.mock.timers.enable({apis: ["Date", "setTimeout"], now: 1_800_000_000_000});
  const archive = Buffer.from("unchanged answer");
  const bundle = {archive, sha256: sha256Hex(archive)};
  const summary = {assignment_id: "asn_1", submission_id: "bsub_current", delivery_mode: "bundle",
    received_at: "2026-09-10T00:00:00Z", source_sha256: "sha256:" + bundle.sha256, source_size_bytes: archive.length};
  const interrupted = {...summary, state: "infra_failed", failure: {code: "sandbox_execution_failed"}};
  const transport = new FakeTransport([
    {assignments: [{assignment_id: "asn_1", title: "Lab", delivery_mode: "bundle", latest_submission: interrupted}]},
    {submission: interrupted},
    {submission: {...summary, state: "queued"}},
    {submission: {...summary, state: "running"}},
    {submission: {...summary, state: "published"}},
    {result: {...summary, state: "published", score: 85, max_score: 100}},
  ]);
  const client = new AutogradeClient(transport, new FakeTokens());
  const duplicate = matchingPendingReceipt((await client.getAssignments())[0]!, bundle, {includePublished: true});
  assert.ok(duplicate?.gradingInterrupted);
  const updates: ResultUpdate[] = [];
  const monitor = new SubmissionResultMonitor(client);
  t.after(() => monitor.cancel());
  monitor.start(monitor.begin(), {submission: duplicate, isSessionCurrent: () => true,
    onUpdate: update => updates.push(update), onAuthenticationRequired: () => assert.fail()});
  const tick = async (ms: number) => {t.mock.timers.tick(ms); await new Promise(resolve => setImmediate(resolve));};
  await tick(0);
  assert.equal(updates.at(-1)?.watching, false);
  await tick(600_000);
  assert.equal(transport.calls.length, 2);
  await monitor.refresh();
  assert.equal(updates.at(-1)?.result.state, "queued");
  assert.equal(updates.at(-1)?.result.gradingInterrupted, undefined);
  await tick(3_000);
  assert.equal(updates.at(-1)?.result.state, "running");
  assert.ok(updates.every(update => update.result.score === undefined));
  await tick(3_000);
  assert.equal(updates.at(-1)?.result.score, 85);
  assert.equal(updates.at(-1)?.watching, false);
  assert.equal(transport.calls.length, 6);
  assert.ok(transport.calls.every(call => call.init.method === "GET" && call.init.body == null));
  assert.ok(transport.calls.slice(1).every(call => /^\/v1\/submissions\/bsub_current(?:\/result)?$/.test(call.endpoint)));
});

test("history monitors the same interrupted receipt after recovery with the server's prefixed digest", async t => {
  const submission = {submission_id:"bsub_current", assignment_id:"asn_1", delivery_mode:"bundle",
    state:"infra_failed", failure:{code:"worker_interrupted",message:"PRIVATE_DIAGNOSTIC"},
    received_at:"2026-09-10T00:00:00Z", source_sha256:"sha256:" + "a".repeat(64), source_size_bytes:123,
    previous_best:{submission_id:"bsub_old", received_at:"2026-09-09T00:00:00Z",score:60,max_score:100}};
  const transport = new FakeTransport([{submissions:[submission],has_more:false}, {submission},
    {submission:{...submission,state:"published"}}, {result:{...submission,state:"published",score:100,max_score:100}}]);
  const client = new AutogradeClient(transport, new FakeTokens());
  const selected = historyReceipt((await client.getSubmissionHistory("asn_1")).submissions[0]!);
  assert.equal(selected.sourceDigest, submission.source_sha256);
  assert.equal(selected.gradingInterrupted, true);
  const updates:ResultUpdate[] = [];
  const monitor = new SubmissionResultMonitor(client);
  t.after(()=>monitor.cancel());
  monitor.start(monitor.begin(), {submission:selected,isSessionCurrent:()=>true,
    onUpdate:value=>updates.push(value),onAuthenticationRequired:()=>assert.fail("unexpected auth")});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(updates.at(-1)?.result.gradingInterrupted, true);
  assert.equal(updates.at(-1)?.result.previousBest?.score, 60);
  assert.equal(updates.at(-1)?.result.score, undefined);
  assert.equal(updates.at(-1)?.watching, false);
  assert.equal(transport.calls.length, 2);
  await monitor.refresh();
  assert.equal(updates.at(-1)?.result.gradingInterrupted, undefined);
  assert.equal(updates.at(-1)?.result.score, 100);
  assert.equal(updates.at(-1)?.result.previousBest?.score, 60);
  assert.doesNotMatch(JSON.stringify(updates), /PRIVATE_DIAGNOSTIC/);
  assert.deepEqual(transport.calls.map(call=>call.endpoint),["/v1/assignments/asn_1/history",
    "/v1/submissions/bsub_current", "/v1/submissions/bsub_current", "/v1/submissions/bsub_current/result"]);
  assert.ok(transport.calls.every(call=>call.init.method === "GET"));
});

test("a result for another receipt or without the expected source is never displayed as a recovered score", async t => {
  const submission = {submission_id:"bsub_current",state:"published",source_sha256:"sha256:"+"a".repeat(64)};
  for (const patch of [{submission_id:"bsub_old"}, {submission_id:undefined}, {source_sha256:undefined},
    {source_sha256:"sha256:"+"b".repeat(64)}]) {
    const transport = new FakeTransport([{submission},{result:{...submission,...patch,score:55,max_score:100}}]);
    const client = new AutogradeClient(transport, new FakeTokens());
    const updates:ResultUpdate[] = [];
    const monitor = new SubmissionResultMonitor(client);
    t.after(()=>monitor.cancel());
    monitor.start(monitor.begin(),{submission:{id:"bsub_current",state:"published",sourceDigest:submission.source_sha256},
      isSessionCurrent:()=>true, onUpdate:value=>updates.push(value), onAuthenticationRequired:()=>assert.fail("unexpected auth")});
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(updates.at(-1)?.watching, false);
    assert.match(updates.at(-1)!.notice, /다릅니다/);
    assert.ok(updates.every(update=>update.result.score === undefined));
  }
});

test("assignment descriptions use authenticated same-origin GET and gracefully handle old servers", async () => {
  const content = "# description\n";
  const document = {assignment_id: "asn_1", revision: 0, content, sha256: "sha256:" + sha256Hex(Buffer.from(content)),
    updated_at: "2026-09-22T04:00:00Z", change_note: "최초 배포 설명", history: []};
  const transport = new FakeTransport([{document}, new ApiError("Not found", 404), {document: null},
    new ApiError("Unavailable", 503)]);
  const client = new AutogradeClient(transport, new FakeTokens());
  assert.equal((await client.getAssignmentDocument("asn_1"))?.content, content);
  assert.equal(await client.getAssignmentDocument("asn_1"), undefined);
  assert.equal(await client.getAssignmentDocument("asn_1"), undefined);
  await assert.rejects(client.getAssignmentDocument("asn_1"), error => error instanceof ApiError && error.status === 503);
  assert.ok(transport.calls.every(call => call.endpoint === "/v1/assignments/asn_1/document" &&
    call.init.method === "GET" && call.bearerToken === "access-token" && call.options?.expectedBaseUrl === transport.baseUrl));
});

test("device preparation sends the normalized course-routing secret with an origin binding", async () => {
  const transport = new FakeTransport([{}]);
  const client = new AutogradeClient(transport, new FakeTokens());
  await client.createDeviceAuthorization("seat", "0.3.0", undefined, undefined, "ak1 2345 6789 abcd");
  assert.equal(transport.calls[0]?.options?.expectedBaseUrl, transport.baseUrl);
  assert.equal(transport.calls[0]?.bearerToken, undefined);
  assert.equal(JSON.parse(String(transport.calls[0]?.init.body)).claim_code, "AK1-2345-6789-ABCD");
  transport.baseUrl = "http://192.168.1.10:20000";
  await assert.rejects(client.createDeviceAuthorization("seat", "0.3.0", undefined, undefined, "AK1-2345-6789-ABCD"), /HTTPS/);
  transport.baseUrl = "https://other.example.edu:20000";
  await assert.rejects(client.createDeviceAuthorization("seat", "0.3.0", undefined, "https://grade.example.edu", "AK1-2345-6789-ABCD"), /변경/);
  assert.equal(transport.calls.length, 1);
});

class FakeTokens implements SessionTokenStore {
  public cleared = false;

  public async hasSession(): Promise<boolean> {
    return !this.cleared;
  }

  public async storeSession(_tokens: TokenResponse, _expectedBaseUrl: string): Promise<void> {}

  public async getAccessToken(_forceRefresh = false): Promise<string> {
    return "access-token";
  }

  public async clear(): Promise<void> {
    this.cleared = true;
  }
}

interface TransportCall {
  readonly endpoint: string;
  readonly init: RequestInit;
  readonly bearerToken?: string;
  readonly options?: RequestOptions;
}

class FakeTransport implements ApiTransport {
  public readonly calls: TransportCall[] = [];

  public constructor(
    private readonly outcomes: unknown[],
    public baseUrl = "https://grade.example.edu",
  ) {}

  public getBaseUrl(): string {
    return this.baseUrl;
  }

  public async request<T>(
    endpoint: string,
    init: RequestInit,
    bearerToken?: string,
    options?: RequestOptions,
  ): Promise<T> {
    this.calls.push({ endpoint, init, bearerToken, options });
    const outcome = this.outcomes.shift();
    if (outcome instanceof Error) {
      throw outcome;
    }
    return outcome as T;
  }

  public async requestBytes(
    endpoint: string,
    init: RequestInit,
    bearerToken?: string,
    options?: RequestOptions,
  ): Promise<Uint8Array> {
    this.calls.push({ endpoint, init, bearerToken, options });
    const outcome = this.outcomes.shift();
    if (outcome instanceof Error) {
      throw outcome;
    }
    return outcome as Uint8Array;
  }
}

class FakeSecretStore implements LegacySecretStore {
  public readonly values = new Map<string, string>();
  public readonly deleted: string[] = [];

  public async delete(key: string): Promise<void> {
    this.deleted.push(key);
    this.values.delete(key);
  }
}

test("session credentials live only in one TokenManager instance", async () => {
  const transport = new FakeTransport([]);
  const currentHost = new TokenManager(transport);
  await currentHost.storeSession({
    access_token: "access-current-host",
    refresh_token: "refresh-current-host",
    expires_in: 300,
  }, transport.getBaseUrl());

  assert.equal(await currentHost.hasSession(), true);
  assert.equal(await currentHost.getAccessToken(), "access-current-host");

  const restartedHost = new TokenManager(transport);
  assert.equal(await restartedHost.hasSession(), false);
  await assert.rejects(
    restartedHost.getAccessToken(),
    (error: unknown) => error instanceof ApiError && error.code === "login_required",
  );
});

test("refresh token rotation remains available within the current host session", async () => {
  const transport = new FakeTransport([{
    access_token: "access-rotated",
    refresh_token: "refresh-rotated",
    expires_in: 300,
  }]);
  const tokens = new TokenManager(transport);
  await tokens.storeSession({
    access_token: "access-original",
    refresh_token: "refresh-original",
    expires_in: 300,
  }, transport.getBaseUrl());

  assert.equal(await tokens.getAccessToken(true), "access-rotated");
  assert.equal(await tokens.getAccessToken(), "access-rotated");
  assert.equal(transport.calls.length, 1);
  assert.equal(transport.calls[0]?.endpoint, "/v1/tokens/refresh");
  assert.deepEqual(JSON.parse(String(transport.calls[0]?.init.body)), {
    refresh_token: "refresh-original",
  });
});

test("changing the configured service address discards the in-memory session", async () => {
  const transport = new FakeTransport([]);
  const tokens = new TokenManager(transport);
  await tokens.storeSession({
    access_token: "access",
    refresh_token: "refresh",
    expires_in: 300,
  }, transport.getBaseUrl());

  transport.baseUrl = "https://other-grade.example.edu";

  assert.equal(await tokens.hasSession(), false);
  await assert.rejects(
    tokens.getAccessToken(),
    (error: unknown) => error instanceof ApiError && error.code === "login_required",
  );
});

test("returned tokens cannot be installed for a different service origin", async () => {
  const transport = new FakeTransport([], "https://other-grade.example.edu");
  const tokens = new TokenManager(transport);

  await assert.rejects(
    tokens.storeSession({
      access_token: "access-from-original-origin",
      refresh_token: "refresh-from-original-origin",
      expires_in: 300,
    }, "https://grade.example.edu"),
    (error: unknown) => error instanceof ApiError && error.code === "login_required",
  );

  assert.equal(await tokens.hasSession(), false);
  await assert.rejects(
    tokens.getAccessToken(),
    (error: unknown) => error instanceof ApiError && error.code === "login_required",
  );
  assert.equal(transport.calls.length, 0);
});

test("refresh token is not sent when the service origin changes during refresh startup", async () => {
  const transport = new FakeTransport([]);
  const tokens = new TokenManager(transport);
  await tokens.storeSession({
    access_token: "access",
    refresh_token: "refresh-secret",
    expires_in: 1,
  }, transport.getBaseUrl());

  let reads = 0;
  transport.getBaseUrl = () => {
    reads += 1;
    return reads === 1
      ? "https://grade.example.edu"
      : "https://other-grade.example.edu";
  };

  await assert.rejects(
    tokens.getAccessToken(true),
    (error: unknown) => error instanceof ApiError && error.code === "login_required",
  );
  assert.equal(transport.calls.length, 0);
});

test("authorized bearer token is bound to the origin selected before token lookup", async () => {
  let configuredBaseUrl = "https://grade.example.edu";
  let fetchCalls = 0;
  const transport = new HttpTransport(
    () => configuredBaseUrl,
    async () => {
      fetchCalls += 1;
      return new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    },
  );
  const tokens: SessionTokenStore = {
    hasSession: async () => true,
    storeSession: async () => undefined,
    getAccessToken: async () => {
      configuredBaseUrl = "https://other-grade.example.edu";
      return "old-origin-token";
    },
    clear: async () => undefined,
  };
  const client = new AutogradeClient(transport, tokens);

  await assert.rejects(
    client.getAssignments(),
    (error: unknown) => error instanceof ApiError && error.code === "login_required",
  );
  assert.equal(fetchCalls, 0);
});

test("claim and device secrets carry an expected-origin transport binding", async () => {
  const transport = new FakeTransport([
    {
      device_code: "device",
      user_code: "USER",
      verification_uri: "https://grade.example.edu/activate",
      expires_in: 300,
    },
    {
      assignment_id: "asn_1",
      course_key: "course",
      delivery_mode: "bundle",
      acceptance_id: "acceptance",
    },
    {
      access_token: "access",
      refresh_token: "refresh",
      expires_in: 300,
    },
  ]);
  const client = new AutogradeClient(transport, new FakeTokens());
  const origin = "https://grade.example.edu";

  await client.createDeviceAuthorization("device", "0.2.1", undefined, origin);
  await client.redeemAssignmentClaim("AK1-2345-6789-ABCD", "device", undefined, origin);
  await client.exchangeDeviceCode("device", undefined, origin);

  assert.deepEqual(
    transport.calls.map((call) => call.options?.expectedBaseUrl),
    [origin, origin, origin],
  );
});

test("activation migration deletes all legacy persisted v1 token entries", async () => {
  const secrets = new FakeSecretStore();
  for (const key of [
    "autograde.auth.accessToken.v1",
    "autograde.auth.refreshToken.v1",
    "autograde.auth.accessExpiresAt.v1",
    "autograde.auth.serviceBaseUrl.v1",
  ]) {
    secrets.values.set(key, `old:${key}`);
  }
  secrets.values.set("unrelated", "keep");

  await clearLegacyPersistedTokens(secrets);

  assert.deepEqual([...secrets.values.entries()], [["unrelated", "keep"]]);
  assert.deepEqual(secrets.deleted.sort(), [
    "autograde.auth.accessExpiresAt.v1",
    "autograde.auth.accessToken.v1",
    "autograde.auth.refreshToken.v1",
    "autograde.auth.serviceBaseUrl.v1",
  ]);
});

test("successful non-JSON responses are rejected", async () => {
  const transport = new HttpTransport(
    () => "https://grade.example.edu",
    async () => new Response("<html>proxy login</html>", {
      status: 200,
      headers: { "Content-Type": "text/html" },
    }),
  );

  await assert.rejects(
    transport.request("/v1/assignments", { method: "GET" }),
    (error: unknown) => error instanceof ApiError && error.code === "invalid_response",
  );
});

test("Retry-After is preserved on API errors", async () => {
  const transport = new HttpTransport(
    () => "https://grade.example.edu",
    async () => new Response(JSON.stringify({ error: "rate_limited" }), {
      status: 429,
      headers: { "Content-Type": "application/json", "Retry-After": "3" },
    }),
  );

  await assert.rejects(
    transport.request("/v1/device-authorizations/token", { method: "POST", body: "{}" }),
    (error: unknown) =>
      error instanceof ApiError &&
      error.status === 429 &&
      error.retryAfterMs === 3_000,
  );
});

test("binary body remains covered by timeout after response headers arrive", async () => {
  const transport = new HttpTransport(() => "https://example.edu", async (_url, init) => {
    const stream = new ReadableStream<Uint8Array>({ start(controller) {
      controller.enqueue(new Uint8Array([1]));
      init?.signal?.addEventListener("abort", () => controller.error(new Error("aborted")), {once:true});
    }});
    return new Response(stream, {headers:{"Content-Type":"application/gzip"}});
  });
  await assert.rejects(transport.requestBytes("/file", {method:"GET"}, undefined, {timeoutMs:25}),
    (error: unknown) => error instanceof ApiError && error.code === "request_timeout");
});

test("binary responses enforce content type and byte limits", async () => {
  const valid = new HttpTransport(
    () => "https://grade.example.edu",
    async () => new Response(Uint8Array.from([1, 2, 3]), {
      status: 200,
      headers: { "Content-Type": "application/gzip" },
    }),
  );
  assert.deepEqual(
    await valid.requestBytes("/starter", { method: "GET" }, undefined, {
      maxResponseBytes: 3,
      acceptedContentTypes: ["application/gzip"],
    }),
    Uint8Array.from([1, 2, 3]),
  );

  await assert.rejects(
    valid.requestBytes("/starter", { method: "GET" }, undefined, {
      maxResponseBytes: 2,
      acceptedContentTypes: ["application/gzip"],
    }),
    (error: unknown) => error instanceof ApiError && error.code === "response_too_large",
  );

  const wrongType = new HttpTransport(
    () => "https://grade.example.edu",
    async () => new Response(Uint8Array.from([1]), {
      status: 200,
      headers: { "Content-Type": "text/html" },
    }),
  );
  await assert.rejects(
    wrongType.requestBytes("/starter", { method: "GET" }, undefined, {
      acceptedContentTypes: ["application/gzip"],
    }),
    (error: unknown) => error instanceof ApiError && error.code === "invalid_response",
  );
});

test("starter download stays on the authenticated assignment endpoint", async () => {
  const archive = Uint8Array.from([0x1f, 0x8b]);
  const transport = new FakeTransport([archive]);
  const client = new AutogradeClient(transport, new FakeTokens());

  assert.deepEqual(
    await client.getStarter(
      "asn /1",
      "https://grade.example.edu/v1/assignments/asn%20%2F1/starter?release=v2",
    ),
    archive,
  );
  assert.equal(
    transport.calls[0]?.endpoint,
    "/v1/assignments/asn%20%2F1/starter?release=v2",
  );
  assert.equal(new Headers(transport.calls[0]?.init.headers).get("Accept"), "application/gzip");
  assert.equal(transport.calls[0]?.bearerToken, "access-token");

  await assert.rejects(
    client.getStarter("asn /1", "https://evil.example/v1/assignments/asn%20%2F1/starter"),
    (error: unknown) => error instanceof ApiError && error.code === "invalid_response",
  );
  assert.equal(transport.calls.length, 1);
});

test("assignment claim redemption sends the one-time secret only in an unauthenticated JSON body", async () => {
  const transport = new FakeTransport([{
    assignment_id: "asn_observer_cpp",
    course_key: "cse101-2026f",
    delivery_mode: "bundle",
    acceptance_id: "aac_01",
  }]);
  const client = new AutogradeClient(transport, new FakeTokens());
  const controller = new AbortController();

  const redemption = await client.redeemAssignmentClaim(
    " ak1 2345-6789-abcd ",
    "pending-device-code",
    controller.signal,
  );

  assert.deepEqual(redemption, {
    assignmentId: "asn_observer_cpp",
    courseKey: "cse101-2026f",
    deliveryMode: "bundle",
    acceptanceId: "aac_01",
  });
  assert.equal(transport.calls.length, 1);
  const call = transport.calls[0];
  assert.equal(call?.endpoint, "/v1/assignment-claims/redeem");
  assert.equal(call?.init.method, "POST");
  assert.equal(call?.bearerToken, undefined);
  assert.equal(call?.options?.signal, controller.signal);
  assert.deepEqual(JSON.parse(String(call?.init.body)), {
    claim_code: "AK1-2345-6789-ABCD",
    device_code: "pending-device-code",
  });
  assert.doesNotMatch(call?.endpoint ?? "", /AK1/);
  assert.equal(new Headers(call?.init.headers).get("Authorization"), null);
});

test("assignment claim redemption rejects malformed claim metadata responses", async () => {
  for (const response of [
    {
      assignment_id: "asn_01",
      course_key: "cse101",
      acceptance_id: "aac_01",
    },
    {
      assignment_id: "asn_01",
      course_key: "cse101",
      delivery_mode: "bundle",
    },
  ]) {
    const client = new AutogradeClient(new FakeTransport([response]), new FakeTokens());
    await assert.rejects(
      client.redeemAssignmentClaim("AK1-2345-6789-ABCD", "pending-device-code"),
      (error: unknown) => error instanceof ApiError && error.code === "invalid_response",
    );
  }
});

test("assignment claim redemption never sends a claim code over private-LAN HTTP", async () => {
  const transport = new FakeTransport([], "http://192.168.50.34:18081");
  const client = new AutogradeClient(transport, new FakeTokens());

  await assert.rejects(
    client.redeemAssignmentClaim("AK1-2345-6789-ABCD", "pending-device-code"),
    (error: unknown) => error instanceof ApiError && error.code === "insecure_claim_redemption",
  );
  assert.equal(transport.calls.length, 0);
});

test("only a boolean on the server's admission envelope identifies a replay", async () => {
  for (const replayed of [false, true, undefined, "false", 1]) {
    const transport = new FakeTransport([{
      submission: {submission_id: "bsub_answer", state: "accepted", replayed: true}, replayed,
    }]);
    const receipt = await new AutogradeClient(transport, new FakeTokens())
      .submitBundle("lab", Uint8Array.of(1), "key");
    assert.equal(receipt.replayed, typeof replayed === "boolean" ? replayed : undefined);
  }
});

test("receipt lookup binds the exact GET to its request key without placing it in a URL or body", async () => {
  const key = "request-abc123";
  const lookup = {lookup: "bundle-receipt-v1", key_sha256: sha256Hex(Buffer.from(key)),
    submission: null, latest_submission_id: null};
  const accepted = {...lookup, latest_submission_id: "bsub_next", submission: {
    delivery_mode: "bundle", submission_id: "bsub_request", assignment_id: "lab/2", state: "accepted",
    received_at: "2026-09-01T14:00:00Z", source_size_bytes: 11, source_sha256: "sha256:" + "a".repeat(64)}};
  const transport = new FakeTransport([lookup, accepted, new ApiError("missing", 404, "not_found")]);
  const client = new AutogradeClient(transport, new FakeTokens());
  assert.deepEqual(await client.lookupBundleReceipt("lab/2", key), {kind: "pending"});
  const found = await client.lookupBundleReceipt("lab/2", key);
  assert(found.kind === "confirmed");
  assert.equal(found.submission.id, "bsub_request");
  assert.equal(found.latestId, "bsub_next");
  assert.deepEqual(await client.lookupBundleReceipt("lab/2", key), {kind: "legacy"});
  assert.equal(transport.calls.length, 3);
  for (const {endpoint, init, bearerToken} of transport.calls) {
    assert.equal(endpoint, "/v1/assignments/lab%2F2/submission-receipt");
    assert.equal(init.method, "GET");
    assert.equal(init.body, undefined);
    assert.equal(new Headers(init.headers).get("idempotency-key"), key);
    assert.equal(new Headers(init.headers).get("cache-control"), "no-store");
    assert.equal(bearerToken, "access-token");
  }
});

test("a lookup outage, stale response, foreign assignment or invalid payload never selects history fallback", async () => {
  const key = "request-abc123";
  const valid = {lookup: "bundle-receipt-v1", key_sha256: sha256Hex(Buffer.from(key)),
    submission: null, latest_submission_id: null};
  for (const value of [
    undefined, {}, {...valid, lookup: "unknown"}, {...valid, key_sha256: sha256Hex(Buffer.from("other"))},
    {...valid, latest_submission_id: "bsub_new"},
    {...valid, latest_submission_id: "bsub_new", submission: {delivery_mode: "bundle",
      submission_id: "bsub_new", assignment_id: "other", received_at: "2026-09-01T14:00:00Z"}},
    new ApiError("no receipt", 404, "receipt_not_found"), new ApiError("denied", 403, "access_denied"),
    new ApiError("offline", 503, "receipt_unavailable"),
  ]) {
    const transport = new FakeTransport([value]);
    const client = new AutogradeClient(transport, new FakeTokens());
    await assert.rejects(client.lookupBundleReceipt("lab", key), ApiError);
    assert.equal(transport.calls.length, 1);
  }
});

test("bundle submission retries the same bytes and idempotency key", async () => {
  const transport = new FakeTransport([
    new ApiError("unavailable", 503, "temporarily_unavailable"),
    { submission: { submission_id: "sub_bundle", state: "accepted" }, replayed: true },
  ]);
  const delays: number[] = [];
  const client = new AutogradeClient(
    transport,
    new FakeTokens(),
    async (milliseconds) => { delays.push(milliseconds); },
  );
  const result = await client.submitBundle("asn/1", Uint8Array.from([1, 2, 3]), "bundle-key");

  assert.equal(result.id, "sub_bundle");
  assert.equal(result.replayed, true);
  assert.equal(delays.length, 1);
  assert.equal(transport.calls.length, 2);
  for (const call of transport.calls) {
    assert.equal(call.endpoint, "/v1/assignments/asn%2F1/submissions");
    const headers = new Headers(call.init.headers);
    assert.equal(headers.get("Idempotency-Key"), "bundle-key");
    assert.equal(headers.has("Autograde-Expected-Latest"), false);
    assert.equal(headers.get("Content-Type"), "application/gzip");
    assert.equal(call.bearerToken, "access-token");
    assert.deepEqual(new Uint8Array(call.init.body as ArrayBuffer), Uint8Array.from([1, 2, 3]));
    assert.equal(call.options?.timeoutMs, SUBMISSION_REQUEST_TIMEOUT_MS);
  }
});

test("bundle retries keep the reviewed latest receipt across token renewal and transport retries", async () => {
  for (const [expectedLatest, digest] of [
    [null, "140bedbf9c3f6d56a9846d2ba7088798683f4da0c248231336e6a05679e4fdfe"],
    ["bsub_previous-A1", "2de424b7b128466fbbd6cb34b373b5470e19da866549a45a2fbd6db6f7cf4e01"],
  ] as const) {
    const transport = new FakeTransport([
      new ApiError("expired", 401),
      {access_token: "new", refresh_token: "next", expires_in: 3600},
      new ApiError("unavailable", 503),
      {submission: {submission_id: "bsub_answer"}, replayed: true},
    ]);
    const tokens = new TokenManager(transport);
    await tokens.storeSession({access_token: "old", refresh_token: "first", expires_in: 3600}, transport.baseUrl);
    const options: {expectedLatest: string | null} = {expectedLatest};
    const client = new AutogradeClient(transport, tokens, async () => { options.expectedLatest = "bsub_other"; });
    const receipt = await client.submitBundle("lab", Uint8Array.of(1), "same-key", options);
    assert.equal(receipt.id, "bsub_answer");
    assert.equal(receipt.replayed, true);
    const endpoint = "/v1/assignments/lab/submissions";
    assert.deepEqual(transport.calls.map(call => call.endpoint), [endpoint, "/v1/tokens/refresh", endpoint, endpoint]);
    for (const {endpoint: path, init} of transport.calls) {
      const headers = new Headers(init.headers);
      assert.equal(headers.get("Autograde-Expected-Latest"), path === endpoint ? expectedLatest ?? "none" : null);
      assert.equal(headers.get("Idempotency-Key"), path === endpoint ? "ag1~same-key~" + digest : null);
    }
  }
});

test("guarded uploads never fall back to an unconditional POST and receipt GET keeps the original key", async () => {
  for (const [status, code] of [[400, "invalid_idempotency_key"], [400, "invalid_expected_latest"],
    [400, undefined], [403, undefined], [415, undefined], [431, undefined]] as const) {
    for (const lost of [false, true]) {
      const key = "A.:-_" + "B".repeat(123);
      const transport = new FakeTransport([
        ...(lost ? [new ApiError("timeout", 0, "request_timeout")] : []),
        new ApiError("sensitive", status, code),
        {lookup: "bundle-receipt-v1", key_sha256: sha256Hex(Buffer.from(key)), submission: null, latest_submission_id: null},
      ]);
      const client = new AutogradeClient(transport, new FakeTokens(), async () => {});
      await assert.rejects(client.submitBundle("lab", Uint8Array.of(1), key, {expectedLatest: null}), error => {
        assert(error instanceof SubmissionProtectionError);
        assert.equal(error.status, lost ? 0 : status);
        assert.equal(error.code, lost ? "receipt_uncertain" : code);
        assert.equal(receiptMayExist(error), lost);
        assert.match(error.message, /교수자.*전산 담당자.*제출 경로/);
        assert.doesNotMatch(error.message, /sensitive|ag1~/);
        return true;
      });
      assert.deepEqual(await client.lookupBundleReceipt("lab", key), {kind: "pending"});
      assert.deepEqual(transport.calls.map(c => c.init.method), lost ? ["POST", "POST", "GET"] : ["POST", "GET"]);
      for (const {endpoint, init} of transport.calls) {
        assert(!endpoint.includes(key));
        const headers = new Headers(init.headers);
        const upload = init.method === "POST";
        assert.equal(headers.get("Idempotency-Key"), upload ? "ag1~" + key + "~" + sha256Hex(Buffer.from("none")) : key);
        assert.equal(headers.get("Autograde-Expected-Latest"), upload ? "none" : null);
      }
    }
  }
});

test("ordinary denials and legacy gzip requests keep their original errors", async () => {
  for (const [error, options] of [
    [new ApiError("마감", 403, "closed"), {expectedLatest: null}],
    [new ApiError("legacy", 400, "invalid_idempotency_key"), undefined],
  ] as const) {
    const transport = new FakeTransport([error]);
    const client = new AutogradeClient(transport, new FakeTokens());
    await assert.rejects(client.submitBundle("lab", Uint8Array.of(1), "same-key", options), e => e === error);
    assert.equal(transport.calls.length, 1);
  }
});

test("an invalid expected receipt cannot silently turn into an unconditional upload", async () => {
  const transport = new FakeTransport([]);
  const client = new AutogradeClient(transport, new FakeTokens());
  for (const expectedLatest of ["", "none", "bsub_", "sub_other", "bsub_a/b", "bsub_two\r\n", "bsub_" + "x".repeat(124)]) {
    await assert.rejects(client.submitBundle("lab", Uint8Array.of(1), "same-key", {expectedLatest}),
      error => error instanceof ApiError && error.code === "invalid_expected_latest" && !receiptMayExist(error));
  }
  for (const key of ["short", "-leading", "a".repeat(129), "key~reserved", "valid-key\r\n"]) {
    await assert.rejects(client.submitBundle("lab", Uint8Array.of(1), key, {expectedLatest: null}),
      error => error instanceof ApiError && error.code === "invalid_idempotency_key" && !receiptMayExist(error));
  }
  assert.equal(transport.calls.length, 0);
});

test("a changed submission stops retries without erasing an earlier ambiguous upload", async () => {
  for (const prior of [undefined, 429, 503]) {
    const conflict = new ApiError("changed", 409, "submission_changed");
    const transport = new FakeTransport(prior ? [new ApiError("retry", prior), conflict] : [conflict]);
    let sleeps = 0;
    const client = new AutogradeClient(transport, new FakeTokens(), async () => { sleeps++; });
    await assert.rejects(client.submitBundle("lab", Uint8Array.of(1), "same-key", {expectedLatest: null}),
      error => prior === 503 ? error instanceof ApiError && error.code === "receipt_uncertain" && receiptMayExist(error)
        : error === conflict && !receiptMayExist(error));
    assert.equal(sleeps, prior ? 1 : 0);
    assert.equal(transport.calls.length, prior ? 2 : 1);
  }
});

test("expired instructor requests cannot start an upload or repeat it around token renewal", async () => {
  const upload = "/v1/assignments/lab/submissions", refresh = "/v1/tokens/refresh";
  for (const [expiredToken, allowed] of [[true, []], [true, [refresh]], [false, [upload]], [false, [upload, refresh]]] as const) {
    const renewed = {access_token: "new", refresh_token: "next", expires_in: 3600};
    const transport = new FakeTransport(expiredToken ? [renewed] : [new ApiError("expired", 401), renewed]);
    const tokens = new TokenManager(transport);
    await tokens.storeSession({access_token: "old", refresh_token: "first", expires_in: expiredToken ? 1 : 3600}, transport.baseUrl);
    const client = new AutogradeClient(transport, tokens, async () => assert.fail("unexpected retry"));
    await assert.rejects(client.submitBundle("lab", Uint8Array.of(1), "key", {
      assertCurrent: () => { if (transport.calls.length >= allowed.length) throw new Error("expired"); },
    }), error => error instanceof ApiError && error.code === "submission_cancelled" && !receiptMayExist(error));
    assert.deepEqual(transport.calls.map(call => call.endpoint), allowed);
  }
});

test("expiry in upload backoff suppresses the next POST and preserves lost acknowledgements", async () => {
  for (const status of [429, 503]) {
    let current = true;
    const transport = new FakeTransport([new ApiError("retry", status)]);
    const client = new AutogradeClient(transport, new FakeTokens(), async () => { current = false; });
    await assert.rejects(client.submitBundle("lab", Uint8Array.of(1), "key", {
      assertCurrent: () => { if (!current) throw new Error("expired"); },
    }), error => error instanceof ApiError && error.code === (status === 503 ? "receipt_uncertain" : "submission_cancelled")
      && receiptMayExist(error) === (status === 503));
    assert.equal(transport.calls.length, 1);
  }
});

test("expiry after a bundle POST cannot discard the same student's successful receipt", async () => {
  const transport = new FakeTransport([{submission: {submission_id: "bsub_answer"}, replayed: false}]);
  const client = new AutogradeClient(transport, new FakeTokens());
  const receipt = await client.submitBundle("lab", Uint8Array.of(1), "key", {
    assertCurrent: () => { if (transport.calls.length) throw new Error("expired"); },
  });
  assert.equal(receipt.id, "bsub_answer");
  assert.equal(receipt.replayed, false);
  assert.equal(transport.calls.length, 1);
});

for (const [name, transientError] of [
  ["timeout", new ApiError("timeout", 0, "request_timeout")],
  ["429", new ApiError("rate limited", 429, "rate_limited", 2_000)],
  ["503", new ApiError("unavailable", 503, "temporarily_unavailable")],
] as const) {
  test(`submission retries ${name} with the same idempotency key and long timeout`, async () => {
    const transport = new FakeTransport([
      transientError,
      { submission: { submission_id: "sub_1", state: "accepted" } },
    ]);
    const delays: number[] = [];
    const client = new AutogradeClient(
      transport,
      new FakeTokens(),
      async (milliseconds) => { delays.push(milliseconds); },
    );

    const result = await client.submit("asn_1", 42, "a".repeat(40), "stable-request-key");

    assert.equal(result.id, "sub_1");
    assert.equal(transport.calls.length, 2);
    assert.equal(delays.length, 1);
    assert.ok(SUBMISSION_REQUEST_TIMEOUT_MS >= 90_000);
    for (const call of transport.calls) {
      assert.equal(call.endpoint, "/v1/submissions");
      assert.equal(new Headers(call.init.headers).get("Idempotency-Key"), "stable-request-key");
      assert.equal(call.options?.timeoutMs, SUBMISSION_REQUEST_TIMEOUT_MS);
    }
    if (name === "429") {
      assert.equal(delays[0], 2_000);
    }
  });
}

test("learning checkpoint API sends only scoped authenticated bytes and validates the receipt", async () => {
  const archive = Buffer.from("sample bundle"), digest = sha256Hex(archive);
  const checkpoint = {checkpoint_id: "cp_one", assignment_id: "a1", archive_sha256: digest,
    created_at: "2026-10-26T10:00:00Z", file_count: 1, source_bytes: 12, version: 1};
  const transport = new FakeTransport([{checkpoint, replayed: false}, {checkpoints: [checkpoint], latest: checkpoint},
    {checkpoint: {...checkpoint, archive_sha256: "a".repeat(64)}}]);
  const tokens = new TokenManager(transport); await tokens.storeSession({access_token: "access", refresh_token: "refresh", expires_in: 3600}, transport.baseUrl);
  const client = new AutogradeClient(transport, tokens), signal = new AbortController().signal;
  const scope = {baseUrl: transport.baseUrl, generation: tokens.getSessionGeneration(), assignmentId: "a1",
    rootPath: "/private/local", scheme: "file", authority: ""};
  assert.deepEqual(await client.saveLearningCheckpoint(scope, archive, digest, signal), checkpoint);
  const call = transport.calls[0]!;
  assert.equal(call.endpoint, "/v1/assignments/a1/learning-checkpoints"); assert.equal(call.init.method, "POST");
  assert.equal(new Headers(call.init.headers).get("Idempotency-Key")?.startsWith("learning-"), true);
  assert.equal(new Headers(call.init.headers).get("Content-Type"), "application/gzip");
  assert.deepEqual(Buffer.from(call.init.body as ArrayBuffer), archive);
  assert.equal(call.bearerToken, "access"); assert.equal(call.options?.signal, signal);
  assert.equal(call.options?.timeoutMs, 20_000); assert.equal(call.options?.expectedBaseUrl, transport.baseUrl);
  assert.deepEqual(await client.getLearningCheckpoints(scope, signal), [checkpoint]);
  await assert.rejects(client.saveLearningCheckpoint(scope, archive, digest, signal), /지문/);
  await tokens.clear();
  await assert.rejects(client.getLearningCheckpoints(scope, signal), /세션이 변경/);
  assert.equal(transport.calls.length, 3);
});

test("learning checkpoint restore checks archive digest and does not follow an advertised URL", async () => {
  const archive = Buffer.from("restore bytes");
  const checkpoint = {checkpoint_id: "cp_one", assignment_id: "a1", archive_sha256: sha256Hex(archive),
    created_at: "2026-10-26T10:00:00Z", file_count: 1, source_bytes: 12, version: 1, download_url: "https://untrusted.invalid/"};
  class CheckpointTransport extends FakeTransport {
    override async requestBytes(endpoint: string, init: RequestInit, bearerToken?: string, options?: RequestOptions): Promise<Uint8Array> {
      this.calls.push({endpoint, init, bearerToken, options}); return archive;
    }
  }
  const transport = new CheckpointTransport([]), tokens = new TokenManager(transport);
  await tokens.storeSession({access_token: "access", refresh_token: "refresh", expires_in: 3600}, transport.baseUrl);
  const client = new AutogradeClient(transport, tokens), signal = new AbortController().signal;
  const scope = {baseUrl: transport.baseUrl, generation: tokens.getSessionGeneration(), assignmentId: "a1", rootPath: "/work", scheme: "file", authority: ""};
  assert.deepEqual(await client.getLearningCheckpointBundle(scope, checkpoint, signal), archive);
  assert.equal(transport.calls[0]?.endpoint, "/v1/assignments/a1/learning-checkpoints/cp_one/bundle");
  assert.equal(transport.calls[0]?.options?.maxResponseBytes, 25 * 1024 * 1024);
  await assert.rejects(client.getLearningCheckpointBundle(scope, {...checkpoint, archive_sha256: "a".repeat(64)}, signal), /지문/);
  await assert.rejects(client.getLearningCheckpointBundle(scope, {...checkpoint, assignment_id: "other"}, signal));
  assert.equal(transport.calls.length, 2);
});

test("checkpoint semantic dedup validates the received digest while retaining stored digest for restore", async () => {
  const archive = Buffer.from("new compression"), digest = sha256Hex(archive), oldDigest = "a".repeat(64);
  const checkpoint = {checkpoint_id: "cp_same_content", assignment_id: "a1", archive_sha256: oldDigest,
    created_at: "2026-10-26T10:00:00Z", file_count: 1, source_bytes: 12, version: 1};
  const transport = new FakeTransport([{checkpoint, received_archive_sha256: digest, replayed: true}]);
  const tokens = new TokenManager(transport); await tokens.storeSession({access_token: "access", refresh_token: "refresh", expires_in: 3600}, transport.baseUrl);
  const client = new AutogradeClient(transport, tokens), controller = new AbortController();
  const scope = {baseUrl: transport.baseUrl, generation: tokens.getSessionGeneration(), assignmentId: "a1", rootPath: "/work", scheme: "file", authority: ""};
  const saved = await client.saveLearningCheckpoint(scope, archive, digest, controller.signal);
  assert.equal(saved.archive_sha256, oldDigest); assert.equal(saved.received_archive_sha256, digest);
  controller.abort(); await assert.rejects(client.getLearningCheckpoints(scope, controller.signal), /취소/);
  assert.equal(transport.calls.length, 1);
});

test("remote learning APIs use authenticated scoped endpoints and exact checkpoint IDs", async () => {
  const session = {id:"space_one",status:"ready",checkpoint_id:"cp_1",created_at:"2026-10-28T10:00:00Z",expires_at:"2026-10-28T11:00:00Z"};
  const output = {exit_code:0,stdout:"hello",stderr:""};
  const transport = new FakeTransport([{enabled:true,provider:"remote_linux",languages:["c","cpp"],session:null}, {session},
    {session:{...session,checkpoint_id:"cp_2"},checkpoint_id:"cp_2",status:"completed",compile:output,run:output},
    {status:"closed",checkpoint_id:"cp_3",cleanup_verified:true}]);
  const tokens = new TokenManager(transport); await tokens.storeSession({access_token:"access",refresh_token:"refresh",expires_in:3600},transport.baseUrl);
  const client = new AutogradeClient(transport,tokens), scope = {baseUrl:transport.baseUrl,generation:tokens.getSessionGeneration(),assignmentId:"a1",rootPath:"/private/student",scheme:"file",authority:""};
  const signal = new AbortController().signal;
  assert.equal((await client.getLearningRuntime(scope,signal)).enabled,true);
  assert.equal((await client.createLearningRuntime(scope,"cp_1",signal)).id,"space_one");
  assert.equal((await client.runLearningRuntime(scope,"space_one","cp_2",{language:"cpp",sources:["main.cpp"],stdin:"42\n"},signal)).checkpoint_id,"cp_2");
  assert.equal((await client.closeLearningRuntime(scope,"space_one","cp_3",signal)).cleanup_verified,true);
  assert.deepEqual(transport.calls.map(call=>call.endpoint),[
    "/v1/assignments/a1/learning-runtime","/v1/assignments/a1/learning-runtime/sessions",
    "/v1/assignments/a1/learning-runtime/sessions/space_one/run","/v1/assignments/a1/learning-runtime/sessions/space_one/close"]);
  assert.ok(transport.calls.every(call=>call.bearerToken==="access"&&call.options?.expectedBaseUrl===transport.baseUrl&&call.options?.signal===signal));
  assert.equal(transport.calls[2]?.options?.timeoutMs,90_000);
  assert.deepEqual(JSON.parse(String(transport.calls[2]?.init.body)),{checkpoint_id:"cp_2",language:"cpp",sources:["main.cpp"],stdin:"42\n"});
  assert.ok(transport.calls.every(call=>!String(call.init.body).includes("/private")));
  await tokens.clear();await assert.rejects(client.getLearningRuntime(scope,signal),/세션이 변경/);assert.equal(transport.calls.length,4);
});

test("remote API rejects wrong result versions, unverified cleanup and invalid requests before dispatch", async()=>{
  const session = {id:"space_one",status:"ready",checkpoint_id:"cp_old",created_at:"2026-10-28T10:00:00Z",expires_at:"2026-10-28T11:00:00Z"};
  const transport = new FakeTransport([{session},{status:"closed",checkpoint_id:"cp_1",cleanup_verified:false}]);
  const tokens = new TokenManager(transport);await tokens.storeSession({access_token:"access",refresh_token:"refresh",expires_in:3600},transport.baseUrl);
  const client = new AutogradeClient(transport,tokens), scope = {baseUrl:transport.baseUrl,generation:tokens.getSessionGeneration(),assignmentId:"a1",rootPath:"/private/student",scheme:"file",authority:""};
  const signal = new AbortController().signal;
  await assert.rejects(client.createLearningRuntime(scope,"cp_1",signal),/일치/);
  await assert.rejects(client.closeLearningRuntime(scope,"space_one","cp_1",signal),/삭제/);
  await assert.rejects(client.runLearningRuntime(scope,"space_one","cp_1",{language:"cpp",sources:["../../secret.cpp"],stdin:""},signal));
  await assert.rejects(client.closeLearningRuntime(scope,"../other","cp_1",signal));
  assert.equal(transport.calls.length,2);
});

test("student workspace identity is read from authenticated /v1/me rather than claim contents", async () => {
  const transport = new FakeTransport([{student_key: "20211001", course_key: "come2201", session: {id: "private-session"}}]);
  const tokens = new TokenManager(transport);
  await tokens.storeSession({access_token: "access", refresh_token: "refresh", expires_in: 3600}, transport.baseUrl);
  assert.equal(await new AutogradeClient(transport, tokens).getAuthenticatedStudentKey(), "20211001");
  assert.equal(transport.calls[0]?.endpoint, "/v1/me");
  assert.equal(transport.calls[0]?.bearerToken, "access");
  assert.equal(transport.calls[0]?.options?.expectedBaseUrl, transport.baseUrl);
});

test("missing or unsafe server student identity never becomes a workspace path", async () => {
  for (const response of [{}, [], null, {student: {student_key: "20211001"}}, {student_key: "../../outside"},
    {student_key: "CON"}, {student_key: "CON.txt"}, {student_key: "student."}, {student_key: "C:\\outside"}, {student_key: 20211001}, {student_key: "20211001 "}]) {
    const transport = new FakeTransport([response]);
    const tokens = new TokenManager(transport);
    await tokens.storeSession({access_token: "access", refresh_token: "refresh", expires_in: 3600}, transport.baseUrl);
    await assert.rejects(new AutogradeClient(transport, tokens).getAuthenticatedStudentKey(), /학번/);
  }
});

test("student workspace identity request rejects a login changed while the server responds", async () => {
  const transport = new FakeTransport([{student_key: "20211001"}]);
  const tokens = new TokenManager(transport);
  await tokens.storeSession({access_token: "access", refresh_token: "refresh", expires_in: 3600}, transport.baseUrl);
  const request = transport.request.bind(transport);
  transport.request = async <T>(...args: Parameters<typeof request>) => {const result = await request<T>(...args); await tokens.clear(); return result;};
  await assert.rejects(new AutogradeClient(transport, tokens).getAuthenticatedStudentKey(), /로그인 또는 서버가 변경/);
});


test("authenticated student identity accepts dotted and long server roster keys without rewriting them", async () => {
  for (const studentKey of ["s.01", "s".repeat(65), "s".repeat(128)]) {
    const transport = new FakeTransport([{student_key: studentKey}]);
    const tokens = new TokenManager(transport);
    await tokens.storeSession({access_token: "access", refresh_token: "refresh", expires_in: 3600}, transport.baseUrl);
    assert.equal(await new AutogradeClient(transport, tokens).getAuthenticatedStudentKey(), studentKey);
  }
});
