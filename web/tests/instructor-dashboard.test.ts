import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";
import { act, createElement, Fragment, type ComponentType } from "react";
import ts from "typescript";
import { sampleBootstrap, sampleResults } from "./fixtures.ts";

function loadDashboard(): ComponentType {
  const require = createRequire(import.meta.url), cache = new Map<string, { exports: unknown }>();
  const sourceRoot = fileURLToPath(new URL("../src/", import.meta.url));
  function load(path: string): unknown {
    assert.ok(path.startsWith(sourceRoot));
    if (path.endsWith(".css")) return { __esModule: true, default: new Proxy({}, { get: (_target, key) => key }) };
    if (cache.has(path)) return cache.get(path)!.exports;
    const module = { exports: {} }; cache.set(path, module);
    const javascript = ts.transpileModule(readFileSync(path, "utf8"), {
      compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
    }).outputText;
    const localRequire = (specifier: string): unknown => {
      if (!specifier.startsWith(".")) return require(specifier);
      const target = resolve(dirname(path), specifier);
      return load([target, `${target}.ts`, `${target}.tsx`].find(existsSync)!);
    };
    new Function("require", "module", "exports", javascript)(localRequire, module, module.exports);
    return module.exports;
  }
  const {InstructorDashboard} = load(resolve(sourceRoot, "features/results/InstructorDashboard.tsx")) as {InstructorDashboard: ComponentType};
  const {SkipToContent} = load(resolve(sourceRoot, "components/SkipToContent.tsx")) as {SkipToContent: ComponentType};
  return () => createElement(Fragment, null, createElement(SkipToContent), createElement(InstructorDashboard));
}

async function mount(query = "", respondToResults?: (url: URL) => Response | Promise<Response>, bootstrap = sampleBootstrap,
  width = 1366, courseKey = "come2201") {
  const params = [courseKey ? "course_key=" + courseKey : "", query].filter(Boolean).join("&");
  const dom = new JSDOM("<!doctype html><div id='root'></div>", { url: "https://example.test/app?" + params, pretendToBeVisual: true });
  const originals = new Map<string, PropertyDescriptor | undefined>();
  const bind = (key: string, value: unknown) => { originals.set(key, Object.getOwnPropertyDescriptor(globalThis, key)); Object.defineProperty(globalThis, key, { configurable: true, writable: true, value }); };
  Object.defineProperty(dom.window.document, "visibilityState", { configurable: true, value: "visible" });
  dom.window.matchMedia = (query: string) => {
    const bound = /^\((min|max)-width:\s*(\d+)px\)$/.exec(query);
    const matches = !!bound && (bound[1] === "min" ? width >= Number(bound[2]) : width <= Number(bound[2]));
    return { matches, addEventListener() {}, removeEventListener() {} } as unknown as MediaQueryList;
  };
  const requests: URL[] = [];
  let hold = false, release: (() => void) | undefined;
  const fetcher: typeof fetch = async (input, options) => {
    assert.equal(options?.method, "GET");
    assert.equal(options?.credentials, "same-origin");
    const url = new URL(String(input), dom.window.location.href); requests.push(url);
    if (url.pathname.endsWith("/bootstrap")) return Response.json(bootstrap);
    assert.ok(bootstrap.courses.some(course => url.pathname === `/instructor/api/v1/courses/${course.course_key}/results`));
    if (hold) { hold = false; await new Promise<void>(resolve => { release = resolve; }); }
    if (respondToResults) return respondToResults(url);
    return Response.json({ ...sampleResults, page: Number(url.searchParams.get("page")) });
  };
  for (const [key, value] of Object.entries({ window: dom.window, document: dom.window.document, navigator: dom.window.navigator,
    HTMLElement: dom.window.HTMLElement, IS_REACT_ACT_ENVIRONMENT: true, fetch: fetcher })) bind(key, value);
  const { createRoot } = await import("react-dom/client"), root = createRoot(dom.window.document.getElementById("root")!);
  await act(async () => root.render(createElement(loadDashboard())));
  const get = <T extends Element>(id: string) => {
    const element = dom.window.document.querySelector<T>(`[data-testid="${id}"]`);
    assert.ok(element, id); return element;
  };
  return { dom, requests, get,
    async select(id: string, value: string) {
      await act(async () => { const select = get<HTMLSelectElement>(id); select.value = value; select.dispatchEvent(new dom.window.Event("change", { bubbles: true })); });
    },
    async refreshWithDelay() {
      hold = true;
      await act(async () => get<HTMLButtonElement>("refresh-results").click());
      assert.ok(release);
    },
    async finishRefresh() { await act(async () => release?.()); },
    async dispose() {
      await act(async () => { root.unmount(); release?.(); }); dom.window.close();
      for (const [key, descriptor] of originals) { if (descriptor) Object.defineProperty(globalThis, key, descriptor); else Reflect.deleteProperty(globalThis, key); }
    },
  };
}

test("React: student results open the whole course or a single student and disappear on a restricted section", async () => {
  const path = "/courses/come2201/instructor/semester-results";
  const navigation = [{ label: "과제·평가", items: [{ id: "semester-results", label: "학기 과제 정산", href: path }] }];
  const course = sampleBootstrap.courses[0];
  const courses = [{ ...course, navigation }, { ...course, course_key: "other", section: "02", navigation: [] }];
  const rows = sampleResults.rows.map((row, index) => index === 1 ? row : { ...row, semester_student_id: index + 34 });
  const app = await mount("assignment_id=observer&student=SAMPLE", url => Response.json({
    ...sampleResults, rows, course_key: url.pathname.includes("/other/") ? "other" : course.course_key,
  }), { ...sampleBootstrap, courses });
  try {
    const { document } = app.dom.window;
    const list = path + "?view=students";
    assert.equal(app.get("student-results").getAttribute("href"), list);
    const links = () => [...document.querySelectorAll('[data-testid="student-all-assignments"]')];
    assert.deepEqual(links().map(link => link.getAttribute("href")), [34, 36, 37].map(id => list + "&student=" + id));
    assert.ok(links().at(-1)?.textContent?.includes("SAMPLE-004"), "an unsubmitted student can be reviewed");
    assert.equal(app.requests.length, 2, "the dashboard does not fetch every student's semester records");
    await app.select("course-select", "other");
    assert.equal(app.get("student-results").getAttribute("href"), list, "selection waits for confirmation");
    assert.equal(app.requests.length, 2);
    const switchButton = app.get<HTMLButtonElement>("course-switch");
    switchButton.focus();
    await act(async () => switchButton.click());
    assert.equal(document.activeElement?.id, "main");
    assert.match(document.activeElement!.getAttribute("aria-label")!, /02/);
    assert.equal(document.querySelector('[data-testid="student-results"]'), null);
    assert.equal(links().length, 0);
    assert.ok(app.get("result-row"));
  } finally { await app.dispose(); }
});

test("React: a failed manual refresh keeps the confirmed page until the instructor applies a changed result set", async () => {
  let status = 200;
  const app = await mount("sort=student&page=2", url => {
    if (status !== 200) return Response.json({ error: { code: status === 409 ? "result_set_changed" : "unavailable" } }, { status });
    return Response.json({ ...sampleResults, total: 24, page: Number(url.searchParams.get("page")) });
  });
  try {
    await act(async () => app.get<HTMLInputElement>("poll-toggle").click());
    const row = app.get("result-row");
    const confirmedAt = app.get("last-success").querySelector(".lastTime")!.textContent;
    status = 503;
    await app.refreshWithDelay();
    const refreshRequest = app.requests.at(-1)!;
    assert.equal(refreshRequest.searchParams.get("page"), "2");
    assert.equal(refreshRequest.searchParams.get("version"), sampleResults.version);
    assert.equal(app.get("result-row"), row);
    assert.match(app.get("last-success").textContent!, /새로 확인 중 · 마지막 확인 결과 표시/);
    assert.equal(app.get("last-success").querySelector(".lastTime")!.textContent, confirmedAt);
    await app.finishRefresh();
    assert.match(app.get("last-success").textContent!, /조회 실패 · 마지막 확인 결과 표시/);
    assert.equal(row.closest("table")?.dataset.snapshotAt, sampleResults.server_time);
    assert.equal(app.get<HTMLElement>("current-score").dataset.label, "조회 당시 점수");
    assert.equal(app.get("last-success").querySelector(".lastTime")!.textContent, confirmedAt);
    assert.equal(app.get("result-row"), row);

    status = 409;
    await act(async () => app.get("api-error").querySelector("button")!.click());
    assert.equal(app.requests.at(-1)!.href, refreshRequest.href);
    assert.equal(app.get("result-row"), row);
    assert.ok(app.get<HTMLButtonElement>("next-page").disabled);
    assert.ok(app.get<HTMLButtonElement>("previous-page").disabled);
    status = 200;
    await act(async () => app.get("update-notice").querySelector("button")!.click());
    const latest = app.requests.at(-1)!;
    assert.equal(latest.searchParams.get("page"), "1");
    assert.equal(latest.searchParams.get("sort"), "student");
    assert.equal(latest.searchParams.has("version"), false);
    assert.equal(app.dom.window.location.search, "?course_key=come2201&sort=student");
    assert.equal(app.dom.window.document.querySelector('[data-testid="update-notice"]'), null);

    status = 403;
    await act(async () => app.get<HTMLButtonElement>("refresh-results").click());
    assert.ok(app.get("auth-entry"));
    assert.equal(app.dom.window.document.querySelector('[data-testid="result-row"]'), null);
    assert.equal(app.dom.window.document.querySelector('[data-testid="last-success"]'), null);
  } finally { await app.dispose(); }
});

test("React: a conflict while opening the next page does not present the previous page as confirmed", async () => {
  const app = await mount("", url => url.searchParams.get("page") === "1"
    ? Response.json({ ...sampleResults, total: 24 })
    : Response.json({ error: { code: "result_set_changed" } }, { status: 409 }));
  try {
    assert.ok(app.get("result-row"));
    await act(async () => app.get<HTMLButtonElement>("next-page").click());
    assert.equal(app.requests.at(-1)!.searchParams.get("version"), sampleResults.version);
    assert.equal(app.dom.window.location.search, "?course_key=come2201&page=2");
    assert.equal(app.dom.window.document.querySelector('[data-testid="result-row"]'), null);
    assert.match(app.get("last-success").textContent!, /아직 확인되지 않음/);
    assert.doesNotMatch(app.get("update-notice").textContent!, /읽는 중인 결과를 유지/);
    await act(async () => app.get("update-notice").querySelector("button")!.click());
    assert.equal(app.dom.window.location.search, "?course_key=come2201");
    assert.ok(app.get("result-row"));
  } finally { await app.dispose(); }
});

test("React: narrow assignment filter exposes the entire selection without duplicating its accessible name", async () => {
  const title = "동일한 이름의 긴 실습 과제 ".repeat(12).trim(), deadline = "마감 2035-04-03 13:50 KST";
  const first = {...sampleResults.assignments[0], assignment_id: "observer", ready: true, title, title_context: "과제 37 · " + deadline};
  const second = {...first, assignment_id: "draft_second", title_context: "과제 02 · " + deadline};
  const app = await mount("assignment_id=observer", () => Response.json({...sampleResults, assignments: [second, first]}), sampleBootstrap, 375);
  try {
    const field = app.get<HTMLSelectElement>("assignment-select");
    const expected = "과제 37 · " + title + " · " + deadline;
    assert.equal(field.selectedOptions[0]?.textContent, expected);
    assert.equal(field.hasAttribute("title"), false);
    assert.equal(app.get("assignment-selection").textContent, expected);
    assert.equal(app.get("assignment-selection").getAttribute("aria-hidden"), "true");
    assert.equal(field.value, "observer");
    assert.ok(app.get("assignment-downloads").textContent?.includes(expected));
    await app.select("assignment-select", "draft_second");
    assert.equal(app.get("assignment-selection").textContent, "과제 02 · " + title + " · " + deadline);
    await app.select("assignment-select", "");
    assert.equal(app.dom.window.document.querySelector('[data-testid="assignment-selection"]'), null);
  } finally { await app.dispose(); }
});

test("React: compact instructor controls retain labels, scoped requests, score semantics and explicit loading", async () => {
  const app = await mount();
  try {
    const { document } = app.dom.window;
    assert.equal(document.querySelectorAll("h1").length, 1);
    assert.equal(app.get<HTMLDetailsElement>("results-summary").open, false);
    assert.match(app.get("results-summary").querySelector("summary")!.textContent!, /접수·채점 중 1건/);
    for (const id of ["course-select", "assignment-select", "status-select", "sort-select", "student-search"]) {
      assert.ok(app.get<HTMLInputElement>(id).labels?.length, `${id} has a persistent keyboard/screen-reader label`);
    }
    const firstRow = app.get("result-row");
    assert.match(firstRow.querySelector('[data-testid="current-score"]')!.textContent!, /0 \/ 100점/);
    assert.match(firstRow.querySelector('[data-testid="previous-best"]')!.textContent!, /100 \/ 100점/);
    await app.select("assignment-select", "observer");
    await app.select("sort-select", "student");
    await app.select("status-select", "pending");
    const selected = app.requests.at(-1)!;
    assert.equal(selected.searchParams.get("assignment_id"), "observer");
    assert.equal(selected.searchParams.get("sort"), "student");
    assert.equal(selected.searchParams.get("status"), "pending");
    const input = app.get<HTMLInputElement>("student-search");
    await act(async () => {
      Object.getOwnPropertyDescriptor(app.dom.window.HTMLInputElement.prototype, "value")!.set!.call(input, "SAMPLE-001");
      input.dispatchEvent(new app.dom.window.Event("input", { bubbles: true }));
    });
    await act(async () => app.get<HTMLFormElement>("filter-form").dispatchEvent(new app.dom.window.Event("submit", { bubbles: true, cancelable: true })));
    assert.equal(app.requests.at(-1)!.searchParams.get("student"), "SAMPLE-001");
    assert.equal(app.requests.at(-1)!.searchParams.get("page"), "1");
    await app.refreshWithDelay();
    assert.equal(app.get<HTMLButtonElement>("refresh-results").disabled, true);
    assert.equal(app.get("refresh-results").textContent, "확인 중…");
    await app.finishRefresh();
    assert.equal(app.get<HTMLButtonElement>("refresh-results").disabled, false);
    assert.match(app.get("last-success").textContent!, /자동 확인 켜짐/);
    assert.ok(document.querySelector('footer details a[href*="legacy=1"]'));
  } finally { await app.dispose(); }
});

test("React: the current queue clock is independent from receipt age and a pinned list", async () => {
  const initial = { ...sampleBootstrap, capabilities: ["results.read", "results.activity"],
    portal_navigation: [{label: "관리", items: [{id: "operations", href: "/instructor/operations", label: "운영"}]}] };
  const receipt = {assignment_id:"", submitted:3, completed:1, waiting:1, running:0,
    awaiting_publication:0, oldest_pending_at:"2026-10-10T03:50:00Z"};
  let seconds = 3, finished = 0;
  const app = await mount("student=SAMPLE-001", url => {
    assert.equal(url.searchParams.get("activity"), "1");
    return Response.json({...sampleResults, grading_progress:{...receipt, activity: {
      waiting:{count:1, oldest_seconds:seconds, delayed:Number(seconds >= 120), unknown:0},
      running:{count:1, oldest_seconds:1, delayed:0, unknown:0}, unconfirmed:0, finished_last_120s:finished
    }}});
  }, initial);
  const update = async () => {
    await act(async () => { app.dom.window.dispatchEvent(new app.dom.window.Event("online")); });
    assert.equal(app.requests.at(-1)!.searchParams.get("progress_only"), "1");
  };
  try {
    const text = () => app.get("grading-advice").textContent!;
    assert.match(app.get("grading-progress").textContent!, /접수 후 1시간/);
    assert.match(app.get("grading-activity").textContent!, /이전 제출 1건.*최장 3초.*최장 1초/);
    assert.doesNotMatch(text(), /점검|작업자/);
    const row = app.get("result-row");
    seconds = 120; finished = 2; await update();
    assert.match(text(), /대기 건수가 줄어드는지/);
    assert.equal(app.get("grading-advice").querySelector("a"), null);
    finished = 0; await update();
    assert.match(text(), /작업자 상태/);
    assert.equal(app.get("grading-advice").querySelector("a")!.getAttribute("href"), "/instructor/operations");
    seconds = 301; finished = 4; await update();
    assert.match(text(), /작업자 상태/);
    assert.equal(app.get("result-row"), row);
    assert.equal(app.requests.length, 5);
  } finally { await app.dispose(); }
});

test("React: interrupted receipts stay accessible even with an empty queue, without a retry action", async () => {
  const detail = "/courses/come2201/instructor/submissions/bsub_original";
  for (const latest of [0, 1]) {
    const app = await mount("student=SAMPLE-003", () => Response.json({...sampleResults,
      rows: [{...sampleResults.rows[2], state: "infra_failed", submission_id: "bsub_original", detail_url: detail,
        ...(latest && {interrupted:true})}],
      summary: {...sampleResults.summary, pending:0},
      grading_progress: {assignment_id:"", submitted:3, completed:1, waiting:0, running:0,
        awaiting_publication:0, oldest_pending_at:null, interrupted:{latest, earlier:1}}}));
    try {
      const panel = app.get("grading-interruption");
      assert.ok(panel.textContent!.includes(`최신 제출 ${latest}건 · 이전 제출 1건`));
      assert.match(panel.textContent!, latest ? /재제출을 요청하기 전에/ : /개별적으로 확인/);
      assert.equal(panel.querySelector("a")!.getAttribute("href"), "/courses/come2201/instructor/submissions/interrupted");
      assert.equal(app.get("grading-progress").querySelector("form,button"), null);
      assert.doesNotMatch(app.get("grading-progress").textContent!, /현재 채점을 기다리거나/);
      const row = app.get("result-row");
      assert.equal(row.textContent!.includes("답안·복구 확인"), Boolean(latest));
      if (latest) assert.ok(row.querySelector(`a[href^="${detail}"]`));
    } finally { await app.dispose(); }
  }
});

test("React: older-only jobs never show an empty pending button or an unconditional receipt guarantee", async () => {
  const app = await mount("", () => Response.json({ ...sampleResults, summary: {...sampleResults.summary, pending: 0},
    grading_progress: { assignment_id:"", submitted:3, completed:1, waiting:0, running:0,
      awaiting_publication:0, oldest_pending_at:null, activity:{
        waiting:{count:1, oldest_seconds:null, delayed:0, unknown:1},
        running:{count:1, oldest_seconds:125, delayed:1, unknown:0}, unconfirmed:1, finished_last_120s:3
      }} }), {...sampleBootstrap, capabilities: ["results.read", "results.activity"]});
  try {
    assert.match(app.get("grading-activity").textContent!, /이전 제출 2건.*시간 미확인 1건.*최장 2분 5초/);
    const advice = app.get("grading-advice");
    assert.match(advice.textContent!, /답안 보관 확인 필요 1건.*운영자.*실행 시간 제한/);
    assert.doesNotMatch(advice.textContent!, /다시 제출할 필요/);
    assert.equal(advice.querySelector("a"), null);
    assert.equal(app.get("grading-progress").querySelector("button"), null);
  } finally { await app.dispose(); }
});

test("React: mid-session server rollback keeps assignment and filters on a single read retry", async () => {
  const app = await mount("student=SAMPLE-001&assignment_id=observer", url => url.searchParams.has("activity")
    ? Response.json({error:{code:"invalid_request"}}, {status:400}) : Response.json({...sampleResults,
      summary:{...sampleResults.summary,scope:"assignment"}}),
    {...sampleBootstrap, capabilities:["results.read","results.activity"]});
  try {
    assert.equal(app.requests.length, 3);
    assert.equal(app.requests[1].searchParams.get("activity"), "1");
    assert.ok(!app.requests[2].searchParams.has("activity"));
    assert.equal(app.requests[2].searchParams.get("student"), "SAMPLE-001");
    assert.equal(app.requests[2].searchParams.get("assignment_id"), "observer");
    assert.ok(app.get("result-row"));
  } finally { await app.dispose(); }
});

test("React: live counts advance while grades and paging stay pinned, and the pending action resets narrower filters", async () => {
  const waiting = {assignment_id: "observer", submitted: 3, waiting: 1, running: 0,
    completed: 1, awaiting_publication: 1, oldest_pending_at: "2026-10-10T04:49:25Z"};
  const version = "b".repeat(64);
  let updates = 0;
  const app = await mount("assignment_id=observer&student=SAMPLE-001&sort=student", url => {
    if (url.searchParams.has("progress_only")) {
      assert.equal(url.search, "?progress_only=1&assignment_id=observer");
      updates++;
      return Response.json({ ...sampleResults, server_time: "2026-10-10T04:51:30Z", version,
        grading_progress: { ...waiting, running: 1, waiting: 0 } });
    }
    const pending = url.searchParams.get("status") === "pending";
    return Response.json({ ...sampleResults, summary: {...sampleResults.summary, scope: "assignment"},
      version: pending ? version : sampleResults.version, grading_progress: waiting,
      rows: [pending ? sampleResults.rows[1] : { ...sampleResults.rows[0], submission_id: "bsub_reading" }], total: 1 });
  });
  try {
    const displayed = app.get("result-row");
    assert.match(app.get("grading-progress").textContent!, /접수 후 35초/);
    assert.match(app.get("grading-progress").textContent!, /공개 대기 1건 포함/);
    for (let n = 0; n < 2; n++) {
      await act(async () => { app.dom.window.dispatchEvent(new app.dom.window.Event("online")); });
    }
    assert.equal(updates, 2);
    assert.equal(app.get("result-row"), displayed);
    assert.equal(app.get<HTMLButtonElement>("next-page").disabled, true);
    assert.match(app.get("grading-progress").textContent!, /채점 중 1건.*접수 후 2분 5초.*운영자/);
    assert.equal(app.get("grading-progress").querySelector("a"), null);
    assert.match(app.get("results-summary").textContent!, /갱신 전 목록/);
    const table = displayed.closest("table")!;
    assert.equal(table.querySelector("caption time")?.getAttribute("datetime"), sampleResults.server_time);
    assert.doesNotMatch(table.textContent!, /최신 제출/);
    assert.match(app.get("submission-download").textContent!, /조회본 ZIP 받기/);
    assert.match(app.get("submission-download").getAttribute("href")!, /bsub_reading\/download\.zip$/);
    assert.equal(app.get<HTMLElement>("current-score").dataset.label, "조회 당시 점수");
    assert.match(app.get("current-score").textContent!, /조회 당시 기록/);
    await act(async () => app.get<HTMLButtonElement>("show-pending").click());
    const query = app.requests.at(-1)!.searchParams;
    assert.equal(query.get("status"), "pending");
    assert.equal(query.get("page"), "1");
    assert.equal(query.get("assignment_id"), "observer");
    assert.equal(query.get("sort"), "student");
    assert.ok(!query.has("student") && !query.has("version"));
    assert.equal(app.get<HTMLInputElement>("student-search").value, "");
    assert.match(app.get("result-row").textContent!, /SAMPLE-002/);
    assert.equal(app.get<HTMLElement>("current-score").dataset.label, "최신 제출 점수");
    assert.equal(app.get("result-row").closest("table")?.dataset.snapshotAt, undefined);
  } finally { await app.dispose(); }
});

async function monitor(query = "assignment_id=observer") {
  let latest = "a", status = 200, hold = false;
  let finish: (() => void) | undefined;
  const app = await mount(query, async url => {
    const assignment_id = url.searchParams.get("assignment_id") || "";
    const response = {
      ...sampleResults, total: 25, page: Number(url.searchParams.get("page") || 1), version: latest.repeat(64),
      rows: [sampleResults.rows[latest.charCodeAt(0) - 97]],
      summary: { ...sampleResults.summary, scope: assignment_id ? "assignment" : "course" },
      grading_progress: { assignment_id, submitted: 3, waiting: 1, running: 0, completed: 1,
        awaiting_publication: 1, oldest_pending_at: "2026-10-10T04:49:25Z" },
    };
    if (!url.searchParams.has("progress_only")) {
      if (hold) { hold = false; await new Promise<void>(resolve => { finish = resolve; }); }
      if (status !== 200) return Response.json({ error: { code: "unavailable" } }, { status });
    }
    return Response.json(response);
  });
  const win = app.dom.window;
  const toggle = () => app.get<HTMLInputElement>("live-results-toggle");
  return {
    ...app, toggle,
    follow: () => act(async () => toggle().click()),
    check: () => act(async () => { win.dispatchEvent(new win.Event("online")); }),
    holdNextPage() { hold = true; },
    releasePage: () => act(async () => { assert.ok(finish); finish(); }),
    update(next: string, code = 200) { latest = next; status = code; },
    row: () => app.get("result-row").textContent!,
    message: () => app.get("live-results-status").textContent!,
    fullReads: () => app.requests.filter(url => url.pathname.endsWith("/results") && !url.searchParams.has("progress_only")),
  };
}

test("React: skipping the instructor menu moves focus without resetting live monitoring or browser history", async () => {
  const app = await monitor();
  try {
    await app.follow();
    const { document, history, location } = app.dom.window;
    const skip = document.querySelector<HTMLAnchorElement>('a.skip-link[href="#main"]')!;
    const initial = [history.length, location.href, app.requests.length];
    const row = app.get("result-row");
    await act(async () => {
      skip.focus();
      skip.click();
      await new Promise(resolve => setTimeout(resolve, 10));
    });
    assert.equal(document.activeElement?.id, "main");
    assert.deepEqual([history.length, location.href, app.requests.length], initial);
    assert.equal(app.toggle().checked, true);
    assert.equal(app.get("result-row"), row);
  } finally { await app.dispose(); }
});

test("React: opt-in follows only changed results on page one, keeps the assignment and adopts the returned version", async () => {
  const app = await monitor();
  try {
    assert.equal(app.toggle().checked, false);
    app.update("b");
    await app.check();
    assert.match(app.row(), /SAMPLE-001/);
    assert.ok(app.get("update-notice"));
    assert.equal(app.fullReads().length, 1);
    await app.follow();
    assert.match(app.message(), /자동 반영 중/);
    assert.match(app.row(), /SAMPLE-002/);
    assert.equal(app.dom.window.document.querySelector('[data-testid="update-notice"]'), null);
    assert.deepEqual(Object.fromEntries(app.fullReads().at(-1)!.searchParams),
      { status: "all", sort: "recent", page: "1", page_size: "20", assignment_id: "observer" });
    await app.check();
    assert.equal(app.fullReads().length, 2, "the next progress check did not reload an unchanged page");
    await act(async () => app.get<HTMLButtonElement>("next-page").click());
    const second = app.fullReads().at(-1)!.searchParams;
    assert.equal(second.get("page"), "2");
    assert.equal(second.get("version"), "b".repeat(64));
    app.update("c");
    await app.check();
    assert.equal(app.fullReads().length, 3);
    assert.match(app.row(), /SAMPLE-002/);
    assert.match(app.message(), /첫 페이지/);
  } finally { await app.dispose(); }
});

test("React: monitoring reuses the normal polling timer, without a second loop or persistent opt-in", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const app = await monitor();
  try {
    await app.follow();
    app.update("b");
    await act(async () => t.mock.timers.tick(4900));
    assert.equal(app.requests.length, 2);
    await act(async () => t.mock.timers.tick(600));
    assert.equal(app.requests.length, 4);
    assert.match(app.row(), /SAMPLE-002/);
    await act(async () => t.mock.timers.tick(5500));
    assert.equal(app.requests.length, 5);
    assert.equal(app.fullReads().length, 2);
    await act(async () => { app.dom.window.dispatchEvent(new app.dom.window.PopStateEvent("popstate")); });
    assert.equal(app.toggle().checked, false);
    assert.equal(app.dom.window.localStorage.length + app.dom.window.sessionStorage.length, 0);
  } finally { await app.dispose(); }
});

test("React: reading and editing block live replacement even after the unpinned request started", async () => {
  const app = await monitor("");
  const win = app.dom.window;
  try {
    await app.follow();
    assert.equal(app.requests.length, 2, "turning on monitoring while current adds no request");
    const row = app.get<HTMLElement>("result-row");
    app.update("b");
    app.holdNextPage();
    await app.check();
    assert.equal(app.fullReads().length, 2);
    const count = app.requests.length;
    await app.check();
    assert.equal(app.requests.length, count, "pending read never overlaps with a poll");
    const control = row.querySelector("summary")!;
    await act(async () => control.focus());
    await app.releasePage();
    assert.equal(win.document.activeElement, control);
    assert.equal(app.get("result-row"), row);
    assert.match(app.message(), /목록 유지/);
    assert.ok(app.get("update-notice"));
    await act(async () => {
      control.blur();
      const range = win.document.createRange();
      range.selectNodeContents(row);
      win.getSelection()!.removeAllRanges();
      win.getSelection()!.addRange(range);
      assert.equal(win.getSelection()!.isCollapsed, false);
      win.document.dispatchEvent(new win.Event("selectionchange"));
    });
    await app.check();
    assert.equal(app.fullReads().length, 2);
    assert.equal(app.get("result-row"), row);
    const search = app.get<HTMLInputElement>("student-search");
    await act(async () => {
      win.getSelection()!.removeAllRanges();
      win.document.dispatchEvent(new win.Event("selectionchange"));
      Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, "value")!.set!.call(search, "DRAFT");
      search.dispatchEvent(new win.Event("input", { bubbles: true }));
    });
    await app.check();
    assert.equal(search.value, "DRAFT");
    assert.equal(app.fullReads().length, 2);
    assert.equal(app.get("result-row"), row);
    await act(async () => {
      Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, "value")!.set!.call(search, "");
      search.dispatchEvent(new win.Event("input", { bubbles: true }));
    });
    await app.check();
    assert.match(app.row(), /SAMPLE-002/);
    assert.equal(app.fullReads().length, 3);
  } finally { await app.dispose(); }
});

test("React: searches, filtered states and non-recent sorting remain pinned and cannot start live replacement", async () => {
  for (const query of ["sort=student", "status=attention", "student=sample"]) {
    const app = await monitor(query);
    try {
      assert.equal(app.toggle().disabled, true);
      await app.follow();
      app.update("b");
      await app.check();
      assert.equal(app.fullReads().length, 1);
      assert.equal(app.toggle().checked, false);
      assert.match(app.row(), /SAMPLE-001/);
    } finally { await app.dispose(); }
  }
});

test("React: going offline, hiding the tab and disabling either toggle never replace a paused page", async () => {
  const app = await monitor();
  const win = app.dom.window;
  const visibility = (state: string) => act(async () => {
    Object.defineProperty(win.document, "visibilityState", { configurable: true, value: state });
    win.document.dispatchEvent(new win.Event("visibilitychange"));
  });
  const network = (online: boolean) => act(async () => {
    Object.defineProperty(win.navigator, "onLine", { configurable: true, value: online });
    win.dispatchEvent(new win.Event(online ? "online" : "offline"));
  });
  try {
    await app.follow();
    app.update("b");
    app.holdNextPage();
    await app.check();
    await visibility("hidden");
    await app.releasePage();
    assert.match(app.row(), /SAMPLE-001/);
    const count = app.requests.length;
    await app.check();
    await network(false);
    await visibility("visible");
    assert.equal(app.requests.length, count);
    await network(true);
    assert.match(app.row(), /SAMPLE-002/);
    await act(async () => app.get<HTMLInputElement>("poll-toggle").click());
    app.update("c");
    const paused = app.requests.length;
    await app.check();
    assert.equal(app.requests.length, paused);
    assert.match(app.row(), /SAMPLE-002/);
    app.holdNextPage();
    await act(async () => app.get<HTMLInputElement>("poll-toggle").click());
    await app.follow();
    await app.releasePage();
    assert.match(app.row(), /SAMPLE-002/);
    assert.ok(app.get("update-notice"));
    await app.follow();
    assert.match(app.row(), /SAMPLE-003/);
  } finally { await app.dispose(); }
});

test("React: a failed automatic read retains the prior list, retries on the next check and drops it on revocation", async () => {
  const app = await monitor();
  try {
    await app.follow();
    app.update("b", 503);
    await app.check();
    assert.match(app.row(), /SAMPLE-001/);
    assert.ok(app.get("api-error") && app.get("update-notice"));
    app.update("b");
    await app.check();
    assert.match(app.row(), /SAMPLE-002/);
    assert.equal(app.dom.window.document.querySelector('[data-testid="api-error"],[data-testid="update-notice"]'), null);
    app.update("c", 403);
    await app.check();
    assert.ok(app.get("auth-entry"));
    assert.equal(app.dom.window.document.querySelector('[data-testid="result-row"],[data-testid="live-results-toggle"]'), null);
  } finally { await app.dispose(); }
});

test("React: a revoked instructor cannot retain the frozen list or progress after a watch request", async () => {
  const app = await mount("", url => url.searchParams.has("progress_only")
    ? Response.json({error: {code: "access_denied"}}, {status: 403})
    : Response.json({ ...sampleResults, grading_progress: {assignment_id: "", submitted: 3, waiting: 1,
      running: 0, completed: 1, awaiting_publication: 0, oldest_pending_at: sampleResults.server_time} }));
  try {
    assert.ok(app.get("grading-progress"));
    await act(async () => { app.dom.window.dispatchEvent(new app.dom.window.Event("online")); });
    assert.ok(app.get("auth-entry"));
    assert.equal(app.dom.window.document.querySelector('[data-testid="result-row"],[data-testid="grading-progress"]'), null);
  } finally { await app.dispose(); }
});

test("React: the rail stays open at fractional desktop widths, even on Escape", async () => {
  const app = await mount("", undefined, sampleBootstrap, 1100.5);
  try {
    const menu = app.get("course-navigation").querySelector<HTMLDetailsElement>("details")!;
    assert.equal(menu.open, true);
    await act(async () => menu.dispatchEvent(new app.dom.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
    assert.equal(menu.open, true);
  } finally { await app.dispose(); }
});

test("React: mobile instructor menu identifies the current screen and Escape restores summary focus", async () => {
  const app = await mount("", undefined, sampleBootstrap, 375);
  try {
    const menu = app.get("course-navigation").querySelector<HTMLDetailsElement>("details")!;
    const summary = menu.querySelector("summary")!;
    assert.equal(menu.open, false);
    await act(async () => summary.click());
    assert.equal(menu.open, true);
    const current = menu.querySelector<HTMLAnchorElement>('a[aria-current="page"]')!;
    assert.match(current.textContent!, /제출·채점 현황현재/);
    current.focus();
    await act(async () => current.dispatchEvent(new app.dom.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true })));
    assert.equal(menu.open, false);
    assert.equal(app.dom.window.document.activeElement, summary);
  } finally { await app.dispose(); }
});

test("React: clearing result filters resets search, assignment, state, sorting and page within the selected course", async () => {
  const app = await mount("assignment_id=observer&student=SAMPLE-001&status=pending&sort=student&page=2");
  try {
    const search = app.get<HTMLInputElement>("student-search");
    assert.equal(search.value, "SAMPLE-001");
    assert.equal(app.requests.at(-1)!.searchParams.get("page"), "2");
    assert.ok(app.get("filter-scope").contains(app.get("reset-filters")));
    // Clear both applied criteria and an edited search that has not been submitted.
    await act(async () => {
      Object.getOwnPropertyDescriptor(app.dom.window.HTMLInputElement.prototype, "value")!.set!.call(search, "UNSENT SEARCH");
      search.dispatchEvent(new app.dom.window.Event("input", { bubbles: true }));
    });
    await act(async () => app.get<HTMLButtonElement>("reset-filters").click());
    const request = app.requests.at(-1)!;
    assert.equal(request.pathname, "/instructor/api/v1/courses/come2201/results");
    assert.deepEqual(Object.fromEntries(request.searchParams), { status: "all", sort: "recent", page: "1", page_size: "20" });
    assert.equal(app.get<HTMLSelectElement>("course-select").value, "come2201");
    assert.equal(app.get<HTMLSelectElement>("assignment-select").value, "");
    assert.equal(app.get<HTMLSelectElement>("status-select").value, "all");
    assert.equal(app.get<HTMLSelectElement>("sort-select").value, "recent");
    assert.equal(search.value, "");
    assert.equal(app.dom.window.document.activeElement, search);
    assert.equal(app.dom.window.location.search, "?course_key=come2201");
    assert.equal(app.dom.window.document.querySelector('[data-testid="reset-filters"]'), null);
    assert.doesNotMatch(app.get("filter-scope").textContent!, /학생 검색:/);
  } finally { await app.dispose(); }
});

test("React: reset is absent for defaults and available when any single result criterion is active", async () => {
  for (const query of ["", "assignment_id=observer", "student=SAMPLE-001", "status=pending", "sort=assignment", "page=2"]) {
    const app = await mount(query);
    try {
      assert.equal(Boolean(app.dom.window.document.querySelector('[data-testid="reset-filters"]')), Boolean(query), query || "defaults");
    } finally { await app.dispose(); }
  }
});

const caseResults = {
  ...sampleResults,
  summary: { ...sampleResults.summary, scope: "assignment", completed: 3 },
  case_insights: { total: 3, perfect: 0, improved: 0, cases: [
    { index: 2, evaluation: "올림 계산", passed: 0, failed: 2, blocked: 1 },
    { index: 1, evaluation: "구간 처리", passed: 1, failed: 1, blocked: 1 },
  ] },
};

const batchBootstrap = { ...sampleBootstrap, capabilities: ["results.read", "results.guidance", "results.guidance.batch"] };
const batchRow = { ...sampleResults.rows[0], state: "published", status_label: "결과 공개", can_write_guidance: true };
const batchSelector = '[data-testid="case-batch-guidance"]';

test("React: entering an individual test cohort suspends live replacement without widening the list", async () => {
  let version = sampleResults.version;
  const app = await mount("assignment_id=observer", () => Response.json({
    ...caseResults, rows: [batchRow], total: 1, version, summary: { ...caseResults.summary, pending: 0 },
    grading_progress: { assignment_id: "observer", submitted: 3, waiting: 0, running: 0,
      completed: 3, awaiting_publication: 0, oldest_pending_at: null },
  }));
  try {
    await act(async () => app.get<HTMLInputElement>("live-results-toggle").click());
    await act(async () => app.get<HTMLButtonElement>("case-failed-2").click());
    assert.equal(app.requests.at(-1)!.searchParams.get("case_filter"), "failed:2");
    const n = app.requests.length;
    version = "f".repeat(64);
    await act(async () => {
      (app.dom.window.document.activeElement as HTMLElement)?.blur();
      app.dom.window.dispatchEvent(new app.dom.window.Event("online"));
    });
    assert.equal(app.requests.length, n + 1);
    assert.equal(app.requests.at(-1)!.searchParams.get("progress_only"), "1");
    assert.match(app.get("live-results-status").textContent!, /테스트 필터/);
    assert.ok(app.get("update-notice"));
  } finally { await app.dispose(); }
});

const followupBootstrap = { ...sampleBootstrap, capabilities: ["results.read", "results.guidance", "results.guidance.followup"] };
const followupSelector = '[data-testid="guidance-followup"]';

test("React: follow-up opens the selected assignment in a new tab without exposing the search or case filter", async () => {
  const app = await mount("assignment_id=observer&case_filter=failed%3A1&student=SAMPLE-001&sort=student",
    () => Response.json({ ...caseResults, rows: [batchRow], total: 1 }), followupBootstrap);
  const { document, location } = app.dom.window;
  try {
    assert.equal(document.querySelectorAll(followupSelector).length, 1);
    const link = app.get<HTMLAnchorElement>("guidance-followup");
    assert.equal(link.href, location.origin + "/courses/come2201/instructor/submissions/guidance-followup?assignment_id=observer");
    assert.equal(link.target, "_blank");
    assert.equal(link.rel, "noopener noreferrer");
    assert.match(link.getAttribute("aria-label")!, /피드백 이후 변화.*Observer.*전체.*새 탭/);
    assert.equal(new URLSearchParams(location.search).get("student"), "SAMPLE-001");
    assert.equal(new URLSearchParams(location.search).get("case_filter"), "failed:1");
    await app.select("assignment-select", "");
    assert.equal(document.querySelector(followupSelector), null);
  } finally { await app.dispose(); }
});

test("React: follow-up is absent on older servers, archived courses and unavailable or hidden assignments", async () => {
  const archived = { ...followupBootstrap, courses: sampleBootstrap.courses.map(course => ({ ...course, status: "archived" })) };
  const hidden = sampleResults.assignments.map(assignment => ({ ...assignment, ready: false }));
  for (const [identity, assignments] of [
    [batchBootstrap, sampleResults.assignments], [archived, sampleResults.assignments],
    [followupBootstrap, []], [followupBootstrap, hidden],
    [followupBootstrap, sampleResults.assignments.map(assignment => ({ ...assignment, followup_unavailable: true }))],
  ] as const) {
    const app = await mount("assignment_id=observer",
      () => Response.json({ ...caseResults, rows: [], total: 0, assignments }), identity);
    try {
      assert.ok(app.get("assignment-select"));
      assert.equal(app.dom.window.document.querySelector(followupSelector), null);
    } finally { await app.dispose(); }
  }
});

test("React: one scoped batch composer opens in a new tab only for unresolved test groups", async () => {
  const item = { index: 1, evaluation: "구간 처리", passed: 1, failed: 2, blocked: 1,
    compared: 3, resolved: 1, repeated: 1, regressed: 1 };
  const app = await mount("assignment_id=observer&sort=student", url => {
    const count = url.searchParams.get("case_filter") === "failed:1" ? 2 : 1;
    const rows = sampleResults.rows.slice(0, count).map(row => ({ ...row, state: "published", submission_count: 2,
      can_write_guidance: true, submission_id: row.row_key, status_label: "결과 공개" }));
    return Response.json({ ...caseResults, rows, total: rows.length,
      case_insights: { total: 4, perfect: 1, improved: 1, precheck_failed: 1, precheck_language: "python", cases: [item] } });
  }, batchBootstrap);
  const { document, location } = app.dom.window;
  try {
    assert.equal(document.querySelector(batchSelector), null);
    for (const filter of ["failed:1", "blocked:1", "repeated:1", "regressed:1", "precheck"]) {
      await act(async () => app.get<HTMLButtonElement>("case-" + filter.replace(":", "-")).click());
      const link = app.get<HTMLAnchorElement>("case-batch-guidance");
      assert.equal(document.querySelectorAll(batchSelector).length, 1);
      assert.equal(link.textContent, "공통 피드백 작성");
      assert.equal(link.target, "_blank");
      assert.equal(link.rel, "noopener noreferrer");
      assert.equal(link.href, location.origin + "/courses/come2201/instructor/submissions/guidance-batch?assignment_id=observer&case_filter=" + encodeURIComponent(filter));
      assert.equal(new URLSearchParams(location.search).get("case_filter"), filter);
      assert.match(document.getElementById(link.getAttribute("aria-describedby")!)!.textContent!,
        /필터는 유지.*새 탭.*과제 전체.*최대 100명.*직접 선택.*기존 피드백.*제외/);
    }
    await act(async () => app.get<HTMLButtonElement>("case-resolved-1").click());
    assert.equal(document.querySelector(batchSelector), null);
    await act(async () => app.get<HTMLButtonElement>("case-filter-clear").click());
    assert.equal(document.querySelector(batchSelector), null);
    assert.ok(app.requests.every(url => !url.pathname.includes("guidance-batch")), "review is never prefetched");
  } finally { await app.dispose(); }
});

test("React: Python reasons select only that group, restore focus and permit individual feedback only", async () => {
  const url = "/courses/come2201/instructor/submissions/bsub_current";
  const row = { ...batchRow, submission_count: 1, previous_best: null, submission_id: "bsub_current", detail_url: url };
  const cases = [
    { index: 1, evaluation: "값 비교", failed: 3, blocked: 0, passed: 0,
      failure_reasons: { mismatch: 1, runtime: 2, timeout: 0, overflow: 0, unknown: 0 } },
    { index: 2, evaluation: "반복 종료", failed: 3, blocked: 0, passed: 0,
      failure_reasons: { mismatch: 0, runtime: 0, timeout: 1, overflow: 1, unknown: 1 } },
  ];
  let changed = false;
  const app = await mount("assignment_id=observer&student=SAMPLE&status=submitted&sort=student", current => {
    if (changed) return Response.json({ error: { code: "result_set_changed" } }, { status: 409 });
    const count = current.searchParams.get("case_filter") === "runtime:1" ? 2 : 1;
    const rows = count === 1 ? [row] : [row, { ...row, student_key: "SAMPLE-4", row_key: "row-4",
      submission_id: "bsub_other", detail_url: null }];
    return Response.json({ ...caseResults, rows, total: rows.length, case_insights: { ...caseResults.case_insights, cases } });
  }, batchBootstrap);
  const doc = app.dom.window.document;
  try {
    const first = app.get("case-reasons-1");
    assert.equal(first.getAttribute("aria-label"), "테스트 1 실패 원인별 학생");
    assert.deepEqual([...first.querySelectorAll("button")].map(button => button.textContent), ["실행 오류 2명", "출력 불일치 1명"]);
    assert.equal(doc.querySelector('[data-testid="case-reason-hint"]'), null);
    for (const [kind, index, label, hint] of [
      ["runtime", 1, "실행 오류", /자료형/], ["mismatch", 1, "출력 불일치", /줄바꿈/],
      ["timeout", 2, "시간 초과", /종료 조건/], ["overflow", 2, "출력량 초과", /print/],
      ["unknown", 2, "원인 미확인", /구분하기 어렵습니다/],
    ] as const) {
      const button = () => app.get<HTMLButtonElement>("case-" + kind + "-" + index);
      await act(async () => button().click());
      const params = app.requests.at(-1)!.searchParams;
      assert.equal(params.get("case_filter"), kind + ":" + index);
      assert.equal(params.get("sort"), "student");
      assert.equal(params.get("status"), "all");
      assert.equal(params.has("student") || params.has("version"), false);
      assert.equal(button().getAttribute("aria-pressed"), "true");
      assert.equal(doc.activeElement, button());
      assert.match(app.get("case-reason-hint").textContent!, hint);
      assert.ok(app.get("filter-scope").textContent!.includes("테스트 " + index + " " + label));
      assert.equal(doc.querySelector(batchSelector), null);
      const review = url + "?assignment_id=observer&case_filter=" + kind + "%3A" + index + "&sort=student";
      assert.equal(app.get("submission-guidance").getAttribute("href"), review + "#submission-guidance");
      assert.ok(doc.querySelector('a[href="' + review + '#review-case-' + index + '"]'));
    }
    await act(async () => app.get<HTMLButtonElement>("case-unknown-2").click());
    assert.equal(app.requests.at(-1)!.searchParams.has("case_filter"), false);
    await act(async () => app.get<HTMLButtonElement>("case-runtime-1").click());
    changed = true;
    await act(async () => app.get<HTMLButtonElement>("refresh-results").click());
    assert.equal(app.requests.at(-1)!.searchParams.get("version"), caseResults.version);
    assert.ok(app.get("case-insights-stale"));
    assert.equal(app.get("case-reasons-1").querySelector("button"), null);
    assert.equal(doc.querySelector('[data-testid="case-reason-hint"]'), null);
  } finally { await app.dispose(); }
});

test("React: a saved reason filter with no matching result never opens an unrelated group", async () => {
  const app = await mount("assignment_id=observer&case_filter=unknown:1", () =>
    Response.json({ ...caseResults, rows: [], total: 0 }), batchBootstrap);
  try {
    assert.equal(app.dom.window.document.querySelector(batchSelector), null);
    assert.equal(app.dom.window.document.querySelector('[data-testid="case-reasons-1"]'), null);
    assert.match(app.get("case-insights").textContent!, /원인 미확인에 해당하는 최신 공개 결과가 없습니다/);
    await act(async () => app.get<HTMLButtonElement>("case-filter-clear").click());
    assert.equal(app.requests.at(-1)!.searchParams.has("case_filter"), false);
  } finally { await app.dispose(); }
});

test("React: batch guidance never broadens a narrower search or uses an unconfirmed snapshot", async () => {
  let status = 200;
  const app = await mount("assignment_id=observer&case_filter=failed:1", () => status === 200
    ? Response.json({ ...caseResults, total: 1, rows: [batchRow] })
    : Response.json({ error: { code: status === 409 ? "result_set_changed" : "unavailable" } }, { status }), batchBootstrap);
  const hidden = () => assert.equal(app.dom.window.document.querySelector(batchSelector), null);
  const input = async (text: string) => act(async () => {
    const field = app.get<HTMLInputElement>("student-search");
    Object.getOwnPropertyDescriptor(app.dom.window.HTMLInputElement.prototype, "value")!.set!.call(field, text);
    field.dispatchEvent(new app.dom.window.Event("input", { bubbles: true }));
  });
  const search = async () => act(async () => { app.get<HTMLFormElement>("filter-form").requestSubmit(); });
  try {
    assert.ok(app.get("case-batch-guidance"));
    await input("SAMPLE");
    hidden();
    await search();
    await input("");
    hidden();
    await search();
    assert.ok(app.get("case-batch-guidance"));
    await app.select("status-select", "published");
    hidden();
    await app.select("status-select", "all");
    assert.ok(app.get("case-batch-guidance"));
    status = 503;
    await app.refreshWithDelay();
    hidden();
    await app.finishRefresh();
    hidden();
    status = 409;
    await act(async () => app.get<HTMLButtonElement>("refresh-results").click());
    assert.ok(app.get("case-insights-stale"));
    hidden();
    status = 200;
    await act(async () => app.get("update-notice").querySelector("button")!.click());
    assert.ok(app.get("case-batch-guidance"));
  } finally { await app.dispose(); }
});

test("React: batch guidance fails closed on older servers, read-only access, empty or mismatched cohorts", async () => {
  const old = { ...batchBootstrap, capabilities: ["results.read", "results.guidance"] };
  const noted = { ...batchRow, instructor_guidance: { revision: 1, updated_at: sampleResults.server_time, acknowledged_at: null } };
  for (const [identity, rows, filter] of [
    [old, [batchRow], "failed:1"],
    [batchBootstrap, [{ ...batchRow, can_write_guidance: false }], "failed:1"],
    [batchBootstrap, [noted], "failed:1"],
    [batchBootstrap, [], "failed:50"],
    [batchBootstrap, [batchRow], "failed:2"],
  ] as const) {
    const app = await mount("assignment_id=observer&case_filter=" + filter, () =>
      Response.json({ ...caseResults, rows, total: rows.length }), identity);
    try {
      assert.ok(app.get("case-insights"));
      assert.equal(app.dom.window.document.querySelector(batchSelector), null);
    } finally { await app.dispose(); }
  }
});

test("React: missing assignments clear the student list and offer a clean, course-scoped recovery", async () => {
  for (const missingOnWatch of [false, true]) {
    const app = await mount("assignment_id=observer&student=SAMPLE&status=submitted&sort=student&page=2", url => {
      if (!missingOnWatch || url.searchParams.has("progress_only")) {
        return Response.json({ error: { code: "not_found" }, request_id: "gone" }, { status: 404 });
      }
      return Response.json({ ...caseResults, page: 2, summary: { ...caseResults.summary, pending: 0 },
        grading_progress: { assignment_id: "observer", submitted: 3, completed: 3, waiting: 0, running: 0,
          awaiting_publication: 0, oldest_pending_at: null } });
    });
    try {
      if (missingOnWatch) {
        assert.ok(app.get("result-row"));
        await act(async () => { app.dom.window.dispatchEvent(new app.dom.window.Event("online")); });
      }
      assert.equal(app.dom.window.document.querySelector('[data-testid="result-row"],[data-testid="auth-entry"],[data-testid="case-insights"],[data-testid="grading-progress"]'), null);
      assert.match(app.get("api-error").textContent!, /과제 결과를 열 수 없습니다.*gone/);
      assert.ok(app.get("course-navigation"));
      assert.doesNotMatch(app.get("course-navigation").innerHTML, /assignment_id=observer|SAMPLE/);
      assert.equal(app.get("recover-assignment").getAttribute("href"), "/app?course_key=come2201");
      assert.equal(app.get("recover-course").getAttribute("href"), "/instructor");
      assert.equal(app.dom.window.document.querySelector('footer a[href*="assignment_id="]'), null);
      assert.ok(app.requests.slice(1).every(url => url.searchParams.get("assignment_id") === "observer"));
    } finally { await app.dispose(); }
  }
});

test("React: unavailable course returns to assigned courses but authentication and policy failures stay blocked", async () => {
  const unavailable = await mount("assignment_id=observer", undefined, { ...sampleBootstrap, courses: [] });
  try {
    assert.equal(unavailable.requests.length, 1);
    assert.equal(unavailable.get("recover-course").getAttribute("href"), "/instructor");
    assert.equal(unavailable.dom.window.document.querySelector('[data-testid="recover-assignment"],[data-testid="auth-entry"]'), null);
  } finally { await unavailable.dispose(); }

  for (const [status, code] of [[401, "unauthorized"], [403, "access_denied"], [404, "next_ui_disabled"]] as const) {
    const app = await mount("assignment_id=observer", () => Response.json({error: {code}}, {status}));
    try {
      const doc = app.dom.window.document;
      assert.equal(doc.querySelector('[data-testid="recover-assignment"],[data-testid="recover-course"],[data-testid="result-row"]'), null);
      assert.equal(Boolean(doc.querySelector('[data-testid="auth-entry"]')), status !== 404);
      if (status === 403) {
        assert.equal(app.get("api-error").querySelector("a")?.getAttribute("href"), "/instructor");
        assert.equal(doc.querySelector('a[href*="api/v1/entry"], [data-testid="course-navigation"]'), null);
      }
    } finally { await app.dispose(); }
  }
});

const adminLinks = [{label: "포털", items: [{id: "admin", label: "교과목·분반 관리", href: "/instructor/admin"}]}];
const resultTasks = [{label: "평가", items: [{id: "results", label: "제출·채점 현황", href: "/instructor?task=results"}]}];

test("React: empty results distinguish first registration, an unassigned teacher and a classic-only class", async () => {
  for (const [portal, tasks, expected] of [
    [adminLinks, [], "/instructor/admin#course-registration"],
    [[], [], "/instructor"],
    [[{label: "담당", items: [{id: "admin", label: "교과목·분반 관리", href: "/instructor"}]}], [], "/instructor"],
    [adminLinks, resultTasks, "/instructor?task=results"],
  ] as [typeof adminLinks, typeof resultTasks, string][]) {
    const app = await mount("", undefined, { ...sampleBootstrap, courses: [], portal_navigation: portal,
      task_navigation: tasks }, 320, "");
    try {
      assert.equal(app.get("course-start").querySelector("a")?.getAttribute("href"), expected);
      assert.equal(app.get("course-start").getAttribute("role"), "status");
      assert.equal(app.requests.length, 1);
      const doc = app.dom.window.document;
      assert.equal(doc.querySelector("form.course-switch, #course-select, [data-testid=course-switch]"), null);
      assert.ok(app.get("empty-switch"));
      if (tasks.length) {
        assert.ok(app.get("course-navigation"));
        assert.equal(doc.querySelector("[data-testid=empty-course-menu]"), null);
      } else {
        const rail = app.get("empty-course-menu");
        assert.equal(rail.querySelector("a, button, [tabindex]"), null);
        assert.match(rail.textContent!, expected === "/instructor" ? /담당 분반이 배정/ : /분반을 등록/);
      }
      assert.equal(doc.querySelector('main a[href="/app"], [data-testid="result-row"], [data-testid="refresh-results"]'), null);
      assert.doesNotMatch(doc.body.textContent!, /기존 제출·채점 화면 열기|자동 반영 중/);
      if (expected === "/instructor") assert.match(app.get("course-start").textContent!, /권한을 요청/);
    } finally { await app.dispose(); }
  }
});

test("React: a first class gets the next course step, never a misleading search suggestion", async () => {
  const base = "/courses/come2201/instructor";
  const navigation = [{ label: "수업", items: ["home", "settings", "students", "assignments"].map(id =>
    ({ id, href: id === "home" ? base : base + "/" + id, label: id })) }];
  for (const [status, enrolled, state, destinations] of [
    ["preparation", 0, "preparation", [base, base + "/settings"]],
    ["active", 0, "no-students", [base, base + "/students"]],
    ["active", 4, "no-assignments", [base + "/assignments", base]],
    ["archived", 0, "archived", [base]],
  ] as const) {
    const results = { ...sampleResults, total: 0, rows: [], assignments: [],
      summary: { scope: "course", active_students: enrolled, submitted_students: 0, submitted: 0,
        unsubmitted: 0, pending: 0, completed: 0, attention: 0, submission_attempts: 0 } };
    let ready = false;
    const app = await mount("", () => Response.json(ready ? sampleResults : results), {
      ...sampleBootstrap, courses: [{ ...sampleBootstrap.courses[0], status, navigation }],
    }, 390);
    try {
      const help = app.get("results-" + state);
      assert.deepEqual(Array.from(help.querySelectorAll("a"), a => a.getAttribute("href")), destinations);
      assert.doesNotMatch(help.textContent!, /등록하세요|만들기|업로드/);
      assert.equal(app.dom.window.document.querySelector("[data-testid=filter-form], [data-testid=next-page]"), null);
      assert.doesNotMatch(app.dom.window.document.body.textContent!, /검색 조건을 확인/);
      assert.ok(app.get("refresh-results"));
      if (state === "no-assignments") {
        ready = true;
        await act(async () => app.get<HTMLButtonElement>("refresh-results").click());
        assert.ok(app.get("result-row"));
        assert.ok(app.get("filter-form"));
        assert.equal(help.isConnected, false);
      }
    } finally { await app.dispose(); }
  }
});

test("React: setup does not guess hidden, mislabeled or other-course destinations", async () => {
  const href = "/courses/come2201/instructor";
  const navigation = [{ label: "수업", items: [{ id: "home", label: "수업 개요", href: href + "/students" }] }];
  const app = await mount("", () => Response.json({ ...sampleResults, rows: [], total: 0, assignments: [] }), {
    ...sampleBootstrap, courses: [{ ...sampleBootstrap.courses[0], navigation }],
    task_navigation: [{ label: "업무", items: [{ id: "assignments", label: "과제 관리", href: "/instructor?task=assignments" }] }],
  });
  try {
    assert.equal(app.get("results-no-assignments").querySelector("a"), null);
    assert.equal(app.requests.length, 2);
  } finally { await app.dispose(); }
});

test("React: empty search recovery keeps the current assignment and sort with keyboard focus", async () => {
  const app = await mount("assignment_id=observer&student=NO_MATCH&status=pending&sort=student&case_filter=failed:1",
    url => Response.json(url.searchParams.has("student") ? { ...caseResults, rows: [], total: 0 } : caseResults));
  try {
    await act(async () => app.get("results-no-matches").querySelector("button")!.click());
    assert.equal(app.dom.window.location.search, "?course_key=come2201&assignment_id=observer&sort=student");
    assert.equal(app.dom.window.document.activeElement, app.get("student-search"));
    assert.equal(app.get<HTMLInputElement>("student-search").value, "");
    assert.ok(app.get("result-row"));
  } finally { await app.dispose(); }
});

test("React: a page outside the list returns to page one without clearing filters", async () => {
  const search = "assignment_id=observer&student=SAMPLE&status=pending&sort=student";
  const app = await mount(search + "&page=99", url => Response.json(url.searchParams.get("page") === "99"
    ? { ...sampleResults, rows: [], page: 99 } : sampleResults));
  try {
    assert.doesNotMatch(app.dom.window.document.body.textContent!, /99 \/ 1페이지/);
    await act(async () => app.get("results-page-missing").querySelector("button")!.click());
    assert.equal(app.dom.window.location.search, "?course_key=come2201&" + search);
    assert.equal(app.dom.window.document.activeElement, app.dom.window.document.querySelector("[data-result-list]"));
    assert.ok(app.get("result-row"));
  } finally { await app.dispose(); }
});

test("React: a rejected link keeps a verified menu and opens no other class before deliberate selection", async () => {
  const app = await mount("assignment_id=lost&student=PRIVATE", undefined, {
    ...sampleBootstrap, portal_navigation: adminLinks, task_navigation: resultTasks,
  }, 1366, "absent");
  try {
    assert.equal(app.requests.length, 1);
    assert.equal(app.get("recover-course").getAttribute("href"), "/instructor?task=results");
    assert.equal(app.get<HTMLSelectElement>("course-select").value, "");
    assert.ok(app.get("course-navigation").querySelector('a[href="/instructor?task=results"]'));
    assert.ok(app.get("portal-navigation").querySelector('a[href="/instructor/admin"]'));
    assert.doesNotMatch(app.get("dashboard").innerHTML, /PRIVATE|absent|assignment_id=lost/);
    await app.select("course-select", "come2201");
    await act(async () => app.get<HTMLButtonElement>("course-switch").click());
    assert.equal(app.dom.window.location.search, "?course_key=come2201");
    assert.ok(app.get("result-row"));
  } finally { await app.dispose(); }
});

test("React: updated progress marks case counts as historical until the teacher refreshes the list", async () => {
  const progress = {assignment_id: "observer", submitted: 3, completed: 3, waiting: 0, running: 0,
    awaiting_publication: 0, oldest_pending_at: null};
  let changed = false;
  const app = await mount("assignment_id=observer&sort=student", url => {
    if (url.searchParams.has("progress_only")) changed = true;
    const insights = changed ? { total: 3, perfect: 3, improved: 2,
      cases: caseResults.case_insights.cases.map(c => ({...c, failed: 0, blocked: 0, passed: 3})) }
      : {...caseResults.case_insights, precheck_failed: 1, precheck_language: "python"};
    return Response.json({ ...caseResults, summary: { ...caseResults.summary, pending: 0 },
      version: changed ? "b".repeat(64) : caseResults.version, case_insights: insights,
      grading_progress: progress, server_time: changed ? "2026-10-10T04:51:00Z" : caseResults.server_time });
  });
  try {
    assert.ok(app.get("case-failed-2"));
    assert.ok(app.get("precheck-teach"));
    await act(async () => { app.dom.window.dispatchEvent(new app.dom.window.Event("online")); });
    const info = app.get("case-insights");
    assert.match(info.textContent!, /갱신 전 테스트별 학습 현황.*실패 2명/);
    assert.match(app.get("case-insights-stale").textContent!, /13:50:00.*최신 결과 반영/);
    assert.equal(info.querySelector("a,button[data-case-filter]"), null);
    assert.doesNotMatch(info.textContent!, /최신 제출의 모든 테스트/);
    await act(async () => app.get("update-notice").querySelector("button")!.click());
    const params = app.requests.at(-1)!.searchParams;
    assert.equal(params.get("assignment_id"), "observer");
    assert.equal(params.get("sort"), "student");
    assert.equal(params.get("page"), "1");
    assert.ok(!params.has("version") && !params.has("progress_only"));
    assert.ok(app.get("case-teach"));
    assert.equal(app.dom.window.document.querySelector('[data-testid="case-insights-stale"]'), null);
    assert.match(app.get("case-insights").textContent!, /모두 테스트 2개를 통과/);
  } finally { await app.dispose(); }
});

function respondToCase(url: URL) {
  const selected = url.searchParams.get("case_filter");
  const page = Number(url.searchParams.get("page"));
  if (!url.searchParams.get("assignment_id")) return Response.json({ ...sampleResults, page });
  if (!selected) return Response.json({ ...caseResults, page });
  const rows = sampleResults.rows.slice(0, selected === "failed:2" ? 2 : 1).map(item => ({
    ...item, state: "published", status_label: "결과 공개", score: 60, max_score: 100,
  }));
  return Response.json({ ...caseResults, page, total: rows.length, rows });
}

test("React: only a numbered case filter deep-links the displayed submission to that test", async () => {
  const detail = "/courses/come2201/instructor/submissions/bsub_displayed";
  const submission = { ...sampleResults.rows[0], state: "published", submission_id: "bsub_displayed", detail_url: detail };
  const app = await mount("assignment_id=observer", () => Response.json({
    ...caseResults, total: 1, rows: [submission],
    case_insights: { ...caseResults.case_insights, precheck_failed: 1, precheck_language: "python" },
  }));
  const check = (suffix: string) => {
    const history = [...app.get("result-row").querySelectorAll("a")].find(a => a.textContent?.includes("이력·코드 확인"));
    assert.equal(history?.getAttribute("href"), detail + "?assignment_id=observer" + suffix);
    assert.equal(app.get("submission-classroom").getAttribute("href"), "/app/classroom?course_key=come2201&assignment_id=observer#submission=bsub_displayed");
    assert.equal(app.get("submission-download").getAttribute("href"), detail + "/download.zip");
  };
  try {
    check("");
    await act(async () => app.get<HTMLButtonElement>("case-failed-2").click());
    check("&case_filter=failed%3A2#review-case-2");
    await act(async () => app.get<HTMLButtonElement>("case-blocked-1").click());
    check("&case_filter=blocked%3A1#review-case-1");
    await act(async () => app.get<HTMLButtonElement>("case-precheck").click());
    check("&case_filter=precheck");
    await act(async () => app.get<HTMLButtonElement>("case-filter-clear").click());
    check("");
  } finally { await app.dispose(); }
});

test("React: lesson tab follows the focused test without carrying search, filters or a referrer", async () => {
  const app = await mount("assignment_id=observer&student=SAMPLE-001&sort=student&page=2", respondToCase);
  const link = () => app.get<HTMLAnchorElement>("case-teach");
  const path = "/courses/come2201/instructor/assignments/observer/teach/";
  try {
    assert.equal(link().textContent, "수업 설명 화면 열기");
    assert.equal(link().target, "_blank");
    assert.equal(link().rel, "noopener noreferrer");
    assert.equal(link().getAttribute("href"), path + "2");
    assert.equal(link().getAttribute("aria-description"), "테스트 2 · 새 탭에서 열기");
    app.get<HTMLDetailsElement>("case-insights-more").open = true;
    await act(async () => app.get<HTMLButtonElement>("case-blocked-1").click());
    assert.equal(link().getAttribute("href"), path + "1");
    assert.equal(link().getAttribute("aria-description"), "테스트 1 · 새 탭에서 열기");
    assert.equal(app.dom.window.document.activeElement, app.get("case-blocked-1"));
    await act(async () => app.get<HTMLButtonElement>("case-filter-clear").click());
    assert.equal(link().getAttribute("href"), path + "2");
    await app.select("assignment-select", "");
    assert.equal(app.dom.window.document.querySelector('[data-testid="case-teach"]'), null);
  } finally { await app.dispose(); }
});

test("React: a lesson starts at the most blocked test or test one if everyone passed", async () => {
  let perfect = false;
  const app = await mount("assignment_id=observer", () => Response.json({
    ...caseResults,
    case_insights: {
      total: 3, perfect: perfect ? 3 : 1, improved: 1,
      cases: [
        { index: 2, evaluation: "둘째 조건", failed: 0, blocked: perfect ? 0 : 2, passed: perfect ? 3 : 1 },
        { index: 1, evaluation: "첫째 조건", failed: 0, blocked: 0, passed: 3 },
      ],
    },
  }));
  try {
    assert.equal(app.get("case-teach").getAttribute("href"), "/courses/come2201/instructor/assignments/observer/teach/2");
    perfect = true;
    await act(async () => app.get<HTMLButtonElement>("refresh-results").click());
    assert.match(app.get("case-insights").textContent!, /모두 테스트 2개를 통과/);
    assert.equal(app.get("case-teach").getAttribute("href"), "/courses/come2201/instructor/assignments/observer/teach/1");
  } finally { await app.dispose(); }
});

test("React: a missing or inactive assignment cannot open a lesson even with aggregate data", async () => {
  for (const assignments of [[], [{ ...sampleResults.assignments[0], ready: false }]]) {
    const app = await mount("assignment_id=observer", () => Response.json({ ...caseResults, assignments,
      case_insights: { ...caseResults.case_insights, precheck_failed: 1, precheck_language: "python" } }));
    try {
      assert.ok(app.get("result-row"));
      assert.equal(app.dom.window.document.querySelector('[data-testid="case-teach"]'), null);
      assert.equal(app.dom.window.document.querySelector('[data-testid="precheck-teach"]'), null);
    } finally { await app.dispose(); }
  }
});

test("React: precheck failures count learners, not tests, and open the correct cohort without an unrelated lesson", async () => {
  const app = await mount("assignment_id=observer&student=old&status=completed", url => {
    const rows = url.searchParams.has("case_filter")
      ? [{ ...sampleResults.rows[0], state: "published", score: 0, max_score: 100, submission_count: 1 }] : sampleResults.rows;
    return Response.json({ ...caseResults, rows, total: rows.length,
      case_insights: { ...caseResults.case_insights, precheck_failed: 1, precheck_language: "python",
        cases: caseResults.case_insights.cases.map(item => ({ ...item, passed: 2, blocked: 1, failed: 0 })) } });
  });
  const doc = app.dom.window.document;
  try {
    assert.equal(app.get("case-precheck").textContent, "실행 전 점검 실패 1명 보기");
    assert.match(app.get("precheck-failed").textContent!, /main.py.*들여쓰기/);
    assert.match(app.get("case-insights").textContent!, /실행된 테스트는 모두 통과/);
    assert.equal(doc.querySelector('[data-testid="case-teach"]'), null);
    const link = app.get<HTMLAnchorElement>("precheck-teach");
    const path = "/courses/come2201/instructor/assignments/observer/teach/precheck";
    assert.equal(link.textContent, "문법 점검 예시 열기");
    assert.equal(link.getAttribute("href"), path);
    assert.equal(link.target, "_blank");
    assert.equal(link.rel, "noopener noreferrer");
    assert.equal(link.getAttribute("aria-description"), "Python 문법 점검 · 새 탭에서 열기");
    await act(async () => app.get<HTMLButtonElement>("case-precheck").click());
    assert.equal(app.get("precheck-teach").getAttribute("href"), path);
    const url = app.requests.at(-1)!;
    assert.equal(url.searchParams.get("case_filter"), "precheck");
    assert.equal(url.searchParams.get("status"), "all");
    assert.equal(url.searchParams.get("student"), null);
    assert.equal(doc.activeElement, app.get("case-precheck"));
    assert.equal(doc.querySelectorAll('[data-testid="result-row"]').length, 1);
    assert.match(app.get("filter-scope").textContent!, /실행 전 점검 실패/);
    assert.match(app.get("case-insights").textContent!, /실행 전 점검 실패 학생만 표시 중/);
    assert.equal(new URL(doc.querySelector<HTMLAnchorElement>('footer a[href*="legacy=1"]')!.href).searchParams.get("case_filter"), "precheck");
    await act(async () => app.get<HTMLButtonElement>("case-filter-clear").click());
    assert.equal(app.requests.at(-1)!.searchParams.has("case_filter"), false);
  } finally { await app.dispose(); }
});

test("React: do not suggest a test lesson when no student ran any test", async () => {
  const app = await mount("assignment_id=observer", () => Response.json({ ...caseResults,
    case_insights: { ...caseResults.case_insights, precheck_failed: 2, precheck_language: "cpp",
      cases: caseResults.case_insights.cases.map(item => ({ ...item, passed: 0, blocked: 3, failed: 0 })) } }));
  try {
    assert.match(app.get("precheck-failed").textContent!, /main.cpp/);
    assert.match(app.get("case-insights").textContent!, /실행된 테스트가 없어/);
    assert.match(app.get("case-insights").textContent!, /앞선 테스트의 실행 시간 초과/);
    assert.equal(app.dom.window.document.querySelector('[data-testid="case-teach"]'), null);
    assert.equal(app.dom.window.document.querySelector('[data-testid="precheck-teach"]'), null);
  } finally { await app.dispose(); }
});

test("React: a Python class with no executed tests can project syntax help until the issue is resolved", async () => {
  let resolved = false;
  const app = await mount("assignment_id=observer", () => Response.json(resolved ? caseResults : { ...caseResults,
    case_insights: { ...caseResults.case_insights, precheck_failed: 3, precheck_language: "python",
      cases: caseResults.case_insights.cases.map(item => ({ ...item, passed: 0, blocked: 3, failed: 0 })) } }));
  const doc = app.dom.window.document;
  try {
    assert.ok(app.get("precheck-teach"));
    assert.equal(doc.querySelector('[data-testid="case-teach"]'), null);
    resolved = true;
    await act(async () => app.get<HTMLButtonElement>("refresh-results").click());
    assert.equal(doc.querySelector('[data-testid="precheck-teach"]'), null);
    assert.ok(app.get("case-teach"));
  } finally { await app.dispose(); }
});

test("React: a stale case filter cannot offer a different Python lesson", async () => {
  const app = await mount("assignment_id=observer&case_filter=failed:50", () => Response.json({
    ...caseResults, rows: [], total: 0,
    case_insights: { ...caseResults.case_insights, precheck_failed: 1, precheck_language: "python" },
  }));
  try {
    assert.match(app.get("case-insights").textContent!, /현재 과제에 이 번호의 테스트가 없습니다/);
    assert.equal(app.dom.window.document.querySelector('[data-testid="case-teach"]'), null);
    assert.equal(app.dom.window.document.querySelector('[data-testid="precheck-teach"]'), null);
  } finally { await app.dispose(); }
});

test("React: each comparison opens a scoped history, labels the filter and preserves the selected lesson", async () => {
  const item = { index: 1, evaluation: "구간 처리", passed: 1, failed: 2, blocked: 0,
    compared: 3, resolved: 1, repeated: 1, regressed: 1 };
  const unpaired = { index: 2, evaluation: "올림 계산", passed: 1, failed: 1, blocked: 1,
    compared: 0, resolved: 0, repeated: 0, regressed: 0 };
  let login = false;
  const app = await mount("assignment_id=observer", url => {
    if (login) return Response.json({ error: { code: "auth_required" } }, { status: 401 });
    const rows = url.searchParams.has("case_filter") ? [{ ...sampleResults.rows[0], state: "published" }] : sampleResults.rows;
    return Response.json({ ...caseResults, rows, total: rows.length,
      case_insights: { ...caseResults.case_insights, cases: [item, unpaired] } });
  });
  const doc = app.dom.window.document;
  try {
    assert.match(app.get("case-insights").textContent!, /앞선 테스트의 실행 시간 초과/);
    assert.match(app.get("case-comparison-1").textContent!, /직전 제출과 비교 3명 · 연속 통과 0명/);
    assert.equal(doc.querySelector('[data-testid="case-comparison-2"]'), null);
    for (const [kind, label] of [["resolved", "실패 → 통과"], ["repeated", "연속 실패"], ["regressed", "통과 → 실패"]]) {
      const button = () => app.get<HTMLButtonElement>(`case-${kind}-1`);
      assert.equal(button().getAttribute("aria-label"), `테스트 1 ${label} 1명 보기`);
      await act(async () => button().click());
      assert.equal(app.requests.at(-1)!.searchParams.get("case_filter"), kind + ":1");
      assert.equal(button().getAttribute("aria-pressed"), "true");
      assert.equal(doc.activeElement, button());
      assert.equal(doc.querySelectorAll('[data-testid="result-row"]').length, 1);
      assert.ok(app.get("filter-scope").textContent!.includes("테스트 1 " + label));
      assert.ok(app.get("case-insights").textContent!.includes(label + " 학생만 표시 중"));
      assert.equal(app.get("case-teach").getAttribute("href"), "/courses/come2201/instructor/assignments/observer/teach/1");
      const legacy = doc.querySelector<HTMLAnchorElement>('footer a[href*="legacy=1"]')!;
      assert.equal(new URL(legacy.href).searchParams.get("case_filter"), kind + ":1");
    }
    login = true;
    await act(async () => app.get<HTMLButtonElement>("refresh-results").click());
    assert.equal(new URL(app.get<HTMLAnchorElement>("auth-entry").href).searchParams.get("case_filter"), "regressed:1");
    assert.equal(doc.querySelector('[data-testid="case-insights"]'), null);
  } finally { await app.dispose(); }
});

test("React: after every test passes the most resolved test and its reachable students stay visible", async () => {
  const item = { index: 1, evaluation: "기본 처리", failed: 0, passed: 3, blocked: 0,
    compared: 3, resolved: 0, repeated: 0, regressed: 0 };
  const app = await mount("assignment_id=observer", () => Response.json({ ...caseResults,
    case_insights: { total: 3, perfect: 3, improved: 1, cases: [item, { ...item, index: 2, resolved: 1, compared: 2 }] } }));
  try {
    assert.match(app.get("case-insights").textContent!, /모두 테스트 2개를 통과/);
    assert.match(app.get("case-comparison-2").textContent!, /직전 제출과 비교 2명 · 연속 통과 1명/);
    assert.equal(app.get("case-resolved-2").closest("details"), null);
    assert.equal(app.dom.window.document.querySelector('[data-testid="case-repeated-2"]'), null);
    assert.equal(app.get("case-teach").getAttribute("href"), "/courses/come2201/instructor/assignments/observer/teach/2");
  } finally { await app.dispose(); }
});

test("React: a stale test number never substitutes another lesson or any rows", async () => {
  const app = await mount("assignment_id=observer&case_filter=failed%3A50", url => url.searchParams.has("case_filter")
    ? Response.json({ ...caseResults, total: 0, rows: [] }) : respondToCase(url));
  try {
    assert.match(app.get("case-insights").textContent!, /테스트 50.*이 번호의 테스트가 없습니다/);
    assert.equal(app.dom.window.document.querySelector('[data-testid="case-teach"],[data-testid="result-row"]'), null);
    await act(async () => app.get<HTMLButtonElement>("case-filter-clear").click());
    assert.equal(app.get("case-teach").getAttribute("href"), "/courses/come2201/instructor/assignments/observer/teach/2");
  } finally { await app.dispose(); }
});

test("React: opening a test resets conflicting criteria, pins the new scope and restores the prior search via Back", async () => {
  const app = await mount("assignment_id=observer&status=pending&student=SAMPLE-001&sort=student&page=2", respondToCase);
  const win = app.dom.window;
  const table = () => win.document.querySelectorAll('[data-testid="result-row"]');
  try {
    const original = win.location.search;
    const button = app.get<HTMLButtonElement>("case-failed-2");
    button.focus();
    await act(async () => button.click());
    const filtered = app.requests.at(-1)!;
    assert.deepEqual(Object.fromEntries(filtered.searchParams), {
      assignment_id: "observer", case_filter: "failed:2", status: "all", page: "1", page_size: "20", sort: "student",
    });
    assert.equal(table().length, 2);
    assert.equal(app.get<HTMLInputElement>("student-search").value, "");
    assert.equal(app.get("case-failed-2").getAttribute("aria-pressed"), "true");
    assert.equal(win.document.activeElement, app.get("case-failed-2"));
    assert.match(app.get("filter-scope").textContent!, /테스트 2 실패/);
    const selected = win.location.search;
    await act(async () => app.get<HTMLButtonElement>("refresh-results").click());
    assert.equal(app.requests.at(-1)!.searchParams.get("version"), sampleResults.version);
    assert.equal(app.requests.at(-1)!.searchParams.get("case_filter"), "failed:2");
    assert.equal(win.location.search, selected);
    for (const direction of ["back", "forward"] as const) {
      await act(async () => {
        const restored = new Promise<void>(resolve => win.addEventListener("popstate", () => resolve(), { once: true }));
        win.history[direction]();
        await restored;
      });
      const back = direction === "back";
      assert.equal(win.location.search, back ? original : selected);
      assert.equal(app.requests.at(-2)!.pathname, "/instructor/api/v1/bootstrap");
      assert.equal(app.requests.at(-1)!.searchParams.has("version"), false);
      assert.equal(app.requests.at(-1)!.searchParams.get("case_filter"), back ? null : "failed:2");
      assert.equal(app.get<HTMLInputElement>("student-search").value, back ? "SAMPLE-001" : "");
    }
    await act(async () => app.get<HTMLButtonElement>("case-blocked-2").click());
    assert.equal(app.requests.at(-1)!.searchParams.has("version"), false);
    assert.equal(table().length, 1);
    assert.match(app.get("filter-scope").textContent!, /테스트 2 미검사/);
    await app.select("sort-select", "recent");
    const input = app.get<HTMLInputElement>("student-search");
    await act(async () => {
      Object.getOwnPropertyDescriptor(win.HTMLInputElement.prototype, "value")!.set!.call(input, "SAMPLE-001");
      input.dispatchEvent(new win.Event("input", { bubbles: true }));
    });
    await act(async () => app.get("filter-form").dispatchEvent(new win.Event("submit", { bubbles: true, cancelable: true })));
    assert.equal(app.requests.at(-1)!.searchParams.get("case_filter"), "blocked:2");
    await act(async () => app.get<HTMLButtonElement>("case-filter-clear").click());
    assert.equal(app.requests.at(-1)!.searchParams.has("case_filter"), false);
    assert.equal(app.requests.at(-1)!.searchParams.get("student"), "SAMPLE-001");
    await act(async () => app.get<HTMLButtonElement>("case-failed-2").click());
    await app.select("assignment-select", "");
    assert.equal(win.location.search, "?course_key=come2201");
    assert.equal(app.requests.at(-1)!.searchParams.has("case_filter"), false);
    assert.equal(win.document.querySelector('[data-testid="case-insights"]'), null);
  } finally { await app.dispose(); }
});

test("React: disappearing public results leave a removable test filter without stale rows", async () => {
  let vanished = false;
  const app = await mount("assignment_id=observer&case_filter=failed%3A2", url =>
    vanished ? Response.json({ ...caseResults, case_insights: undefined, total: 0, rows: [] }) : respondToCase(url));
  try {
    assert.equal(app.get("case-failed-2").getAttribute("aria-pressed"), "true");
    vanished = true;
    await act(async () => app.get<HTMLButtonElement>("refresh-results").click());
    assert.equal(app.dom.window.document.querySelector('[data-testid="result-row"]'), null);
    assert.match(app.get("case-insights").textContent!, /최신 공개 결과가 없습니다/);
    assert.equal(app.dom.window.document.querySelector('[data-testid="case-teach"]'), null);
    await act(async () => app.get<HTMLButtonElement>("case-filter-clear").click());
    assert.equal(app.dom.window.location.search, "?course_key=come2201&assignment_id=observer");
    assert.equal(app.dom.window.document.querySelector('[data-testid="case-insights"]'), null);
  } finally { await app.dispose(); }
});

test("React: pending feedback uses latest submissions, keeps the search and drops acknowledged rows on update", async () => {
  const row = { ...sampleResults.rows[0], state: "published", status_label: "결과 공개",
    instructor_guidance: { revision: 1, updated_at: sampleResults.server_time, acknowledged_at: null } };
  let acknowledged = false;
  const app = await mount("assignment_id=observer&student=SAMPLE-001&sort=student&page=2", url => {
    if (acknowledged && url.searchParams.has("version")) return Response.json({ error: { code: "result_set_changed" } }, { status: 409 });
    const filtered = url.searchParams.get("status") === "guidance_pending";
    const rows = filtered ? (acknowledged ? [] : [row]) : sampleResults.rows;
    return Response.json({ ...sampleResults, page: Number(url.searchParams.get("page")), rows, total: rows.length });
  }, { ...sampleBootstrap, capabilities: ["results.read", "results.guidance"] });
  const win = app.dom.window;
  try {
    const select = app.get<HTMLSelectElement>("status-select");
    assert.equal(select.querySelector('option[value="guidance_pending"]')?.textContent, "피드백 확인 대기");
    await app.select("status-select", "guidance_pending");
    assert.deepEqual(Object.fromEntries(app.requests.at(-1)!.searchParams), {
      assignment_id: "observer", status: "guidance_pending", student: "SAMPLE-001", sort: "student", page: "1", page_size: "20",
    });
    assert.equal(new URLSearchParams(win.location.search).get("status"), "guidance_pending");
    assert.match(app.get("filter-scope").textContent!, /피드백 확인 대기.*1건/);
    assert.match(win.document.getElementById(select.getAttribute("aria-describedby")!)!.textContent!, /최신 제출.*확인 응답.*읽었을 수 있습니다/);
    const legacy = win.document.querySelector<HTMLAnchorElement>('footer a[href*="legacy=1"]')!;
    assert.doesNotMatch(legacy.textContent!, /필터 해제/);
    assert.equal(new URL(legacy.href).searchParams.get("status"), "guidance_pending");
    assert.equal(new URL(legacy.href).searchParams.get("assignment_id"), "observer");

    acknowledged = true;
    await act(async () => app.get<HTMLButtonElement>("refresh-results").click());
    assert.equal(app.requests.at(-1)!.searchParams.get("version"), sampleResults.version);
    assert.ok(app.get("result-row"));
    await act(async () => app.get("update-notice").querySelector("button")!.click());
    assert.equal(app.requests.at(-1)!.searchParams.get("status"), "guidance_pending");
    assert.equal(app.requests.at(-1)!.searchParams.has("version"), false);
    assert.equal(win.document.querySelector('[data-testid="result-row"]'), null);
    assert.match(app.get("filter-scope").textContent!, /피드백 확인 대기.*0건/);
    await act(async () => app.get<HTMLButtonElement>("reset-filters").click());
    assert.equal(win.document.getElementById("guidance-scope"), null);
    assert.equal(win.location.search, "?course_key=come2201");
  } finally { await app.dispose(); }
});

test("React: a pending feedback bookmark on an older server needs explicit consent to show all statuses", async () => {
  const app = await mount("assignment_id=observer&student=SAMPLE-001&status=guidance_pending&page=2");
  try {
    assert.deepEqual(app.requests.map(url => url.pathname), ["/instructor/api/v1/bootstrap"]);
    assert.equal(app.dom.window.document.querySelector('[data-testid="result-row"]'), null);
    await act(async () => app.get("guidance-unavailable").querySelector("button")!.click());
    assert.equal(app.get("status-select").querySelector('option[value="guidance_pending"]'), null);
    assert.equal(app.dom.window.location.search, "?course_key=come2201&assignment_id=observer&student=SAMPLE-001");
    assert.equal(app.requests.at(-1)!.searchParams.get("status"), "all");
    assert.equal(app.requests.at(-1)!.searchParams.get("page"), "1");
  } finally { await app.dispose(); }
});


test("React: an owner acknowledgment refreshes feedback in place on page two without invalidating navigation", async () => {
  let acknowledged = false;
  const app = await mount("assignment_id=observer&student=SAMPLE-001&sort=student&page=2", url => {
    const row = { ...sampleResults.rows[0], state: "published", status_label: "결과 공개",
      submission_id: "bsub_guidance2", detail_url: "/courses/come2201/instructor/submissions/bsub_guidance2",
      instructor_guidance: { revision: 1, updated_at: sampleResults.server_time,
        acknowledged_at: acknowledged ? sampleResults.server_time : null } };
    return Response.json({ ...sampleResults, page: Number(url.searchParams.get("page")), total: 58, rows: [row],
      summary: { ...sampleResults.summary, scope: "assignment" },
      grading_progress: { assignment_id: "observer", submitted: 3, waiting: 1, running: 0, completed: 1,
        awaiting_publication: 1, oldest_pending_at: "2026-10-10T04:49:25Z" },
      guidance_version: (acknowledged ? "e" : "d").repeat(64) });
  }, { ...sampleBootstrap, capabilities: ["results.read", "results.guidance"] });
  try {
    assert.match(app.get("submission-guidance").textContent!, /피드백 확인 대기/);
    acknowledged = true;
    await act(async () => { app.dom.window.dispatchEvent(new app.dom.window.Event("online")); });
    assert.match(app.get("submission-guidance").textContent!, /피드백 · 학생 확인/);
    const latest = app.requests.at(-1)!.searchParams;
    assert.equal(latest.get("page"), "2");
    assert.equal(latest.get("version"), sampleResults.version);
    assert.equal(latest.get("student"), "SAMPLE-001");
    assert.equal(app.get<HTMLButtonElement>("previous-page").disabled, false);
    assert.equal(app.get<HTMLButtonElement>("next-page").disabled, false);
    const n = app.requests.length;
    await act(async () => { app.dom.window.dispatchEvent(new app.dom.window.Event("online")); });
    assert.equal(app.requests.length, n + 1);
    assert.equal(app.requests.at(-1)!.searchParams.get("progress_only"), "1");
    await act(async () => app.get<HTMLButtonElement>("next-page").click());
    assert.equal(app.requests.at(-1)!.searchParams.get("page"), "3");
  } finally { await app.dispose(); }
});
