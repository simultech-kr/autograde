import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";
import { act, createElement, type ComponentType } from "react";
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
  return (load(resolve(sourceRoot, "features/results/InstructorDashboard.tsx")) as { InstructorDashboard: ComponentType }).InstructorDashboard;
}

async function mount(query = "", respondToResults?: (url: URL) => Response, bootstrap = sampleBootstrap) {
  const dom = new JSDOM("<!doctype html><div id='root'></div>", { url: "https://example.test/app?course_key=come2201" + (query ? "&" + query : ""), pretendToBeVisual: true });
  const originals = new Map<string, PropertyDescriptor | undefined>();
  const bind = (key: string, value: unknown) => { originals.set(key, Object.getOwnPropertyDescriptor(globalThis, key)); Object.defineProperty(globalThis, key, { configurable: true, writable: true, value }); };
  Object.defineProperty(dom.window.document, "visibilityState", { value: "visible" });
  dom.window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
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
      rows: [sampleResults.rows[pending ? 1 : 0]], total: 1 });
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
    await act(async () => app.get<HTMLButtonElement>("show-pending").click());
    const query = app.requests.at(-1)!.searchParams;
    assert.equal(query.get("status"), "pending");
    assert.equal(query.get("page"), "1");
    assert.equal(query.get("assignment_id"), "observer");
    assert.equal(query.get("sort"), "student");
    assert.ok(!query.has("student") && !query.has("version"));
    assert.equal(app.get<HTMLInputElement>("student-search").value, "");
    assert.match(app.get("result-row").textContent!, /SAMPLE-002/);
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

test("React: mobile instructor menu identifies the current screen and Escape restores summary focus", async () => {
  const app = await mount();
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
    assert.equal(app.get("result-row").querySelector("a:not([download])")?.getAttribute("href"), detail + suffix);
    assert.equal(app.get("submission-download").getAttribute("href"), detail + "/download.zip");
  };
  try {
    check("");
    await act(async () => app.get<HTMLButtonElement>("case-failed-2").click());
    check("#review-case-2");
    await act(async () => app.get<HTMLButtonElement>("case-blocked-1").click());
    check("#review-case-1");
    await act(async () => app.get<HTMLButtonElement>("case-precheck").click());
    check("");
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
