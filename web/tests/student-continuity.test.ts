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
import {gradingNotice, parseCourse, StudentContractError, type Bootstrap} from "../src/features/student/model.ts";
import {fetchMaterial,fetchPracticeZip,fetchSubmittedZip,parseMaterialCatalog} from "../src/features/student/workbench.ts";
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
// Compile the same source once per test process, without writing generated
// JS to disk. Each mount still evaluates the module in a fresh module map
// with its own browser, imports, student identity and test-specific fixtures.
const compiledModules = new Map<string, (require: (path: string) => unknown, module: {exports: unknown}, exports: unknown) => void>();
function loadPortal(lab?: PracticePackage): ComponentType {
  const require = createRequire(import.meta.url), modules = new Map<string, {exports: unknown}>();
  function load(filename: string): unknown {
    if (modules.has(filename)) return modules.get(filename)!.exports;
    if (lab && filename.endsWith("practicePackage.ts")) return {decodePracticePackage:async () => lab};
    if (filename.endsWith(".css")) return {default: new Proxy({}, {get: (_object, key) => key}), __esModule: true};
    const module = {exports: {}}; modules.set(filename, module);
    if (!compiledModules.has(filename)) {
      const compiled = ts.transpileModule(readFileSync(filename, "utf8"), {compilerOptions: {
        jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true,
      }}).outputText;
      const evaluate = new Function("require", "module", "exports", compiled);
      compiledModules.set(filename, (require, module, exports) => evaluate(require, module, exports));
    }
    compiledModules.get(filename)!((specifier: string) => specifier.startsWith(".") ? load(resolve(dirname(filename), /\.(tsx?|css)$/.test(specifier) ? specifier : `${specifier}.ts`)) : require(specifier), module, module.exports);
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

for (const failure of ["stale", "unknown", "blur during review", "blur during disconnect"] as const) {
  test("React: IDE disconnect protects the active lesson · " + failure, async () => {
    const review = "1234567890." + "b".repeat(64);
    const active = {schema_version:1, course_key:courseKey, student_key:studentKey, session_count:0,
      approval_count:0, claim_count:1, connected_at:null, last_seen_at:null, review, disconnected:false};
    let release!: (value: Response) => void;
    const actions: string[] = [];
    const app = await mount(async (url, options) => {
      if (!url.endsWith("/ide-connection")) return Response.json(url.endsWith("/bootstrap") ? bootstrap() :
        url.endsWith("/claims") ? claimResult() : courseResult());
      const form = new URLSearchParams(String(options?.body)), action = form.get("action")!;
      assert.equal(form.get("csrf"), "synthetic_csrf");
      assert.equal(options?.method, "POST");
      actions.push(action);
      if (action === "disconnect") {
        assert.equal(form.get("confirm"), "disconnect");
        assert.equal(form.get("review"), review);
        if (failure === "stale") return Response.json({error:{code:"ide_connection_changed"}}, {status:409});
        if (failure === "unknown") throw new TypeError("connection failed");
      }
      if (failure === "blur during " + action) return await new Promise<Response>(done => { release = done; });
      return Response.json({ok:true, result:active});
    });
    try {
      const doc = app.document, win = doc.defaultView!;
      win.HTMLDialogElement.prototype.showModal = function() { this.open = true; };
      win.HTMLDialogElement.prototype.close = function() { this.open = false; this.dispatchEvent(new win.Event("close")); };
      assert.equal(doc.querySelector("dialog button"), null);
      await app.click("이 실습 연결 코드 발급");
      assert.ok(app.code());
      assert.deepEqual(actions, []);
      await app.click("IDE 연결 관리");
      assert.ok(doc.querySelector("dialog[open]"));
      if (failure !== "blur during review") {
        assert.match(doc.querySelector("dialog")!.textContent!, /소프트웨어 설계.*01분반/);
        await app.click("이 수업의 IDE 연결 해제");
        assert.equal(app.code(), null);
      }
      if (failure.startsWith("blur")) {
        const signal = app.requests.findLast(request => request.url.endsWith("ide-connection"))!.options!.signal!;
        await app.leave();
        assert.equal(signal.aborted, failure === "blur during review");
        assert.equal(doc.querySelector("dialog[open]"), null);
        await app.return();
        await act(async () => release(Response.json({ok:true, result:failure === "blur during review" ? active :
          {...active, disconnected:true, review:null, claim_count:0}})));
        await app.settle();
        assert.equal(doc.querySelector("dialog[open], dialog button"), null);
      } else {
        assert.match(doc.querySelector("dialog [role=alert]")!.textContent!,
          failure === "stale" ? /해제하지 않았습니다/ : /결과를 확인하지 못했습니다/);
        assert.doesNotMatch(doc.querySelector("dialog")!.textContent!, /이 수업의 IDE 연결 해제/);
        await app.click("상태 다시 확인");
        assert.deepEqual(actions, ["review", "disconnect", "review"]);
      }
      assert.equal(actions.filter(value => value === "disconnect").length, failure === "blur during review" ? 0 : 1);
    } finally { await app.dispose(); }
  });
}

for (const mode of ["valid", "expired", "replaced", "offline", "proxy", "blur", "same student", "timed out"] as const) {
  test("React: unattended seat rechecks only its own visible login · " + mode, async t => {
    t.mock.timers.enable({apis:["setTimeout"]});
    let scope = "a".repeat(64), reads = 0;
    const other = "b".repeat(64);
    const advance = (ms: number) => act(async () => t.mock.timers.tick(ms));
    let reply!: (response: Response) => void;
    const app = await mount(async (url, options) => {
      if (url.endsWith("/bootstrap")) return Response.json({ok:true, result:{...bootstrap().result, navigation_scope:scope}});
      assert.equal(url, "/student/api/session");
      assert.equal(options?.method, "GET");
      reads++;
      if (mode === "blur" || mode === "timed out") return new Promise<Response>((resolve, reject) => {
        reply = resolve;
        if (mode === "timed out") options!.signal!.addEventListener("abort", () => reject(new Error("test timeout")));
      });
      if (mode === "offline") throw new TypeError("offline");
      if (mode === "proxy") return new Response("<h1>Sign in</h1>", {status:401});
      if (mode === "expired") return Response.json({ok:false, error:{code:"login_required"}}, {status:401});
      return Response.json({ok:true, result:{expires_in:540, navigation_scope:mode === "replaced" ? other : scope}});
    }, "?view=account");
    try {
      const doc = app.document;
      const field = doc.querySelector<HTMLInputElement>('[name="current_password"]')!;
      field.focus(); field.value = "in progress";
      const ended = () => doc.querySelector('[data-testid="student-seat-ended"]');
      await advance(14999);
      assert.equal(reads, 0);
      await advance(5002);
      assert.equal(reads, 1);
      if (mode === "valid") {
        assert.ok(doc.activeElement === field && field.value === "in progress" && !app.surface().hidden);
        await advance(20001);
        assert.equal(reads, 2);
      } else if (mode === "blur" || mode === "same student") {
        await app.leave();
        await advance(45000);
        assert.equal(reads, 1);
        if (mode === "same student") scope = other;
        await app.return();
        if (mode === "blur") {
          assert.ok(app.requests.find(r=>r.url.endsWith("/session"))!.options!.signal!.aborted);
          await act(async () => reply(Response.json({ok:false,error:{code:"login_required"}},{status:401})));
          assert.ok(!ended() && !app.surface().hidden && field.value === "");
        } else assert.ok(ended());
      } else if (mode === "expired" || mode === "replaced") {
        assert.ok(ended() && !field.isConnected);
        assert.ok(!doc.body.textContent?.includes(studentKey));
        assert.equal(doc.defaultView!.location.search, "");
        const requests = app.requests.length;
        await app.leave(); await app.return(); await advance(60000);
        assert.ok(ended()); assert.equal(app.requests.length, requests);
      } else {
        if (mode === "timed out") {
          assert.ok(!app.surface().hidden);
          await advance(10000);
        }
        assert.ok(!ended() && app.surface().hidden && field.value === "");
        await advance(30000); assert.equal(reads, 1);
        await app.click("다시 확인");
        assert.ok(!app.surface().hidden && field.isConnected && field.value === "");
      }
      assert.ok(!app.requests.some(r=>r.options?.method === "POST"));
    } finally { await app.dispose(); }
  });
}

test("React: the skip link targets the visible student status while private content is hidden", async () => {
  const app = await mount();
  try {
    const target = () => {
      const matches = app.document.querySelectorAll<HTMLElement>("#main");
      assert.equal(matches.length, 1);
      assert.equal(matches[0].closest('[hidden],[inert],[aria-hidden="true"]'), null);
      assert.equal(matches[0].tabIndex, -1);
      return matches[0];
    };
    const course = target();
    await app.leave();
    assert.equal(target().getAttribute("role"), "status");
    await app.return();
    assert.equal(target(), course);
  } finally { await app.dispose(); }
});

// One synthetic main.py, saved as a single-file ZIP without a comment.
const sourceBytes = Buffer.from("UEsDBBQAAAAAAAAAIQAGHuE8CQAAAAkAAAAHAAAAbWFpbi5weXByaW50KDEpClBLAQIUAxQAAAAAAAAAIQAGHuE8CQAAAAkAAAAHAAAAAAAAAAAAAACAAQAAAABtYWluLnB5UEsFBgAAAAABAAEANQAAAC4AAAAAAA==","base64");
const sourceReceipt = {assignment_id:"assignment_01", assignment_key:"week09", title:"Iterator 실습",
  submission_id:"bsub_own", received_at:stamp(-60000), code_version:"sha256:"+"a".repeat(64), version:2,
  score:9, max_score:10, state:"published", published_at:stamp(-5000), feedback_policy:"score_only" as const};
const sourceName="submission-v2-bsub_own.zip";
const sourcePath="/student/api/course/come2201/submissions/bsub_own/source";
const sourceHeaders={
  "Content-Length":String(sourceBytes.byteLength), "Content-Type":"application/zip",
  "X-Autograde-Submission":sourceReceipt.submission_id, "X-Autograde-Source":sourceReceipt.code_version,
  "Content-Disposition":'attachment; filename="'+sourceName+'"',
  "X-Autograde-SHA256":"sha256:c0491e74717f6f15cb352e8de544ab1f608cc3905b147130f5b95e12ce9340b7",
};
const sourceResponse=()=>new Response(sourceBytes,{headers:sourceHeaders});
function sourceCourse(focused=false) {
  const {result}=courseResult();
  return {ok:true,result:{...result,assignment_scope:focused?sourceReceipt.assignment_id:null,
    overview:{...result.overview,latest:[sourceReceipt],history:[sourceReceipt]}}};
}

test("submitter's ZIP is a single exact no-store POST bound to the selected receipt",async()=>{
  const request=new AbortController();
  let calls=0;
  const {blob,filename}=await fetchSubmittedZip(courseKey,"csrf-proof",sourceReceipt,request.signal,async(path,options)=>{
    calls++;
    assert.equal(path,sourcePath);
    assert.equal(options?.method,"POST");assert.equal(options?.redirect,"error");
    assert.equal(options?.mode,"same-origin");assert.equal(options?.credentials,"same-origin");
    assert.equal(options?.cache,"no-store");assert.equal(options?.signal,request.signal);
    assert.deepEqual(Object.fromEntries(new URLSearchParams(String(options?.body))),
      {csrf:"csrf-proof",assignment_id:"assignment_01",code_version:sourceReceipt.code_version});
    return sourceResponse();
  });
  assert.equal(calls,1);assert.equal(filename,sourceName);
  assert.deepEqual(Buffer.from(await blob.arrayBuffer()),sourceBytes);
  for(const fields of [{assignment_id:"a/b"},{submission_id:"bsub_../other"},{version:0},{code_version:"fake"}])
    await assert.rejects(fetchSubmittedZip(courseKey,"proof",{...sourceReceipt,...fields},request.signal,
      async()=>assert.fail("invalid receipt sent")),StudentContractError);
  request.abort();
  await assert.rejects(fetchSubmittedZip(courseKey,"csrf",sourceReceipt,request.signal,
    async()=>assert.fail("cancelled fetch sent")), {name:"AbortError"});
});

test("submitted ZIP rejects untrusted filenames, mismatched versions, oversize and damaged transfers",async()=>{
  const fetchZip=(response:Response)=>fetchSubmittedZip(courseKey,"csrf",sourceReceipt,new AbortController().signal,async()=>response);
  for(const [header,value] of Object.entries({
    "Content-Type":"text/html","Content-Length":String(25*1024*1024+1),"Content-Disposition":'attachment; filename="../solution.zip"',
    "X-Autograde-Submission":"bsub_other","X-Autograde-Source":"sha256:"+"b".repeat(64),"X-Autograde-SHA256":"sha256:"+"c".repeat(64)
  })){
    const altered=sourceResponse();altered.headers.set(header,value);
    await assert.rejects(fetchZip(altered),StudentContractError);
    const missing=sourceResponse();missing.headers.delete(header);
    await assert.rejects(fetchZip(missing),StudentContractError);
  }
  const corrupt=Buffer.from(sourceBytes);corrupt[37]^=1;
  for(const body of [sourceBytes.subarray(0,-1),Buffer.concat([sourceBytes,Buffer.alloc(1)]),corrupt])
    await assert.rejects(fetchZip(new Response(body,{headers:sourceHeaders})),StudentContractError);
  for(const status of [401,403,404,409,413,429,503]){
    const response=Response.json({error:{message:"sensitive file path"}},{status});
    await assert.rejects(fetchZip(response), (err:Error)=>{
      assert.doesNotMatch(err.message,/sensitive/);
      assert.equal((err as Error & {status:number}).status,status);
      return true;
    });
  }
});

test("React: explicit submitted ZIP confirmation, keyboard cancellation and URL cleanup",async t=>{
  const sent:string[]=[],saved:string[]=[],released:string[]=[];
  const app=await mount(async url=>{
    if(url.endsWith("/bootstrap"))return Response.json(bootstrap());
    if(url.endsWith("/privacy"))return Response.json(privacyOverview("declined",1));
    if(url===sourcePath){sent.push(url);return sourceResponse();}
    return Response.json(sourceCourse());
  },"?course_key=come2201&view=scores");
  const win=app.document.defaultView!;
  win.HTMLAnchorElement.prototype.click=function(){saved.push(this.download);};
  t.mock.method(URL,"createObjectURL",()=>"blob:own");
  t.mock.method(URL,"revokeObjectURL",(value:string)=>released.push(value));
  try{
    const row=app.document.querySelector<HTMLDetailsElement>("#history-bsub_own")!;
    row.parentElement!.closest("details")!.open=true;row.open=true;
    const button=(suffix:string)=>row.querySelector<HTMLButtonElement>('[data-testid="student-source-'+suffix+'"]')!;
    await act(async()=>button("toggle").click());
    assert.match(row.textContent!,/공용 PC.*개인정보.*휴지통/);
    assert.equal(button("cancel"),app.document.activeElement);
    await act(async()=>button("cancel").dispatchEvent(new win.KeyboardEvent("keydown",{bubbles:true,key:"Escape"})));
    assert.equal(button("toggle"),app.document.activeElement);
    assert.equal(button("confirm"),null);
    await act(async()=>button("toggle").click());
    assert.equal(sent.length,0);
    await act(async()=>{button("confirm").click();button("confirm").click();});
    for(let i=0;i<20&&!saved.length;i++)await app.settle();
    assert.deepEqual(saved,[sourceName]);assert.deepEqual(sent,[sourcePath]);
    assert.match(row.textContent!,/다운로드 목록/);
    assert.equal(button("toggle"),app.document.activeElement);
  }finally{await app.dispose();}
  assert.deepEqual(released,["blob:own"]);
});

test("React: cancel, tab switch and replacement seat never save late ZIP bytes",async()=>{
  let finish!:(response:Response)=>void, changed=false;
  const app=await mount(async url=>{
    if(url.endsWith("/bootstrap")){
      const body=bootstrap();
      if(changed)body.result.student.student_key="20260002";
      return Response.json(body);
    }
    if(url.endsWith("/privacy"))return Response.json(privacyOverview("declined",1));
    if(url===sourcePath)return new Promise<Response>(resolve=>{finish=resolve;});
    return Response.json(sourceCourse(true));
  },"?course_key=come2201&view=scores&assignment=assignment_01");
  let saved=false;
  app.document.defaultView!.HTMLAnchorElement.prototype.click=function(){saved=true;};
  try{
    const click=async(suffix:string)=>act(async()=>app.document.querySelector<HTMLButtonElement>(
      '[data-score-assignment="assignment_01"] [data-testid="student-source-'+suffix+'"]')!.click());
    for(const step of ["cancel","leave"]){
      await click("toggle");await click("confirm");
      const latest=app.requests.filter(item=>item.url===sourcePath).at(-1)!;
      assert.equal(latest.options?.signal?.aborted,false);
      if(step==="cancel")await click("cancel");
      else {await app.leave();changed=true;await app.return();}
      assert.equal(latest.options?.signal?.aborted,true);
      await act(async()=>finish(sourceResponse()));
      await app.settle();
      assert.equal(saved,false);
    }
    assert.equal(app.requests.filter(item=>item.url===sourcePath).length,2);
    assert.equal(app.document.querySelector('[data-testid="student-source-toggle"]'),null);
  }finally{await app.dispose();}
});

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

const sizedPractice = {...practiceHeaders, "Content-Length":String(practiceBytes.length)};
function interruptedPractice(error?: Error, prefix = practiceBytes.subarray(0, 31), headers: HeadersInit = sizedPractice) {
  let first = true;
  return new Response(new ReadableStream<Uint8Array>({
    pull(controller) {
      if (first) { first = false; controller.enqueue(prefix); }
      else if (error) controller.error(error);
      else controller.close();
    },
  }), {headers});
}

test("practice ZIP starts over once after a broken 200 stream, retaining only the complete second body", async () => {
  for (const failed of [
    interruptedPractice(new TypeError("socket closed")), interruptedPractice(),
    interruptedPractice(new TypeError("connection lost"), practiceBytes.subarray(0, 2), practiceHeaders),
    interruptedPractice(undefined, practiceBytes.subarray(0, 0)),
  ]) {
    const {signal} = new AbortController();
    const requests: RequestInit[] = [];
    const blob = await fetchPracticeZip(courseKey, "assignment_01", "proof + &", signal, async (url, init) => {
      assert.equal(url, practicePath);
      assert.ok(init);
      requests.push(init);
      if (requests.length === 1) return failed;
      assert.ok(!failed.body?.locked);
      return new Response(new ReadableStream<Uint8Array>({start(controller) {
        for (const part of [practiceBytes.subarray(0, 1), practiceBytes.subarray(1, 3), practiceBytes.subarray(3)]) {
          controller.enqueue(part);
        }
        controller.close();
      }}), {headers:sizedPractice});
    });
    assert.equal(requests.length, 2);
    assert.deepEqual(requests[1], requests[0]);
    for (const init of requests) {
      assert.equal(init.signal, signal);
      assert.equal(init.body, "csrf=proof+%2B+%26");
      assert.equal(init.method, "POST");
      assert.equal(init.credentials, "same-origin");
      assert.equal(init.mode, "same-origin");
      assert.equal(init.cache, "no-store");
      assert.equal(init.redirect, "error");
    }
    assert.equal(blob.type, "application/zip");
    assert.deepEqual(Buffer.from(await blob.arrayBuffer()), practiceBytes);
  }
});

test("practice ZIP validates each response independently and never retries status, header or format errors", async () => {
  for (const retry of [false, true]) {
    const redirected = interruptedPractice();
    Object.defineProperty(redirected, "redirected", {value:true});
    for (const failure of [
      ...[206,302,401,403,404,409,429,500,502,503,504].map(status => new Response("denied", {status})),
      redirected, new Response(null, {headers:sizedPractice}), new TypeError("fetch failed"),
      interruptedPractice(new Error("read failure")), interruptedPractice(new DOMException("Stopped", "AbortError")),
      interruptedPractice(undefined, Buffer.from("not a zip")),
      interruptedPractice(new TypeError("socket closed"), Buffer.from("invalid")),
      interruptedPractice(undefined, undefined, {"Content-Type":"text/html", "Content-Length":"300"}),
      ...["0","2","30","12.5","-1","16777216"].map(size => interruptedPractice(undefined, undefined,
        {...practiceHeaders, "Content-Length":size})),
      new Response(practiceBytes.subarray(0,-1), {headers:practiceHeaders}),
      new Response(Buffer.alloc(practiceBytes.length), {headers:sizedPractice}),
      new Response(Buffer.concat([practiceBytes, Buffer.from("excess")]), {headers:sizedPractice}),
      new Response(Buffer.concat([practiceBytes.subarray(0,-25), Buffer.alloc(25)]), {headers:sizedPractice}),
    ]) {
      let calls = 0;
      await assert.rejects(fetchPracticeZip(courseKey, "assignment_01", "proof", new AbortController().signal, async () => {
        calls++;
        if (retry && calls === 1) return interruptedPractice();
        if (failure instanceof Error) throw failure;
        return failure;
      }), (error:Error) => {
        assert.doesNotMatch(error.message, /다운로드가 중단/);
        if (failure instanceof Response && failure.status !== 200) {
          assert.equal((error as Error & {status:number}).status, failure.status);
        }
        return true;
      });
      assert.equal(calls, retry ? 2 : 1);
    }
  }
});

test("practice ZIP stops after two interrupted bodies and respects cancellation on either read", async () => {
  for (const cancel of [0, 1, 2]) {
    const controller = new AbortController();
    let calls = 0;
    await assert.rejects(fetchPracticeZip(courseKey, "assignment_01", "proof", controller.signal, async () => {
      calls++;
      if (calls !== cancel) return interruptedPractice(calls === 2 ? new TypeError("private diagnostic") : undefined);
      return new Response(new ReadableStream<Uint8Array>({
        pull(stream) {
          controller.abort();
          stream.error(new TypeError("socket interrupted by abort"));
        },
      }, {highWaterMark:0}), {headers:sizedPractice});
    }), cancel ? {name:"AbortError"} : {code:"practice_download_interrupted", message:/다운로드가 중단.*다시 시도/});
    assert.equal(calls, cancel || 2);
  }
});

test("practice ZIP support shows only a valid request ID from the final interrupted response", async () => {
  const final = "0123456789abcdef".repeat(2);
  const fallback = "연습 ZIP 다운로드가 중단되었습니다. 연결을 확인하고 다시 시도하세요.";
  for (const header of [final, undefined, "", final.toUpperCase(), final.slice(1), final + "a",
    final + ", " + final, "g".repeat(32), "private diagnostic"]) {
    let calls = 0;
    await assert.rejects(fetchPracticeZip(courseKey, "assignment_01", "proof", new AbortController().signal, async () => {
      const id = ++calls === 1 ? "a".repeat(32) : header;
      const headers = new Headers(sizedPractice);
      if (id !== undefined) headers.set("x-request-id", id);
      return interruptedPractice(new TypeError("private diagnostic"), undefined, headers);
    }), {code:"practice_download_interrupted", message:header === final
      ? fallback + " 문제가 계속되면 교수자에게 다음 요청 ID를 알려 주세요. " + final : fallback});
    assert.equal(calls, 2);
  }
});

test("practice ZIP retries never apply to course material downloads", async () => {
  const item = parseMaterialCatalog(materialResult(), courseKey)!.items[0];
  for (const failure of [new TypeError("socket closed"), undefined]) {
    let calls = 0;
    await assert.rejects(fetchMaterial(item, courseKey, "proof", new AbortController().signal, async () => {
      calls++;
      return interruptedPractice(failure, undefined, {...practiceHeaders, "Content-Length":String(item.size_bytes)});
    }), failure ?? StudentContractError);
    assert.equal(calls, 1);
  }
});

test("practice download distinguishes a broken lab from a busy queue without echoing server diagnostics", async () => {
  const signal = new AbortController().signal;
  const read = (response:Response) => fetchPracticeZip(courseKey, "assignment_01", "proof", signal, async () => response);
  const failure = (code:string, message="private diagnostic", ok=false) =>
    Response.json({ok,error:{code,message}}, {status:503});
  await assert.rejects(read(failure("practice_unavailable")), {code:"practice_unavailable",message:/과제명.*실습 파일 확인/});
  await assert.rejects(read(failure("lab_busy")), {code:"lab_busy",message:/요청이 많습니다.*잠시 후/});
  for (const response of [
    failure("practice_unavailable", "x".repeat(4096)), failure("practice_unavailable", "private diagnostic", true),
    failure("unknown"), new Response('{"ok":false,"error":{"code":"practice_unavailable"}}', {status:503}),
    new Response("{", {status:503, headers:{"Content-Type":"application/json"}}),
  ]) {
    await assert.rejects(read(response), {code:"practice_download_failed",message:/잠시 후.*계속되면/});
  }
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

test("React: practice ZIP only creates one temporary link for a validated download, never for discarded bodies", async t => {
  let attempts = 0;
  const lastId = "0123456789abcdef".repeat(2);
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url === practicePath) {
      attempts++;
      return attempts === 4 ? new Response(practiceBytes, {headers:sizedPractice})
        : interruptedPractice(attempts === 2 ? new TypeError("private diagnostic") : undefined, undefined,
          {...sizedPractice, "X-Request-ID":attempts === 2 ? lastId : "a".repeat(32)});
    }
    return Response.json(practiceCourse());
  });
  const blobs:Blob[] = [], revoked:string[] = [], saved:string[] = [];
  t.mock.method(URL, "createObjectURL", (blob:Blob) => {blobs.push(blob); return "blob:completed";});
  t.mock.method(URL, "revokeObjectURL", (url:string) => revoked.push(url));
  app.document.defaultView!.HTMLAnchorElement.prototype.click = function() {saved.push(this.href);};
  try {
    await app.click("연습 ZIP 받기");
    assert.equal(attempts, 2);
    assert.match(app.document.body.textContent!, /다운로드가 중단.*다시 시도/);
    assert.ok(app.document.querySelector('[data-testid="practice-download"]')!.parentElement!
      .querySelector('[role="alert"]')!.textContent!.endsWith(lastId));
    assert.doesNotMatch(app.document.body.textContent!, /private diagnostic/);
    assert.equal(blobs.length + saved.length, 0);
    await app.click("연습 ZIP 받기");
    assert.equal(attempts, 4);
    assert.ok(!app.document.body.textContent!.includes(lastId));
    assert.deepEqual(saved, ["blob:completed"]);
    assert.equal(blobs.length, 1);
    assert.deepEqual(Buffer.from(await blobs[0].arrayBuffer()), practiceBytes);
    assert.equal(app.document.querySelector("a[download]"), null);
    assert.deepEqual(app.requests.filter(r=>r.options?.method==="POST").map(r=>r.url), Array(4).fill(practicePath));
  } finally {await app.dispose();}
  assert.deepEqual(revoked, ["blob:completed"]);
});

test("React: leaving during a broken practice ZIP body prevents replay in the next session", async t => {
  let reader!: ReadableStreamDefaultController<Uint8Array>;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url !== practicePath) return Response.json(practiceCourse());
    return new Response(new ReadableStream<Uint8Array>({start(stream) {
      reader = stream;
      stream.enqueue(practiceBytes.subarray(0, 30));
    }}), {headers:sizedPractice});
  });
  const links = t.mock.method(URL, "createObjectURL");
  try {
    await app.click("연습 ZIP 받기");
    assert.ok(app.button("연습 ZIP 받는 중…").disabled);
    await app.leave();
    assert.equal(app.requests.find(r=>r.url===practicePath)!.options!.signal!.aborted, true);
    await app.return();
    await act(async () => reader.error(new TypeError("broken connection")));
    await app.settle();
    assert.deepEqual(app.requests.filter(r=>r.options?.method==="POST").map(r=>r.url), [practicePath]);
    assert.equal(links.mock.callCount(), 0);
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

test("React: a reopened IDE submission over a minute old follows publication with one read per tick", async () => {
  const scoped = `/student/api/course/${courseKey}/assignments/assignment_01`;
  let state = "running", visible = false, reads = 0;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    assert.equal(url, scoped);
    reads++;
    const {result} = courseResult();
    const attempt = {assignment_id:"assignment_01", assignment_key:"week09", title:"Iterator 실습",
      submission_id:"bsub_ide", received_at:stamp(-75000), code_version:"a".repeat(64), version:1,
      state, score:visible ? 7 : null, max_score:visible ? 10 : null, published_at:visible ? stamp(0) : null};
    return Response.json({ok:true, result:{...result, assignment_scope:attempt.assignment_id,
      overview:{...result.overview, latest:[attempt], history:[attempt]}}});
  }, `?course_key=${courseKey}&view=scores&assignment=assignment_01`);
  try {
    assert.equal(reads, 1);
    assert.equal(app.document.querySelector("[data-web-receipt]"), null);
    assert.match(app.document.body.textContent!, /1초마다 자동 갱신/);
    assert.match(app.document.body.textContent!, /동시에 제출한 답안/);
    assert.doesNotMatch(app.document.body.textContent!, /교수자에게 접수번호/);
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
    await app.tick();
    await app.click("상태 새로고침");
    await app.tick();
    assert.equal(readCount(),before + 2, "a manual check should join a slow automatic read");
    assert.equal(app.requests.at(-1)?.options?.signal?.aborted,false);
    assert.ok(app.button("상태 새로고침").disabled);
    await act(async () => finish(result("running"))); await app.settle();
    assert.equal(app.button("상태 새로고침").disabled,false);
    mode = "offline";
    await app.tick();
    assert.match(card.textContent!,/마지막 접수 기록.*상태 새로고침.*접수번호 sub_two/);
    assert.doesNotMatch(card.textContent!,/가장 최근 제출|접수 후|8 \/ 10점/);
    assert.equal(card.getAttribute("data-newest"),"false");
    mode = "published";
    await app.click("다시 조회");
    assert.match(card.textContent!,/8 \/ 10점.*9 \/ 10점/);
    assert.equal(card.getAttribute("data-newest"),"true");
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

const awaitingCourse = {...course, status:"pending", request_status:"pending", enrolled:false, eligible:false, can_withdraw:true};
test("React: the first pending course can open without a tab switch or a second timer", async () => {
  let reads = 0, finish!: (response:Response) => void;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) {
      if (++reads > 1) return new Promise<Response>(resolve => {finish = resolve;});
      return Response.json({ok:true, result:{...bootstrap().result,courses:[awaitingCourse]}});
    }
    return Response.json(url.endsWith("/privacy") ? privacyOverview("declined",1) : homeResult());
  }, "");
  try {
    assert.equal(reads,1);
    assert.equal(app.requests.filter(r => r.url.endsWith("/home")).length,0);
    await app.tick(); await app.tick();
    assert.equal(reads,2);
    await act(async () => finish(Response.json(bootstrap())));
    assert.match(app.document.body.textContent!,/Iterator 실습/);
    assert.match(app.document.body.textContent!,/수강이 확인되었습니다/);
    await app.tick();
    assert.equal(reads,2);
    assert.equal(app.requests.filter(r => r.url.endsWith("/home")).length,2);
    assert.equal(app.requests.filter(r => r.options?.method === "POST").length,0);
  } finally {await app.dispose();}
});

test("React: a pending enrollment poll cannot survive a hidden tab, a logout or a withdrawal", async () => {
  for (const action of ["숨김","로그아웃","신청 취소"]) {
    let reads = 0, finish!: (response:Response) => void;
    const app = await mount(async url => {
      const result = bootstrap().result;
      if (url.endsWith("/bootstrap")) {
        if (++reads > 1) return new Promise<Response>(resolve => {finish = resolve;});
        return Response.json({ok:true,result:{...result,courses:[awaitingCourse]}});
      }
      if (url.endsWith("/logout")) return Response.json({ok:true,result:{...result,authenticated:false,
        student:null,expires_at:null,csrf:"signed_out",courses:[]}});
      return Response.json({ok:true,result:{...result,courses:[]}});
    },"");
    try {
      await app.tick();
      const request = app.requests.filter(r => r.url.endsWith("/bootstrap"))[1];
      if (action === "숨김") await app.leave(); else await app.click(action);
      assert.equal(request.options?.signal?.aborted,true);
      await act(async () => finish(Response.json(bootstrap())));
      await app.tick();
      assert.equal(reads,2);
      assert.equal(app.requests.filter(r => r.url.endsWith("/home")).length,0);
      assert.doesNotMatch(app.document.body.textContent!,/수강이 확인되었습니다/);
    } finally {await app.dispose();}
  }
});

test("React: a catalog refresh waits for the student's search and keeps the current selection", async () => {
  let reads = 0;
  const app = await mount(async url => {
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined",1));
    const result = bootstrap().result;
    return Response.json({ok:true,result:{...result,courses:[++reads === 1 ? awaitingCourse : course,
      {...course,course_key:"come3105",name:"다른 수업",status:"available",request_status:null,enrolled:false}]}});
  },"?view=catalog");
  try {
    const search = app.document.querySelector<HTMLInputElement>('input[placeholder*="분반"]')!;
    const selection = app.document.querySelector<HTMLInputElement>('input[type="checkbox"]:not(:disabled)')!;
    await act(async () => {selection.click(); search.focus();});
    assert.equal(app.document.activeElement === search,true);
    await app.tick();
    assert.equal(reads,1);
    await act(async () => search.blur());
    await app.tick();
    assert.equal(reads,2);
    assert.equal(selection.checked,true);
    assert.match(app.document.body.textContent!,/수강이 확인되었습니다/);
    assert.equal(app.requests.filter(r => r.url.endsWith("/home")).length,0);
  } finally {await app.dispose();}
});

test("React: enrollment revalidation discards the old home, checks the session once and requires a fresh response", async () => {
  for (const mode of ["approved","unconfirmed","different login","repeated change","bad bootstrap","unknown","duplicate"]) {
    let checks = 0, homes = 0;
    const app = await mount(async url => {
      if (url.endsWith("/bootstrap")) {
        const result = bootstrap().result;
        const confirmed = ++checks > 1 && mode !== "unconfirmed";
        if (confirmed && mode === "bad bootstrap") return Response.json({ok:true,result:{}});
        if (confirmed && mode === "different login") result.csrf = "changed";
        result.courses.push({...(confirmed ? course : awaitingCourse),course_key:"come3105",name:"보조 수업"},
          {...awaitingCourse,course_key:"come3200",name:"예비 수업"});
        return Response.json({ok:true,result});
      }
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined",1));
      const value = homeResult();
      const row = value.result.courses[0];
      homes++;
      row.course_key = mode === "unknown" ? "unknown" : homes > 1 && mode === "repeated change" ? "come3200" : "come3105";
      row.overview.assignments[0].title = homes === 1 ? "검증 전 비공개 자료" : "승인 후 수업 내용";
      if (mode === "duplicate") value.result.courses.push(row);
      return Response.json(value);
    },"");
    try {
      assert.equal(checks,mode === "unknown" || mode === "duplicate" ? 1 : 2);
      assert.equal(homes,mode === "approved" || mode === "repeated change" ? 2 : 1);
      assert.doesNotMatch(app.document.body.textContent!,/검증 전 비공개 자료/);
      if (mode === "approved") assert.match(app.document.body.textContent!,/승인 후 수업 내용/);
      else {
        assert.doesNotMatch(app.document.body.textContent!,/승인 후 수업 내용/);
        assert.match(app.document.body.textContent!,/실습 정보를 확인할 수 없습니다/);
      }
    } finally {await app.dispose();}
  }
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
    assert.ok(app.document.querySelector('[data-testid="logout-session-changed"]'));
    assert.doesNotMatch(app.document.body.textContent!, /2026000[12]/);
    assert.equal(app.document.defaultView!.location.search, "");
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

for (const replacement of [null, studentKey, "20260002"]) {
  test("React: Back and Forward retire the previous login's routes · " + (replacement ?? "guest"), async () => {
    let owner: string | null = studentKey, scope = "a".repeat(64);
    const session = () => ({ok:true, result:{...bootstrap().result, navigation_scope:scope,
      student:{student_key:owner,verified:true}, csrf:scope[0] === "a" ? "synthetic_csrf" : "replacement_csrf"}});
    const app = await mount(async url => {
      if (url.endsWith("/bootstrap")) return Response.json(owner ? session() : guest());
      if (url.endsWith("/logout")) { owner = null; return Response.json(guest()); }
      if (url.endsWith("/login")) { owner = replacement; scope = "b".repeat(64); return Response.json(session()); }
      if (url.endsWith("/privacy")) return Response.json({ok:true, result:{...privacyOverview().result,
        student_key:owner, csrf:session().result.csrf, consents:[]}});
      if (url.endsWith("/home")) return Response.json({ok:true, result:{...homeResult().result,student_key:owner}});
      if (url.endsWith("/assignments/assignment_01")) return Response.json({ok:true,
        result:{...courseResult().result,assignment_scope:"assignment_01",materials:null,gradebook:null}});
      return Response.json(courseResult());
    }, "?course_key=come2201&assignment=assignment_01");
    try {
      const doc = app.document, win = doc.defaultView!;
      Object.defineProperty(win.navigator, "locks", {value:{query:async () => ({held:[]})}});
      async function travel(direction: "back" | "forward") {
        await act(async () => {
          const ready = new Promise<void>(resolve => win.addEventListener("popstate", () => resolve(), {once:true}));
          win.history[direction]();
          await ready;
        });
      }
      assert.equal(win.history.state.autogradeStudentScope, scope);
      await app.click("내 점수");
      await app.click("내 계정");
      await travel("back");
      assert.match(win.location.search, /view=scores/);
      await app.click("로그아웃");
      if (replacement) {
        const form = doc.querySelector("form")!;
        form.querySelector<HTMLInputElement>('[name="student_key"]')!.value = replacement;
        form.querySelector<HTMLInputElement>('[name="password"]')!.value = "new-password";
        await act(async () => form.requestSubmit());
        assert.equal(win.history.state.autogradeStudentScope, scope);
      }
      const after = app.requests.length, size = win.history.length;
      for (const direction of ["back", "forward", "forward"] as const) {
        await travel(direction);
        assert.equal(win.location.href, "https://example.test/app/student");
        assert.equal(win.history.length, size);
        assert.equal(doc.querySelector('[data-assignment], [data-score-assignment], [name="current_password"]'), null);
        assert.doesNotMatch(JSON.stringify(win.history.state), /2026000[12]|csrf|assignment_01/);
        assert.equal(Boolean(doc.querySelector('[name="student_key"]')), !replacement);
      }
      assert.ok(app.requests.slice(after).every(r => !r.url.includes("/course/") && r.options?.method !== "POST"));
    } finally { await app.dispose(); }
  });
}

for (const mode of ["missing", "denied", "unrelated", "matching"]) {
  test("React: logout checks other tabs without revealing the account or draft · " + mode, async () => {
    const scope = "a".repeat(64);
    const app = await mount(async url => {
      if (url.endsWith("/bootstrap")) return Response.json({ok:true, result:{...bootstrap().result,navigation_scope:scope}});
      if (url.endsWith("/logout")) return Response.json(guest());
      return Response.json(courseResult());
    });
    try {
      const doc=app.document;
      const navigator=doc.defaultView!.navigator;
      enablePracticeEditor(doc);
      if (mode !== "missing") Object.defineProperty(navigator, "locks", {get:()=>{
        if (mode === "denied") throw new Error("restricted browser");
        return {query: async()=>({held:[{name:"autograde:student:" + (mode==="matching" ? scope : "b".repeat(64))}]})};
      }});
      const posts=()=>app.requests.filter(r=>r.url.endsWith("/logout")).length;
      await app.click("로그아웃");
      if (mode !== "unrelated") {
        assert.equal(posts(),0);
        const warning = doc.querySelector('[data-testid="logout-other-tab"]')!.textContent!;
        assert.match(warning,mode==="matching" ? /다른 탭에 저장/ : /상태를 확인할 수 없습니다/);
        assert.match(warning,/답안과 보고서/);
        assert.ok(!warning.includes(scope) && !warning.includes(studentKey));
        await app.click("계속 작업하기");
        assert.equal(posts(),0);
        await app.click("로그아웃");
        await act(async()=>doc.querySelector<HTMLButtonElement>('[data-testid="confirm-logout"]')!.click());
      }
      assert.equal(posts(),1);
      assert.match(doc.body.textContent!, /학생 로그인/);
    } finally { await app.dispose(); }
  });
}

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

test("React: a guest tab cannot inherit a login from another tab on focus", async () => {
  let switched = false;
  const app = await mount(async () => Response.json(switched ? bootstrap() : guest()), "?course_key=come2201");
  try {
    const doc = app.document;
    doc.querySelector<HTMLInputElement>('[name="student_key"]')!.value = "20260002";
    await app.leave();
    switched = true;
    await app.return();
    assert.ok(doc.querySelector('[data-testid="logout-session-changed"]'));
    assert.doesNotMatch(doc.body.textContent!, /2026000[12]/);
    assert.equal(doc.defaultView!.location.search, "");
    assert.ok(app.requests.every(r => r.url.endsWith("/bootstrap")));
  } finally { await app.dispose(); }
});

for (const recovery of ["manual", "focus"]) {
  test("React: a lost login cannot import another student's session · " + recovery, async () => {
    let tried = false;
    const app = await mount(async url => {
      if (url.endsWith("/login")) { tried = true; throw new Error("lost"); }
      if (!tried) return Response.json(guest());
      const next = bootstrap();
      next.result.student.student_key = "20260002";
      return Response.json(next);
    });
    try {
      const doc = app.document, form = doc.querySelector("form")!;
      form.querySelector<HTMLInputElement>('[name="student_key"]')!.value = studentKey;
      form.querySelector<HTMLInputElement>('[name="password"]')!.value = "example-password";
      await act(async () => form.requestSubmit());
      if (recovery === "manual") await app.click("로그인 상태 확인");
      else { await app.leave(); await app.return(); }
      assert.ok(doc.querySelector('[data-testid="logout-session-changed"]'));
      assert.doesNotMatch(doc.body.textContent!, /2026000[12]/);
      assert.equal(doc.defaultView!.location.search, "");
      assert.equal(app.requests.filter(r => r.options?.method === "POST").length, 1);
      assert.ok(app.requests.every(r => r.url.endsWith("/bootstrap") || r.url.endsWith("/login")));
    } finally { await app.dispose(); }
  });
}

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

for (const failure of ["student_auth_busy", "storage_busy", "rate_limited"] as const)
test("React: login wait retains the course and ID, erases the password and never retries automatically · " + failure, async t => {
  t.mock.timers.enable({apis:["Date"], now});
  t.mock.method(Math, "random", () => 0);
  const limited = failure === "rate_limited", delay = limited ? 900 : 2;
  let sent = 0;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(guest());
    if (url.endsWith("/login") && ++sent === 1)
      return Response.json({error:{code:failure,message:"제출한 경우 접수 내역을 확인하세요."}},
        {status:limited ? 429 : 503,headers:{"Retry-After":String(delay)}});
    if (url.endsWith("/login")) return Response.json(bootstrap());
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    return Response.json(courseResult());
  });
  try {
    const form = app.document.querySelector("form")!, student = form.querySelector<HTMLInputElement>('[name="student_key"]')!;
    const password = form.querySelector<HTMLInputElement>('[name="password"]')!;
    const submit = form.querySelector("button")!;
    student.value = studentKey; password.value = "never-resend";
    await act(async () => form.requestSubmit());
    const cue = app.document.getElementById("login-recovery")!;
    assert.match(cue.querySelector('[role="status"]')!.textContent!, limited ? /로그인 시도가 많아/ : /서버가 혼잡/);
    assert.match(cue.querySelector('[role="timer"]')!.textContent!, limited ? /15분/ : /2초/);
    assert.doesNotMatch(app.document.body.textContent!, /제출한 경우|접수 내역|never-resend/);
    assert.equal(password.value, "");
    assert.equal(password.getAttribute("aria-describedby"), cue.id);
    assert.equal(student.value, studentKey);
    assert.ok(!student.disabled && password.disabled && submit.disabled);
    await act(async () => form.dispatchEvent(new app.document.defaultView!.Event("submit", {bubbles:true, cancelable:true})));
    t.mock.timers.tick(delay * 1000 - 1);
    await app.tick();
    assert.ok(password.disabled && submit.disabled);
    assert.match(cue.querySelector('[role="timer"]')!.textContent!, /1초/);
    t.mock.timers.tick(1);
    await app.tick();
    assert.equal(app.requests.length, 2);
    assert.ok(!password.disabled && !submit.disabled);
    assert.equal(cue.querySelector('[role="timer"]'), null);
    if (failure === "storage_busy") {
      await app.click("로그인 상태 확인");
      assert.equal(app.requests.at(-1)?.options?.method, "GET");
      assert.equal(app.requests.at(-1)?.options?.body, undefined);
      assert.equal(student.value, studentKey);
    }
    assert.equal(sent, 1);
    password.value = "second-password";
    await act(async () => form.requestSubmit());
    assert.equal(sent, 2);
    assert.equal(new URLSearchParams(String(app.requests.filter(row => row.url.endsWith("/login"))[1].options!.body)).get("password"), "second-password");
    assert.equal(app.document.getElementById("login-recovery"), null);
    assert.equal(app.document.defaultView!.location.search, `?course_key=${courseKey}`);
    assert.match(app.document.body.textContent!, /Iterator 실습/);
  } finally { await app.dispose(); }
});

test("React: a shared seat does not carry the previous student's sign-in limit to a different ID", async () => {
  const app = await mount(async url => url.endsWith("/login") ?
    Response.json({error:{code:"rate_limited"}}, {status:429, headers:{"Retry-After":"900"}}) : Response.json(guest()));
  try {
    const form = app.document.querySelector("form")!, student = form.querySelector<HTMLInputElement>('[name="student_key"]')!;
    const password = form.querySelector<HTMLInputElement>('[name="password"]')!;
    student.value = studentKey; password.value = "synthetic-password";
    await act(async () => form.requestSubmit());
    await app.leave(); await app.return();
    assert.ok(password.disabled);
    student.value = "20260002";
    await act(async () => student.dispatchEvent(new app.document.defaultView!.Event("input", {bubbles:true})));
    assert.equal(password.value, "");
    assert.ok(!password.disabled && !form.querySelector("button")!.disabled);
    assert.equal(app.document.getElementById("login-recovery"), null);
    assert.equal(app.requests.filter(r => r.url.endsWith("/login")).length, 1);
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
    assert.doesNotMatch(app.document.body.textContent!, /2026000[12]/);
    assert.equal(app.surface().hidden, true);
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
    assert.doesNotMatch(app.document.body.textContent!, /접수번호를 확인하지 못했나요|공식 제출 이력/);
    await app.leave(); await app.return(); assert.equal(app.surface().hidden, true); assert.equal(attempts, 1);
    assert.doesNotMatch(app.document.body.textContent!, /20260001/);
    await app.click("로그아웃 다시 시도"); assert.equal(app.surface().hidden, false); assert.match(app.document.body.textContent!, /학생 로그인/);
    assert.equal(attempts, 2);
    assert.deepEqual(app.requests.filter(r => r.url.endsWith("/logout")).map(r =>
      new URLSearchParams(String(r.options?.body)).get("csrf")), ["synthetic_csrf", "synthetic_csrf"]);
  } finally {await app.dispose();}
});

for (const scenario of ["different student", "same student new session", "refocus", "queued focus after success"]) {
  test(`React: stale logout cannot expose or end a replacement session · ${scenario}`, async () => {
    let current = bootstrap(), finish: (reply: Response) => void = () => {};
    const app = await mount(async url => {
      if (url.endsWith("/logout")) {
        if (scenario === "queued focus after success") return new Promise<Response>(resolve => {finish = resolve;});
        throw new Error("lost response");
      }
      return Response.json(url.endsWith("/bootstrap") ? current : url.endsWith("/claims") ? claimResult() : courseResult());
    });
    try {
      await app.click("이 실습 연결 코드 발급"); assert.equal(app.code()?.textContent, code);
      await app.click("로그아웃");
      const afterPost = app.requests.length;
      current = bootstrap();
      // Vary identity and CSRF independently so either mismatch must block.
      if (scenario !== "same student new session") current.result.student.student_key = "20260002";
      if (scenario !== "different student") current.result.csrf = "replacement_csrf";
      if (scenario === "refocus" || scenario === "queued focus after success") {
        await app.leave(); await app.return();
        if (scenario === "queued focus after success") await act(async () => finish(Response.json(guest())));
      } else {
        await app.click("로그아웃 다시 시도");
      }
      const masked = () => {
        assert.equal(app.surface().hidden, true);
        assert.match(app.document.querySelector('[data-testid="logout-session-changed"]')!.textContent!, /로그인 상태가 바뀌었습니다/);
        assert.doesNotMatch(app.document.body.textContent!, /2026000[12]|로그아웃했습니다|로그아웃 다시 시도|SYNTHETIC-CLAIM/);
        assert.doesNotMatch(app.document.body.innerHTML, /synthetic_csrf|replacement_csrf/);
        const win = app.document.defaultView!;
        assert.equal(win.localStorage.length + win.sessionStorage.length, 0);
      };
      masked();
      await app.click("다시 확인"); masked();
      await app.leave(); await app.return(); masked();
      assert.ok(app.requests.slice(afterPost).every(r => r.url.endsWith("/bootstrap") && r.options?.method !== "POST"));
      assert.equal(app.requests.filter(r => r.url.endsWith("/logout")).length, 1);
    } finally {await app.dispose();}
  });
}

test("React: retry after a lost successful logout confirms an anonymous browser without a second POST", async () => {
  let ended = false;
  const app = await mount(async url => {
    if (url.endsWith("/logout")) {ended = true; throw new Error("lost response");}
    return Response.json(url.endsWith("/bootstrap") ? ended ? guest() : bootstrap() : courseResult());
  });
  try {
    await app.click("로그아웃");
    await app.click("로그아웃 다시 시도");
    assert.equal(app.surface().hidden, false);
    assert.equal(app.document.querySelector("main h1")?.textContent, "학생 로그인");
    assert.match(app.document.body.textContent!, /학생 포털에서 로그아웃했습니다.*Google에서도 로그아웃하세요/);
    assert.doesNotMatch(app.document.body.textContent!, /20260001|SYNTHETIC-CLAIM/);
    assert.equal(app.requests.filter(r => r.url.endsWith("/logout")).length, 1);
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

test("React: an invitation waits for its roster, then accepts activation without leaving the assignment", async () => {
  let pending = false, eligible = false, verified = false;
  const query = `?course_key=${courseKey}&assignment=assignment_01`;
  const app = await mount(async url => {
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    if (url.includes("/course/")) {
      assert.ok(verified && pending && eligible);
      return Response.json({ok:true, result:{...courseResult().result, assignment_scope:"assignment_01"}});
    }
    if (url.endsWith("/enroll")) pending = true;
    if (url.endsWith("/activate")) {
      assert.ok(eligible);
      verified = true;
    }
    const target = {...course, enrolled:false, eligible,
      status:pending ? "pending" : "available", request_status:pending ? "pending" : null};
    return Response.json({ok:true, result:{...bootstrap().result, student:{student_key:studentKey, verified},
      ...(url.endsWith("/enroll") ? {message:"신청을 접수했습니다. 1개 수업은 교수자 명단 확인을 기다리고 있습니다."} : {}),
      courses:[verified ? course : target]}});
  }, query);
  try {
    await app.click("이 수업 수강 신청");
    assert.match(app.document.body.textContent!, /명단 확인 대기/);
    assert.match(app.document.body.textContent!, /1개 수업은 교수자 명단 확인/);
    assert.equal(app.document.querySelector('input[name="token"]'), null);
    assert.doesNotMatch(app.document.body.textContent!, /계정 활성화 대기|활성화 코드 입력/);
    eligible = true;
    await app.click("수강 상태 다시 확인");
    assert.doesNotMatch(app.document.body.textContent!, /명단 확인 대기|1개 수업은 교수자 명단 확인/);
    assert.match(app.document.body.textContent!, /계정 활성화 대기/);
    assert.ok(!app.requests.some(r => r.url.includes("/course/")));
    const field = app.document.querySelector<HTMLInputElement>('input[name="token"]')!;
    field.value = "private-code";
    await act(async () => field.form!.requestSubmit());
    assert.equal(field.value, "");
    assert.ok(app.document.querySelector('[data-assignment="assignment_01"]'));
    assert.equal(app.document.defaultView!.location.search, query);
    assert.equal(app.requests.filter(r => r.url.endsWith("/enroll")).length, 1);
  } finally { await app.dispose(); }
});

test("React: an activation refusal after roster replacement revalidates the section without replay", async () => {
  let eligible = true;
  let resolveRefresh: (result:Response) => void = () => {};
  const snapshot = () => Response.json({ok:true, result:{...bootstrap().result, student:{student_key:studentKey, verified:false},
    courses:[{...course, enrolled:false, eligible, status:"pending", request_status:"pending"}]}});
  const app = await mount(async url => {
    if (url.endsWith("/activate")) {
      eligible = false;
      return Response.json({error:{code:"activation_status_changed", message:"수강 상태를 확인하세요."}}, {status:403});
    }
    if (url.endsWith("/bootstrap") && !eligible) return new Promise(resolve => { resolveRefresh = resolve; });
    return snapshot();
  });
  try {
    const field = app.document.querySelector<HTMLInputElement>('input[name="token"]')!;
    field.value = "private-code";
    await act(async () => field.form!.requestSubmit());
    assert.equal(field.value, "");
    assert.equal(app.surface().hidden, true);
    await act(async () => resolveRefresh(snapshot()));
    assert.equal(app.surface().hidden, false);
    assert.match(app.document.body.textContent!, /명단 확인 대기/);
    assert.equal(app.document.querySelector('input[name="token"]'), null);
    assert.equal(app.document.defaultView!.location.search, `?course_key=${courseKey}`);
    await app.click("수강 상태 다시 확인");
    assert.ok(app.button("수강 상태 다시 확인").disabled);
    assert.ok(app.button("상태 새로고침").disabled);
    eligible = true;
    await act(async () => resolveRefresh(snapshot()));
    assert.equal(app.document.querySelector<HTMLInputElement>('input[name="token"]')?.value, "");
    assert.equal(app.requests.filter(r => r.url.endsWith("/activate")).length, 1);
    assert.equal(app.requests.filter(r => r.url.endsWith("/bootstrap")).length, 3);
    assert.ok(!app.requests.some(r => r.url.includes("/course/")));
  } finally { await app.dispose(); }
});

test("React: pending and suspended students get consistent instructions across home and catalog", async () => {
  let eligible = false;
  const app = await mount(async () => Response.json({ok:true, result:{...bootstrap().result,
    student:{student_key:studentKey, verified:false}, courses:[
      {...course, enrolled:false, eligible, status:"pending", request_status:"pending"},
      {...course, name:"자료 구조", course_key:"structures", section:"02", enrolled:false, status:"suspended"},
    ]}}), "");
  try {
    const cards = () => Array.from(app.document.querySelectorAll("article"));
    assert.match(cards()[0].textContent!, /명단 확인 대기.*명단 연결 다시 확인/);
    assert.match(cards()[1].textContent!, /수강 상태 확인 필요.*수강 중지 여부.*수강 상태 다시 확인/);
    assert.doesNotMatch(app.document.body.textContent!, /계정 활성화 대기|활성화 코드 입력|수업 열기/);
    await app.click("수강 선택");
    assert.match(app.document.body.textContent!, /명단 확인 대기/);
    assert.match(app.document.body.textContent!, /수강 중지 여부/);
    assert.doesNotMatch(app.document.body.textContent!, /계정 활성화 대기|활성화 코드 입력/);
    eligible = true;
    await app.click("상태 새로고침");
    assert.match(app.document.body.textContent!, /계정 활성화 대기/);
    assert.ok(app.button("활성화 코드 입력"));
    await app.click("내 수업");
    assert.match(cards()[0].textContent!, /계정 활성화 대기/);
    assert.doesNotMatch(cards()[1].textContent!, /활성화|명단 연결/);
    await app.click("계정 활성화");
    assert.ok(app.document.querySelector('input[name="token"]'));
    assert.ok(app.requests.every(r => r.url.endsWith("/bootstrap") || r.url.endsWith("/privacy")));
  } finally { await app.dispose(); }
});

test("React: a course invitation keeps the exact section through registration, request and activation", async () => {
  const query = `?course_key=${courseKey}`;
  const calls: string[] = [];
  const app = await mount(async (url, options) => {
    if (url === "/student/api/privacy") return Response.json(privacyOverview("declined", 1));
    if (url === `/student/api/course/${courseKey}`) {
      assert.deepEqual(calls, ["register", "enroll", "activate"]);
      return Response.json(courseResult());
    }
    const {result} = bootstrap();
    if (url.endsWith("/bootstrap") && !calls.length) return Response.json({ok:true,
      result:{...result, authenticated:false, expires_at:null, student:null, courses:[]}});
    const operation = url.split("/").at(-1)!;
    if (operation !== "bootstrap") calls.push(operation);
    if (operation === "enroll") {
      const body = new URLSearchParams(String(options?.body));
      assert.deepEqual([...body.keys()].sort(), ["course_keys", "csrf"]);
      assert.deepEqual(JSON.parse(body.get("course_keys")!), [courseKey]);
    }
    const verified = calls.includes("activate");
    const pending = calls.includes("enroll");
    const target = {...course, year:2026, semester:"2", enrolled:verified,
      status:verified ? "matched" : pending ? "pending" : "available",
      request_status:verified ? "matched" : pending ? "pending" : null};
    return Response.json({ok:true, result:{...result, student:{student_key:studentKey, verified},
      courses:[{...target, course_key:"other-section", section:"02", enrolled:false}, target]}});
  }, query);
  try {
    const card = () => app.document.querySelector('[data-testid="linked-enrollment"]');
    assert.doesNotMatch(app.document.body.textContent!, /소프트웨어 설계|come2201/);
    await app.click("회원가입");
    const form = app.document.querySelector("form")!;
    form.querySelector<HTMLInputElement>('[name="student_key"]')!.value = studentKey;
    form.querySelector<HTMLInputElement>('[name="password"]')!.value = "test-password";
    await act(async () => form.requestSubmit());
    assert.deepEqual(calls, ["register"]);
    assert.equal(app.document.defaultView!.location.search, query);
    assert.match(card()!.textContent!, /소프트웨어 설계.*2026학년도 2학기 · 01분반/);
    assert.doesNotMatch(card()!.textContent!, /other-section|02분반|come2201/);
    assert.equal(app.document.querySelector('input[name="token"]'), null);
    await app.click("이 수업 수강 신청");
    assert.deepEqual(calls, ["register", "enroll"]);
    assert.match(card()!.textContent!, /계정 활성화 대기/);
    assert.equal(app.requests.some(req => req.url.includes("/course/")), false);
    const field = card()!.querySelector<HTMLInputElement>('input[name="token"]')!;
    field.value = "synthetic-token";
    await act(async () => field.form!.requestSubmit());
    assert.equal(field.value, "");
    assert.equal(card(), null);
    assert.ok(app.document.querySelector('[data-assignment="assignment_01"]'));
    assert.equal(app.document.defaultView!.location.search, query);
    assert.deepEqual(app.requests.filter(req => req.url.includes("/course/") || req.url.endsWith("/home")).map(req => req.url),
      [`/student/api/course/${courseKey}`]);
  } finally { await app.dispose(); }
});

test("React: an existing member explicitly requests an invited section and waits for a roster match", async () => {
  let logged = false, requested = false, matched = false;
  const app = await mount(async (url) => {
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    if (url.endsWith("/login")) logged = true;
    if (url.endsWith("/enroll")) requested = true;
    if (url === `/student/api/course/${courseKey}`) {
      assert.ok(requested && matched);
      return Response.json(courseResult());
    }
    const {result} = bootstrap();
    if (!logged) return Response.json({ok:true, result:{...result, authenticated:false, expires_at:null, student:null, courses:[]}});
    if (matched) return Response.json({ok:true, result});
    return Response.json({ok:true, result:{...result, courses:[{...course, enrolled:false, eligible:false,
      status:requested ? "pending" : "available", request_status:requested ? "pending" : null}]}});
  });
  try {
    const form = app.document.querySelector("form")!;
    form.querySelector<HTMLInputElement>('[name="student_key"]')!.value = studentKey;
    form.querySelector<HTMLInputElement>('[name="password"]')!.value = "test-password";
    await act(async () => form.requestSubmit());
    assert.equal(requested, false);
    await app.click("이 수업 수강 신청");
    assert.match(app.document.body.textContent!, /명단 확인 대기/);
    await app.click("상태 새로고침");
    assert.equal(app.requests.some(req => req.url.includes("/course/")), false);
    assert.equal(app.document.querySelector('input[name="token"]'), null);
    matched = true;
    await app.click("상태 새로고침");
    assert.ok(app.document.querySelector('[data-assignment="assignment_01"]'));
    assert.equal(app.requests.filter(req => req.url.endsWith("/enroll")).length, 1);
  } finally { await app.dispose(); }
});

test("React: a suspended, unknown, ambiguous or Google section never offers manual enrollment", async () => {
  for (const value of [courseKey, "not-offered", `&course_key=${courseKey}`, "invalid%2Fpath", "google"]) {
    const app = await mount(async url => {
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
      const {result} = bootstrap();
      return Response.json({ok:true, result:{...result, student:{...result.student,
        ...(value === "google" && {login_provider:"google"})}, courses:[{...course, enrolled:false,
          status:value === courseKey ? "suspended" : "available"}]}});
    }, `?course_key=${value === "google" ? courseKey : value}`);
    try {
      assert.doesNotMatch(app.document.body.textContent!, /이 수업 수강 신청|not-offered|invalid\/path/);
      assert.match(app.document.body.textContent!, /이 수업을 아직 이용할 수 없습니다/);
      assert.ok(app.requests.every(req => req.url.endsWith("/privacy") || req.url.endsWith("/bootstrap")));
    } finally { await app.dispose(); }
  }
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

test("React: browser practice shows the final interrupted ZIP request ID and clears it on retry", async () => {
  let attempts = 0;
  const lastId = "abcdef01".repeat(4);
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url === practicePath) {
      attempts++;
      if (attempts > 2) return new Response(practiceBytes, {headers:sizedPractice});
      return interruptedPractice(undefined, undefined, {...sizedPractice,
        "X-Request-ID":attempts === 2 ? lastId : "a".repeat(32)});
    }
    const {result} = practiceCourse();
    const row = {...result.overview.assignments[0], web_submission_revision:revision};
    return Response.json({ok:true,result:{...result,overview:{...result.overview,assignments:[row]}}});
  }, undefined, practiceLab);
  try {
    enablePracticeEditor(app.document);
    await app.click("브라우저에서 실습");
    const alert = app.document.querySelector('[data-testid="practice-open"]')!.parentElement!.querySelector('[role="alert"]');
    assert.ok(alert?.textContent?.endsWith(lastId));
    assert.equal(attempts, 2);
    assert.equal(app.document.querySelector('[data-testid="practice-editor-code"]'), null);
    await app.click("브라우저에서 실습");
    assert.ok(!app.document.body.textContent!.includes(lastId));
    assert.ok(app.document.querySelector('[data-testid="practice-editor-code"]'));
    assert.equal(attempts, 3);
  } finally {await app.dispose();}
});

test("Python release maximum uses the editor's eight-decimal scale", () => {
  const task = practiceCourse().result.overview.assignments[0];
  for (const [max_score, shown] of [[0.1 + 0.2, "0.3"], [0.00000001, "0.00000001"], [1420.12345678, "1,420.12345678"]] as const) {
    assert.equal(gradingNotice({...task, environment_package:"python-3.12", max_score, result_policy:"score_only"}),
      shown + "점 만점 · 채점이 끝나면 점수만 공개됩니다.");
  }
});

for (const [policy, expected] of [
  ["immediate", "채점이 끝나면 점수와 피드백을 볼 수 있습니다."],
  ["score_only", "채점이 끝나면 점수만 공개됩니다."],
  ["after_deadline", "마감 후 채점이 완료된 답안의 점수와 피드백이 공개됩니다. 마감이 연장되면 공개도 늦어집니다."],
  ["manual", "교수자가 공개하면 결과를 확인할 수 있습니다."],
  ["unrecognized", "결과 공개 방식은 교수자에게 확인하세요."],
  [undefined, "결과 공개 방식은 교수자에게 확인하세요."],
] as const) {
  test(`React: Python assignment and file confirmation show only release terms · ${policy ?? "legacy"}`, async () => {
    const app = await mount(async url => {
      if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
      const {result} = practiceCourse();
      const row = {...result.overview.assignments[0], web_submission_revision:revision, practice_zip:false,
        result_policy:policy, max_score:policy === "unrecognized" ? -1 : policy ? 120.5 : undefined,
        score:91, tests:[{output:"HIDDEN_OUTPUT"}]};
      return Response.json({ok:true,result:{...result,overview:{...result.overview,assignments:[row]}}});
    });
    try {
      const doc = app.document;
      const text = (policy && policy !== "unrecognized" ? "120.5점 만점 · " : "") + expected;
      assert.equal(doc.querySelector('[data-testid="assignment-grading"]')?.textContent,text);
      await app.click("웹에서 공식 제출");
      await pickAnswer(doc);
      const notice = doc.querySelector('[data-testid="web-submission-grading"]')!;
      assert.equal(notice.textContent,text);
      assert.equal(doc.querySelector('[data-testid="web-submission-confirm"]')?.getAttribute("aria-describedby"),notice.id);
      assert.doesNotMatch(doc.body.textContent!,/HIDDEN_OUTPUT|91점|unrecognized/);
      assert.equal(app.requests.some(item => item.url === answerPath),false);
    } finally { await app.dispose(); }
  });
}

test("React: a browser answer can switch to a file without carrying consent or replacing the student's draft", async () => {
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url === practicePath) return new Response(practiceBytes,{headers:practiceHeaders});
    const {result} = practiceCourse();
    const row = {...result.overview.assignments[0], web_submission_revision:revision};
    return Response.json({ok:true,result:{...result, overview:{...result.overview, assignments:[row]}}});
  },undefined,practiceLab);
  const {document:doc} = app;
  const win = doc.defaultView!;
  const source = () => doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]')!;
  const checked = () => doc.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!;
  const preview = () => doc.querySelector('[data-testid="web-submission-preview"]')!.textContent;
  const draft = "print('브라우저 작성본')\n";
  try {
    enablePracticeEditor(doc);
    await app.click("브라우저에서 실습");
    await act(async () => {
      Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(source(),draft);
      source().dispatchEvent(new win.Event("input",{bubbles:true}));
    });
    await app.click("제출 전 확인하기");
    await act(async () => checked().click());
    await app.click("제출 창 닫기");
    assert.match(doc.querySelector('[data-testid="web-submission-resume"]')!.textContent!, /브라우저 작성본/);
    await app.click("웹에서 공식 제출");
    assert.equal(preview(),draft);
    assert.equal(checked().checked,false);
    assert.equal(app.button("이 코드로 공식 제출").disabled,true);
    await act(async () => checked().click());
    await app.leave();
    await app.return();
    assert.equal(preview(),draft);
    assert.equal(checked().checked,false);
    await act(async () => checked().click());
    await app.click("다른 .py 파일 선택");
    // Cancel the native picker and return from the privacy shield.
    await app.leave();
    await app.return();
    assert.equal(preview(),draft);
    assert.equal(checked().checked,false);
    await app.click("다른 .py 파일 선택");
    await pickAnswer(doc);
    assert.equal(preview(),answerFile);
    assert.equal(checked().checked,false);
    assert.match(doc.body.textContent!, /브라우저 작성본과 다릅니다/);
    assert.match(checked().getAttribute("aria-describedby")!, /-different /);
    await app.click("제출 창 닫기");
    assert.match(doc.querySelector('[data-testid="web-submission-resume"]')!.textContent!, /선택한 파일/);
    await app.click("웹에서 공식 제출");
    await app.click("선택 취소");
    await app.click("작성한 코드 이어서 실습");
    assert.equal(source().value,draft);
    assert.equal(app.requests.some(r => r.url === answerPath),false);
  } finally {await app.dispose();}
});

test("React: a selected .py enters practice only after preparation, protects a different draft and needs fresh consent", async () => {
  let fail = false;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url === practicePath) return new Response(practiceBytes,{status:fail?503:200,headers:practiceHeaders});
    const {result} = practiceCourse();
    const row = {...result.overview.assignments[0], web_submission_revision:revision, max_score:120, result_policy:"score_only"};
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
    assert.equal(doc.querySelector('[data-testid="web-submission-grading"]')?.textContent,
      "120점 만점 · 채점이 끝나면 점수만 공개됩니다.");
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

for (const change of ["none", "google", "google background", "google lost reply", "google session replaced", "google expired", "google other tab", "revision", "withdrawn", "receipt", "other tab", "other student",
    "offline", "offline revision", "offline CSRF", "offline delayed course", "offline account",
    "offline denied", "offline logout", "offline expiry"] as const) {
  test("React: explicit renewal preserves only authorized Python drafts and lookup keys · " + change, async t => {
    const interrupted = change.startsWith("offline");
    const google = change.startsWith("google");
    let googleId = "", receipt = "";
    let approved = false;
    const renewPath = google ? "/student/api/renew-google" : "/student/api/login";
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
      return Response.json({ok:true, result:{...result, courses, csrf, student:{...result.student, student_key:student,
        ...(google ? {login_provider:"google"} : {})}, google_login_enabled: google, renewal_receipt: receipt,
        google_renewal: approved ? {request_id:change === "google other tab" ? "f".repeat(32) : googleId,
          expires_at:stamp(change === "google expired" ? -1000 : 85000)} : undefined,
        expires_at:stamp(csrf === "synthetic_csrf" ? 120000 : 600000)}});
    };
    const app = await mount(async (url, options) => {
      if (url.endsWith("/bootstrap")) {
        if (!disconnected) return session();
        if (change === "offline denied") return Response.json({error:{code:"login_required"}}, {status:401});
        throw new Error("bootstrap offline");
      }
      if (url === renewPath) {
        approved = false;
        if (interrupted) {disconnected = true; throw new Error("renewal offline");}
        csrf = "renewed_csrf";
        if (google) {
          receipt = new URLSearchParams(String(options?.body)).get("receipt")!;
          assert.match(receipt,/^[a-f0-9]{32}$/);
          assert.notEqual(receipt, googleId);
          if (change === "google session replaced") receipt = "f".repeat(32);
          if (change === "google lost reply" || change === "google session replaced") throw new Error("lost body");
        }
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
      if (google || change === "none" || change === "withdrawn") {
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
      if (google) {
        assert.equal(doc.querySelector('[data-testid="practice-editor-password"]'),null);
        const link = doc.querySelector<HTMLAnchorElement>('[data-testid="practice-google-start"]')!;
        googleId = new URL(link.href).searchParams.get("renew")!;
        assert.match(googleId,/^[a-f0-9]{32}$/);
        assert.deepEqual([link.target,link.rel],["_blank","noopener noreferrer"]);
        link.addEventListener("click", event => event.preventDefault());
        await act(async () => link.click());
        const before = posts().length;
        if (change !== "google background") {
          await app.leave();
          assert.equal(doc.querySelector("dialog[open]"),null);
          approved = true;
          await app.return(); await app.settle();
        }
        assert.equal(source()?.value,current);
        assert.equal(posts().length,before);
        if (change === "google expired" || change === "google other tab") {
          assert.doesNotMatch(doc.body.textContent!,/로그인 연장 완료/);
          if (change === "google expired") {
            assert.match(doc.body.textContent!,/확인 시간이 지났습니다/);
            assert.equal(doc.querySelector('[data-testid="practice-google-finish"]'),null);
          }
          return;
        }
        await app.click(change === "google background" ? "확인 후 연장" : "로그인 연장 완료");
      } else {
        await app.click("로그인 연장");
        const field = doc.querySelector<HTMLInputElement>('[data-testid="practice-editor-password"]')!;
        field.value = "synthetic";
        await act(async () => field.form!.requestSubmit());
      }
      await app.settle();
      const renewal = posts().findIndex(item => item.url === renewPath);
      assert.ok(renewal >= 0);
      assert.deepEqual([...new URLSearchParams(String(posts()[renewal].options?.body)).keys()].sort(),
        google ? ["csrf","receipt","request_id"] : ["csrf","password","student_key"]);
      if (google) assert.equal(new URLSearchParams(String(posts()[renewal].options?.body)).get("request_id"),googleId);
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
        if (change === "offline account") {
          assert.ok(doc.querySelector('[data-testid="logout-session-changed"]'));
          assert.doesNotMatch(doc.body.textContent!, /20260001|20269999/);
          sealed();
          return;
        }
        if (change === "offline revision") {
          const recovered = [...doc.querySelectorAll<HTMLTextAreaElement>('[data-testid="practice-recovery"] textarea')];
          assert.deepEqual(recovered.map(input => [input.readOnly,input.value]), [[true,first],[true,current]]);
        }
        assert.equal(app.surface().hidden, false);
        assert.equal(!!doc.querySelector('[data-testid="web-receipt-lookup"]'), change === "offline");
        await open(2);
        if (change === "offline revision") {
          assert.equal(source(),null);
          await app.click("이전 코드를 지우고 새 실습 열기");
        }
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
      if (change === "other tab" || change === "other student" || change === "google session replaced") {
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
        assert.equal(source(),null);
        assert.deepEqual(posts().slice(renewal + 1),[]);
        await app.click("이전 코드를 지우고 새 실습 열기");
        assert.equal(source()!.value,practiceLab.lesson.starter);
        assert.equal(task(1).querySelector("textarea")?.value, first);
        assert.equal(task(2).querySelector('[data-testid="practice-recovery"]'), null);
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

for (const scenario of ["offline", "deadline", "switched", "new session", "expired", "unchanged", 401, 403, 404, 409] as const) {
  test("React: recover only local edits during a transient practice poll failure · " + scenario, async t => {
    let clock = now, interrupted = false, changed = false;
    t.mock.method(Date, "now", () => clock);
    const app = await mount(async url => {
      if (url.endsWith("/bootstrap")) {
        const next = bootstrap();
        next.result.server_time = stamp(clock - now);
        if (changed && scenario === "switched") next.result.student.student_key = "20269999";
        if (changed && scenario === "new session") next.result.csrf = "another_session";
        if (scenario === "expired" && clock > now + 600_000) {
          return Response.json({ok:true,result:{...next.result,authenticated:false,student:null,courses:[],expires_at:null}});
        }
        return Response.json(next);
      }
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
      if (url === practicePath) return new Response(practiceBytes,{headers:practiceHeaders});
      if (interrupted) {
        if (scenario === "offline") throw new Error("connection lost");
        return Response.json({error:{code:"temporarily_unavailable", message:"수업 조회 실패"}},
          {status:typeof scenario === "number" ? scenario : scenario === "deadline" ? 429 : 503,
            headers:{"Retry-After":"90"}});
      }
      const {result} = practiceCourse();
      const task = {...result.overview.assignments[0], due_at:stamp(60_000), web_submission_revision:revision};
      return Response.json({ok:true, result:{...result, server_time:stamp(clock - now),
        assignment_scope:url.endsWith("/assignment_01") ? task.assignment_id : null,
        overview:{...result.overview, assignments:[task]}}});
    }, scenario === "deadline" ? undefined : `?course_key=${courseKey}&assignment=assignment_01`, practiceLab);
    const doc = app.document, win = doc.defaultView!;
    const draft = "print('내 코드만 저장')\n";
    const recovery = () => doc.querySelector<HTMLDetailsElement>('[data-testid="practice-recovery"]');
    const blobs:Blob[] = [], revoked:string[] = [], saved:string[] = [];
    t.mock.method(URL,"createObjectURL",(blob:Blob) => {blobs.push(blob); return "blob:local";});
    t.mock.method(URL,"revokeObjectURL",(url:string) => revoked.push(url));
    win.HTMLAnchorElement.prototype.click = function() {saved.push(this.download);};
    try {
      enablePracticeEditor(doc);
      if (scenario === "deadline") {
        const filter = doc.querySelector<HTMLSelectElement>('select:has(option[value="open"])')!;
        filter.value = "open";
        await act(async () => {filter.dispatchEvent(new win.Event("change",{bubbles:true}));});
      }
      await app.click("브라우저에서 실습");
      const editor = doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]')!;
      if (scenario !== "unchanged") await act(async () => {
        Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(editor,draft);
        editor.dispatchEvent(new win.Event("input",{bubbles:true}));
      });
      interrupted = true;
      await app.tick();
      assert.equal(doc.querySelector("dialog[open]"), null);
      if (typeof scenario === "number" || scenario === "unchanged") {
        assert.equal(recovery(), null);
        return;
      }
      if (scenario === "deadline") {
        clock += 60_000;
        await app.tick();
        assert.equal(doc.querySelector("[data-assignment]"), null);
        assert.equal(app.button("다시 조회").disabled, true);
      } else {
        assert.equal(app.button("작성한 코드 이어서 실습").disabled, true);
        assert.equal(app.button("웹에서 공식 제출").disabled, true);
      }
      assert.equal(recovery()!.open, false);
      await act(async () => recovery()!.querySelector("summary")!.click());
      const field = recovery()!.querySelector("textarea")!;
      assert.equal(field.value,draft);
      assert.ok(field.readOnly);
      assert.match(recovery()!.textContent!,/공식 제출되지 않습니다.*공용 PC/s);
      const requests = app.requests.length;
      await app.click("작성한 코드 main.py로 저장");
      assert.deepEqual(saved,["main.py"]);
      assert.equal(await blobs[0].text(),draft);
      assert.equal(app.requests.length,requests);
      assert.equal(win.localStorage.length + win.sessionStorage.length,0);
      if (scenario === "offline") {
        interrupted = false;
        await app.tick();
        assert.equal(editor.closest("dialog")?.open, true);
        assert.equal(editor.value,draft);
      } else if (scenario === "expired") {
        clock += 601_000;
        await app.tick();
      } else {
        await app.leave();
        assert.equal(recovery(),null);
        assert.equal(app.surface().hidden,true);
        changed = true;
        if (scenario !== "deadline") await app.return();
      }
      assert.equal(recovery(),null);
      assert.deepEqual(revoked,["blob:local"]);
      assert.deepEqual(app.requests.filter(r=>r.options?.method === "POST").map(r=>r.url), [practicePath]);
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
      assert.equal(app.surface().hidden,true);
      assert.ok(doc.querySelector('[data-testid="logout-session-changed"]'));
      assert.doesNotMatch(doc.body.textContent!, /20260001|20269999/);
      assert.equal(doc.querySelector('[data-testid="practice-recovery"]'),null);
      assert.equal(Array.from(doc.querySelectorAll("textarea")).some(field => field.value === draft),false);
    } finally {await app.dispose();}
  });
}

for (const fromFile of [false, true]) for (const switched of [false,true])
test(`React: revoking practice cancels in-flight ${fromFile ? "file" : "starter"} setup and ignores late responses after ${switched ? "an account change" : "renewal"}`, async () => {
  let granted = true, student = studentKey, csrf = "synthetic_csrf";
  let resolveDownload!: (value: Response) => void;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) {
      const body = bootstrap();
      body.result.student.student_key = student;
      body.result.csrf = csrf;
      return Response.json(body);
    }
    if (url === practicePath) return new Promise<Response>(resolve => {resolveDownload = resolve;});
    const {result} = practiceCourse();
    const row = {...result.overview.assignments[0], practice_zip:granted, web_submission_revision:revision};
    return Response.json({ok:true, result:{...result, student_key:student, csrf, overview:{...result.overview, assignments:[row]}}});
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
    if (switched) student = "20260002";
    csrf = "renewed"; granted = true;
    await app.return();
    if (switched) {
      await act(async () => {resolveDownload(new Response(practiceBytes, {headers:practiceHeaders}));});
      assert.ok(app.document.querySelector('[data-testid="logout-session-changed"]'));
      assert.doesNotMatch(app.document.body.textContent!, /2026000[12]/);
      assert.equal(app.document.querySelector('dialog,[data-testid="web-submission-preview"]'), null);
      assert.deepEqual(app.requests.filter(r => r.options?.method === "POST").map(r => r.url), [practicePath]);
      return;
    }
    assert.match(app.document.body.textContent!, /20260001/);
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
  let attempts=0, state="old", elapsed=29000;
  const app=await mount(async url=>{
    if(url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if(url===answerPath) {
      if (++attempts===1) throw new Error("response lost");
      if (attempts===2) return Response.json({ok:false,error:{code:"receipt_not_found"}},{status:404});
      return Response.json({ok:true,result:answerReceipt},{status:202});
    }
    const {result}=practiceCourse();
    const row={...result.overview.assignments[0],web_submission_revision:revision,accepted_at:null};
    const old={assignment_id:"assignment_01",assignment_key:"week09",title:"신호 / 측정",submission_id:"bsub_01",received_at:stamp(-10000),state:"published",score:9,max_score:10,published_at:stamp(-8000),version:1,code_version:"a".repeat(64)};
    const pending = ["queued", "running", "infra_failed", "result_pending"].includes(state);
    const current={...old,submission_id:"bsub_02",received_at:stamp(0),state:pending?state:"published",score:pending?null:7,
      ...(state==="infra_failed" ? {grading_interrupted:true} : {}),
      published_at:pending?null:stamp(1000),version:2,code_version:"b".repeat(64)};
    const newer={...old,submission_id:"bsub_03",version:3,score:5};
    const latest=state==="old"?old:state==="newer"?newer:state==="newer_running"?{...newer,state:"running",published_at:null,score:null}:
      {...current,previous_best_id:old.submission_id,previous_best_score:old.score,previous_best_max_score:old.max_score,previous_best_at:old.received_at};
    const history=state==="old"?[old]:[current,old];
    const checkedAt=state==="old"?0:elapsed;
    return Response.json({ok:true,result:{...result,server_time:stamp(checkedAt),assignment_scope:url.endsWith("/assignment_01")?"assignment_01":null,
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
    assert.equal(app.document.querySelector('[data-testid="web-receipt-review"]'),null);
    await app.click("접수번호만 조회");
    await app.click("같은 답안 다시 확인");
    assert.equal(app.document.querySelector('[data-testid="web-submission-preview"]')?.textContent,answerFile);
    assert.equal(app.document.querySelector('[data-testid="web-submission-file"]'),null);
    assert.equal(app.button("같은 답안으로 다시 제출").disabled,true);
    await act(async()=>app.document.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
    await app.click("같은 답안으로 다시 제출");
    const posts=app.requests.filter(r=>r.options?.method==="POST");
    assert.equal(posts.length,3);
    assert.equal(posts[0].url,answerPath);
    assert.equal(posts[0].options!.body,posts[2].options!.body);
    const fields=Object.fromEntries(new URLSearchParams(String(posts[0].options!.body)));
    assert.deepEqual(Object.fromEntries(new URLSearchParams(String(posts[1].options!.body))),
      {csrf:"synthetic_csrf",request_id:fields.request_id,action:"lookup"});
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
    assert.doesNotMatch(progress.textContent!,/경과/);
    assert.equal(app.document.querySelectorAll(".pendingReceipt").length,1);
    assert.match(app.document.body.textContent!, /3초마다 자동 갱신/);
    elapsed=35000; state="running"; await app.tick();
    assert.match(progress.textContent!,/채점 중/);
    assert.match(progress.textContent!,/접수 후 35초 경과/);
    assert.doesNotMatch(progress.querySelector('[role="status"]')!.textContent!,/경과/);
    assert.match(app.document.body.textContent!, /1초마다 자동 갱신/);
    elapsed=62000; await app.tick();
    assert.match(progress.textContent!, /접수 후 1분 경과.*동시에 제출한 답안/);
    assert.doesNotMatch(progress.textContent!, /교수자에게 접수번호/);
    assert.match(app.document.body.textContent!, /1초마다 자동 갱신/);
    state="infra_failed"; await app.tick();
    const status=progress.querySelector('[role="status"]')!;
    assert.match(status.textContent!, /채점 중단 · 접수 유지.*0점으로 처리되지 않았습니다.*자동으로 재개되지 않습니다.*교수자에게 접수번호/);
    assert.match(progress.textContent!, /접수번호 bsub_02/);
    assert.doesNotMatch(progress.textContent!, /경과|9 \/ 10점/);
    assert.match(result()!.textContent!, /점수 미확정.*이전 제출 중 최고점9 \/ 10점/);
    elapsed=78000; state="queued"; await app.tick();
    assert.match(status.textContent!, /버전 2 · 채점 대기.*같은 답안을 다시 제출할 필요는 없습니다/);
    assert.doesNotMatch(progress.textContent!, /채점 중단|교수자에게 접수번호/);
    assert.match(progress.textContent!, /접수번호 bsub_02/);
    state="running";
    elapsed=120000; await app.tick();
    assert.match(progress.textContent!, /접수 후 2분 경과.*교수자에게 접수번호/);
    assert.match(progress.textContent!, /내 점수.*공식 제출 이력/);
    assert.match(app.document.body.textContent!, /15초마다 자동 갱신/);
    assert.equal(app.requests.filter(r=>r.options?.method==="POST").length,3);
    state="result_pending"; await app.tick();
    assert.doesNotMatch(progress.textContent!,/경과|교수자에게 접수번호/);
    assert.match(progress.textContent!, /내 점수.*공식 제출 이력/);
    assert.match(app.document.body.textContent!, /15초마다 자동 갱신/);
    assert.match(progress.textContent!,/채점 완료 · 공개 대기/);
    assert.doesNotMatch(progress.textContent!,/10점/);
    assert.equal(progress.querySelector("button"),null);
    state="published"; await app.tick(); assert.match(result()!.textContent!,/7 \/ 10점/);
    assert.match(progress.textContent!, /버전 2 · 결과 공개.*7 \/ 10점.*접수번호 bsub_02/);
    assert.equal(app.requests.filter(r=>r.options?.method==="POST").length,posts.length);
    assert.match(app.document.body.textContent!, /15초마다 자동 갱신/);
    state="newer_running"; await app.tick();
    assert.match(progress.textContent!,/웹 제출 버전 2 · 결과 공개.*7 \/ 10점.*최신 제출 버전 3 · 채점 중/);
    assert.doesNotMatch(progress.textContent!,/이번 제출|5 \/ 10점/);
    assert.equal(result()!.getAttribute("data-newest"), "false");
    assert.match(result()!.textContent!,/버전 2 점수7 \/ 10점.*이전 제출 중 최고점9 \/ 10점/);
    assert.doesNotMatch(result()!.textContent!, /이번 제출 점수|가장 최근 제출/);
    assert.match(result()!.textContent!,/이후 제출이 있습니다.*최신 제출 보기 · 버전 3/);
    assert.match(app.document.body.textContent!, /15초마다 자동 갱신/);
    state="newer"; await app.tick(); assert.match(result()!.textContent!,/7 \/ 10점/);
    assert.match(progress.textContent!,/버전 2 · 결과 공개.*7 \/ 10점.*최신 제출 버전 3 · 결과 공개/);
    assert.doesNotMatch(progress.textContent!,/5 \/ 10점/);
    await app.click("버전 2 점수와 이전 최고점 보기");
    assert.equal(app.document.activeElement?.id,"score-title-assignment_01");
    assert.doesNotMatch(result()!.textContent!,/5 \/ 10점/);
    assert.equal(app.document.querySelector("pre"),null);
    const beforeSwitch=app.requests.length;
    await app.click("최신 제출 보기 · 버전 3");
    assert.equal(app.requests.length,beforeSwitch);
    assert.equal(app.document.activeElement,result());
    assert.match(result()!.textContent!,/가장 최근 제출.*버전 3.*5 \/ 10점/);
    assert.equal(app.document.querySelector('[data-testid="web-submission-receipt"]'),null);
    assert.doesNotMatch(app.document.defaultView!.location.href,/bsub_/);
    assert.equal(app.document.defaultView!.localStorage.length,0);
    assert.equal(app.document.defaultView!.sessionStorage.length,0);
  } finally {await app.dispose();}
});

test("React: truncated 503 after acceptance preserves another assignment's unsaved Python until a matching result", async t => {
  let clock = now, reads = 0;
  t.mock.method(Date, "now", () => clock);
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined",1));
    if (url.endsWith("/practice.zip")) return new Response(practiceBytes, {headers:practiceHeaders});
    if (url === answerPath) return Response.json({ok:true,result:{...answerReceipt,replayed:false}}, {status:202});
    const scoped = url.endsWith("/assignment_01");
    if (scoped && ++reads === 1) return new Response('{"error":', {
      status:503,headers:{"Content-Type":"application/json","Retry-After":"30"}});
    const {result} = practiceCourse();
    const tasks = ["assignment_01", "assignment_02"].slice(0, scoped ? 1 : 2).map((id,index) => ({
      ...result.overview.assignments[0], assignment_id:id, assignment_key:"task_" + index,
      title:"실습 " + index, web_submission_revision:revision}));
    const sent = {...answerReceipt,assignment_key:tasks[0].assignment_key,title:tasks[0].title,
      state:"published",score:7,max_score:10,published_at:stamp(1000),version:1,code_version:"a".repeat(64)};
    const latest = reads > 1 ? [sent] : [];
    return Response.json({ok:true,result:{...result, assignment_scope:scoped ? tasks[0].assignment_id : null,
      server_time:stamp(clock-now),overview:{...result.overview,assignments:tasks,latest,history:latest}}});
  }, undefined, practiceLab);
  const doc = app.document, win = doc.defaultView!;
  const editOther = () => act(async () => doc.querySelector<HTMLButtonElement>(
    '[data-assignment="assignment_02"] [data-testid="practice-open"]')!.click());
  const editor = () => doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]')!;
  const code = "print('unsaved second assignment')";
  try {
    enablePracticeEditor(doc);
    await editOther();
    await act(async () => {
      Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(editor(),code);
      editor().dispatchEvent(new win.Event("input",{bubbles:true}));
    });
    await app.click("닫기");
    await app.click("웹에서 공식 제출"); await pickAnswer(doc);
    await act(async () => doc.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
    await app.click("이 코드로 공식 제출");
    assert.equal(doc.querySelector("[data-web-receipt]")?.getAttribute("data-submission-id"),answerReceipt.submission_id);
    assert.ok(app.button("다시 조회").disabled);
    clock += 31000; await app.tick();
    assert.match(doc.querySelector("[data-web-receipt]")!.textContent!, /7 \/ 10점/);
    await act(async () => {
      const back = new Promise<void>(resolve => win.addEventListener("popstate", () => resolve(), {once:true}));
      win.history.back(); await back;
    });
    await editOther();
    assert.equal(editor().value, code);
    assert.equal(app.requests.filter(r => r.url === answerPath).length,1);
    assert.equal(win.localStorage.length + win.sessionStorage.length,0);
  } finally {await app.dispose();}
});

for (const scenario of ["lost", "502", "503", "504", "missing", "busy", "foreign", "left", "scores", "late", "cancel", "manual"]) {
  test("React: one delayed receipt-only check after an uncertain official submission · " + scenario, async t => {
    let clock = now, calls = 0;
    let complete!: (response: Response) => void;
    t.mock.method(Date, "now", () => clock);
    t.mock.method(Math, "random", () => .5);
    const app = await mount(async url => {
      if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
      if (url === answerPath) {
        calls++;
        if (calls === 1) {
          if (scenario === "502" || scenario === "503" || scenario === "504")
            return new Response("busy", {status:Number(scenario), headers:{"Retry-After":"5"}});
          throw new Error("response dropped");
        }
        if (calls === 2) {
          if (scenario === "late") return new Promise<Response>(resolve => { complete = resolve; });
          if (scenario === "missing") return Response.json({error:{code:"receipt_not_found"}}, {status:404});
          if (scenario === "busy") return new Response("busy", {status:503, headers:{"Retry-After":"5"}});
          if (scenario === "foreign") return Response.json({ok:true, result:{...answerReceipt, student_key:"20269999"}});
        }
        return Response.json({ok:true, result:answerReceipt});
      }
      const {result} = practiceCourse();
      const row = {...result.overview.assignments[0], accepted_at:null, web_submission_revision:revision};
      const scoped = url.endsWith("/assignment_01");
      const original = {assignment_id:row.assignment_id, assignment_key:row.assignment_key, title:row.title,
        submission_id:answerReceipt.submission_id, received_at:stamp(0), state:"published", score:7, max_score:10,
        published_at:stamp(1000), version:2, code_version:"b".repeat(64)};
      const newer = {...original, submission_id:"bsub_03", version:3, score:5, received_at:stamp(1500), published_at:stamp(1800)};
      return Response.json({ok:true, result:{...result, assignment_scope:scoped ? row.assignment_id : null, server_time:stamp(clock - now),
        overview:{...result.overview, assignments:[row], latest:scoped ? [newer] : [], history:scoped ? [newer, original] : []}}});
    });
    try {
      await app.click("웹에서 공식 제출");
      await pickAnswer(app.document);
      await act(async () => app.document.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
      await app.click("이 코드로 공식 제출");
      const card = app.document.querySelector('[data-testid="web-receipt-issue"]')!;
      assert.match(card.textContent!, /접수번호를 한 번 자동으로 조회/);
      const posts = () => app.requests.filter(r => r.url === answerPath)
        .map(r => Object.fromEntries(new URLSearchParams(String(r.options?.body))));
      const original = posts()[0];
      assert.equal(original.source, Buffer.from(answerFile).toString("base64url"));
      assert.ok(!app.document.body.innerHTML.includes(original.request_id));
      if (scenario === "left") {await app.leave(); await app.return();}
      if (scenario === "scores") await act(async () => card.querySelector("a")!.click());
      if (scenario === "cancel") await app.click("조회 중단 및 미리보기 지우기");
      const manual = scenario === "manual";
      if (manual) await app.click("접수번호만 조회");
      clock += scenario.startsWith("5") ? 5000 : 2000; await app.tick();
      assert.equal(calls, manual ? 2 : 1);
      clock += 1000; await app.tick();
      if (["left", "scores", "cancel"].includes(scenario)) {
        assert.equal(calls, 1);
        assert.doesNotMatch(app.document.body.textContent!, /접수번호를 한 번 자동으로 조회/);
        return;
      }
      const lookup = {request_id:original.request_id, action:"lookup", csrf:"synthetic_csrf"};
      assert.deepEqual(posts(), [original, lookup]);
      if (scenario === "late") {
        await app.leave(); await app.return();
        await act(async () => complete(Response.json({ok:true, result:answerReceipt})));
        assert.ok(app.requests.filter(r => r.url === answerPath)[1].options?.signal?.aborted);
        assert.doesNotMatch(app.document.defaultView!.location.search, /view=scores/);
        assert.ok(!app.button("접수번호만 조회").disabled);
        return;
      }
      clock += 7000; await app.tick();
      assert.equal(calls, 2);
      if (["busy", "foreign", "missing"].includes(scenario)) {
        assert.ok(!app.document.querySelector("[data-web-receipt]"));
        assert.equal(Boolean(app.document.querySelector('[data-testid="web-receipt-review"]')), scenario === "missing");
        await app.click("접수번호만 조회");
        assert.deepEqual(posts(), [original, lookup, lookup]);
      }
      assert.equal(app.document.querySelector("[data-web-receipt]")?.getAttribute("data-submission-id"), answerReceipt.submission_id);
      assert.equal(app.document.querySelector('[data-score-assignment="assignment_01"] dd')?.textContent, "7 / 10점");
    } finally {await app.dispose();}
  });
}

test("React: leaving cancels auto lookup and manual lookup respects each server cooldown", async t => {
  let clock = now, writes = 0;
  t.mock.method(Date, "now", () => clock);
  t.mock.method(Math, "random", () => .5);
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined",1));
    if (url === answerPath) {
      if (++writes === 1) return Response.json({error:{code:"temporarily_unavailable",message:"Server busy"}},
        {status:503, headers:{"Retry-After":"1"}});
      if (writes === 2) return new Response("<html>busy</html>", {status:429, headers:{"Retry-After":"5"}});
      return Response.json({ok:true,result:answerReceipt});
    }
    const {result} = practiceCourse();
    return Response.json({ok:true,result:{...result, assignment_scope:url.endsWith("/assignment_01")?"assignment_01":null,
      overview:{...result.overview,assignments:[{...result.overview.assignments[0],web_submission_revision:revision}]}}});
  });
  try {
    await app.click("웹에서 공식 제출"); await pickAnswer(app.document);
    await act(async () => app.document.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
    await app.click("이 코드로 공식 제출");
    const lookup = () => app.button("접수번호만 조회");
    const card = app.document.querySelector('[data-testid="web-receipt-issue"]')!;
    assert.ok(card && lookup().disabled);
    assert.match(card.textContent!,/서버 응답이 지연/);
    assert.doesNotMatch(card.textContent!,/응답이 끊겨|Server busy/);
    assert.match(card.querySelector('[role="timer"]')!.textContent!, /2초/);
    await app.click("접수번호만 조회"); await app.leave(); await app.return();
    clock += 1000; await app.tick();
    assert.ok(lookup().disabled);
    assert.equal(writes,1);
    clock += 1000; await app.tick();
    assert.equal(lookup().disabled,false);
    await app.click("접수번호만 조회");
    assert.match(card.querySelector('[role="timer"]')!.textContent!,/6초/);
    assert.ok(lookup().disabled);
    clock += 5000; await app.tick(); await app.click("접수번호만 조회");
    assert.equal(writes,2);
    clock += 1000; await app.tick();
    assert.equal(writes,2);
    assert.equal(lookup().disabled,false);
    await app.click("접수번호만 조회");
    assert.equal(app.document.querySelector("[data-web-receipt]")?.getAttribute("data-submission-id"),answerReceipt.submission_id);
    const posts = app.requests.filter(r=>r.url===answerPath).map(r=>Object.fromEntries(new URLSearchParams(String(r.options?.body))));
    assert.equal(posts.length,3);
    assert.ok(posts[0].source);
    for (const post of posts.slice(1)) assert.deepEqual(post, {request_id:posts[0].request_id,action:"lookup",csrf:"synthetic_csrf"});
  } finally {await app.dispose();}
});

for (const failure of ["offline", "hidden", "switch course", "html 408", "cut 429", "cut 503", 404, 429, 503] as const) {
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
        if (failure === "html 408") return new Response("<html>timeout</html>", {status:408, headers:{"Retry-After":"30"}});
        if (failure === "cut 429" || failure === "cut 503") return new Response('{"error":', {
          status:failure === "cut 429" ? 429 : 503, headers:{"Retry-After":"30","Content-Type":"application/json"}});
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
      const delayed = failure === 429 || failure === 503 || failure === "cut 429" || failure === "cut 503" || failure === "html 408";
      if (delayed) {
        assert.ok(app.button("다시 조회").disabled);
        await app.leave(); await app.return();
        assert.equal(reads,1);
        assert.ok(app.button("다시 조회").disabled);
      }
      const before = app.requests.length;
      const advance = async () => {clock += 20000; await app.tick();};
      if (delayed) {
        await advance();
        assert.equal(app.requests.length, before);
      }
      await advance();
      if (failure === "offline" || delayed) {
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

for (const step of ["submit", "lookup"]) for (const status of [401, 403]) {
  test(`React: denied ${step} (${status}) explains how to check history without carrying a private receipt across login`, async () => {
    let signedIn = true, other = false, calls = 0;
    const app = await mount(async url => {
      if (url.endsWith("/bootstrap")) {
        const {result} = bootstrap();
        if (!signedIn) return Response.json({ok:true, result:{...result, authenticated:false, student:null, expires_at:null}});
        if (other) result.student.student_key = "20269999";
        return Response.json({ok:true, result});
      }
      if (url === answerPath) {
        if (++calls === 1 && step === "lookup") throw new Error("response lost");
        signedIn = false;
        return Response.json({ok:false, error:{code: status === 401 ? "login_required" : "course_access_denied",
          message:"do not echo this private detail"}}, {status});
      }
      const {result} = practiceCourse();
      const row = {...result.overview.assignments[0], title:other ? "새 과제" : "비공개 과제", web_submission_revision:revision};
      return Response.json({ok:true, result:{...result, student_key:other ? "20269999" : studentKey,
        overview:{...result.overview, assignments:[row]}}});
    });
    const doc = app.document, win = doc.defaultView!;
    const posts = () => app.requests.filter(r => r.url === answerPath).map(r => new URLSearchParams(String(r.options?.body)));
    const guide = /내 수업 → 수업 열기 → 실습 과제 → 공식 제출 이력.*같은 과제의 접수 시각과 버전.*다시 제출할 필요가 없습니다/s;
    try {
      await app.click("웹에서 공식 제출");
      await pickAnswer(doc);
      await act(async () => doc.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
      await app.click("이 코드로 공식 제출");
      if (step === "lookup") await app.click("접수번호만 조회");
      const id = posts()[0].get("request_id")!;
      const assertCleared = () => {
        assert.doesNotMatch(doc.body.innerHTML, /비공개 과제|20260001|private-01\.py|한글|do not echo/);
        assert.ok(!doc.body.innerHTML.includes(id) && !win.location.href.includes(id));
        assert.equal(doc.querySelector('[data-testid="web-receipt-lookup"],[data-testid="web-submission-preview"]'), null);
        assert.equal(win.localStorage.length + win.sessionStorage.length, 0);
      };
      assert.equal(app.surface().hidden, true);
      assert.match(doc.querySelector('[role="status"]')!.textContent!, guide);
      assert.match(doc.querySelector('[role="status"]')!.textContent!, /서버가 재시작.*내 점수.*채점 중단.*교수자에게 접수번호/s);
      assertCleared();
      await app.click("다시 확인");
      assert.equal(app.surface().hidden, false);
      const help = doc.querySelector("aside details")!;
      assert.ok(help && !help.hasAttribute("open"));
      assert.match(help.textContent!, guide);
      assertCleared();
      signedIn = other = true;
      await app.leave();
      await app.return();
      assert.ok(doc.querySelector('[data-testid="logout-session-changed"]'));
      assert.doesNotMatch(doc.body.textContent!, /20260001|20269999/);
      assert.doesNotMatch(doc.body.textContent!, /접수번호를 확인하지 못했나요/);
      assertCleared();
      assert.equal(posts().length, step === "lookup" ? 2 : 1);
      assert.equal(posts().filter(fields => fields.has("source")).length, 1);
    } finally {await app.dispose();}
  });
}

for (const path of ["파일", "파일 전용 과제", "브라우저 실습", "다시 끊김", "재시도 중 뒤로 가기", "제출 설정 변경", "마감", "세션 교체", "직접 취소"]) {
  test("React: 점수 화면에서 미접수 답안을 다시 확인한 뒤 같은 요청으로 제출 · " + path, async () => {
    let changed = false, sends = 0, lookups = 0;
    const delayed = Promise.withResolvers<Response>();
    const app = await mount(async (url, options) => {
      const csrf = changed && path === "세션 교체" ? "new_csrf" : "synthetic_csrf";
      if (url.endsWith("/bootstrap")) return Response.json({ok:true, result:{...bootstrap().result,csrf}});
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined",1));
      if (url === practicePath) return new Response(practiceBytes, {headers:practiceHeaders});
      if (url === answerPath) {
        const fields = new URLSearchParams(String(options?.body));
        if (fields.get("action") === "lookup") {
          if (++lookups === 1) return Response.json({error:{code:"not_found"}},{status:404});
          return Response.json({error:{code:"receipt_not_found"}},{status:404});
        }
        if (++sends === 1 || path === "다시 끊김" && sends === 2) throw new Error("offline");
        if (path === "재시도 중 뒤로 가기" && sends === 2) return delayed.promise;
        return Response.json({ok:true,result:{...answerReceipt,replayed:false}},{status:202});
      }
      const {result} = practiceCourse();
      const row = {...result.overview.assignments[0], practice_zip:path !== "파일 전용 과제",
        web_submission_revision:changed && path === "제출 설정 변경" ? "b".repeat(64) : revision,
        due_at:stamp(changed && path === "마감" ? -1 : 60000)};
      return Response.json({ok:true,result:{...result,csrf,assignment_scope:url.endsWith("/assignment_01")?"assignment_01":null,
        overview:{...result.overview,assignments:[row]}}});
    },undefined,practiceLab);
    const doc = app.document, win = doc.defaultView!;
    const get = (id:string) => doc.querySelector<HTMLElement>('[data-testid="'+id+'"]');
    const confirm = async () => act(async () => {get("web-submission-confirm")!.click();});
    const posts = () => app.requests.filter(r=>r.url === answerPath).map(r=>String(r.options?.body));
    const code = path === "브라우저 실습" ? "print('실습')\n" : answerFile;
    try {
      if (path === "브라우저 실습") {
        enablePracticeEditor(doc);
        await app.click("브라우저에서 실습");
        const field = get("practice-editor-code")!;
        await act(async () => {
          Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(field,code);
          field.dispatchEvent(new win.Event("input",{bubbles:true}));
        });
        await app.click("제출 전 확인하기");
      } else {
        await app.click("웹에서 공식 제출"); await pickAnswer(doc);
      }
      await confirm(); await app.click("이 코드로 공식 제출");
      const original = new URLSearchParams(posts()[0]);
      assert.equal(original.get("source"),Buffer.from(code).toString("base64url"));
      const scores = get("web-receipt-issue")!.querySelector<HTMLAnchorElement>("a")!;
      await act(async () => scores.click());
      assert.match(win.location.search,/view=scores/);
      await app.click("접수번호만 조회");
      assert.equal(get("web-receipt-review"),null);
      await app.click("접수번호만 조회");
      assert.equal(sends,1);
      assert.ok(get("web-receipt-review"));
      assert.ok(!doc.body.innerHTML.includes(original.get("request_id")!));
      assert.ok(!doc.body.textContent!.includes(code));
      changed = true;
      if (path === "세션 교체") { await app.leave(); await app.return(); }
      else if (path === "직접 취소") await app.click("조회 중단 및 미리보기 지우기");
      else await app.click("같은 답안 다시 확인");
      if (["세션 교체","직접 취소","제출 설정 변경","마감"].includes(path)) {
        changed = false;
        await app.tick();
        assert.equal(get("web-submission-preview"),null);
        assert.equal(get("web-receipt-review"),null);
        assert.equal(sends,1);
        return;
      }
      const interrupted = path === "다시 끊김" || path === "재시도 중 뒤로 가기";
      for (let attempt = 0; attempt < (interrupted ? 2 : 1); attempt++) {
        if (attempt) {
          assert.equal(get("web-receipt-review"),null);
          await app.click("접수번호만 조회");
          await app.click("같은 답안 다시 확인");
        }
        assert.equal(get("web-submission-preview")?.textContent,code);
        assert.ok(doc.activeElement === get("web-submission-preview"));
        assert.ok(!doc.body.textContent!.includes("private-01.py"));
        assert.equal(get("web-submission-file"),null);
        assert.equal((get("web-submission-confirm") as HTMLInputElement).checked,false);
        assert.equal(app.button("같은 답안으로 다시 제출").disabled,true);
        if (path === "브라우저 실습") {
          await confirm();
          await app.click("제출 창 닫기");
          assert.match(get("web-submission-resume")!.textContent!,/같은 요청 번호/);
          await act(async () => get("web-submission-open")!.click());
          assert.equal(get("web-submission-preview")?.textContent,code);
          assert.equal(get("web-submission-file"),null);
          assert.equal(get("web-submission-pick"),null);
          assert.equal(app.button("같은 답안으로 다시 제출").disabled,true);
        }
        await confirm();
        assert.equal(sends,1+attempt);
        await app.click("같은 답안으로 다시 제출");
        assert.equal(posts().at(-1),posts()[0]);
        if (path === "재시도 중 뒤로 가기" && !attempt) {
          const pop = new Promise<void>(resolve => win.addEventListener("popstate",()=>resolve(),{once:true}));
          await act(async () => {win.history.back(); await pop;});
          await act(async () => delayed.reject(new Error("response lost")));
          assert.match(win.location.search,/view=scores/);
          assert.equal(get("web-submission-preview"),null);
          assert.equal(get("web-receipt-review"),null);
        }
      }
      assert.equal(get("web-submission-receipt")?.getAttribute("data-submission-id"),"bsub_02");
      assert.equal(get("web-receipt-lookup"),null);
      assert.equal(get("web-submission-preview"),null);
      assert.equal(win.localStorage.length + win.sessionStorage.length,0);
      assert.ok(!win.location.href.includes(original.get("request_id")!));
    } finally {await app.dispose();}
  });
}

for (const path of ["deadline", "navigation", "discard", "account change", "expiry", "logout", "grant revoked"]) {
  test("React: a lost web POST is looked up without sending code again · " + path, async () => {
    let calls = 0, ended = false, changed = false, revoked = false, expired = false;
    const originalNow = Date.now;
    Date.now = () => now + (expired ? 601000 : ended ? 65000 : 0);
    const app = await mount(async url => {
      if (url.endsWith("/logout") || (url.endsWith("/bootstrap") && expired)) return Response.json({ok:true,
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
      if (path === "account change" || path === "logout" || path === "expiry") {
        enablePracticeEditor(app.document);
        await app.click("로그아웃");
        const review = app.document.querySelector<HTMLDialogElement>('[data-testid="logout-review"]')!;
        assert.ok(review.open);
        assert.match(review.textContent!, /접수 확인이 필요한 제출 1건/);
        assert.doesNotMatch(review.textContent!, /작성 중인 답안/);
        assert.ok(!review.textContent!.includes(id));
        assert.equal(app.requests.filter(r=>r.url.endsWith("/logout")).length,0);
        if (path === "expiry") {
          expired = true;
          await app.tick();
          assert.equal(app.document.querySelector('[data-testid="logout-review"]'),null);
          assert.match(app.document.body.textContent!,/학생 로그인/);
          assert.match(app.document.body.textContent!,/접수된 답안은 서버에 남습니다.*내 점수/);
          assert.ok(!app.document.body.textContent!.includes(id));
          assert.equal(app.requests.filter(r=>r.url.endsWith("/logout")).length,0);
        } else if (path === "account change") {
          await app.leave();
          assert.ok(!review.isConnected);
          changed=true;
          await app.return();
          assert.equal(app.document.querySelector('[data-testid="logout-review"]'),null);
          assert.equal(app.requests.filter(r=>r.url.endsWith("/logout")).length,0);
        } else {
          await app.click("계속 작업하기");
          assert.ok(lookup());
          assert.equal(app.requests.filter(r=>r.url.endsWith("/logout")).length,0);
          await app.click("로그아웃");
          await app.click("이 탭의 작업을 지우고 로그아웃");
          assert.equal(app.requests.filter(r=>r.url.endsWith("/logout")).length,1);
        }
      }
      if (path === "discard") await app.click("조회 중단 및 미리보기 지우기");
      if (["account change","expiry","logout","discard"].includes(path)) {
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

for (const path of ["file", "lookup", "other draft", "new receipt", "revision", "withdrawn", "new session", "file only"]) {
  test("React: revise exactly the acknowledged .py in this tab · " + path, async () => {
    let sent = false, changed = false, fail = false;
    const app = await mount(async (url, options) => {
      const csrf = changed && path === "new session" ? "rotated_csrf" : "synthetic_csrf";
      if (url.endsWith("/bootstrap")) return Response.json({ok:true, result:{...bootstrap().result,csrf}});
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined",1));
      if (url === practicePath) return new Response(practiceBytes, {headers:practiceHeaders,status:fail ? 503 : 200});
      if (url === answerPath) {
        const lookup = new URLSearchParams(String(options?.body)).get("action") === "lookup";
        sent = true;
        if (path === "lookup" && !lookup) throw new Error("response lost");
        return Response.json({ok:true,result:{...answerReceipt,replayed:lookup}},{status:lookup ? 200 : 202});
      }
      const {result} = practiceCourse();
      const row = {...result.overview.assignments[0],
        practice_zip: !(path === "file only" && !sent || path === "withdrawn" && changed),
        web_submission_revision:path === "revision" && changed ? "b".repeat(64) : revision};
      const receipt = {...answerReceipt,assignment_key:row.assignment_key,title:row.title,version:2,code_version:"b".repeat(64),
        state:"published",score:70,max_score:100,published_at:stamp(1000)};
      const latest = path === "new receipt" && changed ? {...receipt,submission_id:"bsub_03",version:3} : receipt;
      return Response.json({ok:true,result:{...result,csrf,assignment_scope:url.endsWith("/assignment_01")?"assignment_01":null,
        overview:{...result.overview,assignments:[row],latest:sent?[latest]:[],history:sent?[receipt]:[]}}});
    },undefined,practiceLab);
    const doc=app.document, win=doc.defaultView!;
    const field=()=>doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]');
    const restore=()=>doc.querySelector<HTMLButtonElement>('[data-testid="practice-submitted-open"]');
    const guarded=()=>!win.dispatchEvent(new win.Event("beforeunload",{cancelable:true}));
    const posts=()=>app.requests.filter(r=>r.url===answerPath);
    const draft="print('keep me')";
    try {
      enablePracticeEditor(doc);
      if (path === "other draft") {
        await app.click("브라우저에서 실습");
        await act(async () => {
          Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(field(),draft);
          field()!.dispatchEvent(new win.Event("input",{bubbles:true}));
        });
        await app.click("닫기");
        assert.equal(guarded(),true);
      }
      await app.click("웹에서 공식 제출");
      await pickAnswer(doc);
      await act(async () => doc.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
      await app.click("이 코드로 공식 제출");
      if (path === "lookup") {
        assert.equal(restore(),null);
        await app.click("접수번호만 조회");
        assert.equal(new URLSearchParams(String(posts()[1].options?.body)).has("source"),false);
      }
      const result=doc.querySelector('[data-score-assignment="assignment_01"]')!;
      assert.equal(result.textContent!.includes("제출한 파일로 수정 · 버전 2"),path !== "file only");
      const link=result.querySelector<HTMLAnchorElement>('a[aria-label$="과제로 돌아가기"]')!;
      await act(async () => link.click());
      assert.ok(!doc.body.textContent!.includes("한글") && !doc.body.textContent!.includes("private-01.py"));
      if (path === "file only") {assert.equal(restore(),null); return;}
      assert.equal(restore()?.textContent,"제출한 파일로 수정 · 버전 2");
      if (["new receipt", "revision", "withdrawn", "new session"].includes(path)) {
        changed = true;
        await app.leave();
        await app.return();
        assert.equal(restore(),null);
        if (path !== "new receipt") {
          changed = false;
          await app.leave();
          await app.return();
          assert.equal(restore(),null);
        }
        assert.equal(field(),null);
        return;
      }
      await act(async () => restore()!.click());
      if (path === "other draft") {
        assert.equal(field(),null);
        assert.equal(guarded(),true);
        await app.click("취소");
        await app.click("작성한 코드 이어서 실습");
        assert.equal(field()!.value,draft);
        await app.click("닫기");
        await act(async () => restore()!.click());
        fail=true;
        await app.click("제출한 파일로 바꾸기");
        assert.equal(field(),null);
        assert.equal(guarded(),true);
        fail=false;
        await act(async () => restore()!.click());
        await app.click("제출한 파일로 바꾸기");
      }
      assert.equal(field()!.value,answerFile.replace("\r\n","\n"));
      assert.equal(guarded(),false);
      await app.click("제출 전 확인하기");
      assert.equal(doc.querySelector('[data-testid="web-submission-preview"]')?.textContent,answerFile);
      assert.equal(app.button("이 코드로 공식 제출").disabled,true);
      assert.equal(posts().length,path === "lookup"?2:1);
      assert.equal(win.localStorage.length + win.sessionStorage.length,0);
      assert.ok(app.requests.filter(r=>r.url===practicePath).every(r=>r.options?.body==="csrf=synthetic_csrf"));
    } finally {await app.dispose();}
  });
}

for (const path of ["limit", "discard", "lookup", "accepted", "revision", "withdrawn", "deadline", "session", "account"]) {
  test("React: keep the last accepted .py until a resubmission is confirmed · " + path, async () => {
    let version = 1, changed = false;
    const first = "print('accepted copy')", second = "print('different copy')";
    const app = await mount(async (url, options) => {
      const csrf = changed && path === "session" ? "rotated_csrf" : "synthetic_csrf";
      const student = changed && path === "account" ? "20269999" : studentKey;
      if (url.endsWith("/bootstrap")) return Response.json({ok:true,result:{...bootstrap().result,csrf,
        student:{student_key:student,verified:true}}});
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined",1));
      if (url === practicePath) return new Response(practiceBytes,{headers:practiceHeaders});
      if (url === answerPath) {
        const lookup = new URLSearchParams(String(options?.body)).get("action") === "lookup";
        if (version === 2 && !lookup) {
          if (path === "limit") return Response.json({ok:false,error:{code:"submission_limit_exceeded",message:"제출 한도"}},{status:429});
          if (path !== "accepted") throw new Error("response lost");
        }
        version++;
        return Response.json({ok:true,result:{...answerReceipt,submission_id:"bsub_0"+version,replayed:lookup}},
          {status:lookup ? 200 : 202});
      }
      const {result} = practiceCourse();
      const row = {...result.overview.assignments[0],web_submission_revision:changed && path === "revision" ? "c".repeat(64) : revision,
        due_at:changed && path === "deadline" ? stamp(-1) : stamp(86400000),practice_zip:!(changed && path === "withdrawn")};
      const receipt = {...answerReceipt,submission_id:"bsub_0"+version,assignment_key:row.assignment_key,
        title:row.title,version,code_version:"b".repeat(64),state:"published",score:70,max_score:100,
        published_at:stamp(1000),feedback_policy:"score_only"};
      const latest = version > 1 ? [receipt] : [];
      return Response.json({ok:true,result:{...result,csrf,student_key:student,
        assignment_scope:url.endsWith("/assignment_01")?"assignment_01":null,
        overview:{...result.overview,assignments:[row],latest,history:latest}}});
    },undefined,practiceLab);
    const doc = app.document;
    const restore = () => doc.querySelector<HTMLButtonElement>('[data-testid="practice-submitted-open"]');
    const lookup = () => doc.querySelector('[data-testid="web-receipt-lookup"]');
    async function send(code:string) {
      await app.click(code === first ? "웹에서 공식 제출" : "웹에서 다시 제출");
      await pickAnswer(doc,code);
      await act(async () => doc.querySelector<HTMLInputElement>('[data-testid="web-submission-confirm"]')!.click());
      await app.click("이 코드로 공식 제출");
    }
    async function back() {
      const result = doc.querySelector('[data-score-assignment="assignment_01"]')!;
      const link = result.querySelector<HTMLAnchorElement>('a[aria-label$="과제로 돌아가기"]')!;
      await act(async () => link.click());
    }
    try {
      enablePracticeEditor(doc);
      await send(first);
      await back();
      assert.equal(restore()?.textContent,"제출한 파일로 수정 · 버전 2");
      await send(second);
      if (path === "limit") {
        assert.match(doc.body.textContent!,/제출 한도/);
        assert.equal(lookup(),null);
        await app.click("선택 취소");
        await app.click("제출 창 닫기");
      } else if (path === "accepted") {
        await back();
      } else {
        assert.ok(lookup());
        assert.equal(restore(),null);
        if (path === "lookup") {
          await app.click("접수번호만 조회");
          await back();
        } else if (path === "discard") {
          await app.click("조회 중단 및 미리보기 지우기");
        } else {
          changed = true;
          await app.leave(); await app.return();
          if (["account","session"].includes(path)) assert.equal(lookup(),null);
          else await app.click("조회 중단 및 미리보기 지우기");
          changed = false;
          await app.leave(); await app.return();
          assert.equal(restore(),null);
          assert.ok(!doc.body.textContent!.includes(first) && !doc.body.textContent!.includes(second));
          return;
        }
      }
      const posts = app.requests.filter(r=>r.url===answerPath).map(r=>new URLSearchParams(String(r.options?.body)));
      assert.equal(posts.filter(body=>body.has("source")).length,2);
      assert.equal(posts.length,path==="lookup"?3:2);
      if (path === "lookup") assert.equal(posts[1].get("request_id"),posts[2].get("request_id"));
      const promoted = path === "accepted" || path === "lookup";
      assert.equal(restore()?.textContent,"제출한 파일로 수정 · 버전 "+(promoted ? 3 : 2));
      await act(async () => restore()!.click());
      assert.equal(doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]')!.value,promoted ? second : first);
      assert.equal(doc.defaultView!.localStorage.length+doc.defaultView!.sessionStorage.length,0);
    } finally {await app.dispose();}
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
      const hasEdits = guarded();
      await app.click("로그아웃");
      if (hasEdits) {
        const review = () => doc.querySelector<HTMLDialogElement>('[data-testid="logout-review"]');
        assert.ok(review()?.open);
        assert.match(review()!.textContent!, /작성 중인 답안 1개/);
        assert.doesNotMatch(review()!.textContent!, /접수 확인이 필요한 제출|edited on this seat/);
        await app.click("계속 작업하기");
        assert.equal(review(),null);
        assert.equal(guarded(),true);
        assert.equal(app.requests.filter(r=>r.url.endsWith("/logout")).length,0);
        await app.click("로그아웃");
        await app.click("이 탭의 작업을 지우고 로그아웃");
      }
      assert.equal(app.requests.filter(r=>r.url.endsWith("/logout")).length,1);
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

for (const scenario of ["deadline", "saving", "graded", "scores", "revoked", "new session"] as const) {
  test("React: a live course update while writing a report · "+scenario, async t => {
    let clock = now;
    t.mock.method(Date, "now", () => clock);
    const {result} = practiceCourse();
    const task = {...result.overview.assignments[0], report_enabled:true, due_at:stamp(60_000)};
    const receipt = {assignment_id:task.assignment_id, assignment_key:task.assignment_key, title:task.title,
      submission_id:"receipt_01",received_at:stamp(-10000),code_version:"b".repeat(64),version:1,max_score:10};
    const saving = Promise.withResolvers<Response>();
    const app = await mount(async (url, options) => {
      if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined",1));
      if (url.endsWith("/report")) {
        if (new URLSearchParams(String(options?.body)).get("action") === "save") return saving.promise;
        return Response.json({ok:true,result:{
          schema_version:1,student_key:studentKey,course_key:courseKey,assignment_id:task.assignment_id,
          editable:true,title:task.title,template_version:1,head:"",commit:"",history:[],submissions:[],
          blocks:[{id:"part_0",title:"목적",prompt:"목표를 적으세요.",markdown:"",required:true,evidence:null}],
        }});
      }
      const changed = clock > now;
      const receipts = scenario !== "graded" ? [] : [changed
        ? {...receipt,state:"published",published_at:stamp(1000),score:10}
        : {...receipt,state:"running",published_at:null,score:null}];
      const assignments = changed && scenario === "revoked" ? [] : [task];
      return Response.json({ok:true,result:{...result,server_time:stamp(clock-now),
        csrf:changed && scenario === "new session" ? "replacement" : result.csrf,
        overview:{...result.overview,assignments,latest:receipts,history:receipts}}});
    }, "?course_key="+courseKey+(scenario === "scores" ? "&view=scores" : ""));
    const doc = app.document, win = doc.defaultView!;
    try {
      enablePracticeEditor(doc);
      const filter = doc.querySelector<HTMLSelectElement>('select:has(option[value="open"])');
      if (scenario !== "scores") {
        assert.ok(filter);
        filter.value = scenario === "graded" ? "pending" : "open";
        await act(async () => {filter.dispatchEvent(new win.Event("change", {bubbles:true}));});
      }
      const opener = app.button("실습 보고서");
      await act(async () => opener.click());
      const field = () => doc.querySelector<HTMLTextAreaElement>('[data-testid="report-markdown"]');
      const draft = "아직 저장하지 않은 관찰";
      await act(async () => {
        Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(field(), draft);
        field()!.dispatchEvent(new win.Event("input", {bubbles:true}));
      });
      if (scenario === "saving") await app.click("지금 저장");
      clock += scenario === "graded" ? 1000 : 60_000;
      await app.tick();
      if (scenario === "revoked" || scenario === "new session") {
        assert.equal(doc.querySelector('[data-testid="report-editor"]'), null);
        assert.equal(field(), null);
        return;
      }
      assert.ok(doc.querySelector('dialog[open][data-testid="report-editor"]'), "report must survive the poll");
      if (scenario === "saving") {
        assert.equal(app.requests.filter(r=>r.url.endsWith("/report")).at(-1)?.options?.signal?.aborted,false);
        await act(async () => saving.resolve(Response.json({ok:false,error:{code:"report_closed"}},{status:403})));
      }
      assert.equal(field()?.value,draft);
      assert.equal(field()?.readOnly,scenario !== "graded");
      assert.equal(app.button("지금 저장").disabled,scenario !== "graded");
      if (scenario !== "graded") assert.match(doc.querySelector("dialog[open]")!.textContent!,/닫기 전에 복사/);
      assert.doesNotMatch(JSON.stringify(win.history.state), /아직 저장|synthetic_csrf|20260001/);
      await app.click("닫기");
      await app.click("취소");
      assert.equal(field()?.value,draft);
      await app.click("닫기");
      await act(async () => {
        const popped = new Promise<void>(resolve => win.addEventListener("popstate",()=>resolve(),{once:true}));
        app.button("저장하지 않고 닫기").click();
        await popped;
      });
      assert.equal(field(),null);
      if (filter) {
        assert.equal(filter.value,scenario === "graded" ? "pending" : "open");
        assert.equal(doc.querySelector("[data-assignment]"),null);
        assert.equal(doc.activeElement,filter);
      } else assert.equal(doc.activeElement,opener);
      assert.deepEqual(app.requests.filter(r=>r.options?.method === "POST").map(r=>new URLSearchParams(String(r.options?.body)).get("action")),
        scenario === "saving" ? ["load","save"] : ["load"]);
    } finally {await app.dispose();}
  });
}

test("React: a changed Python assignment protects the previous code through download, cancellation and failed replacement", async t => {
  let active = revision, fail = false, interrupted = false;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url === practicePath && interrupted) return interruptedPractice();
    if (url === practicePath) return new Response(practiceBytes, {status:fail ? 503 : 200, headers:practiceHeaders});
    const {result} = practiceCourse();
    const row = {...result.overview.assignments[0], web_submission_revision:active};
    return Response.json({ok:true, result:{...result, overview:{...result.overview, assignments:[row]}}});
  }, undefined, practiceLab);
  const doc = app.document, win = doc.defaultView!;
  const field = () => doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]');
  const former = () => doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-recovery"] textarea');
  const initial = "print('이전 초안')\n";
  const blobs:Blob[] = [], revoked:string[] = [], saved:string[] = [];
  t.mock.method(URL,"createObjectURL",(blob:Blob) => {blobs.push(blob); return "blob:temporary";});
  t.mock.method(URL,"revokeObjectURL",(url:string) => revoked.push(url));
  win.HTMLAnchorElement.prototype.click = function() {saved.push(this.download);};
  try {
    enablePracticeEditor(doc);
    await app.click("브라우저에서 실습");
    await act(async () => {
      Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(field(),initial);
      field()!.dispatchEvent(new win.Event("input",{bubbles:true}));
    });
    await app.click("닫기");
    await app.leave();
    active = "b".repeat(64);
    await app.return(); await app.settle();
    assert.equal(former()?.value,initial);
    assert.equal(former()?.readOnly,true);
    await app.click("브라우저에서 실습");
    assert.equal(field(),null);
    assert.equal(app.requests.filter(r=>r.url === practicePath).length,1);
    await app.click("취소");
    assert.equal(former()?.value,initial);
    const recovery = doc.querySelector('[data-testid="practice-recovery"]')!;
    await act(async () => recovery.querySelector("summary")!.click());
    assert.match(recovery.textContent!,/공용 PC/);
    await app.click("이전 코드 main.py로 저장");
    assert.deepEqual(saved,["main.py"]);
    assert.equal(await blobs[0].text(),initial);
    assert.equal(former()?.value,initial);
    await app.click("웹에서 공식 제출");
    await pickAnswer(doc);
    await app.click("선택한 파일로 실습");
    assert.equal(field(),null);
    assert.equal(app.requests.filter(r=>r.url === practicePath).length,1);
    fail = true;
    await app.click("이전 코드를 지우고 새 실습 열기");
    assert.equal(field(),null);
    assert.equal(former()?.value,initial);
    fail = false;
    interrupted = true;
    await app.click("선택한 파일로 실습");
    await app.click("이전 코드를 지우고 새 실습 열기");
    assert.equal(app.requests.filter(r=>r.url===practicePath).length,4);
    assert.match(doc.body.textContent!, /다운로드가 중단.*다시 시도/);
    assert.equal(field(),null);
    assert.equal(former()?.value,initial);
    assert.equal(blobs.length,1);
    interrupted = false;
    await app.click("선택한 파일로 실습");
    await app.click("이전 코드를 지우고 새 실습 열기");
    assert.equal(former(),null);
    assert.equal(field()?.value,answerFile.replace("\r\n","\n"));
    assert.deepEqual(revoked,["blob:temporary"]);
    assert.equal(app.requests.some(r=>r.url===answerPath),false);
    assert.equal(app.requests.some(r=>String(r.options?.body).includes("이전 초안")),false);
    assert.equal(win.localStorage.length + win.sessionStorage.length,0);
  } finally {await app.dispose();}
});

test("React: an announced lesson follows the server across a cancellation, new reservation and opening", async () => {
  let phase = "scheduled", reads = 0;
  const app = await mount(async url => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
    assert.equal(url, `/student/api/course/${courseKey}/assignments/assignment_01`);
    reads++;
    const {result} = courseResult();
    const overview = {...result.overview, assignments: phase === "open" ? result.overview.assignments : [],
      ...(phase === "scheduled" ? {reserved_opens_at:stamp(750000)} : {})};
    return Response.json({ok:true, result:{...result, assignment_scope:"assignment_01", overview}});
  }, `?course_key=${courseKey}&assignment=assignment_01`);
  try {
    const text = () => app.document.body.textContent!;
    assert.match(text(), /KST 시작/);
    assert.match(text(), /로그인이 만료됩니다/);
    assert.equal(app.document.querySelector("#student-assignment-scope strong")?.textContent, "공개 예정");
    assert.doesNotMatch(text(), /Iterator 실습|과제를 확인할 수 없습니다/);
    assert.equal(app.document.querySelector("[data-assignment]"), null);
    await app.leave();
    const hiddenReads = reads;
    await app.tick();
    assert.equal(reads, hiddenReads);
    phase = "cancelled";
    await app.return();
    await app.settle();
    assert.doesNotMatch(text(), /KST 시작|Iterator 실습/);
    assert.match(text(), /과제를 확인할 수 없습니다/);
    phase = "scheduled";
    await app.tick();
    assert.match(text(), /KST 시작/);
    phase = "open";
    const previousReads = reads;
    await app.tick();
    assert.equal(reads, previousReads + 1);
    assert.match(text(), /Iterator 실습/);
    assert.doesNotMatch(text(), /KST 시작|과제를 확인할 수 없습니다/);
    assert.equal(app.requests.some(request => request.options?.method === "POST"), false);
  } finally {await app.dispose();}
});

for (const scenario of ["restore", "draft", "replace with private draft", "wrong receipt", "offline", "denied lab", "no grant", "score only", "blur"]) {
  test("React: explicit server restore never submits or overwrites work · "+scenario, async () => {
    const code = "print('내 제출본')";
    let restored = 0, release: (()=>void) | undefined;
    const app = await mount(async (url, options) => {
      if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
      if (url.endsWith("/privacy")) return Response.json(privacyOverview("declined", 1));
      if (url === practicePath) return new Response(practiceBytes, {headers:practiceHeaders,status:scenario==="denied lab"?503:200});
      if (url === serverDraftPath) return draftReply(firstDraft,
        new URLSearchParams(String(options?.body)).get("action")==="restore" ? "print('임시본')" : undefined);
      if (url === answerPath) {
        restored++;
        const params = Object.fromEntries(new URLSearchParams(String(options?.body)));
        assert.deepEqual(params,{csrf:"synthetic_csrf", revision, action:"restore",submission_id:"bsub_02"});
        if (scenario==="offline") throw new Error("offline");
        if (scenario==="blur") await new Promise<void>(resolve=>{release=resolve;});
        return Response.json({ok:true,result:{...answerReceipt,revision,source:Buffer.from(code).toString("base64url"),
          submission_id:scenario==="wrong receipt"?"bsub_03":answerReceipt.submission_id}});
      }
      const {result} = practiceCourse();
      const row = {...result.overview.assignments[0],web_submission_revision:revision,web_restore_available:scenario!=="no grant",
        ...(scenario==="replace with private draft" ? {practice_draft:firstDraft,result_policy:"immediate"} : {})};
      const receipt = {...answerReceipt,assignment_key:row.assignment_key,title:row.title,version:2,code_version:"b".repeat(64),
        state:"published",score:60,max_score:100,published_at:stamp(1000),feedback_policy:scenario==="score only"?"score_only":"details_allowed"};
      return Response.json({ok:true,result:{...result,overview:{...result.overview,assignments:[row],latest:[receipt],history:[receipt]}}});
    }, undefined, practiceLab);
    const doc=app.document, win=doc.defaultView!;
    const field=()=>doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]');
    const restore=()=>doc.querySelector<HTMLButtonElement>('[data-testid="restore-server-submission"]');
    try {
      enablePracticeEditor(doc);
      assert.equal(restored,0);
      if (scenario==="score only" || scenario==="no grant") {assert.equal(restore(),null); return;}
      assert.match(restore()!.textContent!,/서버 제출본으로 이어서 실습 · 버전 2/);
      if (scenario==="draft") {
        await app.click("브라우저에서 실습");
        await act(async () => {
          Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(field(),"print(42)");
          field()!.dispatchEvent(new win.Event("input",{bubbles:true}));
        });
        await app.click("닫기");
        await act(async()=>restore()!.click());
        await app.click("취소");
        assert.equal(restored,0);
        await app.click("작성한 코드 이어서 실습");
        assert.equal(field()!.value,"print(42)");
        await app.click("닫기");
      }
      await act(async()=>restore()!.click());
      if (scenario==="draft") await app.click("제출한 파일로 바꾸기");
      if (scenario==="blur") {
        assert.ok(release);
        await app.leave();
        await act(async()=>release!());
        await app.return();
      }
      assert.equal(restored,scenario==="denied lab"?0:1);
      if (scenario==="replace with private draft") {
        const marker=()=>doc.querySelector('[data-testid="practice-source-version"]');
        assert.match(marker()!.textContent!,/서버 제출본 · 버전 2/);
        for (const action of ["open","restore","confirm","close"]) {
          await act(async()=>doc.querySelector<HTMLButtonElement>('[data-testid="practice-draft-'+action+'"]')!.click());
        }
        assert.equal(field()!.value,"print('임시본')");
        assert.equal(marker(),null);
      } else if (scenario==="restore" || scenario==="draft") {
        assert.equal(field()!.value,code);
        assert.equal(win.localStorage.length+win.sessionStorage.length,0);
        await app.click("닫기");
        assert.equal(restore(),null);
        assert.equal(win.dispatchEvent(new win.Event("beforeunload",{cancelable:true})), true);
        await app.click("작성한 코드 이어서 실습");
        assert.equal(field()!.value,code);
        assert.equal(restored,1);
      } else {
        assert.equal(field(),null);
        assert.ok(!doc.body.textContent?.includes("내 제출본"));
        assert.ok(restore());
      }
      assert.equal(app.requests.filter(r=>r.url===answerPath).length,restored);
    } finally { await app.dispose(); }
  });
}

const serverDraftPath = answerPath.replace("/submissions","/practice-draft");
const firstDraft = {version:"a".repeat(32), saved_at:"2026-10-29T03:00:00.000001Z"};
const nextDraft = {version:"b".repeat(32), saved_at:"2026-10-30T02:50:00.000002Z"};
test("Only an immediate Python browser assignment with an explicit capability can use server drafts", () => {
  const {result} = practiceCourse();
  const parse = (fields:object) => {
    const row = {...result.overview.assignments[0], result_policy:"immediate", web_submission_revision:revision,
      practice_draft:firstDraft, ...fields};
    const value = {ok:true, result:{...result,overview:{...result.overview,assignments:[row]}}};
    return parseCourse(value,courseKey,studentKey).overview.assignments[0].practice_draft;
  };
  assert.deepEqual(parse({}),firstDraft);
  assert.equal(parse({practice_draft:null}),null);
  for (const fields of [{practice_draft:undefined},{practice_draft:{}},{practice_draft:{...firstDraft,source:"private"}},
    {practice_draft:{...firstDraft,version:"a".repeat(31)}},{practice_draft:{...firstDraft,saved_at:"1234"}},
    {result_policy:"score_only"},{result_policy:"manual"},{result_policy:"after_deadline"},{result_policy:undefined},
    {practice_zip:false},{environment_package:"cpp"},{web_submission_revision:undefined}])
    assert.equal(parse(fields),undefined);
});
const draftReply = (head:typeof firstDraft|null, code?:string) => Response.json({ok:true,result:{
  schema_version:1, student_key:studentKey, course_key:courseKey, assignment_id:"assignment_01",
  revision, practice_draft:head, ...(code === undefined ? {} : {source:Buffer.from(code).toString("base64url")}),
}});

async function withServerDraft(head:typeof firstDraft|null, send:(form:URLSearchParams)=>Promise<Response>) {
  const actions:string[] = [];
  const app = await mount(async (url,options) => {
    if (url.endsWith("/bootstrap")) return Response.json(bootstrap());
    if (url === practicePath) return new Response(practiceBytes,{headers:practiceHeaders});
    if (url === serverDraftPath) {
      const form = new URLSearchParams(String(options?.body));
      actions.push(form.get("action")!);
      assert.equal(options?.method,"POST");
      assert.equal(options?.cache,"no-store");
      assert.equal(form.get("csrf"),"synthetic_csrf");
      assert.equal(form.get("revision"),revision);
      assert.equal(form.has("source"), form.get("action") === "save");
      return send(form);
    }
    const {result} = practiceCourse();
    const row = {...result.overview.assignments[0],web_submission_revision:revision,
      practice_draft:head,result_policy:"immediate"};
    return Response.json({ok:true,result:{...result,overview:{...result.overview,assignments:[row]}}});
  },undefined,practiceLab);
  const doc = app.document, win = doc.defaultView!;
  enablePracticeEditor(doc);
  const control = (id:string) => doc.querySelector<HTMLButtonElement>('[data-testid="practice-draft-'+id+'"]');
  const press = async (id:string) => act(async () => {const node = control(id); assert.ok(node,id); node.click();});
  const autosave = async (action:"enable"|"disable") => act(async () => {
    const button = doc.querySelector<HTMLButtonElement>('[data-testid="practice-autosave-'+action+'"]');
    assert.ok(button && !button.disabled, action);
    button.click();
  });
  const autosaveStatus = () => doc.querySelector('[data-testid="practice-autosave-status"]')!.textContent!;
  const editor = () => doc.querySelector<HTMLTextAreaElement>('[data-testid="practice-editor-code"]')!;
  const edit = async (value:string) => act(async () => {
    Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(editor(),value);
    editor().dispatchEvent(new win.Event("input",{bubbles:true}));
  });
  return {...app,actions,control,press,editor,edit,autosave,autosaveStatus};
}

test("React: autosave requires consent to replace an existing copy and never saves after switching it off", async t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  const advance = (ms:number) => act(async () => t.mock.timers.tick(ms));
  const app = await withServerDraft(firstDraft,async form => {
    if (form.get("action")==="status") return draftReply(app.actions.includes("save") ? nextDraft : firstDraft);
    assert.equal(form.get("version"),firstDraft.version);
    return draftReply(nextDraft);
  });
  try {
    await app.click("브라우저에서 실습");
    await app.edit("print(1)");
    await advance(30000);
    assert.deepEqual(app.actions,[]);
    await app.press("open");
    await app.autosave("enable");
    assert.match(app.control("confirm")!.textContent!,/덮어쓰/);
    await app.press("cancel");
    await app.press("close");
    await advance(30000);
    assert.deepEqual(app.actions,["status"]);
    assert.match(app.autosaveStatus(),/꺼짐/);
    await app.press("open");
    await app.autosave("enable");
    await app.press("confirm");
    assert.match(app.autosaveStatus(),/켜짐/);
    await app.edit("print(2)");
    await app.press("open");
    await advance(5000);
    await app.autosave("disable");
    await app.press("close");
    await app.edit("print(3)");
    await advance(30000);
    assert.match(app.autosaveStatus(),/꺼짐/);
    assert.deepEqual(app.actions,["status","status","save","status"]);
    assert.equal(app.editor().value,"print(3)");
  } finally {await app.dispose();}
});

test("React: autosave serializes edits against the acknowledged version and sends only valid changed Python source", async t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  const advance = (ms:number) => act(async () => t.mock.timers.tick(ms));
  const writes:{version:string|null;source:string}[] = [];
  let acknowledge!:(response:Response)=>void;
  const app = await withServerDraft(null,async form => {
    if (form.get("action")==="status") return draftReply(null);
    assert.deepEqual([...form.keys()].sort(),["action","csrf","revision","source","version"]);
    writes.push({version:form.get("version"),source:Buffer.from(form.get("source")!,"base64url").toString()});
    if (writes.length===1) return draftReply(firstDraft);
    if (writes.length===2) return new Promise(resolve => {acknowledge=resolve;});
    return draftReply({...nextDraft,version:"c".repeat(32)});
  });
  try {
    await app.click("브라우저에서 실습");
    await app.edit("print(1)");
    await app.press("open");
    await app.autosave("enable");
    await app.click("직접 입력");
    const win=app.document.defaultView!, input=app.document.querySelector('[data-testid="practice-editor-input"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(win.HTMLTextAreaElement.prototype,"value")!.set!.call(input,"private stdin");
      input.dispatchEvent(new win.Event("input",{bubbles:true}));
    });
    await advance(3000);
    for (const invalid of ["  ","가".repeat(11000)]) {
      await app.edit(invalid);
      await advance(3000);
    }
    await app.edit("print(2)");
    await advance(1700);
    await app.edit("print('버전 2')");
    await advance(1999);
    assert.deepEqual(writes,[{version:"none",source:"print(1)"}]);
    await advance(1);
    assert.match(app.autosaveStatus(),/저장 중/);
    await app.edit("print(3)");
    await app.edit("print(4)");
    await advance(5000);
    assert.equal(writes.length,2);
    await act(async () => acknowledge(draftReply(nextDraft)));
    assert.equal(app.editor().value,"print(4)");
    await advance(2000);
    await advance(20000);
    assert.deepEqual(writes,[
      {version:"none",source:"print(1)"},
      {version:firstDraft.version,source:"print('버전 2')"},
      {version:nextDraft.version,source:"print(4)"},
    ]);
    assert.match(app.autosaveStatus(),/저장됨/);
    assert.equal(app.requests.some(r=>r.url===answerPath),false);
    assert.equal(window.localStorage.length+window.sessionStorage.length,0);
  } finally {await app.dispose();}
});

test("React: manual save advances the autosave version and deletion cannot recreate a draft", async t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  let head:typeof firstDraft|null=null;
  const versions:string[] = [];
  const app = await withServerDraft(null,async form => {
    if (form.get("action")==="status") return draftReply(head);
    versions.push(form.get("version")!);
    head=form.get("action")==="delete" ? null
      : versions.length===1 ? firstDraft : versions.length===2 ? nextDraft : {...nextDraft,version:"c".repeat(32)};
    return draftReply(head);
  });
  try {
    await app.click("브라우저에서 실습");
    await app.press("open");
    await app.autosave("enable");
    await app.edit("print(2)");
    await app.press("open");
    await app.press("save");
    await app.press("confirm");
    await app.press("close");
    assert.match(app.autosaveStatus(),/켜짐/);
    await app.edit("print(3)");
    await act(async () => t.mock.timers.tick(2000));
    await app.press("open");
    await app.press("delete");
    await app.press("confirm");
    await app.press("close");
    await app.edit("print(4)");
    await act(async () => t.mock.timers.tick(30000));
    assert.equal(app.editor().value,"print(4)");
    assert.match(app.autosaveStatus(),/꺼짐/);
    assert.deepEqual(app.actions,["status","save","status","save","save","status","delete"]);
    assert.deepEqual(versions,["none",firstDraft.version,nextDraft.version,"c".repeat(32)]);
  } finally {await app.dispose();}
});

test("React: a failed status check pauses autosave even when closing the draft panel", async t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  const app = await withServerDraft(null,async form => {
    if (form.get("action")==="save") return draftReply(firstDraft);
    if (app.actions.length===1) return draftReply(null);
    throw new Error("offline");
  });
  try {
    await app.click("브라우저에서 실습");
    await app.press("open");
    await app.autosave("enable");
    await app.edit("print(2)");
    await app.press("open");
    assert.ok(app.control("refresh"));
    await app.press("close");
    await act(async () => t.mock.timers.tick(30000));
    assert.equal(app.editor().value,"print(2)");
    assert.match(app.autosaveStatus(),/중지/);
    assert.deepEqual(app.actions,["status","save","status"]);
  } finally {await app.dispose();}
});

test("React: autosave for continuous typing saves the latest valid code within twelve seconds", async t => {
  t.mock.timers.enable({apis:["setTimeout","Date"],now});
  const writes:string[] = [];
  const app = await withServerDraft(null,async form => {
    if (form.get("action")==="status") return draftReply(null);
    writes.push(Buffer.from(form.get("source")!,"base64url").toString());
    return draftReply(writes.length===1 ? firstDraft : nextDraft);
  });
  try {
    await app.click("브라우저에서 실습");
    await app.press("open");
    await app.autosave("enable");
    for (let i=1; i<=12; i++) {
      await app.edit("print("+i+")");
      assert.equal(writes.length,1);
      await act(async () => t.mock.timers.tick(1000));
    }
    assert.deepEqual(writes,[practiceLab.lesson.starter,"print(12)"]);
  } finally {await app.dispose();}
});

test("React: a pending autosave asks before close or preview and cancellation keeps the latest edit", async t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  const app = await withServerDraft(null,async form => draftReply(
    form.get("action")==="status" ? null : form.get("version")==="none" ? firstDraft : nextDraft));
  try {
    await app.click("브라우저에서 실습");
    await app.press("open");
    await app.autosave("enable");
    await app.edit("print(5)");
    for (const action of ["close","use"]) {
      const button = app.document.querySelector<HTMLButtonElement>('[data-testid="practice-editor-'+action+'"]')!;
      await act(async () => button.click());
      const cancel = app.document.activeElement as HTMLButtonElement;
      assert.equal(cancel.textContent,"취소");
      await act(async () => t.mock.timers.tick(2500));
      assert.deepEqual(app.actions,["status","save"]);
      await act(async () => cancel.click());
      assert.equal(app.editor().value,"print(5)");
    }
    await act(async () => t.mock.timers.tick(2000));
    assert.deepEqual(app.actions,["status","save","save"]);
    assert.equal(app.requests.some(r=>r.url===answerPath),false);
  } finally {await app.dispose();}
});

for (const failure of ["lost","conflict","stale"]) test("React: autosave stops without replay and preserves newer edits after "+failure, async t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  const app = await withServerDraft(null,async form => {
    if (form.get("action")==="status") return draftReply(null);
    if (form.get("version")==="none" || failure==="stale") return draftReply(firstDraft);
    if (failure==="lost") throw new Error("offline");
    return Response.json({ok:false,error:{code:"draft_changed",message:"stale"}},{status:409});
  });
  try {
    await app.click("브라우저에서 실습");
    await app.press("open");
    await app.autosave("enable");
    await app.edit("print(42)");
    await act(async () => t.mock.timers.tick(2000));
    assert.match(app.autosaveStatus(),failure==="conflict" ? /다른 창/ : /확인할 수 없/);
    assert.equal(app.editor().value,"print(42)");
    await app.edit("print(43)");
    await act(async () => t.mock.timers.tick(30000));
    assert.equal(app.editor().value,"print(43)");
    assert.deepEqual(app.actions,["status","save","save"]);
    assert.equal(app.requests.some(r=>r.url===answerPath),false);
  } finally {await app.dispose();}
});

for (const inFlight of [false,true]) test("React: autosave does not resume on focus after leaving with a "+(inFlight?"pending":"scheduled")+" save", async t => {
  t.mock.timers.enable({apis:["setTimeout"]});
  let finish!:(response:Response)=>void;
  const app = await withServerDraft(null,async form => {
    if (form.get("action")==="status") return draftReply(null);
    if (form.get("version")==="none") return draftReply(firstDraft);
    return new Promise(resolve => {finish=resolve;});
  });
  try {
    await app.click("브라우저에서 실습");
    await app.press("open");
    await app.autosave("enable");
    await app.edit("print(42)");
    await act(async () => t.mock.timers.tick(inFlight ? 2000 : 1500));
    await app.leave();
    if (inFlight) {
      assert.ok(app.requests.filter(r=>r.url===serverDraftPath).at(-1)?.options?.signal?.aborted);
      await act(async () => finish(draftReply(nextDraft)));
    }
    await app.return();
    assert.equal(app.editor().value,"print(42)");
    assert.match(app.autosaveStatus(),/꺼짐/);
    await app.edit("print(43)");
    await act(async () => t.mock.timers.tick(30000));
    assert.deepEqual(app.actions,inFlight ? ["status","save","save"] : ["status","save"]);
  } finally {await app.dispose();}
});

test("React: explicit Python draft save, cancel, restore and delete remain separate from official submission", async () => {
  const source = "print('저장 중 🙂')\n";
  const app = await withServerDraft(null,async form=>{
    if (form.get("action")==="status") return draftReply(null);
    if (form.get("action")==="save") {
      assert.equal(form.get("version"),"none");
      assert.equal(form.get("source"),Buffer.from(source).toString("base64url"));
      return draftReply(firstDraft);
    }
    assert.equal(form.get("version"),firstDraft.version);
    return form.get("action")==="restore" ? draftReply(firstDraft,source) : draftReply(null);
  });
  try {
    await app.click("브라우저에서 실습");
    await app.edit(source);
    assert.deepEqual(app.actions,[]);
    await app.press("open");
    assert.equal(app.control("restore"),null);
    assert.equal(app.control("delete"),null);
    await app.press("save");
    assert.match(app.control("status")!.textContent!,/저장 시각.*KST.*공식 제출은 별도/);
    assert.ok(app.control("available"));
    await app.press("save");
    await app.press("cancel");
    await app.press("delete");
    await app.press("cancel");
    assert.deepEqual(app.actions,["status","save"]);
    await app.press("restore");
    await app.press("confirm");
    assert.equal(app.editor().value,source);
    await app.press("delete");
    await app.press("confirm");
    assert.equal(app.control("available"),null);
    assert.equal(app.editor().value,source);
    assert.deepEqual(app.actions,["status","save","restore","delete"]);
    assert.equal(app.requests.some(r=>r.url===answerPath),false);
    assert.equal(window.localStorage.length + window.sessionStorage.length,0);
  } finally {await app.dispose();}
});

test("React: a conflicting draft requires a fresh status check and a new explicit restore", async () => {
  const source = "print(11)", changed = "print(22)";
  const app = await withServerDraft(firstDraft,async form=>{
    if (form.get("action")==="status") return draftReply(app.actions.length===1 ? firstDraft : nextDraft);
    if (form.get("action")==="save") {
      assert.equal(form.get("version"),firstDraft.version);
      return Response.json({ok:false,error:{code:"draft_changed",message:"stale"}},{status:409});
    }
    assert.equal(form.get("version"),nextDraft.version);
    return draftReply(nextDraft,changed);
  });
  try {
    assert.match(app.control("available")!.textContent!,/서버 임시본 있음/);
    await app.click("브라우저에서 실습");
    assert.equal(app.editor().value,practiceLab.lesson.starter);
    await app.edit(source);
    await app.press("open");
    await app.press("save");
    await app.press("confirm");
    assert.match(app.control("error")!.textContent!,/임시본이 바뀌었습니다/);
    assert.equal(app.control("save"),null);
    await app.press("refresh");
    assert.equal(app.editor().value,source);
    await app.press("restore");
    await app.press("cancel");
    assert.equal(app.editor().value,source);
    await app.press("restore");
    await app.press("confirm");
    assert.equal(app.editor().value,changed);
    assert.deepEqual(app.actions,["status","save","status","restore"]);
  } finally {await app.dispose();}
});

test("React: a delayed restore cannot populate another seat or refresh on focus", async () => {
  let resume!:(response:Response)=>void;
  const app = await withServerDraft(firstDraft,async form => form.get("action")==="status"
    ? draftReply(firstDraft) : new Promise(resolve => {resume=resolve;}));
  try {
    await app.click("브라우저에서 실습");
    await app.edit("print(42)");
    await app.press("open");
    await app.press("restore");
    await app.press("confirm");
    await app.leave();
    assert.equal(app.document.querySelector("dialog[open]"),null);
    await act(async()=>resume(draftReply(firstDraft,"print('NOT FOR THIS SEAT')")));
    await app.return();
    assert.doesNotMatch(app.document.body.textContent!,/NOT FOR THIS SEAT/);
    assert.equal(app.editor().value,"print(42)");
    assert.deepEqual(app.actions,["status","restore"]);
  } finally {await app.dispose();}
});

test("React: a lost save response never retries or overwrites the student's code", async () => {
  const app = await withServerDraft(null,async form => {
    if (form.get("action")==="save") throw new Error("offline");
    return draftReply(app.actions.length===1 ? null : firstDraft);
  });
  try {
    await app.click("브라우저에서 실습");
    await app.edit("print(7)");
    await app.press("open");
    await app.press("save");
    assert.match(app.control("error")!.textContent!,/서버 응답을 확인하지 못했습니다/);
    await app.press("refresh");
    assert.equal(app.editor().value,"print(7)");
    assert.deepEqual(app.actions,["status","save","status"]);
    assert.ok(app.control("restore"));
  } finally {await app.dispose();}
});
