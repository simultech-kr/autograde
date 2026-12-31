import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";
import { StrictMode, act, createElement, type ComponentType } from "react";
import ts from "typescript";
import { sampleBootstrap } from "./fixtures.ts";

import { parseClassroom } from "../src/lib/contracts/classroom.ts";
import { initialFocus, snapshotFocus } from "../src/features/classroom/receiptFocus.ts";

function loadDashboard(): ComponentType {
  const require = createRequire(import.meta.url), cache = new Map<string, { exports: unknown }>();
  const sourceRoot = fileURLToPath(new URL("../src/", import.meta.url));
  function load(path: string): unknown {
    assert.ok(path.startsWith(sourceRoot));
    if (path.endsWith(".css")) return { __esModule: true, default: new Proxy({}, { get: (_target, key) => key }) };
    if (cache.has(path)) return cache.get(path)!.exports;
    const module = { exports: {} }; cache.set(path, module);
    const javascript = ts.transpileModule(readFileSync(path, "utf8"), {
      fileName: path, compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
    }).outputText;
    const localRequire = (specifier: string): unknown => {
      if (!specifier.startsWith(".")) return require(specifier);
      const target = resolve(dirname(path), specifier);
      return load([target, `${target}.ts`, `${target}.tsx`].find(existsSync)!);
    };
    new Function("require", "module", "exports", javascript)(localRequire, module, module.exports);
    return module.exports;
  }
  return (load(resolve(sourceRoot, "features/classroom/ClassroomDashboard.tsx")) as { ClassroomDashboard: ComponentType }).ClassroomDashboard;
}

const query = "course_key=come2201&assignment_id=a1";
const hash = "#submission=bsub_NEW";
const meta = { contract_version: "1", request_id: "test-only", course_key: "come2201", selected_assignment_id: "a1",
  version: "a".repeat(64), server_time: "2026-10-25T10:00:00Z" };

function snapshot(id = "bsub_NEW") {
  const latest = { submission_id: id, received_at: meta.server_time, state: "published", score: 82, max_score: 100,
    code_version: "a".repeat(64), delivery_mode: "bundle" };
  return { ...meta, summary: { total: 1, online: 1, stale: 0, offline: 0, never_connected: 0, submitted: 1, pending: 0 },
    assignments: [{ assignment_id: "a1", assignment_key: "week1", title: "파이썬 반복문", title_context: "과제 53 · 마감일 미설정", release_id: "r1", delivery_mode: "bundle" }],
    students: [{ student_key: "TEST-001", student_name: "가상 학생", activity: null,
      connection: { state: "online", last_seen_at: meta.server_time, environment: null },
      submission: { state: "published", submitted: true, latest, previous_best: null } }] };
}

test("only a complete, safe, unambiguous result link may focus the current receipt", () => {
  const params = new URLSearchParams(query);
  assert.equal(initialFocus(params, ""), null);
  for (const invalid of ["#submission=sub_TEST", "#submission=bsub_", hash + "?x=1", hash + "&student=OTHER",
    hash + "a".repeat(121), hash + "\n", hash + "%00"]) assert.equal(initialFocus(params, invalid), "stale");
  for (const invalid of ["course_key=come2201", query + "&course_key=come2201", query + "&student=TEST", query + "a".repeat(127)]) {
    assert.equal(initialFocus(new URLSearchParams(invalid), hash), "stale");
  }
  const pending = initialFocus(params, hash), data = parseClassroom(snapshot());
  const linked = snapshotFocus(pending, data);
  assert.deepEqual(linked, { student: "TEST-001", receipt: { course: "come2201", assignment: "a1", id: "bsub_NEW" } });
  assert.equal(snapshotFocus(pending, { ...data, selected_assignment_id: "other" }), "stale");
  assert.equal(snapshotFocus(pending, { ...data, course_key: "other" }), "stale");
  assert.equal(snapshotFocus(pending, { ...data, assignments: [] }), "stale");
  const other = { ...data.students[0], student_key: "OTHER" };
  assert.equal(snapshotFocus(pending, { ...data, students: [...data.students, other] }), "stale");
  assert.equal(snapshotFocus(linked, { ...data, students: [other] }), "stale");
  const changed = parseClassroom(snapshot("bsub_CHANGED"));
  changed.students[0].submission.previous_best = { submission_id: "bsub_NEW", score: 95, max_score: 100, received_at: meta.server_time };
  assert.equal(snapshotFocus(linked, changed), "stale");
  assert.deepEqual(snapshotFocus({ student: "TEST-001" }, changed), { student: "TEST-001" });
  data.students[0].submission.latest!.delivery_mode = "repo";
  assert.equal(snapshotFocus(pending, data), "stale");
});

async function mount({ fragment = hash, detailID = "bsub_NEW", failDetail = false, classroom = snapshot(), capabilities = ["classroom.read", "classroom.control"],
  bootstrap = sampleBootstrap, queryString = query } = {}) {
  const dom = new JSDOM("<!doctype html><div id='root'></div>", {
    url: "https://example.test/app/classroom?" + queryString + fragment, pretendToBeVisual: true,
  });
  const { window } = dom;
  const originals = new Map<string, PropertyDescriptor | undefined>();
  let stream: EventTarget;
  class Source extends window.EventTarget {
    constructor() { super(); stream = this; }
    close() {}
  }
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
  window.HTMLDialogElement.prototype.showModal = function() { this.open = true; };
  window.HTMLDialogElement.prototype.close = function() { this.open = false; this.dispatchEvent(new window.Event("close")); };
  Object.assign(window, { EventSource: Source });
  const requests: string[] = [], posted: Record<string, unknown>[] = [];
  const fetcher: typeof fetch = async (input, options) => {
    const url = new URL(String(input), window.location.href); requests.push(url.href);
    if (url.pathname.endsWith("/bootstrap")) return Response.json({ ...bootstrap, capabilities });
    if (url.pathname.endsWith("/classroom")) return Response.json(classroom);
    if (url.pathname.endsWith("/students/TEST-001")) {
      if (failDetail) { failDetail = false; return Response.json({}, { status: 503 }); }
      const student = snapshot(detailID).students[0];
      return Response.json({ ...meta, student: { ...student, activities: [], submissions: [student.submission.latest],
        code_storage: { state: "receipt_recorded", verified: false, message: "접수 기록" },
        analysis: { workspace_opened: 1, file_saved: 1, submission_started: 1, submission_finished: 1, window: "recent100", note: "실습 기록" },
        controls: { supported: true, actions: ["notice"], reason: "확인 후 실행" }, commands: [] } });
    }
    assert.equal(options?.method, "POST"); assert.ok(url.pathname.endsWith("/students/TEST-001/commands"));
    posted.push(JSON.parse(String(options.body)));
    return posted.length === 1 ? Response.json({}, { status: 503 }) :
      Response.json({ error: { code: "classroom_submission_changed", message: "제출이 변경되었습니다." } }, { status: 409 });
  };
  for (const [key, value] of Object.entries({ window, document: window.document, navigator: window.navigator,
    HTMLElement: window.HTMLElement, HTMLButtonElement: window.HTMLButtonElement, EventSource: Source,
    IS_REACT_ACT_ENVIRONMENT: true, fetch: fetcher })) {
    originals.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  }
  const { createRoot } = await import("react-dom/client"), root = createRoot(window.document.getElementById("root")!);
  await act(async () => root.render(createElement(StrictMode, null, createElement(loadDashboard()))));
  const get = <T extends HTMLElement = HTMLElement>(selector: string) => {
    const element = window.document.querySelector<T>(selector);
    assert.ok(element, selector + " " + window.document.body.textContent);
    return element;
  };
  return { window, requests, posted, get,
    async click(selector: string) { await act(async () => get(selector).click()); },
    channel: () => stream,
    async heartbeat(data = JSON.stringify({ server_time: meta.server_time }), target = stream) {
      await act(async () => { target.dispatchEvent(new window.MessageEvent("heartbeat", { data })); });
    },
    async revoke(data: string) {
      await act(async () => { stream.dispatchEvent(new window.MessageEvent("access_revoked", { data })); });
    },
    async publish(id: string) { await act(async () => { stream.dispatchEvent(new window.MessageEvent("snapshot", {
      data: JSON.stringify({ ...snapshot(id), version: "b".repeat(64) }) })); }); },
    async draft() {
      const area = get<HTMLTextAreaElement>("dialog textarea");
      await act(async () => {
        Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value")!.set!.call(area, "반복문을 다시 확인해 보세요.");
        area.dispatchEvent(new window.Event("input", { bubbles: true }));
      });
    },
    async send() {
      await this.draft(); await this.click("dialog button[type=submit]");
    },
    async dispose() {
      await act(async () => root.unmount()); window.close();
      for (const [key, descriptor] of originals) { if (descriptor) Object.defineProperty(globalThis, key, descriptor); else Reflect.deleteProperty(globalThis, key); }
    },
  };
}

const controls = "dialog nav button:nth-child(3)", stale = "[data-testid=classroom-receipt-stale]";

test("React: the ten-minute wait filter uses the latest server check even in a quiet classroom", async () => {
  const classroom = snapshot();
  classroom.students[0].submission.state = "queued";
  Object.assign(classroom.students[0].submission.latest, {state: "queued", score: null, max_score: null});
  classroom.summary.pending = 1;
  const app = await mount({ fragment: "", classroom });
  try {
    const { window } = app;
    const old = app.channel(), reads = app.requests.length;
    const filter = app.get<HTMLSelectElement>("option[value=grading_wait]").closest("select")!;
    await act(async () => {
      filter.value = "grading_wait";
      filter.dispatchEvent(new window.Event("change", { bubbles: true }));
    });
    const visible = () => !!window.document.querySelector("[data-student]");
    const count = () => app.get("option[value=attention]").textContent;
    for (const data of ["invalid", "{}", '{"server_time":2027}', '{"server_time":"2027-02-30T11:00:00Z"}',
      '{"server_time":"2026-10-25T10:09:59.999999Z"}']) {
      await app.heartbeat(data);
      assert.equal(visible(), false);
      assert.equal(count(), "조치 필요 0명");
    }
    await app.heartbeat('{"server_time":"2026-10-25T10:10:00.000000Z"}');
    await app.heartbeat(); // older than the last confirmed check
    assert.equal(app.requests.length, reads);
    assert.equal(visible(), true);
    assert.equal(count(), "조치 필요 1명");
    assert.match(app.get("[data-stream]").textContent!, /19:10:00/);
    await app.click(".pickerActions button");
    assert.equal(visible(), true);
    await app.publish("bsub_NEW");
    assert.equal(visible(), false);
    assert.equal(count(), "조치 필요 0명");
    await act(async () => { window.dispatchEvent(new window.PopStateEvent("popstate")); });
    assert.notEqual(old, app.channel());
    await app.heartbeat('{"server_time":"2026-10-25T10:13:00Z"}', old);
    assert.equal(count(), "조치 필요 0명");
    assert.match(app.get("[data-stream]").textContent!, /19:00:00/);
  } finally { await app.dispose(); }
});

test("React: without assigned courses the classroom has one next step, no running connection or IDE controls", async () => {
  for (const admin of [false, true]) {
    const portal_navigation = admin ? [{ label: "포털", items: [
      {id: "admin", label: "교과목·분반 관리", href: "/instructor/admin"},
    ] }] : [];
    const app = await mount({ fragment: "", queryString: "", bootstrap: {
      ...sampleBootstrap, courses: [], task_navigation: [], portal_navigation,
    } });
    try {
      assert.ok(app.requests.every(url => url.endsWith("/bootstrap")));
      assert.equal(app.get('[data-testid="course-start"] a').getAttribute("href"),
        admin ? "/instructor/admin#course-registration" : "/instructor");
      assert.equal(app.window.document.querySelector("main select, [data-stream], dialog, [data-student]"), null);
      assert.doesNotMatch(app.get("main").textContent!, /다시 연결|실시간 연결|마지막 확인|과제 선택|IDE 작업 요청/);
      assert.equal(app.posted.length, 0);
    } finally { await app.dispose(); }
  }
});

test("React: invalid classroom links keep verified navigation, hide live status and drop stale request context", async () => {
  for (const queryString of ["course_key=absent", "course_key=come2201&assignment_id=invalid!"]) {
    const app = await mount({ fragment: "", queryString, bootstrap: { ...sampleBootstrap, task_navigation: [
      {label: "수업", items: [{id: "classroom", label: "실습 교실", href: "/instructor?task=classroom"}]},
    ] } });
    try {
      assert.ok(app.requests.every(url => url.endsWith("/bootstrap")));
      assert.equal(app.get('[data-testid="recover-course"]').getAttribute("href"), "/instructor?task=classroom");
      assert.equal(app.window.document.querySelector("main select, [data-stream], dialog, [data-student]"), null);
      assert.doesNotMatch(app.get("main").innerHTML, /absent|invalid!|실시간 연결|마지막 확인|IDE 작업 요청/);
      assert.ok(app.get('[data-testid="course-navigation"]'));
      if (queryString.includes("assignment_id")) {
        assert.equal(app.get('[data-testid="recover-assignment"]').getAttribute("href"), "/app/classroom?course_key=come2201");
      } else {
        assert.equal(app.get<HTMLSelectElement>("#course-select").value, "");
      }
    } finally { await app.dispose(); }
  }
});

test("React: stream removal clears all records, with task recovery only for an explicit missing resource", async () => {
  for (const data of ['{"error":{"code":"not_found"}}', '{"error":{"code":"instructor_auth_required"}}', "other"]) {
    const app = await mount();
    try {
      await app.heartbeat();
      assert.equal(app.get('[data-testid="classroom-legacy"]').getAttribute("href"),
        "/courses/come2201/instructor/classroom?legacy=1&assignment_id=a1");
      await app.revoke(data);
      const missing = data.includes("not_found");
      assert.equal(app.window.document.querySelector("[data-testid=classroom-legacy]"), null);
      if (!missing) {
        const back = new URL(app.get("main [role=alert] a").getAttribute("href")!, "https://portal.invalid");
        assert.equal(back.searchParams.get("assignment_id"), data.includes("instructor_auth_required") ? "a1" : null);
        assert.equal(back.searchParams.get("course_key"), "come2201");
        assert.equal(back.hash, "");
        assert.doesNotMatch(back.search, /bsub_|TEST-001/);
      }
      assert.equal(app.get("main [role=alert] a").textContent, missing ? "과제 다시 선택" : "교수자 인증");
      assert.equal(app.window.document.querySelector("[data-student], dialog[open], [data-testid=classroom-current-score]"), null);
      assert.equal(!!app.window.document.querySelector("[data-testid=course-navigation]"), missing);
      assert.equal(app.posted.length, 0);
    } finally { await app.dispose(); }
  }
});
test("React: reopening a same-document receipt consumes the new fragment once and revalidates the student", async () => {
  const app = await mount({ fragment: "" });
  try {
    for (const id of ["bsub_OLD", "bsub_NEW", ""]) {
      const { window } = app;
      await act(async () => {
        window.history.pushState(null, "", "?" + query + (id ? "#submission=" + id : ""));
        window.dispatchEvent(new window.PopStateEvent("popstate"));
      });
      assert.equal(window.location.hash, "");
      assert.equal(app.get<HTMLDialogElement>("dialog").open, id === "bsub_NEW");
      assert.equal(Boolean(window.document.querySelector(stale)), id === "bsub_OLD");
      assert.equal(app.posted.length, 0);
    }
  } finally { await app.dispose(); }
});
test("React: matching result opens once, waits for live detail and binds retries to the exact receipt", async () => {
  const app = await mount();
  try {
    assert.equal(app.window.location.hash, "");
    assert.equal(app.window.sessionStorage.length, 0);
    assert.ok(!app.requests.some(url => url.includes("bsub_")));
    assert.ok(app.get<HTMLDialogElement>("dialog").open);
    const name = "과제 53 · 파이썬 반복문 · 마감일 미설정";
    const select = app.get<HTMLSelectElement>('select[aria-label="공식 제출 확인 과제"]');
    assert.equal(select.selectedOptions[0]?.textContent, name);
    assert.equal(select.hasAttribute("title"), false);
    assert.equal(app.get('[data-testid="classroom-assignment-selection"]').textContent, name);
    assert.ok(app.get("dialog").textContent?.includes(name));
    assert.match(app.get("[data-testid=classroom-current-score]").textContent!, /82/);
    await app.click(controls);
    assert.equal(app.window.document.querySelector("dialog form"), null);
    await app.heartbeat();
    assert.ok(app.get("dialog form").textContent?.includes(name));
    assert.equal(app.posted.length, 0);
    await app.send();
    assert.equal(app.posted[0].expected_submission_id, "bsub_NEW");
    assert.equal(app.posted[0].assignment_id, "a1");
    assert.equal(app.posted[0].message, "반복문을 다시 확인해 보세요.");
    await app.click("dialog button[type=submit]");
    assert.deepEqual(app.posted[0], app.posted[1]);
    assert.equal(app.get<HTMLDialogElement>("dialog").open, false);
    assert.ok(app.get(stale));
    await app.publish("bsub_NEW");
    assert.equal(app.get<HTMLDialogElement>("dialog").open, false);
  } finally { await app.dispose(); }
});

test("React: resubmission closes the dialog and a manual selection cannot replay the linked request", async () => {
  const app = await mount();
  try {
    await app.heartbeat(); await app.click(controls); await app.send();
    await app.publish("bsub_CHANGED");
    assert.ok(app.get(stale)); assert.equal(app.get<HTMLDialogElement>("dialog").open, false);
    await app.publish("bsub_NEW");
    assert.equal(app.get<HTMLDialogElement>("dialog").open, false);
    await app.click("[data-student=TEST-001]"); await app.click(controls);
    assert.equal(app.get<HTMLTextAreaElement>("dialog textarea").value, "");
    await app.send();
    assert.equal(app.posted[1].expected_submission_id, undefined);
    assert.notEqual(app.posted[1].request_key, app.posted[0].request_key);
  } finally { await app.dispose(); }
});

test("React: failed details can be retried and a draft survives tab suspension without allowing requests", async () => {
  const app = await mount({ failDetail: true });
  try {
    await app.heartbeat(); await app.click(controls);
    assert.equal(app.window.document.querySelector("dialog form"), null);
    assert.doesNotMatch(app.get("dialog").textContent!, /TEST-001/);
    await app.click("dialog [role=alert] button"); await app.draft();
    for (const hidden of [true, false]) {
      Object.defineProperty(app.window.document, "hidden", { value: hidden, configurable: true });
      await act(async () => { app.window.document.dispatchEvent(new app.window.Event("visibilitychange")); });
      assert.equal(app.window.document.querySelector("dialog form"), null);
    }
    await app.heartbeat();
    assert.match(app.get<HTMLTextAreaElement>("dialog textarea").value, /반복문/);
    assert.equal(app.posted.length, 0);
    await app.click("dialog header button"); await app.publish("bsub_NEW");
    assert.equal(app.get<HTMLDialogElement>("dialog").open, false);
  } finally { await app.dispose(); }
});

test("React: a mismatched detail or malformed link shows a generic notice without sending a request", async () => {
  for (const options of [{ detailID: "bsub_OTHER" }, { fragment: "#submission=PRIVATE_TEST" }]) {
    const app = await mount(options);
    try {
      assert.equal(app.window.location.hash, "");
      assert.equal(app.get<HTMLDialogElement>("dialog").open, false);
      assert.doesNotMatch(app.get(stale).textContent!, /PRIVATE_TEST|bsub_|TEST-001/);
      if (options.fragment) assert.ok(!app.requests.some(url => url.includes("/students/")));
      assert.equal(app.posted.length, 0);
    } finally { await app.dispose(); }
  }
});

test("React: receipt links cannot grant classroom read or IDE control permissions", async () => {
  const app = await mount({ capabilities: ["results.read"] });
  try {
    assert.equal(app.window.location.hash, "");
    assert.ok(app.requests.every(url => url.endsWith("/bootstrap")));
    assert.match(app.get("[role=alert]").textContent!, /조회 권한/);
    assert.equal(app.get("[role=alert] a").getAttribute("href"), "/instructor");
    assert.equal(app.window.document.querySelector('a[href*="api/v1/entry"], [data-stream]'), null);
  } finally { await app.dispose(); }
  const viewer = await mount({ capabilities: ["classroom.read"] });
  try {
    await viewer.heartbeat(); await viewer.click(controls);
    assert.equal(viewer.window.document.querySelector("dialog form"), null);
  } finally { await viewer.dispose(); }
});
