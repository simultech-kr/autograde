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
import {StudentContractError, type Bootstrap} from "../src/features/student/model.ts";
import {fetchPracticeZip} from "../src/features/student/workbench.ts";
import type {PracticePackage} from "../src/features/student/practicePackage.ts";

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

// Execute the actual component with React DOM. Requests, focus events, effects
// and form submissions are real. Only the editor flow can supply an inert lab
// fixture after fetch. The package verifier has separate byte-level tests.
function loadPortal(lab?: PracticePackage): ComponentType {
  const require = createRequire(import.meta.url), modules = new Map<string, {exports: unknown}>();
  function load(filename: string): unknown {
    if (modules.has(filename)) return modules.get(filename)!.exports;
    if (lab && filename.endsWith("practicePackage.ts")) return {decodePracticePackage:async () => lab};
    if (filename.endsWith(".css")) return {default: new Proxy({}, {get: (_object, key) => key}), __esModule: true};
    const module = {exports: {}}; modules.set(filename, module);
    const compiled = ts.transpileModule(readFileSync(filename, "utf8"), {compilerOptions: {jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true}}).outputText;
    new Function("require", "module", "exports", compiled)((specifier: string) => specifier.startsWith(".") ? load(resolve(dirname(filename), /\.(tsx?|css)$/.test(specifier) ? specifier : `${specifier}.ts`)) : require(specifier), module, module.exports);
    return module.exports;
  }
  return (load(fileURLToPath(new URL("../src/features/student/StudentPortal.tsx", import.meta.url))) as {StudentPortal: ComponentType}).StudentPortal;
}

type Handler = (url: string, options: RequestInit | undefined) => Promise<Response>;
async function mount(handler?: Handler, query = `?course_key=${courseKey}`, lab?: PracticePackage) {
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
  await act(async () => root.render(createElement(loadPortal(lab))));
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

// One stored Autograde-Python-Lab.html file containing <p>test</p>.
const practiceBytes = Buffer.from("UEsDBBQAAAAAAAAAIQA+EY9OCwAAAAsAAAAZAAAAQXV0b2dyYWRlLVB5dGhvbi1MYWIuaHRtbDxwPnRlc3Q8L3A+UEsBAhQDFAAAAAAAAAAhAD4Rj04LAAAACwAAABkAAAAAAAAAAAAAAIABAAAAAEF1dG9ncmFkZS1QeXRob24tTGFiLmh0bWxQSwUGAAAAAAEAAQBHAAAAQgAAAAAA", "base64");
const practicePath = `/student/api/course/${courseKey}/assignments/assignment_01/practice.zip`;
const practiceHeaders = {"Content-Type":"application/zip"};
const practiceCourse = () => {
  const {result} = courseResult();
  const row = {...result.overview.assignments[0], environment_package:"python-3.12", practice_zip:true,
    title:"신호 / 측정", title_context:"오전 수업"};
  return {ok:true, result:{...result, overview:{...result.overview, assignments:[row]}}};
};

test("React: a score card opens the exact unsubmitted browser exercise without a claim or submission", async () => {
  const app=await mount(async url=>{
    if(url.endsWith("/bootstrap")) return Response.json(bootstrap());
    const {result}=practiceCourse();
    const row={...result.overview.assignments[0],accepted_at:null,web_submission_revision:"a".repeat(64),has_submission:false};
    return Response.json({ok:true,result:{...result,assignment_scope:url.endsWith("/assignment_01")?"assignment_01":null,
      overview:{...result.overview,assignments:[row]}}});
  },`?course_key=${courseKey}&view=scores`);
  try {
    const card=app.document.querySelector('[data-score-assignment="assignment_01"]')!;
    assert.match(card.textContent!,/브라우저에서 실습/);
    const link=card.querySelector<HTMLAnchorElement>('[data-testid="score-open-assignment"]')!;
    assert.equal(link.getAttribute("href"),`/app/student?course_key=${courseKey}&assignment=assignment_01`);
    await act(async()=>link.click());
    const task=app.document.querySelector('[data-assignment="assignment_01"]')!;
    assert.ok(task.querySelector('[data-testid="practice-open"]'));
    assert.match(task.textContent!,/제출 전 확인하기/);
    assert.equal(app.requests.some(r=>r.options?.method==="POST"),false);
  } finally { await app.dispose(); }
});

test("React: a truncated course links to an exact result instead of recommending another submission", async () => {
  const app=await mount(async url=>{
    if(url.endsWith("/bootstrap")) return Response.json(bootstrap());
    const {result}=practiceCourse(), scoped=url.endsWith("/assignment_01");
    const row={...result.overview.assignments[0],web_submission_revision:"a".repeat(64),has_submission:true};
    const latest={assignment_id:"assignment_01",assignment_key:"week09",title:row.title,submission_id:"bsub_01",received_at:stamp(-10000),
      state:"published",score:9,max_score:10,published_at:stamp(-8000),version:1,code_version:"a".repeat(64)};
    return Response.json({ok:true,result:{...result,assignment_scope:scoped?"assignment_01":null,
      overview:{...result.overview,assignments:[row],latest:scoped?[latest]:[],latest_truncated:!scoped}}});
  });
  try {
    const card=app.document.querySelector('[data-assignment="assignment_01"]')!;
    assert.match(card.textContent!,/제출 기록 추가 확인 필요/);
    assert.doesNotMatch(card.textContent!,/실습 순서|여기에서 코드를 작성/);
    const link=card.querySelector<HTMLAnchorElement>('a[href*="view=scores"]')!;
    assert.equal(link.textContent,"이 과제 제출 기록 확인");
    await act(async()=>link.click());
    const score=app.document.querySelector('[data-score-assignment="assignment_01"]')!;
    assert.match(score.textContent!,/9\s*\/\s*10/);
    assert.ok(!score.querySelector('[data-testid="score-open-assignment"]'));
    assert.equal(app.requests.some(r=>r.options?.method==="POST"),false);
  } finally { await app.dispose(); }
});

test("practice ZIP requires a scoped POST, a complete binary response and strictly less than 16 MiB", async () => {
  const signal = new AbortController().signal;
  const read = (response:Response) => fetchPracticeZip(courseKey, "assignment_01", "proof", signal, async () => response);
  const headers = practiceHeaders;
  for (const response of [
    Response.json({ok:true}), new Response("login", {headers}), new Response(practiceBytes.subarray(0,-1), {headers}),
    new Response(practiceBytes, {headers:{...headers, "Content-Length":"99"}}),
    new Response(practiceBytes, {headers:{...headers, "Content-Length":String(16*1024*1024)}}),
    new Response(new Uint8Array(16*1024*1024), {headers}),
  ]) await assert.rejects(read(response), StudentContractError);
  for (const [status, text] of [[401,/로그인이 만료/],[403,/수강 권한/],[404,/더 이상/],[409,/내용이 바뀌/],[429,/잠시 후/],[503,/잠시 후/]] as const) {
    await assert.rejects(read(new Response("private diagnostic", {status})), text);
  }
  let called = false;
  const fetcher = async () => {called = true; return new Response(practiceBytes, {headers});};
  for (const [course, id] of [["../","a"],[courseKey,"../path"],[courseKey,"a?b"],[courseKey,"/other"]]) {
    await assert.rejects(fetchPracticeZip(course,id,"proof",signal,fetcher), StudentContractError);
  }
  await assert.rejects(fetchPracticeZip(courseKey,"assignment_01","proof",AbortSignal.abort(),fetcher));
  assert.equal(called,false);
});

test("React: only open, enabled Python assignments offer practice, including accepted and submitted work", async () => {
  let status = 503;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url === practicePath) return new Response(practiceBytes, {status, headers:practiceHeaders});
    const {result} = practiceCourse(), row = result.overview.assignments[0];
    const assignments = [row, {...row,assignment_id:"submitted",has_submission:true},
      {...row,assignment_id:"closed",due_at:stamp(-1000)}, {...row,assignment_id:"scheduled",opens_at:stamp(10000)},
      {...row,assignment_id:"disabled",practice_zip:false}, {...row,assignment_id:"old",practice_zip:undefined},
      {...row,assignment_id:"not_python",environment_package:undefined}];
    return Response.json({ok:true,result:{...result,overview:{...result.overview,assignments}}});
  });
  const saved:string[] = [];
  app.document.defaultView!.HTMLAnchorElement.prototype.click = function() {saved.push(this.download);};
  try {
    const buttons = app.document.querySelectorAll('[data-testid="practice-download"]');
    assert.deepEqual(Array.from(buttons, el => el.closest("article")!.dataset.assignment), ["assignment_01","submitted"]);
    assert.match(buttons[0].getAttribute("aria-label")!, /신호.*오전 수업.*연습 ZIP 받기/);
    assert.match(buttons[0].parentElement!.textContent!, /설치 없이.*Chrome.*HTML.*main.py.*공식 제출/);
    assert.equal(app.requests.some(r=>r.url.endsWith("practice.zip")),false);
    await app.click("연습 ZIP 받기");
    assert.match(buttons[0].parentElement!.textContent!,/잠시 후/);
    assert.equal(saved.length,0);
    status=200;
    await app.click("연습 ZIP 받기");
    assert.deepEqual(saved,["Autograde-신호 _ 측정-연습.zip"]);
    assert.match(buttons[0].parentElement!.textContent!, /다운로드 목록/);
    const posts = app.requests.filter(r=>r.options?.method==="POST");
    assert.equal(posts.length,2);
    for (const {url,options} of posts) {
      assert.equal(url,practicePath);
      assert.equal(options?.credentials,"same-origin"); assert.equal(options?.mode,"same-origin");
      assert.equal(options?.redirect,"error"); assert.equal(options?.cache,"no-store");
      assert.equal(options?.body,"csrf=synthetic_csrf");
    }
    assert.equal(app.code(),null);
  } finally {await app.dispose();}
});

test("React: a linked Python practice download is cancelled on leaving and cannot resume for another student", async () => {
  let response!: (value:Response) => void, changed=false;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) {
      const body = bootstrap();
      if (changed) body.result.student.student_key="20260002";
      return Response.json(body);
    }
    if (url === practicePath) return new Promise<Response>(resolve=>{response=resolve;});
    const {result} = practiceCourse();
    return Response.json({ok:true,result:{...result,assignment_scope:"assignment_01",student_key:changed?"20260002":studentKey}});
  }, `?course_key=${courseKey}&assignment=assignment_01`);
  let saved=false;
  app.document.defaultView!.HTMLAnchorElement.prototype.click = function() {saved=true;};
  try {
    await app.click("연습 ZIP 받기");
    assert.ok(app.button("연습 ZIP 받는 중…").disabled);
    const request=app.requests.find(row=>row.url===practicePath)!;
    await app.leave();
    assert.ok(request.options?.signal?.aborted);
    changed=true;
    await app.return();
    await act(async()=>{response(new Response(practiceBytes, {headers:practiceHeaders}));});
    assert.equal(saved,false);
    assert.equal(app.requests.filter(row=>row.url===practicePath).length,1);
    assert.equal(app.requests.some(row=>row.url.endsWith("/claims")),false);
  } finally {await app.dispose();}
});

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

test("React: best links and historical feedback use exact attempts on both course and focused score pages", async () => {
  const assignment_id = "assignment_01", published_at = stamp(-10000);
  const rows = [10,8,6,7].map((score, index) => ({
    assignment_id, assignment_key:"week09", title:"Iterator 실습", submission_id:"bsub_" + (index + 1),
    received_at:stamp(-60000 + index), code_version:String(index).repeat(64), state:"published", score,
    max_score:10, published_at, version:index + 1, feedback_policy:["details_allowed","score_only",null,"details_allowed"][index],
  }));
  const current = {...rows[3], previous_best_id:rows[0].submission_id, previous_best_score:10, previous_best_max_score:10,
    previous_best_at:rows[0].received_at};
  for (const focused of [false,true]) {
    const details: string[] = [];
    let status = 404;
    const app = await mount(async url => {
      if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
      if (url.includes("/submissions/")) {
        details.push(url);
        if (status !== 200) return Response.json({error:{message:"private diagnostic"}}, {status});
        return Response.json({ok:true,result:{student_key:studentKey, course_key:courseKey, assignment_id, submission_id:"bsub_1",
          feedback_available:true, result:{submission_id:"bsub_1", source_sha256:rows[0].code_version, state:"published", published_at, score:10, max_score:10,
            rubric:{case_4:{score:10,max_score:10,feedback:"첫 버전 피드백"}}, diagnostics:[]}}});
      }
      const {result} = courseResult();
      return Response.json({ok:true,result:{...result,assignment_scope:focused ? assignment_id : null,
        overview:{...result.overview,latest:[current],history:rows.toReversed()}}});
    }, `?course_key=${courseKey}&view=scores${focused ? "&assignment=" + assignment_id : ""}`);
    try {
      const card=app.document.querySelector('[data-score-assignment="assignment_01"]')!;
      assert.match(card.querySelector('[data-score-change]')!.textContent!,/직전 버전 3 대비 \+1점/);
      const best = card.querySelector<HTMLAnchorElement>('a[data-previous-best]')!;
      assert.equal(best.hash,"#history-bsub_1");
      const first = app.document.querySelector<HTMLDetailsElement>(best.hash)!;
      assert.equal(first.open,false);
      await act(async()=>best.click());
      assert.ok(first.open && first.parentElement!.closest("details")?.open);
      assert.match(app.document.querySelector("#history-bsub_2")!.textContent!,/총점만 공개/);
      assert.match(app.document.querySelector("#history-bsub_3")!.textContent!,/공개 여부를 확인할 수 없습니다/);
      assert.equal(app.document.querySelector("#history-bsub_2 button, #history-bsub_3 button"),null);
      assert.equal(app.document.querySelectorAll('[id="feedback-bsub_4"]').length,1);
      assert.equal(app.document.querySelectorAll('[id="history-feedback-bsub_4"]').length,1);
      assert.equal(details.length,0);
      const open=first.querySelector<HTMLButtonElement>('button[aria-controls="history-feedback-bsub_1"]')!;
      await act(async()=>open.click());
      assert.match(first.textContent!,/이 버전의 결과를 볼 수 없습니다/);
      assert.doesNotMatch(first.textContent!,/private diagnostic/);
      status=200;
      await app.click("상세 결과 다시 확인");
      assert.match(first.textContent!,/평가 항목 4/);
      assert.match(first.textContent!,/첫 버전 피드백/);
      assert.doesNotMatch(card.textContent!,/첫 버전 피드백/);
      assert.deepEqual(details, Array(2).fill(`/student/api/course/${courseKey}/submissions/bsub_1`));
      status=401;
      await act(async()=>app.document.querySelector<HTMLButtonElement>('button[aria-controls="history-feedback-bsub_4"]')!.click());
      assert.ok(app.surface().hidden);
      assert.doesNotMatch(app.document.body.textContent!,/첫 버전 피드백|private diagnostic/);
    } finally {await app.dispose();}
  }
});

test("React: a reopened assignment score follows a recent IDE submission through publication with one read per tick", async () => {
  const scoped = `/student/api/course/${courseKey}/assignments/assignment_01`;
  let state = "running", visible = false, reads = 0;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    assert.equal(url, scoped);
    reads++;
    const {result} = courseResult();
    const attempt = {assignment_id:"assignment_01", assignment_key:"week09", title:"Iterator 실습",
      submission_id:"bsub_ide", received_at:stamp(-20000), code_version:"a".repeat(64), version:1,
      state, score:visible ? 7 : null, max_score:visible ? 10 : null, published_at:visible ? stamp(0) : null};
    return Response.json({ok:true, result:{...result, assignment_scope:attempt.assignment_id,
      overview:{...result.overview, latest:[attempt], history:[attempt]}}});
  }, `?course_key=${courseKey}&view=scores&assignment=assignment_01`);
  try {
    assert.equal(reads, 1);
    assert.equal(app.document.querySelector("[data-web-receipt]"), null);
    assert.match(app.document.body.textContent!, /3초마다 자동 갱신/);
    for (const phase of ["graded", "published"]) {
      const before: number = reads;
      state = phase;
      await app.tick();
      assert.equal(reads, before + 1);
      assert.match(app.document.body.textContent!, /3초마다 자동 갱신/);
      assert.doesNotMatch(app.document.body.textContent!, /7 \/ 10점/);
    }
    visible = true;
    await app.tick();
    assert.match(app.document.body.textContent!, /7 \/ 10점/);
    assert.match(app.document.body.textContent!, /15초마다 자동 갱신/);
    assert.ok(app.requests.every(request => request.options?.method === "GET"));
  } finally {await app.dispose();}
});

test("React: course and scores share one official receipt, slow reads survive automatic ticks, and reconnect does not resubmit", async () => {
  const receipt = {assignment_id:"assignment_01", assignment_key:"week09", title:"실습", submission_id:"sub_two", received_at:stamp(-38000), code_version:"a".repeat(64), score:8, max_score:10, published_at:null, version:2, previous_best_id:"sub_one", previous_best_score:9, previous_best_max_score:10, previous_best_at:stamp(-86400000)};
  const result = (state:string) => {
    const {result:course} = courseResult();
    course.overview.assignments[0].due_at = stamp(-18000);
    const latest = [{...receipt,state,published_at:state === "published" ? stamp(0) : null}];
    return Response.json({ok:true,result:{...course,overview:{...course.overview,latest,history:latest}}});
  };
  let mode = "queued";
  let finish!: (value:Response) => void;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    if (mode === "hold") return new Promise<Response>(resolve => { finish = resolve; });
    if (mode === "offline") throw new Error("server offline");
    return result(mode);
  });
  try {
    const readCount = () => app.requests.filter(item => item.url === "/student/api/course/" + courseKey).length;
    const receiptText = app.document.querySelector('[data-assignment] .pendingReceipt')!.textContent!;
    assert.match(receiptText, /마감 전 공식 제출 접수 완료 · 버전 2.*접수 후 38초.*접수번호 sub_two/);
    assert.match(app.document.body.textContent!,/서버 확인 .*12:00:00 KST · 15초마다 자동 갱신/);
    await app.click("내 점수");
    const card = app.document.querySelector('[data-score-assignment="assignment_01"]')!;
    assert.match(app.document.body.textContent!, /15초마다 자동 갱신/);
    assert.equal(card.querySelector(".pendingReceipt")!.textContent,receiptText);
    mode = "hold";
    const before = readCount();
    await app.click("상태 새로고침");
    await app.tick();
    assert.equal(readCount(),before + 1);
    assert.equal(app.requests.at(-1)?.options?.signal?.aborted,false);
    await act(async () => finish(result("running"))); await app.settle();
    assert.match(card.textContent!,/답안을 채점/);
    mode = "offline";
    await app.tick();
    assert.match(card.textContent!,/마지막 접수 기록.*상태 새로고침.*접수번호 sub_two/);
    assert.doesNotMatch(card.textContent!,/가장 최근 제출|접수 후|8 \/ 10점/);
    mode = "published";
    await app.click("다시 조회");
    assert.match(card.textContent!,/8 \/ 10점.*9 \/ 10점/);
    assert.equal(card.querySelector(".pendingReceipt"), null);
    assert.equal(app.requests.filter(item => item.options?.method === "POST").length, 0);
    const reads = readCount();
    await app.leave(); await app.tick();
    assert.equal(readCount(),reads);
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

test("React: a partial score goes back to that exact assignment without a claim or submission", async () => {
  const target = "assignment_01";
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    const {result} = courseResult(), selected = url.endsWith("/assignments/" + target);
    const current = {assignment_id:target, assignment_key:"week09", title:"Iterator 실습", submission_id:"submission_01",
      received_at:stamp(-60000), code_version:"a".repeat(64), state:"published", score:3, max_score:10, published_at:stamp(0), version:1};
    if (!selected) result.overview.assignments.unshift({...result.overview.assignments[0],assignment_id:"another"});
    return Response.json({ok:true, result:{...result, assignment_scope:selected ? target : null,
      overview:{...result.overview, latest:[current],history:[current]}}});
  }, "?course_key=come2201&view=scores");
  try {
    const link=app.document.querySelector<HTMLAnchorElement>('[data-score-assignment="assignment_01"] a[aria-label$="과제로 돌아가기"]')!;
    assert.ok(link);
    assert.equal(link.search, "?course_key=come2201&assignment=assignment_01");
    await act(async()=>link.click());
    assert.equal(app.document.defaultView!.location.search,link.search);
    const card=app.document.querySelector('[data-assignment="assignment_01"]');
    assert.ok(card);
    assert.equal(app.document.activeElement,card);
    assert.equal(app.document.querySelector('[data-assignment="another"]'),null);
    assert.ok(app.requests.some(({url})=>url==="/student/api/course/come2201/assignments/assignment_01"));
    assert.equal(app.requests.filter(({options})=>options?.method==="POST").length,0);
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
    assert.equal(app.document.querySelector('option[value="completed"]'), null);
    const all = Array.from(app.document.querySelectorAll("a")).find(link => link.textContent === "이 수업 전체 과제 보기")!;
    await act(async () => all.click());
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
    form.querySelector<HTMLInputElement>('input[name="password"]')!.value="second-password";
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
    const seatNotice = () => app.document.querySelector('[data-testid="student-shared-seat"]');
    assert.match(seatNotice()!.textContent!, /공용 PC.*탭을 닫아도.*로그아웃.*로그인 화면/);
    await app.click("이 실습 연결 코드 발급"); mode = "revoked"; await app.leave(); await app.return();
    assert.equal(app.code(), null); assert.equal(app.surface().hidden, true);
    mode = "normal"; await app.click("다시 확인"); assert.equal(app.code(), null);
    await app.click("이 실습 연결 코드 발급"); assert.equal(app.code()?.textContent, code);
    await app.click("로그아웃"); assert.equal(app.code(), null); assert.match(app.document.body.textContent!, /학생 로그인/);
    assert.equal(seatNotice(), null);
  } finally {await app.dispose();}
});

const guest = () => ({...bootstrap(), result: {...bootstrap().result, courses: [], authenticated: false, student: null, expires_at: null}});

test("React: sign-in explains when a Python answer needs no IDE code", async () => {
  for (const query of ["", `?course_key=${courseKey}&assignment=assignment_01`]) {
    const app = await mount(async () => Response.json(guest()), query);
    try {
      const instructions = app.document.querySelector("aside")!.textContent!;
      assert.match(instructions, /‘브라우저에서 실습’이 보이면.*제출 전 확인하기/);
      assert.match(instructions, /‘웹에서 공식 제출’이 있는 Python 과제는 수령 코드 없이 \.py 파일/);
      assert.match(instructions, /IDE에서 실습하려면.*수령 코드/);
      assert.equal(app.requests.some(row => row.url.includes("/student/api/course/")), false);
    } finally { await app.dispose(); }
  }
});

test("React: a slow login announces progress, locks inputs and sends only one POST even on repeated submit", async t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  let finish!: (response: Response) => void;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(guest());
    if (url.endsWith("/login")) return new Promise(resolve => { finish = resolve; });
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    return Response.json(courseResult());
  });
  try {
    const form = app.document.querySelector("form")!, password = form.querySelector<HTMLInputElement>('input[name="password"]')!;
    const student = form.querySelector<HTMLInputElement>('input[name="student_key"]')!, submit = form.querySelector("button")!;
    const status = app.document.querySelector('[role="status"][aria-atomic="true"]')!;
    student.value = studentKey; password.value = "synthetic-password";
    await act(async () => {
      form.requestSubmit();
      form.dispatchEvent(new app.document.defaultView!.Event("submit", {bubbles:true, cancelable:true}));
    });
    assert.equal(password.value, "");
    assert.ok(password.disabled && student.disabled && submit.disabled && app.button("회원가입").disabled);
    assert.equal(form.getAttribute("aria-busy"), "true");
    assert.equal(status.closest('[aria-busy="true"]'), null);
    assert.match(status.textContent!, /확인하고 있습니다/);
    await act(async () => t.mock.timers.tick(6000));
    assert.match(status.textContent!, /로그인 응답을 기다리고 있습니다/);
    assert.equal(submit.textContent, "로그인 확인 중…");
    await act(async () => finish(Response.json(bootstrap())));
    assert.equal(app.document.querySelector('input[name="password"]'), null);
    assert.equal(status.isConnected, false);
    assert.equal(app.requests.filter(r => r.options?.method === "POST").length, 1);
    assert.equal(app.requests.filter(r => r.url.endsWith("/login")).length, 1);
  } finally { await app.dispose(); }
});

for (const confirmed of [false, true]) test("React: lost login response uses a manual session read with no password replay, confirmed=" + confirmed, async t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  let submitCount = 0;
  let recheck!: (response: Response) => void;
  const app = await mount(async (url, options) => {
    if (url.endsWith("/bootstrap")) return submitCount ? new Promise(resolve => { recheck = resolve; }) : Response.json(guest());
    if (url.endsWith("/login") && ++submitCount === 1) return new Promise((_, reject) => {
      options!.signal!.addEventListener("abort", () => reject(options!.signal!.reason), {once:true});
    });
    if (url.endsWith("/login")) return Response.json(bootstrap());
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    return Response.json(courseResult());
  });
  try {
    const form = app.document.querySelector("form")!, student = form.querySelector<HTMLInputElement>('input[name="student_key"]')!;
    const password = form.querySelector<HTMLInputElement>('input[name="password"]')!;
    student.value = studentKey; password.value = "synthetic-password";
    await act(async () => form.requestSubmit());
    await act(async () => t.mock.timers.tick(20000));
    assert.match(app.document.querySelector('[role="alert"]')!.textContent!, /로그인 응답을 제때 받지 못했습니다/);
    assert.doesNotMatch(app.document.body.textContent!, /기다리고 있습니다/);
    assert.equal(form.getAttribute("aria-busy"), "false");
    assert.equal(student.value, studentKey);
    assert.equal(password.value, "");
    assert.equal(app.requests.length, 2);
    password.value = "secret-not-to-resend";
    await app.click("로그인 상태 확인");
    assert.equal(password.value, "");
    assert.match(app.document.body.textContent!, /비밀번호를 다시 보내지 않고/);
    assert.equal(app.requests.length, 3);
    assert.equal(app.requests.at(-1)!.url, "/student/api/bootstrap");
    assert.equal(app.requests.at(-1)!.options!.method, "GET");
    assert.equal(app.requests.at(-1)!.options!.body, undefined);
    await act(async () => recheck(Response.json(confirmed ? bootstrap() : guest())));
    assert.equal(submitCount, 1);
    if (!confirmed) {
      assert.match(app.document.body.textContent!, /로그인이 확인되지 않았습니다/);
      assert.equal(password.disabled, false);
      assert.equal(student.value, studentKey);
      password.value = "new-password";
      await act(async () => form.requestSubmit());
      assert.equal(submitCount, 2);
    }
    assert.equal(app.document.defaultView!.location.search, `?course_key=${courseKey}`);
    assert.match(app.document.body.textContent!, /Iterator 실습/);
    assert.equal(app.document.querySelector('input[name="password"]'), null);
    assert.equal(app.document.querySelector('[role="alert"]'), null);
  } finally { await app.dispose(); }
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

test("React: a new student signs up once and picks a course before activation", async () => {
  const app = await mount(async (url, options) => {
    const {result} = bootstrap();
    if (url === "/student/api/bootstrap") {
      return Response.json({ok:true, result:{...result, authenticated:false, expires_at:null, student:null, courses:[]}});
    }
    assert.equal(url, "/student/api/register");
    const fields = new URLSearchParams(String(options?.body));
    assert.deepEqual([...fields.keys()].sort(), ["csrf", "password", "student_key"]);
    assert.equal(fields.get("student_key"), studentKey);
    return Response.json({ok:true, result:{...result, student:{student_key:studentKey, verified:false},
      courses:[{...course, enrolled:false, status:"available", request_status:null}]}});
  }, "");
  try {
    await app.click("회원가입");
    const form = app.document.querySelector("form")!;
    form.querySelector<HTMLInputElement>('[name="student_key"]')!.value = studentKey;
    const password = form.querySelector<HTMLInputElement>('[name="password"]')!;
    assert.equal(password.minLength, 8);
    password.value = "new-password";
    assert.doesNotMatch(form.textContent!, /로그인하세요/);
    await act(async () => form.requestSubmit());
    assert.equal(password.value, "");
    assert.equal(app.document.querySelector("main h1")?.textContent, "수강할 수업 선택");
    assert.match(app.document.body.textContent!, /계정 활성화가 필요합니다/);
    assert.equal(app.document.defaultView!.location.search, "?view=catalog");
    assert.equal(app.requests.some(request => request.url.endsWith("/enroll") || request.url.endsWith("/activate")), false);
  } finally {await app.dispose();}
});

test("React: account registration, enrollment and activation complete on the original assignment link", async () => {
  const query = `?course_key=${courseKey}&assignment=assignment_01`;
  let registered = false, requested = false, verified = false;
  const app = await mount(async (url, options) => {
    if (url === "/student/api/privacy") return Response.json(privacyOverview("declined", 1));
    if (url === "/student/api/register") registered = true;
    if (url === "/student/api/enroll") {
      const keys = new URLSearchParams(String(options?.body)).get("course_keys");
      assert.equal(keys, JSON.stringify([courseKey]));
      requested = true;
    }
    if (url === "/student/api/activate") {
      const token = new URLSearchParams(String(options?.body)).get("token");
      if (token !== "correct") return Response.json({error:{code:"invalid_activation_code", message:"코드를 다시 입력하세요."}}, {status:403});
      verified = true;
    }
    if (url.endsWith("/assignments/assignment_01")) {
      assert.ok(verified && requested);
      return Response.json({ok:true,result:{...courseResult().result, assignment_scope:"assignment_01"}});
    }
    const {result} = bootstrap();
    if (!registered) return Response.json({ok:true, result:{...result, authenticated:false, expires_at:null, student:null, courses:[]}});
    const available = {...course, enrolled:false, status:"available", request_status:null};
    return Response.json({ok:true, result:{...result, student:{student_key:studentKey,verified},
      courses:[{...available, course_key:"other"}, verified && requested ? course :
        requested ? {...available, status:"pending", request_status:"pending"} : available]}});
  }, query);
  try {
    await app.click("회원가입");
    const form = app.document.querySelector("form")!;
    form.querySelector<HTMLInputElement>('input[name="student_key"]')!.value = studentKey;
    form.querySelector<HTMLInputElement>('input[name="password"]')!.value = "new-password";
    await act(async () => form.requestSubmit());
    assert.equal(requested, false);
    await app.click("이 수업 수강 신청");
    assert.equal(requested, true);
    const field = app.document.querySelector<HTMLInputElement>('input[name="token"]')!;
    field.value = "typo";
    await act(async () => field.form!.requestSubmit());
    assert.equal(app.document.activeElement, field);
    assert.equal(app.requests.some(row => row.url.includes("/student/api/course/")), false);
    field.value = "correct";
    await act(async () => field.form!.requestSubmit());
    assert.equal(app.document.defaultView!.location.search, query);
    assert.equal(app.document.activeElement?.getAttribute("data-assignment"), "assignment_01");
    assert.deepEqual(app.requests.filter(row => row.url.includes("/student/api/course/") || row.url.endsWith("/home")).map(row => row.url),
      [`/student/api/course/${courseKey}/assignments/assignment_01`]);
  } finally { await app.dispose(); }
});

const answerPath = `/student/api/course/${courseKey}/assignments/assignment_01/submissions`;
const revision = "a".repeat(64);
const answerReceipt = {schema_version:1,student_key:studentKey,course_key:courseKey,assignment_id:"assignment_01",submission_id:"bsub_02",received_at:stamp(0),replayed:true};
const answerFile = "print('한글 <b>출력</b>')\r\n";
async function pickAnswer(doc:Document, source = answerFile) {
  const input = doc.querySelector<HTMLInputElement>('[data-testid="web-submission-file"]')!;
  Object.defineProperty(input,"files",{configurable:true,value:[new File([source],"private-01.py")]});
  await act(async()=>{input.dispatchEvent(new doc.defaultView!.Event("change",{bubbles:true}));});
}

test("React: browser practice requires both grants on the same open Python assignment", async () => {
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    const {result} = practiceCourse();
    const row = {...result.overview.assignments[0], web_submission_revision:revision};
    const assignments = [row, {...row, assignment_id:"resubmit", has_submission:true},
      {...row, assignment_id:"zip_only", web_submission_revision:undefined},
      {...row, assignment_id:"file_only", practice_zip:false},
      {...row, assignment_id:"legacy", practice_zip:undefined},
      {...row, assignment_id:"invalid", web_submission_revision:"F".repeat(64)},
      {...row, assignment_id:"scheduled", opens_at:stamp(60000)},
      {...row, assignment_id:"closed", due_at:stamp(-1)},
      {...row, assignment_id:"other", environment_package:undefined}];
    return Response.json({ok:true, result:{...result, overview:{...result.overview, assignments}}});
  });
  try {
    const cards = (id:string) => Array.from(app.document.querySelectorAll(`[data-testid="${id}"]`),
      el => el.closest("article")!.dataset.assignment);
    assert.deepEqual(cards("practice-open"), ["assignment_01", "resubmit"]);
    assert.deepEqual(cards("practice-download"), ["assignment_01", "resubmit", "zip_only", "invalid"]);
    assert.deepEqual(cards("web-submission-open"), ["assignment_01", "resubmit", "file_only", "legacy"]);
    const future = app.document.querySelector('[data-assignment="scheduled"]')!;
    assert.match(future.textContent!, /KST부터 실습을 시작할 수 있습니다/);
    assert.equal(future.querySelector<HTMLButtonElement>("button")!.disabled, true);
    assert.doesNotMatch(future.textContent!, /실습 순서|실습 연결 코드 발급|연습 ZIP 받기/);
    assert.equal(app.requests.some(r => r.options?.method === "POST"), false);
  } finally {await app.dispose();}
});

test("React: unsupported browser practice keeps ZIP and manual preview available without submitting", async () => {
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    const {result} = practiceCourse();
    const row = {...result.overview.assignments[0], web_submission_revision:revision};
    return Response.json({ok:true, result:{...result, overview:{...result.overview, assignments:[row]}}});
  });
  try {
    Object.defineProperty(app.document.defaultView!, "Worker", {value:undefined});
    await app.click("브라우저에서 실습");
    assert.match(app.document.body.textContent!, /바로 실행할 수 없습니다.*연습 ZIP/);
    assert.equal(app.button("연습 ZIP 받기").disabled, false);
    await app.click("웹에서 공식 제출");
    await pickAnswer(app.document);
    await act(async () => app.document.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
    assert.equal(app.button("이 코드로 공식 제출").disabled, false);
    assert.equal(app.document.querySelector('[data-testid="practice-open"]'),null);
    await app.click("선택한 파일로 실습");
    assert.match(app.document.body.textContent!, /바로 실행할 수 없습니다.*연습 ZIP/);
    assert.equal(app.document.querySelector('[data-testid="web-submission-preview"]')?.textContent, answerFile);
    assert.equal(app.button("이 코드로 공식 제출").disabled, true);
    assert.equal(app.requests.some(r => r.options?.method === "POST"), false);
  } finally {await app.dispose();}
});

const practiceLab:PracticePackage = {
  lesson:{id:"assigned",topic:"수업 과제",title:"신호 / 측정",task:"입력 그대로 출력",starter:"# starter",
    cases:[{name:"예제",input:"31\n",output:"31\n"}]},
  runtime:{worker:"",assets:{},version:"3.12.7",pyodide:"0.27.7"}, notices:[]
};

function enablePracticeEditor(doc: Document) {
  const win = doc.defaultView!;
  win.HTMLDialogElement.prototype.showModal = function(){this.open=true;};
  win.HTMLDialogElement.prototype.close = function(){this.open=false;};
  Object.defineProperty(win.crypto,"subtle",{value:crypto.subtle});
  Object.assign(win,{Worker:class {},DecompressionStream,MessageChannel,WebAssembly});
}

test("React: a selected .py enters practice only after preparation, protects a different draft and needs fresh consent", async () => {
  let fail = false;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url === practicePath) return new Response(practiceBytes,{status:fail?503:200,headers:practiceHeaders});
    const {result} = practiceCourse();
    const row = {...result.overview.assignments[0], web_submission_revision:revision};
    return Response.json({ok:true, result:{...result, overview:{...result.overview, assignments:[row]}}});
  },undefined,practiceLab);
  const {document:doc} = app;
  const source = () => doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]')!;
  const checked = () => doc.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!;
  const preview = () => doc.querySelector('[data-testid="web-submission-preview"]')!.textContent;
  const attempts = () => app.requests.filter(r => r.url === practicePath);
  try {
    enablePracticeEditor(doc);
    await app.click("웹에서 공식 제출");
    await pickAnswer(doc);
    await act(async () => checked().click());
    await app.click("선택한 파일로 실습");
    assert.equal(source().value,answerFile.replace("\r\n","\n"));
    assert.equal(attempts()[0].options?.body,"csrf=synthetic_csrf");
    await app.click("제출 전 확인하기");
    assert.equal(preview(), answerFile);
    assert.equal(checked().checked,false);
    await app.click("선택 취소");
    const second = "print(31)\n";
    await pickAnswer(doc, second);
    await app.click("선택한 파일로 실습");
    assert.equal(attempts().length,1);
    assert.equal(checked().disabled,true);
    await act(async () => doc.querySelector<HTMLButtonElement>('[data-testid="practice-file-cancel"]')!.click());
    assert.equal(preview(), second);
    assert.equal(checked().disabled,false);
    await app.click("선택한 파일로 실습");
    fail=true;
    await app.click("작성한 코드를 파일 내용으로 바꾸기");
    assert.equal(preview(),second);
    assert.equal(source(),null);
    assert.equal(checked().checked,false);
    fail=false;
    await app.click("선택 취소");
    await app.click("작성한 코드 이어서 실습");
    assert.equal(source().value,answerFile.replace("\r\n","\n"));
    await act(async () => doc.querySelector<HTMLButtonElement>('[data-testid="practice-editor-close"]')!.click());
    await app.click("웹에서 공식 제출");
    await pickAnswer(doc,second);
    await app.click("선택한 파일로 실습");
    await app.click("작성한 코드를 파일 내용으로 바꾸기");
    assert.equal(source().value,second);
    await app.click("제출 전 확인하기");
    assert.equal(preview(),second);
    assert.equal(app.button("이 코드로 공식 제출").disabled,true);
    assert.equal(app.requests.some(r => r.url===answerPath),false);
    assert.ok(attempts().every(r => r.options?.body==="csrf=synthetic_csrf"));
  } finally {await app.dispose();}
});

for (const change of ["none", "revision", "withdrawn", "receipt", "other tab", "other student",
    "offline", "offline revision", "offline CSRF", "offline delayed course", "offline account",
    "offline denied", "offline logout", "offline expiry"] as const) {
  test("React: explicit renewal preserves only authorized Python drafts and lookup keys · " + change, async t => {
    const interrupted = change.startsWith("offline");
    let disconnected = false, recovering = false;
    const delayedCourse = Promise.withResolvers<void>();
    let clock = now;
    if (change === "offline expiry") t.mock.method(Date, "now", () => clock);
    let csrf = "synthetic_csrf", enrolled = true;
    let student = studentKey;
    const other = "come3105";
    const session = () => {
      const {result} = bootstrap();
      const courses = [course, {...course, course_key:other, code:"COME3105", enrolled,
        status:enrolled ? "matched" : "suspended"}];
      if (recovering && change === "offline logout") return Response.json({ok:true, result:{...result,
        authenticated:false, student:null, expires_at:null, courses:[]}});
      return Response.json({ok:true, result:{...result, courses, csrf, student:{...result.student, student_key:student},
        expires_at:stamp(csrf === "synthetic_csrf" ? 120000 : 600000)}});
    };
    const app = await mount(async (url, options) => {
      if (url.endsWith("/bootstrap")) {
        if (!disconnected) return session();
        if (change === "offline denied") return Response.json({error:{code:"login_required"}}, {status:401});
        throw new Error("bootstrap offline");
      }
      if (url === "/student/api/login") {
        if (interrupted) {disconnected = true; throw new Error("renewal offline");}
        csrf = "renewed_csrf";
        if (change === "withdrawn") enrolled = false;
        if (change === "other student") return Response.json({...bootstrap(),result:{...bootstrap().result,
          csrf, student:{student_key:"20260002", verified:true}}});
        return session();
      }
      if (url.endsWith("/practice.zip")) return new Response(practiceBytes,{headers:practiceHeaders});
      if (url === answerPath) {
        const fields = new URLSearchParams(String(options?.body));
        if (fields.get("action") !== "lookup") throw new Error("lost response");
        return Response.json({ok:true,result:answerReceipt});
      }
      const {result} = practiceCourse();
      const key = url.includes("/course/" + other) ? other : courseKey;
      const scoped = url.endsWith("/assignment_01");
      const assignments = ["assignment_01", "assignment_02"].slice(0, scoped ? 1 : 2).map((id, index) => ({
        ...result.overview.assignments[0], assignment_id:id, assignment_key:"task_" + index, title:"실습 " + index,
        web_submission_revision:((csrf === "renewed_csrf" && change === "revision") ||
          (recovering && change === "offline revision")) ? "b".repeat(64) : revision,
      }));
      const delayed = recovering && change === "offline delayed course";
      if (delayed) await delayedCourse.promise;
      return Response.json({ok:true,result:{...result,student_key:student,
        csrf:delayed || (change === "other tab" && csrf === "renewed_csrf") ? "third_csrf" : csrf,
        course:{...course,course_key:key}, links:{assignments:"/courses/" + key + "/assignments"},
        assignment_scope:scoped ? "assignment_01" : null, overview:{...result.overview, assignments}}});
    }, undefined, practiceLab);
    const doc = app.document, win = doc.defaultView!;
    const task = (id:number) => doc.querySelector<HTMLElement>('[data-assignment="assignment_0' + id + '"]')!;
    const source = () => doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]');
    const open = async (id:number) => act(async () => task(id).querySelector<HTMLButtonElement>('[data-testid="practice-open"]')!.click());
    const edit = async (id:number, code:string) => {
      await open(id);
      assert.equal(source()!.value, practiceLab.lesson.starter);
      await act(async () => {
        Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(source(),code);
        source()!.dispatchEvent(new win.Event("input",{bubbles:true}));
      });
    };
    const choose = async (key:string) => {
      const field = doc.querySelector<HTMLSelectElement>('select[aria-label="현재 수업"]')!;
      field.value = key;
      await act(async () => {field.dispatchEvent(new win.Event("change",{bubbles:true}));});
    };
    const posts = () => app.requests.filter(item => item.options?.method === "POST");
    const first = "print(11)\n", current = "print(22)\n", separate = "print(33)\n";
    try {
      enablePracticeEditor(doc);
      if (change === "none" || change === "withdrawn") {
        await choose(other);
        await edit(1,separate);
        await app.click("닫기");
        await choose(courseKey);
      }
      await edit(1,first);
      if (change === "receipt" || interrupted && change !== "offline revision") {
        await app.click("제출 전 확인하기");
        await act(async () => doc.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
        await app.click("이 코드로 공식 제출");
        assert.ok(doc.querySelector('[data-testid="web-receipt-lookup"]'));
      } else await app.click("닫기");
      await edit(2,current);
      await app.click("로그인 연장");
      const field = doc.querySelector<HTMLInputElement>('[data-testid="practice-editor-password"]')!;
      field.value = "synthetic";
      await act(async () => field.form!.requestSubmit());
      await app.settle();
      const renewal = posts().findIndex(item => item.url === "/student/api/login");
      assert.ok(renewal >= 0);
      assert.deepEqual([...new URLSearchParams(String(posts()[renewal].options?.body)).keys()].sort(),["csrf","password","student_key"]);
      assert.equal(doc.querySelector('[data-testid="web-submission-preview"], [data-testid="web-submission-confirm"]'), null);
      assert.equal(win.localStorage.length + win.sessionStorage.length,0);
      if (interrupted) {
        const sealed = () => {
          assert.equal(app.surface().hidden, true);
          assert.equal(source(), null);
          assert.equal(doc.querySelector('dialog[open], [data-testid="practice-recovery"], [data-testid="web-submission-preview"]'), null);
          assert.equal(win.localStorage.length + win.sessionStorage.length, 0);
          assert.deepEqual(posts().slice(renewal + 1), []);
        };
        sealed();
        if (change === "offline") {await app.click("다시 확인"); sealed();}
        disconnected = false; recovering = true;
        if (change === "offline CSRF") csrf = "another_cookie";
        if (change === "offline account") student = "20269999";
        // A sleeping tab has not seen its expiry tick and may get a stale response.
        if (change === "offline expiry") clock += 120001;
        await app.click("다시 확인"); await app.settle();
        assert.deepEqual(posts().slice(renewal + 1), []);
        assert.equal(source(), null);
        if (change === "offline delayed course") {
          assert.equal(task(2), null);
          await act(async () => delayedCourse.resolve());
          await app.settle();
          sealed();
          return;
        }
        if (change === "offline logout") {
          assert.match(doc.body.textContent!, /학생 로그인/);
          assert.equal(doc.querySelector('[data-testid="web-receipt-lookup"]'), null);
          return;
        }
        if (change === "offline revision") {
          const recovered = [...doc.querySelectorAll<HTMLTextAreaElement>('[data-testid="practice-recovery"] textarea')];
          assert.deepEqual(recovered.map(input => [input.readOnly,input.value]), [[true,first],[true,current]]);
        }
        assert.equal(app.surface().hidden, false);
        assert.equal(!!doc.querySelector('[data-testid="web-receipt-lookup"]'), change === "offline");
        await open(2);
        assert.equal(source()!.value, change === "offline" ? current : practiceLab.lesson.starter);
        if (change === "offline") {
          await app.click("닫기");
          await app.click("접수번호만 조회");
          const requests = posts().filter(item => item.url === answerPath).map(item => Object.fromEntries(new URLSearchParams(String(item.options?.body))));
          assert.equal(requests.length, 2);
          assert.deepEqual(requests[1], {request_id:requests[0].request_id,action:"lookup",csrf:"synthetic_csrf"});
          assert.ok(doc.querySelector('[data-testid="web-submission-receipt"]'));
        }
        return;
      }
      if (change === "other tab" || change === "other student") {
        assert.equal(app.surface().hidden,true);
        assert.equal(source(),null);
        assert.equal(doc.querySelector('[data-testid="practice-recovery"]'), null);
        assert.deepEqual(posts().slice(renewal + 1),[]);
        return;
      }
      if (change === "revision") {
        assert.equal(source(), null);
        assert.deepEqual(posts().slice(renewal + 1),[]);
        const recovered = Array.from(doc.querySelectorAll<HTMLTextAreaElement>('[data-testid="practice-recovery"] textarea'));
        assert.deepEqual(recovered.map(input => [input.readOnly,input.value]), [[true,first],[true,current]]);
        await open(2);
        assert.equal(source()!.value,practiceLab.lesson.starter);
        return;
      }
      assert.equal(source()!.value,current);
      assert.deepEqual(posts().slice(renewal + 1).map(item => [item.url,item.options?.body]),
        [[practicePath.replace("assignment_01","assignment_02"),"csrf=renewed_csrf"]]);
      await app.click("닫기");
      if (change === "receipt") {
        await app.click("접수번호만 조회");
        const fields = posts().filter(item => item.url === answerPath).map(item => Object.fromEntries(new URLSearchParams(String(item.options?.body))));
        assert.equal(fields.length,2);
        assert.deepEqual(fields[1],{request_id:fields[0].request_id,action:"lookup",csrf:"renewed_csrf"});
        assert.ok(doc.querySelector('[data-testid="web-submission-receipt"]'));
        return;
      }
      await open(1);
      assert.equal(source()!.value,first);
      await app.click("닫기");
      if (change === "withdrawn") {
        enrolled = true;
        await app.leave(); await app.return();
      }
      await choose(other);
      await open(1);
      assert.equal(source()!.value,change === "withdrawn" ? practiceLab.lesson.starter : separate);
      await app.click("닫기");
      await app.leave(); csrf = "another_cookie"; await app.return();
      await open(1);
      assert.equal(source()!.value,practiceLab.lesson.starter);
      await app.click("닫기"); await choose(courseKey); await open(2);
      assert.equal(source()!.value,practiceLab.lesson.starter);
    } finally {await app.dispose();}
  });
}

for (const phase of ["editing", "renewing", "switched", "submitting", "late click"] as const) {
  test("React: browser practice crosses the deadline in the open filter while " + phase, async t => {
    let clock = now, student = studentKey, csrf = "synthetic_csrf";
    t.mock.method(Date, "now", () => clock);
    const pending = Promise.withResolvers<Response>();
    const session = () => {
      const {result} = bootstrap();
      return Response.json({ok:true, result:{...result, csrf, student:{...result.student,student_key:student},
        server_time:stamp(clock-now), expires_at:stamp(csrf === "synthetic_csrf" ? 120000 : 600000)}});
    };
    const app = await mount(async url => {
      if (url.endsWith("/bootstrap")) return session();
      if (url === practicePath) return new Response(practiceBytes,{headers:practiceHeaders});
      if (url === "/student/api/login" || url === answerPath) return pending.promise;
      const {result} = practiceCourse();
      // Once closed, the actual course projection omits both web grants.
      const open = clock < now + 60000;
      const row = {...result.overview.assignments[0], due_at:stamp(60000), title_context:undefined,
        practice_zip:open || undefined, web_submission_revision:open ? revision : undefined};
      return Response.json({ok:true,result:{...result,csrf,student_key:student,server_time:stamp(clock-now),
        assignment_scope:url.endsWith("/assignment_01") ? row.assignment_id : null,
        overview:{...result.overview,assignments:[row]}}});
    }, undefined, practiceLab);
    const doc = app.document, win = doc.defaultView!;
    const draft = "n = int(input())\nprint(n)  # 마지막 수정\n";
    const posts = () => app.requests.filter(r => r.options?.method === "POST");
    try {
      enablePracticeEditor(doc);
      const filter = doc.querySelector<HTMLSelectElement>('select:has(option[value="open"])')!;
      filter.value = "open";
      await act(async () => {filter.dispatchEvent(new win.Event("change", {bubbles:true}));});
      await app.click("브라우저에서 실습");
      const source = doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]')!;
      await act(async () => {
        Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(source,draft);
        source.dispatchEvent(new win.Event("input",{bubbles:true}));
      });
      clock += 59000;
      await app.tick();
      assert.match(doc.querySelector('[data-testid="practice-editor-deadline"]')!.textContent!, /01초 남음.*공식 제출/);
      if (phase === "renewing" || phase === "switched") {
        await app.click("로그인 연장");
        const password = doc.querySelector<HTMLInputElement>('[data-testid="practice-editor-password"]')!;
        password.value = "synthetic";
        await act(async () => password.form!.requestSubmit());
        assert.equal(posts().at(-1)?.url, "/student/api/login");
        assert.equal(new URLSearchParams(String(posts().at(-1)?.options?.body)).has("source"), false);
      } else if (phase === "submitting" || phase === "late click") {
        await app.click("제출 전 확인하기");
        assert.equal(doc.querySelector('[data-testid="web-submission-preview"]')?.textContent,draft);
        assert.match(doc.querySelector('[data-testid="web-submission-deadline"]')!.textContent!, /01초 남음.*공식 제출/);
        await act(async () => doc.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
        if (phase === "late click") clock += 1000; // Server deadline passed before a new render.
        await app.click("이 코드로 공식 제출");
        if (phase === "submitting") assert.equal(posts().at(-1)?.url, answerPath);
        else assert.ok(doc.querySelector('[data-testid="web-deadline-issue"]'));
      }
      clock += 1000;
      await app.tick();
      if (phase === "submitting") {
        assert.equal(posts().at(-1)?.options?.signal?.aborted, false);
        await act(async () => pending.resolve(Response.json({ok:true,result:{...answerReceipt,
          received_at:stamp(59999),replayed:false}},{status:202})));
        await app.tick();
        assert.equal(doc.querySelector('[data-testid="web-submission-receipt"]')?.getAttribute("data-submission-id"),"bsub_02");
        assert.deepEqual(posts().map(r => r.url),[practicePath,answerPath]);
        return;
      }
      if (phase === "switched") {
        student = "20269999"; csrf = "other_csrf";
        await act(async () => pending.resolve(session()));
        await app.tick();
        assert.equal(doc.querySelector('[data-testid="practice-recovery"], [data-testid="practice-editor-code"]'),null);
        assert.deepEqual(posts().map(r => r.url),[practicePath,"/student/api/login"]);
        return;
      }
      if (phase === "renewing") {
        csrf = "renewed_csrf";
        await act(async () => pending.resolve(session()));
        await app.settle();
      }
      await app.tick();
      const recovery = doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-recovery"] textarea');
      assert.ok(recovery, "the student must be able to recover the draft after the deadline");
      assert.equal(recovery.readOnly,true);
      assert.equal(recovery.value,draft);
      assert.equal(doc.querySelector('dialog[open], [data-testid="practice-open"], [data-testid="web-submission-open"]'),null);
      assert.deepEqual(posts().map(r => r.url),phase === "renewing" ? [practicePath,"/student/api/login"] : [practicePath]);
      assert.equal(win.localStorage.length + win.sessionStorage.length,0);
      await app.leave();
      student = "20269999"; csrf = "other_csrf";
      await app.return();
      assert.equal(app.surface().hidden,false);
      assert.equal(doc.querySelector('[data-testid="practice-recovery"]'),null);
      assert.equal(Array.from(doc.querySelectorAll("textarea")).some(field => field.value === draft),false);
    } finally {await app.dispose();}
  });
}

for (const fromFile of [false, true]) test(`React: revoking practice cancels in-flight ${fromFile ? "file" : "starter"} setup and the new session ignores late responses`, async () => {
  let granted = true, student = studentKey;
  let resolveDownload!: (value: Response) => void;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) {
      const body = bootstrap();
      body.result.student.student_key = student;
      return Response.json(body);
    }
    if (url === practicePath) return new Promise<Response>(resolve => {resolveDownload = resolve;});
    const {result} = practiceCourse();
    const row = {...result.overview.assignments[0], practice_zip:granted, web_submission_revision:revision};
    return Response.json({ok:true, result:{...result, student_key:student, overview:{...result.overview, assignments:[row]}}});
  });
  try {
    // Only advertise capabilities. The pending download must never reach the editor.
    const win = app.document.defaultView!;
    Object.defineProperty(win.HTMLDialogElement.prototype, "showModal", {value:() => assert.fail("unexpected dialog")});
    Object.defineProperty(win.crypto, "subtle", {value:crypto.subtle});
    Object.assign(win, {Worker:class {}, DecompressionStream, MessageChannel, WebAssembly});
    if (fromFile) {
      await app.click("웹에서 공식 제출");
      await pickAnswer(app.document);
      await app.click("선택한 파일로 실습");
      assert.equal(app.button("제출 창 닫기").disabled,true);
      assert.equal(app.button("선택 취소").disabled,true);
      assert.equal(app.document.querySelector<HTMLInputElement>('[data-testid="web-submission-file"]')!.disabled,true);
    } else await app.click("브라우저에서 실습");
    const request = app.requests.find(r => r.url === practicePath)!;
    assert.equal(request.options?.body, "csrf=synthetic_csrf");
    assert.equal(request.options?.signal?.aborted, false);
    granted = false;
    await app.tick();
    assert.equal(request.options?.signal?.aborted, true);
    assert.equal(app.document.querySelector('[data-testid="practice-open"]'), null);
    assert.equal(app.button(fromFile ? "제출 창 닫기" : "웹에서 공식 제출").disabled, false);
    if (fromFile) {
      assert.equal(app.document.querySelector('[data-testid="practice-file-open"]'),null);
      assert.equal(app.document.querySelector('[data-testid="web-submission-preview"]')?.textContent,answerFile);
      assert.equal(app.document.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.checked,false);
    }
    await app.leave();
    student = "20260002"; granted = true;
    await app.return();
    assert.match(app.document.body.textContent!, /20260002/);
    assert.doesNotMatch(app.document.body.textContent!, /20260001/);
    assert.equal(app.button("브라우저에서 실습").disabled, false);
    await app.click("웹에서 공식 제출");
    await pickAnswer(app.document);
    await act(async () => {resolveDownload(new Response(practiceBytes, {headers:practiceHeaders}));});
    assert.equal(app.document.querySelector("dialog"), null);
    assert.equal(app.document.querySelector('[data-testid="web-submission-preview"]')?.textContent, answerFile);
    assert.deepEqual(app.requests.filter(r => r.options?.method === "POST").map(r => r.url), [practicePath]);
  } finally {await app.dispose();}
});

test("React: only teacher-enabled and open Python tasks accept answers, and previews cannot cross revision or student changes", async()=>{
  let currentRevision=revision, changed=false;
  const app=await mount(async url=>{
    if (url.endsWith("/bootstrap")) {
      const body=bootstrap(); if(changed) body.result.student.student_key="20269999";
      return Response.json(body);
    }
    const {result}=practiceCourse();
    const first={...result.overview.assignments[0],web_submission_revision:currentRevision,practice_zip:false};
    const assignments=[first,{...first,assignment_id:"missing",web_submission_revision:undefined},{...first,assignment_id:"invalid",web_submission_revision:"F".repeat(64)},
      {...first,assignment_id:"scheduled",opens_at:stamp(60000)},{...first,assignment_id:"closed",due_at:stamp(-1)},
      {...first,assignment_id:"other",environment_package:undefined}];
    return Response.json({ok:true,result:{...result,student_key:changed?"20269999":studentKey,overview:{...result.overview,assignments}}});
  });
  try {
    assert.equal(app.document.querySelectorAll('[data-testid="web-submission-open"]').length,1);
    assert.equal(app.document.querySelector('[data-testid="practice-download"]'),null);
    await app.click("웹에서 공식 제출");
    await pickAnswer(app.document);
    assert.equal(app.document.querySelector("pre")?.textContent,answerFile);
    assert.equal(app.document.querySelector('[data-testid="practice-file-open"]'),null);
    assert.equal(app.document.querySelector("pre b"),null);
    assert.equal(app.button("이 코드로 공식 제출").disabled,true);
    currentRevision="b".repeat(64);
    await app.tick();
    assert.equal(app.document.querySelector("pre"),null);
    await app.click("웹에서 공식 제출"); await pickAnswer(app.document);
    await app.leave(); changed=true; await app.return();
    assert.equal(app.document.querySelector("pre"),null);
    assert.equal(app.requests.some(r=>r.options?.method==="POST"),false);
  } finally {await app.dispose();}
});

test("React: official submission survives picker blur, retries the same POST only on request and follows only its exact score", async()=>{
  let attempts=0, state="old";
  const app=await mount(async url=>{
    if(url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if(url===answerPath) {
      if (++attempts===1) throw new Error("response lost");
      return Response.json({ok:true,result:answerReceipt},{status:202});
    }
    const {result}=practiceCourse();
    const row={...result.overview.assignments[0],web_submission_revision:revision,accepted_at:null};
    const old={assignment_id:"assignment_01",assignment_key:"week09",title:"신호 / 측정",submission_id:"bsub_01",received_at:stamp(-10000),state:"published",score:9,max_score:10,published_at:stamp(-8000),version:1,code_version:"a".repeat(64)};
    const pending = ["queued", "running", "result_pending"].includes(state);
    const current={...old,submission_id:"bsub_02",received_at:stamp(0),state:pending?state:"published",score:pending?null:7,
      published_at:pending?null:stamp(1000),version:2,code_version:"b".repeat(64)};
    const newer={...old,submission_id:"bsub_03",version:3,score:5};
    const latest=state==="old"?old:state==="newer"?newer:state==="newer_running"?{...newer,state:"running",published_at:null,score:null}:current;
    const history=state==="old"?[old]:[current,old];
    return Response.json({ok:true,result:{...result,assignment_scope:url.endsWith("/assignment_01")?"assignment_01":null,
      overview:{...result.overview,assignments:[row],latest:[latest],history}}});
  });
  try {
    await app.click("웹에서 다시 제출");
    await app.leave(); await pickAnswer(app.document);
    assert.equal(app.surface().hidden,true);
    await app.return();
    assert.equal(app.document.querySelector("pre")?.textContent,answerFile);
    const confirm=app.document.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!;
    await act(async()=>confirm.click());
    assert.equal(attempts,0);
    await app.click("이 코드로 공식 제출");
    assert.equal(attempts,1);
    await app.tick(); assert.equal(attempts,1);
    await app.click("같은 답안으로 접수 확인");
    const posts=app.requests.filter(r=>r.options?.method==="POST");
    assert.equal(posts.length,2);
    assert.equal(posts[0].url,answerPath);
    assert.equal(posts[0].options!.body,posts[1].options!.body);
    const fields=Object.fromEntries(new URLSearchParams(String(posts[0].options!.body)));
    assert.match(fields.request_id,/^[0-9a-f]{32}$/);
    assert.deepEqual(fields,{csrf:"synthetic_csrf",request_id:fields.request_id,revision,source:Buffer.from(answerFile).toString("base64url")});
    const progress=app.document.querySelector('[data-testid="web-submission-receipt"]')!;
    assert.equal(progress.getAttribute("data-submission-id"),"bsub_02");
    assert.doesNotMatch(progress.textContent!,/9 \/ 10점/);
    assert.match(app.document.defaultView!.location.search,/view=scores&assignment=assignment_01/);
    assert.match(app.document.body.textContent!,/접수번호가 일치/);
    assert.match(app.document.body.textContent!, /3초마다 자동 갱신/);
    const result=()=>app.document.querySelector('[data-score-assignment="assignment_01"]');
    assert.equal(result(),null);
    state="queued"; await app.tick();
    assert.match(result()!.textContent!,/점수 미확정/);
    assert.match(progress.textContent!,/버전 2 · 채점 대기/);
    assert.equal(app.document.querySelectorAll(".pendingReceipt").length,1);
    state="running"; await app.tick();
    assert.match(progress.textContent!,/채점 중/);
    state="result_pending"; await app.tick();
    assert.match(progress.textContent!,/채점 완료 · 공개 대기/);
    assert.doesNotMatch(progress.textContent!,/10점/);
    assert.equal(progress.querySelector("button"),null);
    state="published"; await app.tick(); assert.match(result()!.textContent!,/7 \/ 10점/);
    assert.match(app.document.body.textContent!, /15초마다 자동 갱신/);
    state="newer_running"; await app.tick();
    assert.match(result()!.textContent!,/7 \/ 10점/);
    assert.match(app.document.body.textContent!, /15초마다 자동 갱신/);
    state="newer"; await app.tick(); assert.match(result()!.textContent!,/7 \/ 10점/);
    assert.match(progress.textContent!,/버전 2 · 결과 공개.*7 \/ 10점/);
    assert.doesNotMatch(progress.textContent!,/5 \/ 10점/);
    await app.click("점수와 이전 최고점 보기");
    assert.equal(app.document.activeElement?.id,"score-title-assignment_01");
    assert.doesNotMatch(result()!.textContent!,/5 \/ 10점/);
    assert.equal(app.document.querySelector("pre"),null);
    assert.equal(app.document.defaultView!.localStorage.length,0);
    assert.equal(app.document.defaultView!.sessionStorage.length,0);
  } finally {await app.dispose();}
});

for (const failure of ["offline", "hidden", "switch course", 404, 429, 503] as const) {
  test("React: automatic first score read recovery after submission from the course list · " + failure, async t => {
    let clock = now, reads = 0;
    t.mock.method(Date, "now", () => clock);
    const scoped = `/student/api/course/${courseKey}/assignments/assignment_01`;
    const app = await mount(async url => {
      if (url.endsWith("/bootstrap")) {
        const auth = bootstrap();
        if (failure === "switch course") auth.result.courses.push({...course, course_key:"other"});
        return Response.json(auth);
      }
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
      if (url === answerPath) return Response.json({ok:true, result:{...answerReceipt, replayed:false}}, {status:202});
      const {result} = practiceCourse();
      const row = {...result.overview.assignments[0], accepted_at:null, web_submission_revision:revision};
      if (url === `/student/api/course/${courseKey}`) {
        return Response.json({ok:true, result:{...result, overview:{...result.overview, assignments:[row]}}});
      }
      if (url !== scoped) return Response.json({error:{code:"not_found"}}, {status:404});
      reads++;
      if (reads === 1) {
        if (failure === 404) return Response.json({error:{code:"not_found"}}, {status:404});
        if (failure !== 429 && failure !== 503) throw new Error("connection lost");
        // Longer than the read's 20s retry budget. The next poll must also respect the delay.
        const retryAfter = failure === 429 ? "30" : new Date(clock + 30000).toUTCString();
        return Response.json({error:{code:"temporarily_unavailable"}}, {status:failure, headers:{"Retry-After":retryAfter}});
      }
      const sent = {assignment_id:row.assignment_id, assignment_key:row.assignment_key, title:row.title,
        submission_id:answerReceipt.submission_id, received_at:stamp(0), state:"published", score:7, max_score:10,
        published_at:stamp(5000), version:2, code_version:"b".repeat(64)};
      const newer = {...sent, submission_id:"bsub_03", received_at:stamp(6000), published_at:stamp(9000), version:3, score:5};
      return Response.json({ok:true, result:{...result, assignment_scope:row.assignment_id, server_time:stamp(clock - now),
        overview:{...result.overview, assignments:[row], latest:[newer], history:[newer, sent]}}});
    });
    try {
      await app.click("웹에서 공식 제출");
      await pickAnswer(app.document);
      await act(async () => app.document.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
      await app.click("이 코드로 공식 제출");
      const score = () => app.document.querySelector('[data-score-assignment="assignment_01"] dd');
      assert.equal(reads, 1);
      assert.equal(score(), null);
      const progress = app.document.querySelector("[data-web-receipt]")!;
      if (failure === 404) assert.doesNotMatch(progress.textContent!, /자동으로 조회/);
      else assert.match(progress.textContent!, /같은 답안을 다시 보내지 않고/);
      if (failure === "hidden") await app.leave();
      if (failure === "switch course") {
        const select = app.document.querySelector<HTMLSelectElement>('select[aria-label="현재 수업"]')!;
        select.value = "other";
        await act(async () => {select.dispatchEvent(new app.document.defaultView!.Event("change", {bubbles:true}));});
        assert.match(app.document.defaultView!.location.search, /course_key=other/);
      }
      const before = app.requests.length;
      const advance = async () => {clock += 20000; await app.tick();};
      if (failure === 429 || failure === 503) {
        await advance();
        assert.equal(app.requests.length, before);
      }
      await advance();
      if (failure === "offline" || failure === 429 || failure === 503) {
        assert.deepEqual(app.requests.slice(before).map(r => [r.options?.method, r.url]), [["GET", scoped]]);
        assert.equal(score()?.textContent, "7 / 10점");
        assert.match(progress.textContent!, /7 \/ 10점/);
        assert.doesNotMatch(progress.textContent!, /5 \/ 10점|자동으로 조회/);
      } else {
        await advance();
        assert.equal(app.requests.length, before);
        assert.equal(score(), null);
      }
      assert.deepEqual(app.requests.filter(r => r.options?.method === "POST").map(r => r.url), [answerPath]);
    } finally {await app.dispose();}
  });
}

for (const [page,outcome] of [["assignment","accepted"],["open tasks","accepted"],["open tasks","conflict"],["assignment","response lost"]]) {
test(`React: one POST across a deadline and focus changes (${page}, ${outcome})`, async()=>{
  const originalNow=Date.now;
  let clock=now, changed=false, resolve!: (reply: Response) => void, reject!: (reason:Error) => void;
  Date.now=()=>clock;
  const app=await mount(async url=>{
    const student=changed ? "20269999" : studentKey;
    if(url.endsWith("/bootstrap")) {
      const auth=bootstrap();
      auth.result.student.student_key=student;
      auth.result.server_time=stamp(clock-now);
      return Response.json(auth);
    }
    if(url===answerPath) return new Promise<Response>((accept,fail)=>{resolve=accept; reject=fail;});
    const {result}=practiceCourse();
    const row={...result.overview.assignments[0],web_submission_revision:revision,due_at:stamp(10000)};
    const scoped=url.endsWith("/assignment_01");
    const assignments=scoped ? [row] : [row, {...row,assignment_id:"other",web_submission_revision:undefined}];
    return Response.json({ok:true,result:{...result,student_key:student,server_time:stamp(clock-now),assignment_scope:scoped?"assignment_01":null,overview:{...result.overview,assignments}}});
  }, `?course_key=${courseKey}` + (page==="assignment" ? "&assignment=assignment_01" : ""));
  try {
    if (page==="open tasks") {
      const filter=app.document.querySelector<HTMLSelectElement>('select:has(option[value="open"])')!;
      filter.value="open";
      await act(async()=>{filter.dispatchEvent(new app.document.defaultView!.Event("change",{bubbles:true}));});
      assert.ok(app.document.querySelector('[data-assignment="other"]'));
    }
    await app.click("웹에서 공식 제출");
    await pickAnswer(app.document);
    const confirm=app.document.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!;
    await act(async()=>confirm.click());
    await app.click("이 코드로 공식 제출");
    const sent=app.requests.find(request=>request.url===answerPath)!;
    assert.ok(sent);
    clock+=11000;
    await app.tick();
    assert.equal(sent.options?.signal?.aborted,false);
    assert.equal(app.document.querySelector('[data-assignment="other"]'),null);
    assert.match(app.document.querySelector('[data-assignment="assignment_01"]')!.textContent!,/접수 확인 중/);
    assert.doesNotMatch(app.document.querySelector('[data-assignment="assignment_01"]')!.textContent!,/미제출/);
    await app.leave(); await app.return();
    assert.equal(app.surface().hidden,true);
    assert.equal(sent.options?.signal?.aborted,false);
    await act(async()=>{
      if (outcome==="response lost") reject(new Error("connection closed"));
      else if (outcome==="conflict") resolve(Response.json({ok:false,error:{code:"submission_changed",message:"과제 설정이 바뀌었습니다."}},{status:409}));
      else resolve(Response.json({ok:true,result:{...answerReceipt,replayed:false}},{status:202}));
    });
    assert.equal(app.surface().hidden,false);
    const recovery=()=>app.document.querySelector('[data-testid="web-deadline-issue"]');
    const receipt=app.document.querySelector('[data-testid="web-submission-receipt"]');
    if (outcome==="accepted") {
      assert.equal(receipt?.getAttribute("data-submission-id"),"bsub_02");
      assert.equal(recovery(),null);
    } else {
      await app.tick();
      assert.equal(receipt,null);
      assert.equal(app.document.querySelector('[data-testid="web-submission-file"]'),null);
      assert.match(recovery()!.textContent!,outcome==="conflict" ? /새 접수번호를 받지 못했습니다/ : /접수 여부를 확인할 수 없습니다/);
      const link=recovery()!.querySelector("a")!;
      assert.equal(link.getAttribute("href"),`/app/student?course_key=${courseKey}&view=scores&assignment=assignment_01`);
      if (outcome==="conflict") {
        await act(async()=>link.click());
        assert.match(app.document.defaultView!.location.search,/view=scores&assignment=assignment_01/);
        assert.ok(app.document.querySelector('[data-score-assignment="assignment_01"]'));
      } else {
        const card=app.document.querySelector('[data-assignment="assignment_01"]')!;
        assert.match(card.textContent!, /접수 여부 확인 필요/);
        assert.doesNotMatch(card.textContent!, /미제출/);
        await app.leave(); changed=true; await app.return();
      }
      assert.equal(recovery(),null);
    }
    assert.equal(app.requests.filter(request=>request.url===answerPath).length,1);
  } finally {Date.now=originalNow; await app.dispose();}
});
}

for (const path of ["deadline", "navigation", "discard", "account change", "logout", "grant revoked"]) {
  test("React: a lost web POST is looked up without sending code again · " + path, async () => {
    let calls = 0, ended = false, changed = false, revoked = false;
    const originalNow = Date.now;
    Date.now = () => now + (ended ? 65000 : 0);
    const app = await mount(async url => {
      if (url.endsWith("/logout")) return Response.json({ok:true,
        result:{...bootstrap().result, authenticated:false, student:null, expires_at:null}});
      if (url.endsWith("/bootstrap")) {
        const auth = bootstrap();
        if (changed) auth.result.student.student_key = "20269999";
        return Response.json(auth);
      }
      if (url === answerPath) {
        if (++calls === 1) throw new Error("lost response");
        if (calls === 2) return Response.json({ok:false,error:{code:"receipt_not_found"}}, {status:404});
        if (calls === 3) return Response.json({ok:true,result:{...answerReceipt,student_key:"20269999"}});
        if (calls === 4) return Response.json({ok:true,result:{...answerReceipt,replayed:false}});
        return Response.json({ok:true,result:answerReceipt});
      }
      const {result} = practiceCourse();
      const row = {...result.overview.assignments[0], web_submission_revision: revoked ? undefined : revision,
        due_at:stamp(60000)};
      return Response.json({ok:true,result:{...result,student_key:changed?"20269999":studentKey,server_time:stamp(ended?65000:0),
        assignment_scope:url.endsWith("/assignment_01")?"assignment_01":null,overview:{...result.overview,assignments:[row]}}});
    });
    try {
      await app.click("웹에서 공식 제출"); await pickAnswer(app.document);
      await act(async()=>app.document.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
      await app.click("이 코드로 공식 제출");
      const lookup = () => app.document.querySelector<HTMLButtonElement>('[data-testid="web-receipt-lookup"]');
      const posts = () => app.requests.filter(r=>r.url===answerPath).map(r=>Object.fromEntries(new URLSearchParams(String(r.options?.body))));
      const id = posts()[0].request_id;
      assert.ok(lookup());
      assert.ok(app.document.activeElement === lookup());
      if (path === "account change") {await app.leave(); changed=true; await app.return();}
      if (path === "logout") await app.click("로그아웃");
      if (path === "discard") await app.click("조회 중단 및 미리보기 지우기");
      if (["account change","logout","discard"].includes(path)) {
        assert.ok(!lookup());
        assert.ok(!app.document.querySelector('[data-testid="web-submission-preview"]'));
        assert.equal(calls,1);
        return;
      }
      if (path === "navigation") {
        const link = app.document.querySelector<HTMLAnchorElement>('[data-testid="web-receipt-issue"] a')!;
        await act(async()=>link.click());
        assert.match(app.document.defaultView!.location.search,/view=scores/);
      }
      if (path === "deadline") ended = true;
      if (path === "grant revoked") revoked = true;
      await app.tick();
      assert.equal(calls,1);
      assert.ok(!app.document.querySelector('[data-testid="web-submission-preview"]'));
      assert.ok(lookup());
      for (let i = 0; i < 3; i++) {
        await app.click("접수번호만 조회");
        assert.ok(!app.document.querySelector('[data-testid="web-submission-receipt"]'));
        assert.match(app.document.body.textContent!, i ? /접수번호를 조회하지 못했습니다/ : /처리 중일 수 있으니/);
      }
      await app.click("접수번호만 조회");
      assert.ok(!lookup());
      assert.equal(app.document.querySelector('[data-testid="web-submission-receipt"]')?.getAttribute("data-submission-id"),"bsub_02");
      assert.equal(calls,5);
      for (const post of posts().slice(1)) assert.deepEqual(post,{request_id:id,action:"lookup",csrf:"synthetic_csrf"});
      const win = app.document.defaultView!;
      assert.ok(!win.location.href.includes(id) && !app.document.body.innerHTML.includes(id));
      assert.equal(win.localStorage.length + win.sessionStorage.length,0);
    } finally {Date.now = originalNow; await app.dispose();}
  });
}

for (const path of ["editor", "editor lookup", "different file", "different file lookup", "file only lookup", "logout"]) {
  test("React: brand navigation, draft shelf and unload warning follow the actual submitted code · " + path, async () => {
    const interrupted = path.endsWith("lookup"), draft = path !== "file only lookup", editor = path.startsWith("editor");
    const app = await mount(async (url, options) => {
      if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
      if (url.endsWith("/logout")) return Response.json({ok:true,result:{...bootstrap().result, authenticated:false,student:null,expires_at:null,courses:[]}});
      if (url === "/student/api/home") {
        const {result} = homeResult();
        return Response.json({ok:true,result:{...result,courses:[{course_key:courseKey,overview:practiceCourse().result.overview}]}});
      }
      if (url === "/student/api/privacy") return Response.json(privacyOverview("declined",1));
      if (url === practicePath) return new Response(practiceBytes,{headers:practiceHeaders});
      if (url === answerPath) {
        if (new URLSearchParams(String(options?.body)).get("action") === "lookup") return Response.json({ok:true,result:answerReceipt});
        if (interrupted) throw new Error("lost response");
        return Response.json({ok:true,result:{...answerReceipt,replayed:false}},{status:202});
      }
      const {result} = practiceCourse(), row = {...result.overview.assignments[0],web_submission_revision:revision};
      return Response.json({ok:true,result:{...result,assignment_scope:url.endsWith("/assignment_01")?"assignment_01":null,
        overview:{...result.overview,assignments:[row]}}});
    }, undefined, practiceLab);
    const doc = app.document, win = doc.defaultView!, code = "print('edited on this seat')";
    const guarded = () => !win.dispatchEvent(new win.Event("beforeunload",{cancelable:true}));
    const shelf = () => doc.querySelector('[data-testid="practice-drafts"]');
    const source = () => doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]')!;
    const edit = async (value:string) => act(async () => {
      Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(source(),value);
      source().dispatchEvent(new win.Event("input",{bubbles:true}));
    });
    const home = async () => {
      const event = new win.MouseEvent("click",{button:0,bubbles:true,cancelable:true});
      await act(async () => {doc.querySelector<HTMLAnchorElement>("header a")!.dispatchEvent(event);});
      assert.equal(event.defaultPrevented,true);
      assert.equal(win.location.pathname + win.location.search,"/app/student");
    };
    const resume = async () => {
      assert.match(shelf()!.textContent!,/작성 중인 답안 1개/);
      assert.match(shelf()!.textContent!,/신호 \/ 측정/);
      assert.ok(!doc.body.textContent!.includes(code));
      const link = shelf()!.querySelector("a")!;
      assert.equal(link.getAttribute("href"),"/app/student?course_key=come2201&assignment=assignment_01");
      await act(async () => link.click());
      await app.click("작성한 코드 이어서 실습");
      assert.equal(source().value,code);
    };
    const posts = () => app.requests.filter(r=>r.url===answerPath).map(r=>Object.fromEntries(new URLSearchParams(String(r.options?.body))));
    try {
      enablePracticeEditor(doc);
      assert.equal(guarded(),false);
      if (draft) {
        await app.click("브라우저에서 실습");
        assert.equal(guarded(),false);
        await edit(code);
        assert.equal(guarded(),true);
        await edit(practiceLab.lesson.starter);
        assert.equal(guarded(),false);
        await edit(code);
        await app.click("닫기");
        await home();
        assert.equal(guarded(),true);
        await resume();
        if (editor) await app.click("제출 전 확인하기");
        else await app.click("닫기");
      }
      if (path !== "logout") {
        if (!editor) {await app.click("웹에서 공식 제출"); await pickAnswer(doc);}
        await act(async () => doc.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
        await app.click("이 코드로 공식 제출");
        assert.equal(posts().length,1);
        assert.equal(Buffer.from(posts()[0].source,"base64url").toString(),editor ? code : answerFile);
        if (interrupted) {
          await home();
          assert.equal(guarded(),true);
          assert.equal(shelf(),null);
          await app.click("접수번호만 조회");
          assert.deepEqual(posts().slice(1),[{request_id:posts()[0].request_id,action:"lookup",csrf:"synthetic_csrf"}]);
        }
        assert.ok(doc.querySelector('[data-testid="web-submission-receipt"]'));
        assert.equal(guarded(),draft && !editor);
        await home();
        if (draft && !editor) {await resume(); await app.click("닫기");}
        else assert.equal(shelf(),null);
        if (editor) {
          // An acknowledged draft can still be revised, relative to the accepted code.
          const task = doc.querySelector<HTMLButtonElement>('button[aria-label^="신호 / 측정"][aria-label$="실습 이어가기"]')!;
          await act(async () => task.click());
          await app.click("작성한 코드 이어서 실습");
          assert.equal(source().value,code);
          assert.equal(guarded(),false);
          await edit(code + " # revision");
          assert.equal(guarded(),true);
          await edit(code);
          assert.equal(guarded(),false);
          await app.click("닫기");
        }
      }
      await app.click("로그아웃");
      assert.match(doc.body.textContent!,/학생 로그인/);
      assert.equal(shelf(),null);
      assert.equal(guarded(),false);
      assert.equal(win.localStorage.length + win.sessionStorage.length,0);
    } finally {await app.dispose();}
  });
}

for (const scores of [false,true]) test("React: report access stays in the current "+(scores ? "score" : "assignment")+" card, including browser Back",async()=>{
  const {result}=practiceCourse();
  const row={...result.overview.assignments[0],report_enabled:true};
  const receipt={assignment_id:row.assignment_id,assignment_key:row.assignment_key,title:row.title,submission_id:"receipt_01",
    received_at:stamp(-60000),code_version:"a".repeat(64),state:"published",score:3,max_score:10,published_at:stamp(0),version:1};
  const app=await mount(async url=>{
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined",1));
    if (url.endsWith("/report")) return Response.json({ok:true,result:{
      schema_version:1,student_key:studentKey,course_key:courseKey,assignment_id:row.assignment_id,
      editable:true,title:row.title,template_version:1,head:"",commit:"",history:[],
      blocks:[{id:"part_0",title:"목적",prompt:"목표를 적으세요.",markdown:"",required:true,evidence:null}],
      submissions:[{...receipt,submission_id:"newer",version:2},receipt],
    }});
    return Response.json({ok:true,result:{...result,overview:{...result.overview,
      assignments:[row,{...row,assignment_id:"unavailable",report_enabled:false},
        {...row,assignment_id:"scheduled",opens_at:stamp(50000)}],latest:[receipt],history:[receipt]}}});
  }, "?course_key="+courseKey+(scores ? "&view=scores" : ""));
  try {
    const doc=app.document, win=doc.defaultView!, original=win.location.href;
    enablePracticeEditor(doc);
    const buttons=doc.querySelectorAll<HTMLButtonElement>('[data-testid="'+(scores?"score-report-open":"report-open")+'"]');
    assert.equal(buttons.length,1);
    assert.ok(buttons[0].closest(scores?'[data-score-assignment="assignment_01"]':'[data-assignment="assignment_01"]'));
    const back=async(action:()=>void)=>act(async()=>{
      const popped=new Promise<void>(resolve=>win.addEventListener("popstate",()=>resolve(),{once:true}));
      action(); await popped;
    });
    await act(async()=>buttons[0].click());
    assert.equal(win.location.href,original);
    assert.doesNotMatch(JSON.stringify(win.history.state),/receipt_01|synthetic_csrf|20260001/);
    const crumb=doc.querySelector('[data-testid="report-location"]')!;
    assert.equal(crumb.children.length,3);
    assert.match(crumb.textContent!,scores ? /내 수업.*내 점수.*실습 보고서/ : /내 수업.*실습 과제.*실습 보고서/);
    assert.equal(doc.querySelector<HTMLSelectElement>('[data-testid="report-submission"]')!.value,scores ? receipt.submission_id : "newer");
    assert.equal(app.requests.filter(r=>r.url.endsWith("/report")).length,1);
    await back(()=>doc.querySelector<HTMLButtonElement>('[data-testid="report-close"]')!.click());
    assert.equal(doc.querySelector("dialog[open]"),null);
    assert.equal(doc.activeElement,buttons[0]);
    await act(async()=>buttons[0].click());
    if (scores) {
      const text=doc.querySelector<HTMLTextAreaElement>('[data-testid="report-markdown"]')!;
      await act(async()=>{
        Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(text,"작성 중인 답안");
        text.dispatchEvent(new win.Event("input",{bubbles:true}));
      });
      await back(()=>win.history.back());
      assert.match(doc.querySelector("dialog[open] [role=alert]")!.textContent!,/사라집니다/);
      await act(async()=>app.button("취소").click());
      assert.equal(doc.querySelector<HTMLTextAreaElement>('[data-testid="report-markdown"]')!.value,"작성 중인 답안");
      await back(()=>win.history.back());
      await back(()=>app.button("저장하지 않고 닫기").click());
    } else await back(()=>win.history.back());
    assert.equal(win.location.href,original);
    assert.equal(doc.querySelector("dialog[open]"),null);
    assert.equal(doc.activeElement,buttons[0]);
    assert.ok(app.requests.filter(r=>r.options?.method==="POST").every(r=>r.url.endsWith("/assignments/assignment_01/report")
      && new URLSearchParams(String(r.options?.body)).get("action")==="load"));
  } finally {await app.dispose();}
});
