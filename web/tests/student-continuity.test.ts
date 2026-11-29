import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {dirname, resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {JSDOM} from "jsdom";
import {act, createElement, type ComponentType} from "react";
import ts from "typescript";
import {ResumeBarrier, canResumePrivate, copyHandoffValue, usableClaim} from "../src/features/student/continuity.ts";
import type {Bootstrap} from "../src/features/student/model.ts";

const studentKey = "20260001", code = "SYNTHETIC-CLAIM", courseKey = "come2201";
const now = Date.parse("2026-10-30T03:00:00Z");
const stamp = (milliseconds: number) => new Date(now + milliseconds).toISOString();
const course = {course_key: courseKey, code: "COME2201", name: "소프트웨어 설계", section: "01", status: "matched", request_status: "matched", enrolled: true, eligible: true, can_withdraw: false};
const bootstrap = () => ({ok: true, result: {authenticated: true, csrf: "synthetic_csrf", expires_at: stamp(600000), server_time: stamp(0), student: {student_key: studentKey, verified: true}, api_base_url: "https://example.test:20000", courses: [{...course}]}});
const courseResult = () => ({ok: true, result: {student_key: studentKey, course, csrf: "synthetic_csrf", server_time: stamp(0), api_base_url: "https://example.test:20000", links: {assignments: `/courses/${courseKey}/assignments`}, overview: {assignments: [{assignment_id: "assignment_01", assignment_key: "week09", title: "Iterator 실습", opens_at: null, due_at: stamp(86400000), accepted_at: stamp(-86400000)}], latest: [], history: [], history_truncated: false, latest_truncated: false, assignments_truncated: false, limit: 100}}});
const homeResult = () => ({ok:true, result:{schema_version:1, student_key:studentKey, server_time:stamp(0), courses_truncated:false,
  courses:[{course_key:courseKey, overview:courseResult().result.overview}]}});
const materialResult = () => ({items:[{id:"mat_iterator",kind:"material",title:"Iterator 실습 안내",filename:"20260001.zip",format:"zip",size_bytes:120,
  updated_at:stamp(-3600000),opens_at:stamp(-3600000),closes_at:stamp(86400000),availability:"open",revision:1,file_revision:1,edition:1,
  instructions:"공개 예제로 실습을 확인하세요.",change_note:"",requested:false,download_path:`/student/api/course/${courseKey}/materials/mat_iterator/download`}],truncated:false});
const claimResult = (expiry = stamp(180000)) => ({ok: true, result: {student_key: studentKey, claim: {assignment_id: "assignment_01", title: "Iterator 실습", code, expires_at: expiry, api_url: "https://example.test:20000"}}});
const privacyResult = (decision = "unanswered", revision = 0) => ({ok: true, result: {student_key: studentKey, course_key: courseKey, decision, revision,
  updated_at: revision ? stamp(0) : null, research_allowed: decision === "granted", history: [],
  policy: Object.fromEntries(["version", "title", "purpose", "items", "retention", "choice", "withdrawal", "scope", "contact"].map(key => [key, `synthetic ${key}`]))}});

const privacyOverview = (decision = "unanswered", revision = 0) => ({ok:true, result:{student_key:studentKey, csrf:"synthetic_csrf", policy:privacyResult().result.policy, consents:[{...privacyResult(decision, revision).result, course_name:course.name}]}});

test("only the same unexpired identity and active enrollment can resume private context", () => {
  const value = bootstrap().result as Bootstrap;
  assert.equal(canResumePrivate(studentKey, value, courseKey, now), true);
  for (const changed of [
    {...value, student: {student_key: "20260002", verified: true}},
    {...value, student: {...value.student!, verified: false}},
    {...value, courses: [{...value.courses[0], enrolled: false}]},
    {...value, authenticated: false, student: null, expires_at: null},
    {...value, expires_at: stamp(-1)},
  ]) assert.equal(canResumePrivate(studentKey, changed, courseKey, now), false);
  const claim = claimResult().result.claim;
  assert.equal(usableClaim(claim, "assignment_01", now), true);
  assert.equal(usableClaim(claim, "assignment_02", now), false);
  assert.equal(usableClaim(claim, "assignment_01", now + 180000), false);
});

test("focus waits for outstanding mutations exactly once without replay", () => {
  const barrier = new ResumeBarrier(); barrier.begin(); barrier.begin();
  assert.equal(barrier.request(), false); assert.equal(barrier.request(), false);
  assert.equal(barrier.finish(), false); assert.equal(barrier.finish(), true);
  assert.equal(barrier.finish(), false); assert.equal(barrier.waiting, false);
});

test("copy reports manual fallback when the browser denies clipboard access", async () => {
  assert.equal(await copyHandoffValue(code), "manual");
  assert.equal(await copyHandoffValue(code, {writeText: async () => {throw new Error("denied");}}), "manual");
});

// Execute the actual component with React DOM. Only TSX/CSS loading is adapted for
// Node's test runner; requests, focus events, effects and form submissions are real.
function loadPortal(): ComponentType {
  const require = createRequire(import.meta.url), modules = new Map<string, {exports: unknown}>();
  function load(filename: string): unknown {
    if (modules.has(filename)) return modules.get(filename)!.exports;
    if (filename.endsWith(".css")) return {default: new Proxy({}, {get: (_object, key) => key}), __esModule: true};
    const module = {exports: {}}; modules.set(filename, module);
    const compiled = ts.transpileModule(readFileSync(filename, "utf8"), {compilerOptions: {jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true}}).outputText;
    new Function("require", "module", "exports", compiled)((specifier: string) => specifier.startsWith(".") ? load(resolve(dirname(filename), /\.(tsx?|css)$/.test(specifier) ? specifier : `${specifier}.ts`)) : require(specifier), module, module.exports);
    return module.exports;
  }
  return (load(fileURLToPath(new URL("../src/features/student/StudentPortal.tsx", import.meta.url))) as {StudentPortal: ComponentType}).StudentPortal;
}

type Handler = (url: string, options: RequestInit | undefined) => Promise<Response>;
async function mount(handler?: Handler, query = `?course_key=${courseKey}`) {
  const dom = new JSDOM("<!doctype html><div id='root'></div>", {url: `https://example.test/app/student${query}`, pretendToBeVisual: true});
  const originals = new Map<string, PropertyDescriptor | undefined>();
  const bind = (key: string, value: unknown) => {originals.set(key, Object.getOwnPropertyDescriptor(globalThis, key)); Object.defineProperty(globalThis, key, {configurable: true, writable: true, value});};
  let visible = true, focused = true;
  Object.defineProperty(dom.window.document, "visibilityState", {get: () => visible ? "visible" : "hidden"});
  dom.window.document.hasFocus = () => focused;
  const intervals = new Map<number, () => void>(); let timer = 0;
  for (const [key, value] of Object.entries({window: dom.window, document: dom.window.document, navigator: dom.window.navigator, HTMLElement: dom.window.HTMLElement, FormData: dom.window.FormData, IS_REACT_ACT_ENVIRONMENT: true, matchMedia: () => ({matches: false}), requestAnimationFrame: (callback: FrameRequestCallback) => {callback(0); return 1;}, setInterval: (callback: () => void) => {intervals.set(++timer, callback); return timer;}, clearInterval: (id: number) => intervals.delete(id)})) bind(key, value);
  const requests: {url: string; options?: RequestInit}[] = [];
  bind("fetch", async (url: string, options?: RequestInit) => {requests.push({url, options}); return handler ? handler(url, options) : Response.json(url.endsWith("/claims") ? claimResult() : url.endsWith("/bootstrap") ? bootstrap() : url === "/student/api/home" ? homeResult() : courseResult());});
  const {createRoot} = await import("react-dom/client");
  const root = createRoot(dom.window.document.getElementById("root")!);
  await act(async () => root.render(createElement(loadPortal())));
  async function settle() {await act(async () => {await new Promise(resolve => setTimeout(resolve, 0));});}
  const button = (label: string) => {const match = Array.from(dom.window.document.querySelectorAll("button")).find(node => node.textContent === label); assert.ok(match, `button ${label}`); return match;};
  return {
    document: dom.window.document, requests, button, settle,
    surface: () => dom.window.document.querySelector("[data-theme] > div") as HTMLElement,
    code: () => dom.window.document.querySelector('[aria-label="발급한 수령 코드"]'),
    async click(label: string) {
      const link = Array.from(dom.window.document.querySelectorAll("nav a")).find(node => node.textContent === label) as HTMLAnchorElement | undefined;
      await act(async () => (link || button(label)).click());
    },
    async leave() {await act(async () => {visible = false; focused = false; dom.window.dispatchEvent(new dom.window.Event("blur")); dom.window.document.dispatchEvent(new dom.window.Event("visibilitychange"));});},
    async return() {await act(async () => {visible = true; focused = true; dom.window.document.dispatchEvent(new dom.window.Event("visibilitychange")); dom.window.dispatchEvent(new dom.window.Event("focus"));});},
    async tick() {await act(async () => {for (const callback of Array.from(intervals.values())) callback();});},
    async dispose() {await act(async () => root.unmount()); dom.window.close(); for (const [key, descriptor] of originals) {if (descriptor) Object.defineProperty(globalThis, key, descriptor); else Reflect.deleteProperty(globalThis, key);}},
  };
}

test("React: IDE switch masks data, preserves the same valid code, and never automatically reissues", async () => {
  const app = await mount();
  try {
    await app.click("이 실습 연결 코드 발급"); assert.equal(app.code()?.textContent, code);
    assert.match(app.document.body.textContent!, /이전 수락일 수 있으므로/);
    await app.leave(); assert.equal(app.surface().hidden, true);
    await app.return(); assert.equal(app.surface().hidden, false); assert.equal(app.code()?.textContent, code);
    await app.click("발급한 코드 보기"); assert.equal(app.requests.filter(r => r.url.endsWith("/claims")).length, 1);
    await app.click("수령 코드 복사"); assert.match(app.document.body.textContent!, /자동 복사가 허용되지 않았습니다/);
    assert.equal(app.document.defaultView!.localStorage.length, 0); assert.equal(app.document.defaultView!.sessionStorage.length, 0);
  } finally {await app.dispose();}
});

test("React: my scores separates the current submission from earlier best and refreshes safely", async () => {
  let state = "queued", switched = false;
  const receipt = {assignment_id: "assignment_01", assignment_key: "week09", title: "Iterator 실습", submission_id: "submission_02", received_at: stamp(-60000), code_version: "a".repeat(64), score: 3, max_score: 10, published_at: null, version: 2, previous_best_id: "submission_01", previous_best_score: 9, previous_best_max_score: 10, previous_best_at: stamp(-86400000)};
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) {const body = bootstrap(); if (switched) body.result.student.student_key = "20260002"; return Response.json(body);}
    const body = courseResult(); if (switched) body.result.student_key = "20260002";
    const current = {...receipt, state, published_at: state === "published" ? stamp(0) : null};
    return Response.json({...body, result: {...body.result, overview: {...body.result.overview, latest: switched ? [] : [current], history: switched ? [] : [current]}}});
  });
  try {
    await app.click("내 점수");
    const summary = () => app.document.querySelector('[data-score-assignment="assignment_01"]')!;
    assert.match(app.document.defaultView!.location.search, /view=scores/);
    assert.match(summary().textContent!, /점수 미확정/); assert.match(summary().textContent!, /9 \/ 10점/);
    assert.doesNotMatch(summary().textContent!, /3 \/ 10점/);
    state = "graded"; await app.tick(); assert.doesNotMatch(summary().textContent!, /3 \/ 10점/);
    state = "published"; await app.tick(); assert.match(summary().textContent!, /3 \/ 10점/);
    assert.match(summary().textContent!, /9 \/ 10점/);
    assert.ok(app.document.getElementById("history-submission_02"));
    assert.equal(app.requests.filter(item => item.options?.method === "POST").length, 0);
    switched = true; await app.leave(); assert.equal(app.surface().hidden, true); await app.return();
    assert.doesNotMatch(app.document.body.textContent!, /9 \/ 10점/);
    assert.equal(app.document.defaultView!.localStorage.length, 0); assert.equal(app.document.defaultView!.sessionStorage.length, 0);
  } finally {await app.dispose();}
});

test("React: a mistyped activation code keeps the account form available and focuses the correction", async () => {
  const body = bootstrap();
  body.result.student.verified = false;
  body.result.courses = [];
  const message = "활성화 코드를 다시 입력하거나 교수자에게 새 코드를 요청하세요.";
  const app = await mount(async (url, options) => {
    if (url === "/student/api/activate") {
      const token = new URLSearchParams(String(options?.body)).get("token");
      if (token !== "correct") return Response.json({error:{code:"invalid_activation_code", message}}, {status:403});
      body.result.student.verified = true;
    }
    if (url === "/student/api/privacy") return Response.json(privacyOverview("declined", 1));
    return Response.json(body);
  }, "?view=account");
  try {
    const field = app.document.querySelector<HTMLInputElement>('input[name="token"]')!;
    const form = field.form!;
    field.value = "typo";
    await act(async () => form.requestSubmit());
    assert.equal(app.surface().hidden, false);
    assert.equal(app.document.defaultView!.location.search, "?view=account");
    assert.equal(app.document.activeElement, field);
    assert.equal(field.value, "");
    assert.equal(field.getAttribute("aria-invalid"), "true");
    const description = app.document.getElementById(field.getAttribute("aria-describedby")!);
    assert.equal(description?.textContent, message);

    field.value = "correct";
    await act(async () => form.requestSubmit());
    assert.equal(app.document.querySelector('input[name="token"]'), null);
    assert.match(app.document.querySelector("main")!.textContent!, /활성화 완료/);
    assert.equal(app.requests.filter(item => item.url.endsWith("/bootstrap")).length, 1);
    assert.equal(app.requests.filter(item => item.url.endsWith("/activate")).length, 2);
  } finally { await app.dispose(); }
});

test("React: an activation request rejected for CSRF still shields the account", async () => {
  const body = bootstrap();
  body.result.student.verified = false;
  body.result.courses = [];
  const app = await mount(async url => {
    if (url === "/student/api/activate") return Response.json({error:{code:"invalid_request", message:"화면을 새로 열어 주세요."}}, {status:403});
    if (url === "/student/api/privacy") return Response.json(privacyOverview("declined", 1));
    return Response.json(body);
  }, "?view=account");
  try {
    const field = app.document.querySelector<HTMLInputElement>('input[name="token"]')!;
    field.value = "code";
    await act(async () => field.form!.requestSubmit());
    assert.equal(app.surface().hidden, true);
    assert.equal(app.document.querySelector('input[name="token"]'), null);
  } finally { await app.dispose(); }
});

test("React: incorrect current password stays inline; a rejected session still shields the form", async () => {
  let revoked = false;
  const app = await mount(async url => {
    if (url.endsWith("/password")) return Response.json({error: {
      code: revoked ? "login_required" : "invalid_current_password", message: "현재 비밀번호를 다시 입력하세요.",
    }}, {status: revoked ? 401 : 403});
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    return Response.json(bootstrap());
  }, "?view=account");
  try {
    const field = app.document.querySelector<HTMLInputElement>('[name=current_password]')!;
    const form = field.form!;
    const next = form.querySelector<HTMLInputElement>('[name=new_password]')!;
    next.value = "synthetic new password";
    form.querySelector<HTMLInputElement>('[name=confirm_password]')!.value = next.value;
    field.value = "wrong current password";
    await act(async () => form.requestSubmit());
    assert.equal(app.surface().hidden, false);
    assert.equal(app.document.activeElement, field);
    assert.equal(field.value, "");
    assert.equal(next.value, "synthetic new password");
    assert.match(app.document.getElementById(field.getAttribute("aria-describedby")!)!.textContent!, /현재 비밀번호/);
    revoked = true;
    field.value = "another test phrase";
    await act(async () => form.requestSubmit());
    assert.equal(app.surface().hidden, true);
    assert.equal(app.document.querySelector('[name=current_password]'), null);
  } finally {await app.dispose();}
});

test("React: a lost claim response can be recovered from its card without automatic reissue", async () => {
  const ids: string[] = [];
  const app = await mount(async (url, options) => {
    if (url.endsWith("/claims")) {
      ids.push(new URLSearchParams(String(options?.body)).get("request_id")!);
      if (ids.length === 1) return new Response("temporarily unavailable", {status:503});
      return Response.json(claimResult());
    }
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    return Response.json(url.endsWith("/bootstrap") ? bootstrap() : courseResult());
  });
  try {
    await app.click("이 실습 연결 코드 발급");
    const card = app.document.querySelector('[data-assignment="assignment_01"]')!;
    assert.match(card.querySelector('[role=alert]')!.textContent!, /발급 결과를 확인하지 못했습니다/);
    assert.equal(app.button("수령 코드 발급 다시 확인").getAttribute("aria-label"), "Iterator 실습 · 수령 코드 발급 다시 확인");
    await app.tick();
    assert.equal(ids.length, 1);
    await app.click("수령 코드 발급 다시 확인");
    assert.match(ids[0], /^[0-9a-f]{32}$/);
    assert.deepEqual(ids, [ids[0], ids[0]]);
    assert.equal(app.code()?.textContent, code);
    assert.equal(card.querySelector('[role=alert]'), null);
  } finally {await app.dispose();}
});

test("React: learning actions retain the selected course across materials and scores", async () => {
  const app = await mount(async url => {
    if (url === "/student/api/privacy") return Response.json(privacyOverview("declined", 1));
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url === "/student/api/home") return Response.json(homeResult());
    const value = courseResult();
    return Response.json({...value,result:{...value.result,materials:materialResult()}});
  }, "");
  try {
    assert.match(app.document.body.textContent!, /지금 확인할 실습/);
    assert.equal(app.requests.filter(item=>item.url === "/student/api/home").length, 1);
    await app.click("자료 받기");
    assert.match(app.document.defaultView!.location.search, /course_key=come2201&view=materials/);
    assert.equal(app.document.querySelector('a[href="/courses/come2201/materials"]'), null);
    const material = app.document.querySelector('article[aria-label="Iterator 실습 안내 자료"]')!;
    assert.match(material.textContent!, /20260001.zip/);
    assert.match(material.textContent!, /120 B/);
    assert.equal(material.querySelector<HTMLButtonElement>('button[aria-label="Iterator 실습 안내 ZIP 다운로드"]')?.disabled, false);
    assert.doesNotMatch(app.document.body.textContent!, /공식 제출 이력/);
    await app.click("내 점수"); assert.match(app.document.defaultView!.location.search, /course_key=come2201&view=scores/);
    await app.click("정보 활용 설정"); assert.equal(app.document.defaultView!.location.search, "?view=privacy");
    await app.click("내 계정"); assert.match(app.document.body.textContent!, /새 회원 비밀번호 확인/);
    assert.equal(app.requests.filter(r => r.options?.method === "POST").length, 0);
  } finally {await app.dispose();}
});

test("React: a home task clears an earlier completed filter and focuses the chosen assignment", async () => {
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url === "/student/api/home") return Response.json(homeResult());
    if (url === "/student/api/privacy") return Response.json(privacyOverview("declined", 1));
    const value = courseResult();
    return Response.json({...value, result:{...value.result, assignment_scope:url.endsWith("/assignments/assignment_01") ? "assignment_01" : null}});
  });
  try {
    const filter = Array.from(app.document.querySelectorAll("select")).find(select=>select.querySelector('option[value="completed"]'))!;
    assert.ok(filter);
    await act(async()=>{filter.value="completed";filter.dispatchEvent(new app.document.defaultView!.Event("change",{bubbles:true}));});
    assert.equal(app.document.querySelector('[data-assignment="assignment_01"]'),null);
    await app.click("내 수업");
    const task = app.document.querySelector<HTMLButtonElement>('button[aria-label="Iterator 실습 · 실습 이어가기"]')!;
    assert.ok(task);
    await act(async()=>task.click());
    const assignment = app.document.querySelector<HTMLElement>('[data-assignment="assignment_01"]')!;
    assert.ok(assignment);
    assert.equal(app.document.activeElement,assignment);
    assert.match(app.document.defaultView!.location.search,/assignment=assignment_01/);
    const restored = Array.from(app.document.querySelectorAll("select")).find(select=>select.querySelector('option[value="completed"]'))!;
    assert.equal(restored.value,"all");
    assert.equal(app.requests.filter(item=>item.options?.method === "POST").length,0);
  } finally {await app.dispose();}
});

test("React: a late home response cannot cross logout and a different student's login", async () => {
  let current:string|null=studentKey, complete:(response:Response)=>void=()=>{};
  const identity=()=>{
    const value=bootstrap();
    return {...value,result:{...value.result,authenticated:current!==null,
      student:current ? {student_key:current,verified:true} : null,
      expires_at:current ? value.result.expires_at : null,
      csrf:current===studentKey ? "synthetic_csrf" : current ? "second_session_csrf" : "entry_csrf"}};
  };
  const app=await mount(async(url,options)=>{
    if(url==="/student/api/bootstrap") return Response.json(identity());
    if(url==="/student/api/logout") {
      assert.equal(new URLSearchParams(String(options?.body)).get("csrf"),"synthetic_csrf");
      current=null; return Response.json(identity());
    }
    if(url==="/student/api/login") {
      const fields=new URLSearchParams(String(options?.body));
      assert.equal(fields.get("csrf"),"entry_csrf");
      assert.equal(fields.get("student_key"),"20260002");
      current="20260002"; return Response.json(identity());
    }
    if(url==="/student/api/home") {
      if(current===studentKey) return new Promise<Response>(resolve=>{complete=resolve;});
      const value=homeResult();value.result.student_key="20260002";
      value.result.courses[0].overview.assignments[0].title="둘째 학생 전용 실습";
      return Response.json(value);
    }
    if(url==="/student/api/privacy") return Response.json({...privacyOverview(),result:{...privacyOverview().result,student_key:current,csrf:identity().result.csrf,consents:[]}});
    throw new Error(`Unexpected request ${url}`);
  },"");
  try {
    const first=app.requests.find(request=>request.url==="/student/api/home")!;
    assert.ok(first);
    assert.equal(app.document.body.textContent!.includes("Iterator 실습"),false);
    await app.click("로그아웃");
    assert.equal(first.options?.signal?.aborted,true);
    assert.equal(app.document.querySelector("main h1")?.textContent,"학생 로그인");
    const form=app.document.querySelector("form")!;
    form.querySelector<HTMLInputElement>('input[name="student_key"]')!.value="20260002";
    form.querySelector<HTMLInputElement>('input[name="password"]')!.value="654321";
    await act(async()=>form.requestSubmit());
    assert.match(app.document.body.textContent!,/둘째 학생 전용 실습/);
    await act(async()=>complete(Response.json(homeResult())));
    assert.match(app.document.body.textContent!,/둘째 학생 전용 실습/);
    assert.doesNotMatch(app.document.body.textContent!,/Iterator 실습|20260001/);
    assert.equal(app.requests.filter(request=>request.url==="/student/api/home").length,2);
    assert.equal(app.document.defaultView!.localStorage.length,0);
    assert.equal(app.document.defaultView!.sessionStorage.length,0);
  } finally {await app.dispose();}
});

test("React: optional consent is explicit, recorded, withdrawable and stale tabs cannot re-grant", async () => {
  let decision = "unanswered", revision = 0, conflict = false;
  const posts: URLSearchParams[] = [];
  const app = await mount(async (url, options) => {
    if (url.endsWith("/privacy")) {
      if (options?.method === "POST") {
        const values = new URLSearchParams(String(options.body)); posts.push(values);
        if (conflict) {decision = "declined"; revision++; return Response.json({ok: false, error: {code: "consent_conflict", message: "다른 화면에서 동의 상태가 변경되었습니다."}}, {status: 409});}
        assert.equal(values.get("csrf"), "synthetic_csrf"); assert.equal(values.has("student_key"), false);
        decision = values.get("decision")!; revision++;
      }
      return Response.json(url === "/student/api/privacy" ? privacyOverview(decision, revision) : privacyResult(decision, revision));
    }
    return Response.json(url.endsWith("/bootstrap") ? bootstrap() : courseResult());
  }, "?view=privacy");
  try {
    assert.equal(posts.length, 0); assert.match(app.document.body.textContent!, /아직 선택하지 않음/);
    await app.click("동의합니다"); assert.equal(posts.length, 1); assert.match(app.document.body.textContent!, /동의함/);
    await app.click("동의 철회"); assert.equal(posts.length, 2); assert.equal(posts[1].get("revision"), "1");
    assert.match(app.document.body.textContent!, /동의하지 않음/);
    conflict = true; await app.click("동의합니다"); assert.equal(posts.length, 3);
    assert.match(app.document.body.textContent!, /다른 화면에서 동의 상태가 변경/);
    assert.equal(Array.from(app.document.querySelectorAll("button")).some(node => node.textContent === "동의합니다"), false);
    await app.click("상태 새로고침"); assert.match(app.document.body.textContent!, /동의하지 않음/);
    assert.equal(posts.length, 3); assert.equal(app.document.defaultView!.localStorage.length, 0);
  } finally {await app.dispose();}
});

test("React: lost consent response clears stale choice and refresh never repeats the mutation", async () => {
  let decision = "unanswered", revision = 0, fail = false, posts = 0;
  const app = await mount(async (url, options) => {
    if (url.endsWith("/privacy")) {
      if (options?.method === "POST") {
        decision = new URLSearchParams(String(options.body)).get("decision")!; revision++; posts++;
        if (fail) return Response.json({ok: false, error: {code: "internal_error", message: "저장 결과를 확인하세요."}}, {status: 500});
      }
      return Response.json(url === "/student/api/privacy" ? privacyOverview(decision, revision) : privacyResult(decision, revision));
    }
    return Response.json(url.endsWith("/bootstrap") ? bootstrap() : courseResult());
  }, "?view=privacy");
  try {
    await app.click("동의합니다"); assert.match(app.document.body.textContent!, /정보 활용에 동의했습니다/);
    await app.click("상태 새로고침"); assert.doesNotMatch(app.document.body.textContent!, /정보 활용에 동의했습니다/);
    fail = true; await app.click("동의 철회");
    assert.equal(Array.from(app.document.querySelectorAll("button")).some(node => node.textContent === "동의합니다"), false);
    await app.click("상태 새로고침");
    assert.match(app.document.body.textContent!, /동의하지 않음/);
    assert.equal(posts, 2);
  } finally {await app.dispose();}
});

test("React: blur during claim POST does not abort it; focus revalidates after the result", async () => {
  let complete: (response: Response) => void = () => {};
  const app = await mount(async url => url.endsWith("/claims") ? new Promise<Response>(resolve => {complete = resolve;}) : Response.json(url.endsWith("/bootstrap") ? bootstrap() : courseResult()));
  try {
    await app.click("이 실습 연결 코드 발급"); const before = app.requests.length;
    await app.leave(); await app.return(); assert.equal(app.requests.length, before);
    assert.equal(app.requests.find(r => r.url.endsWith("/claims"))?.options?.signal?.aborted, false);
    assert.equal(app.surface().hidden, true);
    await act(async () => complete(Response.json(claimResult()))); await app.settle();
    assert.equal(app.code()?.textContent, code); assert.equal(app.surface().hidden, false);
    assert.equal(app.requests.filter(r => r.url.endsWith("/claims")).length, 1);
  } finally {await app.dispose();}
});

test("React: failed revalidation remains masked, then revoked membership clears the code", async () => {
  let mode = "normal";
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) {if (mode === "offline") throw new Error("offline"); const body = bootstrap(); if (mode === "revoked") body.result.courses[0].enrolled = false; return Response.json(body);}
    return Response.json(url.endsWith("/claims") ? claimResult() : courseResult());
  });
  try {
    await app.click("이 실습 연결 코드 발급"); mode = "offline"; await app.leave(); await app.return();
    assert.equal(app.surface().hidden, true); assert.match(app.document.body.textContent!, /로그인 상태를 다시 확인/);
    mode = "revoked"; await app.click("다시 확인"); assert.equal(app.surface().hidden, false); assert.equal(app.code(), null);
    assert.match(app.document.body.textContent!, /이 수업을 아직 이용할 수 없습니다/);
  } finally {await app.dispose();}
});

test("React: another account and an expired code never inherit the previous handoff", async () => {
  let switched = false;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) {const body = bootstrap(); if (switched) body.result.student.student_key = "20260002"; return Response.json(body);}
    if (url.endsWith("/claims")) return Response.json(claimResult(stamp(-1000)));
    const body = courseResult(); if (switched) body.result.student_key = "20260002"; return Response.json(body);
  });
  try {
    await app.click("이 실습 연결 코드 발급"); assert.equal(app.code(), null); assert.match(app.document.body.textContent!, /수령 코드가 만료되었습니다/);
    switched = true; await app.leave(); await app.return(); assert.equal(app.code(), null);
    assert.match(app.document.body.textContent!, /20260002/); assert.doesNotMatch(app.document.body.textContent!, /20260001/);
  } finally {await app.dispose();}
});

test("React: server revocation and logout discard the previous account's valid code", async () => {
  let mode = "normal";
  const anonymous = () => ({...bootstrap(), result: {...bootstrap().result, authenticated: false, student: null, expires_at: null}});
  const app = await mount(async url => {
    if (url.endsWith("/logout")) {mode = "anonymous"; return Response.json(anonymous());}
    if (url.endsWith("/bootstrap")) {
      if (mode === "revoked") return Response.json({ok: false, error: {code: "login_required", message: "다시 로그인하세요."}}, {status: 403});
      return Response.json(mode === "anonymous" ? anonymous() : bootstrap());
    }
    return Response.json(url.endsWith("/claims") ? claimResult() : courseResult());
  });
  try {
    await app.click("이 실습 연결 코드 발급"); mode = "revoked"; await app.leave(); await app.return();
    assert.equal(app.code(), null); assert.equal(app.surface().hidden, true);
    mode = "normal"; await app.click("다시 확인"); assert.equal(app.code(), null);
    await app.click("이 실습 연결 코드 발급"); assert.equal(app.code()?.textContent, code);
    await app.click("로그아웃"); assert.equal(app.code(), null); assert.match(app.document.body.textContent!, /학생 로그인/);
  } finally {await app.dispose();}
});

test("React: a failed login keeps the student number and course but clears the password", async () => {
  const anonymous = {...bootstrap(), result: {...bootstrap().result, authenticated: false, student: null, expires_at: null}};
  const app = await mount(async url => url.endsWith("/login") ? Response.json({ok: false, error: {code: "login_denied", message: "학번과 비밀번호를 확인하세요."}}, {status: 401}) : Response.json(anonymous));
  try {
    const student = app.document.querySelector<HTMLInputElement>('input[name="student_key"]')!, password = app.document.querySelector<HTMLInputElement>('input[name="password"]')!;
    student.value = studentKey; password.value = "synthetic-password";
    await act(async () => student.form!.dispatchEvent(new app.document.defaultView!.Event("submit", {bubbles: true, cancelable: true})));
    assert.equal(student.value, studentKey); assert.equal(password.value, "");
    assert.equal(app.document.defaultView!.location.search, `?course_key=${courseKey}`);
    assert.match(app.document.body.textContent!, /학번과 비밀번호를 확인하세요/);
  } finally {await app.dispose();}
});

test("React: a valid code from another account is removed on return", async () => {
  let switched = false;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) {const body = bootstrap(); if (switched) body.result.student.student_key = "20260002"; return Response.json(body);}
    if (url.endsWith("/claims")) return Response.json(claimResult());
    const body = courseResult(); if (switched) body.result.student_key = "20260002"; return Response.json(body);
  });
  try {
    await app.click("이 실습 연결 코드 발급"); assert.equal(app.code()?.textContent, code);
    switched = true; await app.leave(); await app.return(); assert.equal(app.code(), null);
    assert.doesNotMatch(app.document.body.textContent!, /20260001/);
  } finally {await app.dispose();}
});

test("React: a late claim after navigation cannot restore a discarded code", async () => {
  let complete: (response: Response) => void = () => {};
  const app = await mount(async url => url.endsWith("/claims") ? new Promise<Response>(resolve => {complete = resolve;}) : Response.json(url.endsWith("/bootstrap") ? bootstrap() : url === "/student/api/home" ? homeResult() : courseResult()));
  try {
    await app.click("이 실습 연결 코드 발급"); await app.click("내 수업");
    await act(async () => complete(Response.json(claimResult()))); assert.equal(app.code(), null);
    assert.match(app.document.body.textContent!, /지금 확인할 실습/);
  } finally {await app.dispose();}
});

test("React: stale enrollment plus denied course does not enter an automatic retry loop", async () => {
  let restored = false;
  const app = await mount(async url => url.endsWith("/bootstrap") ? Response.json(bootstrap()) : restored ? Response.json(courseResult()) : Response.json({ok: false, error: {code: "course_denied", message: "수강 상태를 확인하세요."}}, {status: 403}));
  try {
    await app.settle();
    assert.equal(app.requests.filter(request => !request.url.endsWith("/student/api/privacy")).length, 2); assert.equal(app.surface().hidden, true);
    assert.match(app.document.body.textContent!, /로그인 상태를 다시 확인/);
    restored = true; await app.click("다시 확인"); assert.equal(app.surface().hidden, false);
    assert.match(app.document.body.textContent!, /Iterator 실습/);
  } finally {await app.dispose();}
});

test("React: logout clears private data before an unknown result and only explicit retry completes it", async () => {
  let rejectLogout: (error: Error) => void = () => {}, attempts = 0;
  const anonymous = () => ({...bootstrap(), result: {...bootstrap().result, authenticated: false, student: null, expires_at: null}});
  const app = await mount(async url => {
    if (url.endsWith("/logout")) {attempts++; return attempts === 1 ? new Promise<Response>((_resolve, reject) => {rejectLogout = reject;}) : Response.json(anonymous());}
    return Response.json(url.endsWith("/bootstrap") ? bootstrap() : url.endsWith("/claims") ? claimResult() : courseResult());
  });
  try {
    await app.click("이 실습 연결 코드 발급"); await app.click("로그아웃");
    assert.equal(app.code(), null); assert.equal(app.surface().hidden, true); assert.doesNotMatch(app.document.body.textContent!, /20260001/);
    await act(async () => rejectLogout(new Error("connection lost")));
    assert.equal(app.surface().hidden, true); assert.match(app.document.body.textContent!, /로그아웃 완료를 확인하지 못했습니다/);
    await app.leave(); await app.return(); assert.equal(app.surface().hidden, true); assert.equal(attempts, 1);
    assert.doesNotMatch(app.document.body.textContent!, /20260001/);
    await app.click("로그아웃 다시 시도"); assert.equal(app.surface().hidden, false); assert.match(app.document.body.textContent!, /학생 로그인/);
    assert.equal(attempts, 2);
  } finally {await app.dispose();}
});

test("React: logout rejection cannot revive a student and confirmed server logout returns to login", async () => {
  let ended = false;
  const app = await mount(async url => {
    if (url.endsWith("/logout")) {ended = true; return Response.json({ok: false, error: {code: "login_required", message: "로그인이 필요합니다."}}, {status: 401});}
    if (url.endsWith("/bootstrap")) return Response.json(ended ? {...bootstrap(), result: {...bootstrap().result, authenticated: false, student: null, expires_at: null}} : bootstrap());
    return Response.json(url.endsWith("/claims") ? claimResult() : courseResult());
  });
  try {
    await app.click("이 실습 연결 코드 발급"); await app.click("로그아웃");
    assert.equal(app.code(), null); assert.equal(app.surface().hidden, true);
    await app.click("다시 확인"); assert.equal(app.surface().hidden, false); assert.match(app.document.body.textContent!, /학생 로그인/);
  } finally {await app.dispose();}
});

test("React: authenticated action authorization and malformed responses fail closed", async () => {
  for (const status of [401, 403, 200]) {
    const pending = () => {const value = bootstrap(); value.result.courses[0] = {...value.result.courses[0], enrolled: false, status: "pending", request_status: "pending", can_withdraw: true}; return value;};
    const app = await mount(async url => url.endsWith("/withdraw") ? Response.json(status === 200 ? {ok: true, result: {bad: true}} : {ok: false, error: {code: "login_required", message: "다시 확인하세요."}}, {status}) : Response.json(pending()), "");
    try {
      await app.click("신청 취소"); assert.equal(app.surface().hidden, true); assert.doesNotMatch(app.document.body.textContent!, /20260001/);
      await app.click("다시 확인"); assert.equal(app.surface().hidden, false); assert.equal(app.button("신청 취소").disabled, false);
    } finally {await app.dispose();}
  }
});

test("React: enrollment refresh during POST waits for completion and never leaves busy stuck", async () => {
  let complete: (response: Response) => void = () => {};
  const pending = () => {const value = bootstrap(); value.result.courses[0] = {...value.result.courses[0], enrolled: false, status: "pending", request_status: "pending", can_withdraw: true}; return value;};
  const app = await mount(async url => url.endsWith("/withdraw") ? new Promise<Response>(resolve => {complete = resolve;}) : Response.json(pending()), "");
  try {
    await app.click("신청 취소"); await app.click("내 수업"); const count = app.requests.length;
    await app.click("명단 연결 다시 확인"); assert.equal(app.requests.length, count);
    assert.equal(app.requests.find(r => r.url.endsWith("/withdraw"))?.options?.signal?.aborted, false);
    await act(async () => complete(Response.json(pending())));
    assert.equal(app.button("신청 취소").disabled, false); assert.equal(app.button("로그아웃").disabled, false);
    assert.equal(app.requests.filter(r => r.url.endsWith("/withdraw")).length, 1);
    assert.equal(app.requests.filter(r => r.url.endsWith("/bootstrap")).length, 2);
  } finally {await app.dispose();}
});

test("React: teacher gradebook shows own values, escapes text, and removes withdrawn publication", async () => {
  let published = true;
  const result = () => ({...courseResult(), result:{...courseResult().result, gradebook:published ? {
    publication_id:"gbook_term",title:"학기 성적",published_at:stamp(0),version:1,
    items:[{key:"mid",label:"중간고사",value:0},{key:"final",label:"기말고사",value:null},{key:"attendance",label:"출석",value:9.5},{key:"note",label:"평가 의견",value:"<img src=x onerror=alert(1)>"}]
  } : null}});
  const app = await mount(async url => Response.json(url.endsWith("/bootstrap") ? bootstrap() : url.endsWith("/privacy") ? privacyOverview("declined", 1) : result()), `?course_key=${courseKey}&view=scores`);
  try {
    assert.equal(app.document.querySelector('[data-gradebook-item]'), null);
    await app.click("시험·출석 성적");
    assert.equal(app.document.querySelector('[data-gradebook-item="mid"] dd')?.textContent, "0");
    assert.equal(app.document.querySelector('[data-gradebook-item="final"] dd')?.textContent, "미입력");
    assert.equal(app.document.querySelector('[data-gradebook-item="attendance"] dd')?.textContent, "9.5");
    assert.equal(app.document.querySelector('[data-gradebook-item="note"] img'), null);
    await app.leave(); assert.equal(app.surface().hidden, true);
    published = false; await app.return();
    assert.equal(app.surface().hidden, false);
    assert.equal(app.document.querySelector('[data-gradebook-item]'), null);
    assert.match(app.document.body.textContent!, /아직 공개된 성적표가 없습니다/);
  } finally {await app.dispose();}
});
