import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {dirname, resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {JSDOM} from "jsdom";
import {act, createElement, type ComponentType} from "react";
import ts from "typescript";
import {parseBootstrap, parseCourse, StudentContractError, type Course, type Receipt} from "../src/features/student/model.ts";

const key = "20260001", courseKey = "come2201", csrf = "synthetic_csrf";
const stamp = (offset = 0) => new Date(Date.now() + offset).toISOString();
const course = {course_key:courseKey, code:"COME2201", name:"설계 실습", section:"01", status:"matched", request_status:"matched", enrolled:true, eligible:true, can_withdraw:false};
const anonymous = () => ({ok:true, result:{authenticated:false, csrf, expires_at:null, server_time:stamp(), student:null, courses:[], api_base_url:"https://example.test:20000"}});
const authenticated = () => ({ok:true, result:{authenticated:true, csrf, expires_at:stamp(600000), server_time:stamp(), student:{student_key:key, verified:true}, courses:[course], api_base_url:"https://example.test:20000"}});
const courseResult = () => ({ok:true, result:{schema_version:1, student_key:key, course, csrf, server_time:stamp(), api_base_url:"https://example.test:20000", links:{assignments:`/courses/${courseKey}/assignments`, materials:`/courses/${courseKey}/materials`}, overview:{assignments:[{assignment_id:"assignment_01", assignment_key:"hello", title:"Hello 실습", opens_at:null, due_at:stamp(86400000), accepted_at:null}], latest:[{submission_id:"submission_02", assignment_id:"assignment_01", assignment_key:"hello", title:"Hello 실습", received_at:stamp(-10000), state:"published", score:5, max_score:10, published_at:stamp(-5000), code_version:"b".repeat(64), version:2, previous_best_score:10, previous_best_max_score:10, previous_best_id:"submission_01", previous_best_at:stamp(-20000)}], history:[] as Receipt[], assignments_truncated:false, latest_truncated:false, history_truncated:false, limit:100}}});
const homeResult = () => ({ok:true,result:{schema_version:1,student_key:key,server_time:stamp(),courses_truncated:false,
  courses:[{course_key:courseKey,overview:courseResult().result.overview}]}});
const materials = () => ({items:[{id:"mat_hello",kind:"material",title:"Hello 실습 자료",filename:"20260001.pdf",format:"pdf",size_bytes:4,
  updated_at:stamp(),opens_at:stamp(-10000),closes_at:stamp(86400000),availability:"open",revision:1,file_revision:1,edition:1,
  instructions:"제공한 예제로 실습하세요.",change_note:"",requested:false,download_path:`/student/api/course/${courseKey}/materials/mat_hello/download`}],truncated:false});
const privacy = () => ({ok:true, result:{student_key:key, csrf, policy:Object.fromEntries(["version","title","purpose","items","retention","choice","withdrawal","scope","contact"].map(field=>[field,`synthetic ${field}`])), consents:[]}});

test("member bootstrap separates authentication, activation and enrollment", () => {
  assert.equal(parseBootstrap(anonymous()).student, null);
  assert.equal(parseBootstrap(authenticated()).student?.student_key, key);
  const pending = {...authenticated().result, student:{student_key:key, verified:false},
    courses:[{...course,status:"pending",request_status:"pending",enrolled:false,can_withdraw:true}]};
  assert.equal(parseBootstrap({ok:true,result:pending}).student?.verified, false);
  assert.equal(parseBootstrap({ok:true,result:pending}).courses[0].can_withdraw, true);
  for (const result of [
    {...authenticated().result, student:null},
    {...authenticated().result, expires_at:null},
    {...anonymous().result, student:{student_key:key, verified:true}},
  ]) assert.throws(()=>parseBootstrap({ok:true,result}), StudentContractError);
});

// Run the production component; adapt only TSX/CSS module loading for Node.
function loadPortal(): ComponentType {
  const require=createRequire(import.meta.url), cache=new Map<string,{exports:unknown}>();
  function load(path:string):unknown {
    if (cache.has(path)) return cache.get(path)!.exports;
    if (path.endsWith(".css")) return {default:new Proxy({}, {get:(_object,key)=>key}), __esModule:true};
    const module={exports:{}}; cache.set(path,module);
    const javascript=ts.transpileModule(readFileSync(path,"utf8"),{compilerOptions:{jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,esModuleInterop:true}}).outputText;
    new Function("require","module","exports",javascript)((specifier:string)=>specifier.startsWith(".") ? load(resolve(dirname(path),/\.(tsx?|css)$/.test(specifier) ? specifier : `${specifier}.ts`)) : require(specifier),module,module.exports);
    return module.exports;
  }
  return (load(fileURLToPath(new URL("../src/features/student/StudentPortal.tsx",import.meta.url))) as {StudentPortal:ComponentType}).StudentPortal;
}

async function mount(initiallyAuthenticated=false, query="", catalog?: {courses: Course[]}, getCourse=courseResult, historyState: unknown = null, google = false, classroom = false, getHome=homeResult) {
  const dom=new JSDOM("<!doctype html><div id='root'></div>",{url:`https://example.test/app/student${query}`,pretendToBeVisual:true});
  const originals=new Map<string,PropertyDescriptor|undefined>();
  dom.window.history.replaceState(historyState, "");
  const bind=(name:string,value:unknown)=>{originals.set(name,Object.getOwnPropertyDescriptor(globalThis,name));Object.defineProperty(globalThis,name,{configurable:true,writable:true,value});};
  Object.defineProperty(dom.window.document,"visibilityState",{value:"visible"});
  dom.window.document.hasFocus=()=>true;
  for(const [name,value] of Object.entries({window:dom.window,document:dom.window.document,navigator:dom.window.navigator,HTMLElement:dom.window.HTMLElement,FormData:dom.window.FormData,IS_REACT_ACT_ENVIRONMENT:true,matchMedia:()=>({matches:false}),requestAnimationFrame:(callback:FrameRequestCallback)=>{callback(0);return 1;},setInterval:()=>1,clearInterval:()=>{}})) bind(name,value);
  let logged=initiallyAuthenticated, sessionCsrf=csrf;
  const snapshot=()=>{const value=authenticated();return {...value,result:{...value.result,csrf:sessionCsrf,navigation_scope:(catalog || sessionCsrf !== csrf ? "b" : "a").repeat(64),courses:catalog?.courses ?? value.result.courses}};};
  const requests:{url:string;fields:URLSearchParams}[]=[];
  bind("fetch",async(url:string,options?:RequestInit)=>{
    const fields=new URLSearchParams(String(options?.body||"")); requests.push({url,fields});
    if(url==="/student/api/login") {assert.equal(fields.get("student_key"),key);assert.equal(fields.get("password"),"personal-password");assert.equal(fields.get("csrf"),csrf);logged=true;return Response.json(snapshot());}
    if(url==="/student/api/bootstrap") {
      const body = logged ? snapshot() : anonymous();
      return Response.json(!google ? body : {ok:true, result:{...body.result, google_login_enabled:true, google_classroom_enabled:classroom,
        student:logged ? {student_key:key, verified:true, login_provider:"google"} : null}});
    }
    if(url==="/student/api/enroll" && catalog) return Response.json(snapshot());
    if(url==="/student/api/home") return Response.json(getHome());
    if(url==="/student/api/privacy") {const value=privacy();value.result.csrf=sessionCsrf;return Response.json(value);}
    if(url===`/student/api/course/${courseKey}/claims`) return Response.json({ok:true,result:{student_key:key,claim:{assignment_id:"assignment_01",title:"Hello 실습",code:"SYNTHETIC-CODE",expires_at:stamp(180000),api_url:"https://example.test:20000"}}});
    const target = url.match(/^\/student\/api\/course\/come2201\/assignments\/([A-Za-z0-9_-]+)$/)?.[1];
    if (target) {
      const {result} = getCourse(), {overview} = result;
      return Response.json({ok:true, result:{...result, assignment_scope:target, gradebook:null, materials:null, overview:{
        ...overview, assignments:overview.assignments.filter(row=>row.assignment_id===target),
        latest:overview.latest.filter(row=>row.assignment_id===target), history:overview.history.filter((row:{assignment_id:string})=>row.assignment_id===target)
      }}});
    }
    if(url===`/student/api/course/${courseKey}`) {const value=getCourse();return Response.json({...value,result:{...value.result,csrf:sessionCsrf,materials:materials()}});}
    throw new Error(`Unexpected request ${url}`);
  });
  const {createRoot}=await import("react-dom/client");
  const root=createRoot(dom.window.document.getElementById("root")!);
  await act(async()=>root.render(createElement(loadPortal())));
  return {document:dom.window.document,requests,
    async click(label:string){const button=Array.from(dom.window.document.querySelectorAll<HTMLElement>("a, button")).find(node=>node.textContent?.trim()===label);assert.ok(button,`button ${label}`);await act(async()=>button.click());},
    async refocus(nextCsrf = csrf){sessionCsrf=nextCsrf;await act(async()=>{dom.window.dispatchEvent(new dom.window.Event("focus"));});},
    async dispose(){await act(async()=>root.unmount());dom.window.close();for(const [name,descriptor] of originals){if(descriptor)Object.defineProperty(globalThis,name,descriptor);else Reflect.deleteProperty(globalThis,name);}}
  };
}

test("React: personal login grants enrollment navigation, claims, materials and own scores", async()=>{
  const app=await mount();
  try {
    assert.equal(app.document.querySelector('nav[aria-label="학생 메뉴"], nav[aria-label="수업 메뉴"]'), null);
    assert.match(app.document.body.textContent!, /개인 비밀번호/);
    assert.doesNotMatch(app.document.body.textContent!, /수업 비밀번호|기존 수업|별도 회원가입/);
    const form=app.document.querySelector("form")!;
    const password=form.querySelector<HTMLInputElement>('input[name="password"]')!;
    assert.equal(password.minLength,8);
    form.querySelector<HTMLInputElement>('input[name="student_key"]')!.value=key;
    password.value="personal-password";
    assert.equal(form.checkValidity(),true);
    await act(async()=>form.requestSubmit());
    assert.equal(password.value,"");
    assert.equal(app.requests.filter(request=>request.url==="/student/api/login").length,1);
    assert.equal(app.requests.some(request=>request.url==="/student/api/register"),false);
    const buttons=Array.from(app.document.querySelectorAll("button, a")).map(button=>button.textContent?.trim());
    for (const action of ["수강 선택", "수업 추가"]) assert.ok(buttons.includes(action));
    for (const blocked of ["계정 활성화", "신청 취소"]) assert.equal(buttons.includes(blocked), false);
    assert.match(app.document.body.textContent!,/지금 확인할 실습/);
    assert.equal(app.requests.filter(request=>request.url==="/student/api/home").length,1);
    await app.click("수업 열기 →");
    await app.click("수령 코드 발급");
    assert.equal(app.document.querySelector('[aria-label="발급한 수령 코드"]')?.textContent,"SYNTHETIC-CODE");
    const claim=app.requests.find(request=>request.url.endsWith("/claims"))!;
    assert.equal(claim.fields.get("assignment_id"),"assignment_01");
    assert.equal(claim.fields.has("student_key"),false);
    await app.click("학습 자료");
    assert.equal(app.document.querySelector('a[href="/courses/come2201/materials"]'),null);
    const material=app.document.querySelector('article[aria-label="Hello 실습 자료 자료"]')!;
    assert.match(material.textContent!,/20260001.pdf/);
    assert.equal(material.querySelector<HTMLButtonElement>('button[aria-label="Hello 실습 자료 PDF 다운로드"]')?.disabled,false);
    await app.click("내 점수");
    const scores=app.document.querySelector('[data-score-assignment="assignment_01"]')!;
    assert.match(scores.textContent!,/5 \/ 10점/);assert.match(scores.textContent!,/10 \/ 10점/);
    await app.click("내 계정");
    assert.match(app.document.body.textContent!,/활성화 완료/);
    assert.equal(app.document.querySelector<HTMLInputElement>('input[name="current_password"]')?.minLength,8);
    assert.equal(app.document.querySelector<HTMLInputElement>('input[name="new_password"]')?.minLength,8);
    assert.equal(app.document.defaultView!.localStorage.length,0);assert.equal(app.document.defaultView!.sessionStorage.length,0);
  } finally {await app.dispose();}
});

test("React: enrolled course navigation stays in place across loading, a failed read and recovery", async () => {
  const app = await mount(true);
  try {
    const {document} = app;
    const globalMenu = () => document.querySelector('header nav[aria-label="학생 메뉴"]');
    const tabs = () => document.querySelector('main nav[aria-label="수업 메뉴"]');
    const labels = (menu: Element | null) => Array.from(menu!.querySelectorAll("a"), link => link.textContent);
    const top = globalMenu();
    assert.deepEqual(labels(top), ["내 수업", "수강 선택", "내 계정", "정보 활용 설정"]);
    assert.equal(tabs(), null);
    const fetch = globalThis.fetch;
    let stop!: () => void;
    const waiting = new Promise<void>(resolve => { stop = resolve; });
    globalThis.fetch = async (...args) => {
      if (String(args[0]) !== `/student/api/course/${courseKey}`) return fetch(...args);
      await waiting;
      throw new Error("offline");
    };
    await app.click("수업 열기 →");
    const initial = tabs();
    assert.match(document.body.textContent!, /수업 정보를 확인하고 있습니다/);
    assert.deepEqual(labels(initial), ["실습 과제", "학습 자료", "내 점수"]);
    assert.equal(initial!.querySelector("[aria-current=page]")?.textContent, "실습 과제");
    assert.equal(document.querySelector("[data-assignment]"), null);
    await act(async () => stop());
    assert.match(document.body.textContent!, /서버에 연결하지 못했습니다/);
    assert.equal(tabs(), initial);
    globalThis.fetch = fetch;
    await app.click("학습 자료");
    assert.equal(tabs(), initial);
    assert.equal(tabs()!.querySelector("[aria-current=page]")?.textContent, "학습 자료");
    assert.match(document.body.textContent!, /20260001\.pdf/);
    await app.click("내 계정");
    assert.equal(tabs(), null);
    assert.equal(globalMenu(), top);
    assert.equal(top!.querySelector("[aria-current=page]")?.textContent, "내 계정");
  } finally { await app.dispose(); }
});

test("React: an authenticated catalog link opens course selection without submitting enrollment",async()=>{
  const app=await mount(true,"?view=catalog");
  try {
    assert.equal(app.document.querySelector("main h1")?.textContent,"수강할 수업 선택");
    assert.match(app.document.body.textContent!,/설계 실습/);
    assert.equal(app.requests.some(request=>request.url.endsWith("/enroll")||request.url.endsWith("/activate")),false);
  } finally {await app.dispose();}
});

test("React: browser back preserves the catalog and does not enroll implicitly",async()=>{
  const app=await mount(true);
  try {
    const browser=app.document.defaultView!;
    await app.click("수강 선택");
    await app.click("내 계정");
    assert.equal(browser.location.search,"?view=account");
    await act(async()=>{
      const navigated=new Promise<void>(resolve=>browser.addEventListener("popstate",()=>resolve(),{once:true}));
      browser.history.back();
      await navigated;
    });
    assert.equal(app.document.querySelector("main h1")?.textContent,"수강할 수업 선택");
    assert.equal(browser.location.search,"?view=catalog");
    assert.equal(app.requests.some(request=>request.url.endsWith("/enroll")||request.url.endsWith("/activate")),false);
  } finally {await app.dispose();}
});

test("React: a new session for the same student cannot inherit a prior claim",async()=>{
  const app=await mount(true,`?course_key=${courseKey}`);
  try {
    await app.click("수령 코드 발급");
    assert.equal(app.document.querySelector('[aria-label="발급한 수령 코드"]')?.textContent,"SYNTHETIC-CODE");
    assert.ok(Array.from(app.document.querySelectorAll("a")).some(link=>link.textContent?.trim()==="수강 선택"));
    const before = app.requests.length;
    await app.refocus("new_csrf");
    assert.equal(app.document.querySelector('[aria-label="발급한 수령 코드"]'),null);
    assert.equal(app.requests.filter(request=>request.url.endsWith("/claims")).length,1);
    assert.ok(app.document.querySelector('[data-testid="student-seat-ended"]'));
    assert.equal(app.document.querySelectorAll("nav,form,[data-assignment]").length, 0);
    assert.deepEqual(app.requests.slice(before).map(r=>r.url), ["/student/api/bootstrap"]);
  } finally {await app.dispose();}
});

test("React: a task deep link focuses its assignment after initial authentication", async()=>{
  const app=await mount(true,`?course_key=${courseKey}&assignment=assignment_01`);
  try {
    assert.equal(app.document.activeElement?.getAttribute("data-assignment"),"assignment_01");
    assert.equal(app.document.querySelectorAll("[data-parent-link]").length,1);
  } finally {await app.dispose();}
});

test("assignment response validation rejects broad or mixed results, gradebooks and materials", () => {
  const {result} = courseResult(), target = "assignment_01";
  const scoped = {...result, assignment_scope:target, gradebook:null, materials:null};
  assert.equal(parseCourse({ok:true,result:scoped}, courseKey, key, target).overview.assignments.length, 1);
  for (const mixed of [result, {...scoped, assignment_scope:"other"}, {...scoped, gradebook:{}},
    {...scoped, materials:{}}, ...["assignments","latest","history"].map(field => ({
      ...scoped, overview:{...scoped.overview, [field]:[{assignment_id:"wrong"}]},
    }))]) {
    assert.throws(() => parseCourse({ok:true,result:mixed}, courseKey, key, target), StudentContractError);
  }
});

test("React: explicit empty, ambiguous and inaccessible result links show no other academic records", async () => {
  for (const query of ["unknown&tab=gradebook", "unknown#history-submission_02", "", "unsafe%2Fkey", "assignment_01&assignment=other"]) {
    const app = await mount(true, `?course_key=${courseKey}&view=scores&assignment=${query}`);
    try {
      assert.ok(app.document.querySelector("[data-unavailable-assignment]"));
      assert.ok(app.document.activeElement?.hasAttribute("data-unavailable-assignment"));
      assert.equal(app.document.querySelector('nav[aria-label="수업 메뉴"] a[aria-current=page]')?.textContent, "내 점수");
      assert.equal(app.document.querySelector('[data-score-assignment], [aria-label="성적 종류"]'), null);
      assert.doesNotMatch(app.document.body.textContent!, /Hello 실습|공식 제출 이력|이전 최고/);
      assert.equal(app.requests.some(request => request.url === `/student/api/course/${courseKey}`), false);
      await app.click("이 수업 전체 점수 보기");
      assert.equal(app.document.querySelector("[data-score-assignment]")?.getAttribute("data-score-assignment"), "assignment_01");
    } finally {await app.dispose();}
  }
});

test("React: malformed or ambiguous course links stay out of the dashboard before and after login", async () => {
  for (const value of ["not%2Fa-course", `${courseKey}&course_key=other`]) {
    const app = await mount(false, `?course_key=${value}&view=scores&assignment=assignment_01`);
    try {
      const form = app.document.querySelector("form")!;
      form.querySelector<HTMLInputElement>('input[name="student_key"]')!.value = key;
      form.querySelector<HTMLInputElement>('input[name="password"]')!.value = "personal-password";
      await act(async () => form.requestSubmit());
      assert.match(app.document.body.textContent!, /과제 링크의 수업을 확인해 주세요/);
      assert.equal(app.document.querySelector('nav[aria-label="수업 메뉴"]'), null);
      assert.equal(app.document.querySelector('[data-score-assignment], [data-unavailable-assignment]'), null);
      assert.equal(app.requests.some(request => request.url.includes("/student/api/course/") || request.url === "/student/api/home"), false);
    } finally {await app.dispose();}
  }
});

test("React: choosing a missing course resolves only the original result and never opens all scores", async () => {
  for (const assignment of ["assignment_01", "not_here", "", "duplicate&assignment=assignment_01"]) {
    const app = await mount(true, `?view=scores&assignment=${assignment}`);
    try {
      assert.match(app.document.body.textContent!, /과제 링크의 수업을 확인해 주세요/);
      assert.equal(app.document.querySelector("[data-score-assignment]"), null);
      const select = app.document.querySelector<HTMLSelectElement>('select[aria-label="현재 수업"]')!;
      const browser = app.document.defaultView!;
      await act(async () => { select.value = courseKey; select.dispatchEvent(new browser.Event("change", {bubbles:true})); });
      const expected = assignment.startsWith("duplicate&") ? "" : assignment;
      assert.equal(new URL(browser.location.href).searchParams.get("assignment"), expected);
      assert.equal(app.requests.some(request => request.url === `/student/api/course/${courseKey}`), false);
      if (assignment === "assignment_01") {
        assert.equal(app.document.querySelector("[data-score-assignment] dl dd")?.textContent, "5 / 10점");
      } else {
        assert.ok(app.document.querySelector("[data-unavailable-assignment]"));
        assert.equal(app.document.querySelector('[data-score-assignment], [aria-label="성적 종류"]'), null);
        await app.click("실습 과제 목록으로");
        assert.ok(app.document.querySelector('[data-assignment="assignment_01"]'));
        assert.equal(app.document.querySelector("[data-score-assignment]"), null);
      }
    } finally {await app.dispose();}
  }
});

test("React: switching from a known section opens the chosen section without carrying a task ID", async () => {
  const other = {...course, course_key:"other", section:"B"} as Course;
  const app = await mount(true, `?course_key=${courseKey}&view=scores&assignment=assignment_01`, {courses:[course as Course, other]});
  try {
    assert.ok(app.document.querySelector("[data-score-assignment]"));
    const fetch = globalThis.fetch, requested: string[] = [];
    globalThis.fetch = async (...args) => {
      const url = String(args[0]);
      if (!url.startsWith("/student/api/course/other")) return fetch(...args);
      requested.push(url);
      const {result} = courseResult();
      return Response.json({ok:true, result:{...result, course:other,
        links:{assignments:"/courses/other/assignments"}, overview:{...result.overview, assignments:[], latest:[], history:[]}}});
    };
    const select = app.document.querySelector<HTMLSelectElement>('select[aria-label="현재 수업"]')!;
    await act(async () => { select.value = "other"; select.dispatchEvent(new app.document.defaultView!.Event("change", {bubbles:true})); });
    assert.deepEqual(requested, ["/student/api/course/other"]);
    const target = new URL(app.document.defaultView!.location.href);
    assert.equal(target.searchParams.has("assignment"), false);
    assert.equal(target.searchParams.get("view"), "scores");
    assert.equal(app.document.querySelector("[data-unavailable-assignment], [role=alert]"), null);
    assert.equal(app.document.querySelector("[data-score-assignment]"), null);
    assert.doesNotMatch(app.document.body.textContent!, /5 \/ 10점/);
  } finally {await app.dispose();}
});

async function backToList(document: Document) {
  const browser = document.defaultView!;
  await act(async () => {
    const ready = new Promise<void>(resolve => browser.addEventListener("popstate", () => resolve(), {once: true}));
    browser.history.back();
    await ready;
  });
}

test("React: Back from a score restores the course filter and the originating assignment", async () => {
  const app = await mount(true, `?course_key=${courseKey}`);
  try {
    const browser = app.document.defaultView!;
    const select = app.document.querySelector<HTMLSelectElement>("select")!;
    await act(async () => {select.value="completed"; select.dispatchEvent(new browser.Event("change", {bubbles:true}));});
    await app.click("평가 결과 보기");
    assert.ok(app.document.querySelector("[data-score-assignment]"));
    await backToList(app.document);
    assert.equal(app.document.querySelector("select")?.value, "completed");
    assert.equal(app.document.activeElement?.getAttribute("data-assignment"), "assignment_01");
    assert.doesNotMatch(JSON.stringify(browser.history.state), /assignment_01|20260001|synthetic_csrf|submission_02|Hello/);
    await app.refocus("rotated_csrf");
    // A replacement login must neither restore a private filter nor render
    // fresh course data in the abandoned tab. A new view defaults to "all".
    assert.ok(app.document.querySelector('[data-testid="student-seat-ended"]'));
    assert.equal(app.document.querySelectorAll("select,[data-assignment]").length, 0);
    assert.ok(!browser.history.state?.autogradeStudentList);
  } finally {await app.dispose();}
});

test("React: only a supported filter for this session's course list applies, never on a direct task", async () => {
  const state = {scope:"a".repeat(64), page:"course/" + courseKey, option:"open"};
  for (const [patch, suffix, expected] of [
    [{}, "", "open"], [{option:"another"}, "", "all"], [{page:"course/other"}, "", "all"],
    [{scope:"c".repeat(64)}, "", "all"], [{}, "&assignment=assignment_01", undefined],
  ] as const) {
    const app = await mount(true, `?course_key=${courseKey}${suffix}`, undefined, courseResult, {autogradeStudentList:{...state,...patch}});
    try {
      assert.equal(app.document.querySelector("select")?.value, expected);
      assert.equal(Boolean(app.document.querySelector('[data-assignment="assignment_01"]')), expected !== "open");
    } finally {await app.dispose();}
  }
});

test("React: home expansion survives Back to a later task and resets when the filter changes", async () => {
  const value = courseResult(), overview = value.result.overview;
  overview.latest = [];
  overview.assignments = Array.from({length:7}, (_, i) => ({...overview.assignments[0],
    assignment_id:"task_" + i, assignment_key:"key_" + i, title:"실습 " + i, due_at:stamp(86_400_000+i*1000)}));
  const getHome = () => ({ok:true,result:{...homeResult().result,courses:[{course_key:courseKey,overview}]}});
  const app = await mount(true,"",undefined,()=>value,null,false,false,getHome);
  try {
    await app.click("실습 1개 더 보기");
    const seventh = app.document.querySelector<HTMLButtonElement>('[data-task-assignment="task_6"]')!;
    await act(async () => seventh.click());
    assert.ok(app.document.querySelector('[data-assignment="task_6"]'));
    await backToList(app.document);
    assert.equal(app.document.activeElement?.getAttribute("data-task-assignment"), "task_6");
    assert.equal(app.document.querySelectorAll("[data-task-assignment]").length, 7);
    await app.click("진행 가능7");
    assert.equal(app.document.querySelectorAll("[data-task-assignment]").length, 6);
  } finally {await app.dispose();}
});

test("React: Back restores the material search page, and a new filter starts on page one", async () => {
  const app = await mount(true);
  try {
    const path = "/student/api/course/" + courseKey, original = globalThis.fetch;
    const pages: [string, string][] = [];
    const catalog = (page:number) => ({...materials(), page, total:2, page_size:1, truncated:page < 2});
    globalThis.fetch = async (input, init) => {
      if (String(input) === path) return Response.json({ok:true,result:{...courseResult().result, materials:catalog(1)}});
      if (String(input) !== path + "/materials/search") return original(input,init);
      const params = new URLSearchParams(String(init?.body));
      pages.push([params.get("page")!, params.get("query")!]);
      return Response.json({ok:true,result:{student_key:key,course_key:courseKey,...catalog(Number(params.get("page")))}});
    };
    const waitForPage = async (page:number) => {
      const until = Date.now() + 2000;
      while (!app.document.body.textContent!.includes(page + " / 2페이지") && Date.now() < until)
        await act(async () => {await new Promise(resolve=>setTimeout(resolve,10));});
      assert.ok(app.document.body.textContent!.includes(page + " / 2페이지"));
    };
    await app.click("자료 받기");
    const browser = app.document.defaultView!, search = app.document.querySelector('input[type="search"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(browser.HTMLInputElement.prototype, "value")!.set!.call(search, key);
      search.dispatchEvent(new browser.Event("input", {bubbles:true}));
    });
    await waitForPage(1);
    await app.click("다음 자료");
    await waitForPage(2);
    await app.click("내 점수");
    // Hold the course read past the zero-delay page-two search timer. The
    // scores snapshot must not start a search while Back is loading the list.
    const fetch = globalThis.fetch;
    let release!: () => void;
    const pending = new Promise<void>(resolve => {release = resolve;});
    globalThis.fetch = async (...args) => {
      if (String(args[0]) === path) await pending;
      return fetch(...args);
    };
    try {
      await backToList(app.document);
      await act(async () => {await new Promise(resolve => setTimeout(resolve, 0));});
      assert.deepEqual(pages, [["1",key],["2",key]]);
    } finally {
      await act(async () => release());
    }
    await waitForPage(2);
    assert.equal(app.document.querySelector<HTMLInputElement>('input[type="search"]')?.value, key);
    assert.doesNotMatch(JSON.stringify(browser.history.state) + browser.location.href, /20260001|synthetic_csrf/);
    const field = app.document.querySelector("select")!;
    await act(async () => {field.value="pdf";field.dispatchEvent(new app.document.defaultView!.Event("change",{bubbles:true}));});
    await waitForPage(1);
    assert.deepEqual(pages,[["1",key],["2",key],["2",key],["1",key]]);
  } finally {await app.dispose();}
});

test("React: a removed result clears the last score and offers a route back to assignments", async () => {
  const app = await mount(true, `?course_key=${courseKey}&view=scores&assignment=assignment_01`);
  try {
    assert.equal(app.document.querySelector("[data-score-assignment] dl dd")?.textContent, "5 / 10점");
    const fetch = globalThis.fetch;
    globalThis.fetch = async (...args) => String(args[0]).endsWith("/assignments/assignment_01")
      ? Response.json({ok:false, error:{code:"not_found", message:"찾을 수 없습니다."}}, {status:404})
      : fetch(...args);
    await app.click("상태 새로고침");
    assert.ok(app.document.querySelector("[data-unavailable-assignment]"));
    assert.equal(app.document.querySelector('[data-score-assignment], [aria-label="성적 종류"]'), null);
    assert.doesNotMatch(app.document.body.textContent!, /5 \/ 10점|로그인 상태를 다시 확인해 주세요/);
    assert.equal(app.requests.some(request => request.url === `/student/api/course/${courseKey}`), false);
    await app.click("실습 과제 목록으로");
    assert.ok(app.document.querySelector('[data-assignment="assignment_01"]'));
  } finally {await app.dispose();}
});

test("React: an available result with a history fragment opens and focuses the requested version", async () => {
  function withHistory() {
    const data = courseResult();
    data.result.overview.history.push({...data.result.overview.latest[0]});
    return data;
  }
  const app = await mount(true, `?course_key=${courseKey}&view=scores&assignment=assignment_01#history-submission_02`, undefined, withHistory);
  try {
    const record = app.document.querySelector<HTMLDetailsElement>("details#history-submission_02")!;
    assert.ok(record.open && record.parentElement?.closest("details")?.open);
    assert.ok(app.document.activeElement === record.querySelector("summary"));
  } finally {await app.dispose();}
});

test("React: opening a published result keeps focus on its score after the next frame", async () => {
  const app = await mount(true, `?course_key=${courseKey}`);
  const originalFrame = globalThis.requestAnimationFrame;
  const frames: FrameRequestCallback[] = [];
  globalThis.requestAnimationFrame = callback => frames.push(callback);
  const paint = async () => { await act(async () => { for (const frame of frames.splice(0)) frame(0); }); };
  try {
    await app.click("평가 결과 보기");
    await paint();
    const card = app.document.querySelector<HTMLElement>('[data-score-assignment="assignment_01"]')!;
    assert.equal(app.document.activeElement?.getAttribute("data-score-assignment"), "assignment_01");
    assert.equal(card.querySelector("dl dd")?.textContent, "5 / 10점");

    const gradebookButton = Array.from(app.document.querySelectorAll("a")).find(link => link.textContent?.trim() === "이 수업 전체 점수 보기")!;
    gradebookButton.focus();
    await app.click("상태 새로고침");
    assert.ok(app.document.activeElement === gradebookButton, "a data refresh must not repeat navigation");

    await app.click("내 점수");
    await paint();
    assert.ok(app.document.defaultView!.location.search.includes("assignment=assignment_01"));
    await app.click("이 수업 전체 점수 보기");
    await paint();
    assert.ok(app.document.activeElement === app.document.querySelector("main h1"));

    const browser = app.document.defaultView!;
    await act(async () => {
      const navigated = new Promise<void>(resolve => browser.addEventListener("popstate", () => resolve(), {once: true}));
      browser.history.back();
      await navigated;
    });
    await paint();
    assert.equal(app.document.activeElement?.getAttribute("data-score-assignment"), "assignment_01");

    const historyButton = Array.from(app.document.querySelectorAll("a")).find(link => link.textContent?.trim() === "이 수업 전체 점수 보기")!;
    historyButton.focus();
    await act(async () => {
      browser.history.pushState(null, "", "#history-submission_02");
      browser.dispatchEvent(new browser.PopStateEvent("popstate"));
    });
    assert.ok(app.document.activeElement === historyButton, "a history fragment owns its own focus");
  } finally {
    globalThis.requestAnimationFrame = originalFrame;
    await app.dispose();
  }
});

const catalogCourse = (section: string): Course => ({
  ...course, course_key: `class_${section}`, code: "DES100", name: "설계 기초", term: "2026학년도 2학기", section,
  enrolled: false, status: "available", request_status: null,
});

test("React: assignment tabs, parent and browser history keep the same exercise until an explicit course link", async () => {
  const task = "assignment_01";
  const exercise = "/app/student?course_key=come2201&assignment=" + task;
  const scores = "/app/student?course_key=come2201&view=scores&assignment=" + task;
  const app = await mount(true, exercise.slice(exercise.indexOf("?")));
  try {
    const doc = app.document;
    const win = doc.defaultView!;
    const tabs = () => Array.from(doc.querySelectorAll<HTMLAnchorElement>('nav[aria-label="수업 메뉴"] a'));
    const links = () => tabs().map(link => link.getAttribute("href"));
    const wanted = [exercise, "/app/student?course_key=come2201&view=materials", scores];
    assert.deepEqual(links(), wanted);
    assert.deepEqual(tabs().map(link => link.getAttribute("aria-describedby")),
      ["student-assignment-scope", null, "student-assignment-scope"]);
    assert.match(doc.getElementById("student-assignment-scope")!.textContent!, /Hello 실습/);
    await app.click("수령 코드 발급");
    await app.click("실습 과제");
    assert.equal(doc.querySelector('[aria-label="발급한 수령 코드"]')?.textContent, "SYNTHETIC-CODE");
    await app.click("내 점수");
    assert.equal(win.location.pathname + win.location.search, scores);
    assert.equal(doc.activeElement?.getAttribute("data-score-assignment"), task);
    assert.equal(doc.querySelector("[data-score-assignment] dl dd")?.textContent, "5 / 10점");
    assert.equal(doc.querySelector('[aria-label="성적 종류"]'), null);
    assert.deepEqual(links(), wanted);
    const parent = doc.querySelector<HTMLAnchorElement>("a[data-parent-link]")!;
    assert.equal(parent.getAttribute("href"), exercise);
    await act(async () => parent.click());
    assert.equal(win.location.pathname + win.location.search, exercise);
    assert.equal(doc.activeElement?.getAttribute("data-assignment"), task);
    await backToList(doc);
    assert.equal(win.location.pathname + win.location.search, scores);
    await app.click("실습 과제");
    assert.equal(win.location.pathname + win.location.search, exercise);
    assert.ok(!app.requests.some(r => r.url === "/student/api/course/come2201"));
    await app.click("이 수업 전체 과제 보기");
    assert.equal(win.location.search, "?course_key=come2201");
    assert.equal(doc.getElementById("student-assignment-scope"), null);
    assert.equal(tabs()[2].getAttribute("href"), "/app/student?course_key=come2201&view=scores");
  } finally { await app.dispose(); }
});

test("React: an unresolved exercise never broadens to other scores when switching tabs", async () => {
  for (const target of ["", "unknown", "assignment_01&assignment=another"]) {
    const app = await mount(true, "?course_key=come2201&assignment=" + target);
    try {
      await app.click("내 점수");
      assert.equal(new URL(app.document.defaultView!.location.href).searchParams.get("assignment"),
        target === "unknown" ? target : "");
      assert.ok(app.document.querySelector("[data-unavailable-assignment]"));
      await app.click("실습 과제");
      assert.ok(app.document.querySelector("[data-unavailable-assignment]"));
      assert.doesNotMatch(app.document.body.textContent!, /Hello 실습|5 \/ 10점/);
      assert.ok(!app.requests.some(r => r.url === "/student/api/course/come2201"));
    } finally { await app.dispose(); }
  }
});

test("React: a pending or failed exercise read can only navigate to that exercise's results", async () => {
  for (const status of ["waiting", "removed"]) {
    const app = await mount(true, "?course_key=come2201&assignment=assignment_01");
    const original = globalThis.fetch;
    let resume!: () => void;
    const wait = new Promise<void>(resolve => {resume = resolve;});
    const reads: string[] = [];
    globalThis.fetch = async (...args) => {
      if (!String(args[0]).startsWith("/student/api/course/")) return original(...args);
      reads.push(String(args[0]));
      if (status === "waiting") await wait;
      return Response.json({ok:false, error:{code:"not_found", message:"찾을 수 없습니다."}}, {status:404});
    };
    try {
      await app.click("상태 새로고침");
      await app.click("내 점수");
      assert.equal(app.document.defaultView!.location.search, "?course_key=come2201&view=scores&assignment=assignment_01");
      assert.deepEqual(reads, Array(2).fill("/student/api/course/come2201/assignments/assignment_01"));
      await act(async () => resume());
      assert.ok(app.document.querySelector("[data-unavailable-assignment]"));
      assert.equal(app.document.querySelector("[data-score-assignment]"), null);
      assert.doesNotMatch(app.document.body.textContent!, /Hello 실습|5 \/ 10점/);
    } finally { resume(); await app.dispose(); }
  }
});

test("React: missing course in a section link lets one enrolled student choose without opening it automatically", async () => {
  for (const query of ["?view=course", "?view=materials", "?view=scores", "?course_key=retired&view=scores"]) {
    const app = await mount(true, query);
    try {
      const doc = app.document;
      const select = doc.querySelector<HTMLSelectElement>('select[aria-label="현재 수업"]')!;
      assert.equal(select.value, "");
      assert.match(doc.body.textContent!, /확인할 수업을 선택하세요/);
      assert.ok(!app.requests.some(r => r.url.startsWith("/student/api/course/") || r.url === "/student/api/home"));
      const win = doc.defaultView!;
      await act(async () => { select.value = courseKey; select.dispatchEvent(new win.Event("change", {bubbles:true})); });
      const view = new URLSearchParams(query).get("view");
      assert.equal(win.location.search, "?course_key=come2201" + (view === "course" ? "" : "&view=" + view));
      assert.equal(doc.querySelector('select[aria-label="현재 수업"]'), null);
      assert.ok(doc.querySelector(view === "course" ? "[data-assignment]" : view === "scores"
        ? "[data-score-assignment]" : 'article[aria-label="Hello 실습 자료 자료"]'));
    } finally { await app.dispose(); }
  }
});

test("React: an invitation stays on the named course when another course is already enrolled", async () => {
  const invited = catalogCourse("02");
  const app = await mount(true, "?course_key=class_02", {courses:[course as Course, invited]});
  try {
    assert.ok(app.document.querySelector('[data-testid="linked-enrollment"]'));
    assert.equal(app.document.querySelector('select[aria-label="현재 수업"]'), null);
    assert.ok(!app.requests.some(r => r.url.startsWith("/student/api/course/") || r.url === "/student/api/enroll"));
  } finally { await app.dispose(); }
});

test("React: enrollment keeps selected sections across searches and requires review when a selection becomes unavailable", async () => {
  const first = catalogCourse("01"), second = catalogCourse("02"), catalog = {courses: [first, second]};
  const app = await mount(true, "?view=catalog", catalog);
  try {
    const browser = app.document.defaultView!;
    const search = app.document.querySelector<HTMLInputElement>('input[placeholder="교과목명·코드·학기·분반"]')!;
    const checkbox = (section: string) => {
      const label = Array.from(app.document.querySelectorAll("label")).find(label => label.textContent?.includes(`${section}분반`));
      assert.ok(label);
      return label.querySelector<HTMLInputElement>('input[type="checkbox"]')!;
    };
    async function filter(value: string) {
      await act(async () => {
        Object.getOwnPropertyDescriptor(browser.HTMLInputElement.prototype, "value")!.set!.call(search, value);
        search.dispatchEvent(new browser.Event("input", {bubbles: true}));
      });
    }

    await act(async () => checkbox("01").click());
    await filter("02분반");
    assert.equal(app.document.querySelectorAll('input[type="checkbox"]').length, 1);
    await act(async () => checkbox("02").click());
    assert.match(app.document.body.textContent!, /현재 검색 결과 밖의 선택 1개/);
    await filter("없는 수업");
    assert.match(app.document.body.textContent!, /검색한 수업이 없습니다/);
    assert.match(app.document.body.textContent!, /현재 검색 결과 밖의 선택 2개/);
    await app.click("수업 검색 초기화");
    assert.equal(app.document.activeElement, search);
    assert.equal(checkbox("01").checked, true);
    assert.equal(checkbox("02").checked, true);

    catalog.courses = [{...first, status: "pending", request_status: "pending", can_withdraw: true}, second];
    await app.click("상태 새로고침");
    assert.equal(checkbox("01").disabled, true);
    assert.match(app.document.body.textContent!, /수강 상태가 바뀐 수업/);
    const submit = Array.from(app.document.querySelectorAll("button")).find(node => node.textContent === "선택한 2개 수업 신청")!;
    assert.equal(submit.disabled, true);
    await act(async () => submit.click());
    assert.equal(app.requests.some(request => request.url.endsWith("/enroll")), false);
    const remove = app.document.querySelector<HTMLButtonElement>('button[aria-label*="01분반 선택 해제"]')!;
    await act(async () => remove.click());
    assert.equal(app.document.activeElement, search);
    await app.click("선택한 1개 수업 신청");
    const post = app.requests.filter(request => request.url.endsWith("/enroll"));
    assert.equal(post.length, 1);
    assert.deepEqual(JSON.parse(post[0].fields.get("course_keys")!), [second.course_key]);
  } finally {await app.dispose();}
});

test("React: the course selection permits up to the server limit and replacing the last choice", async () => {
  const catalog = {courses: Array.from({length: 21}, (_, index) => catalogCourse(String(index + 1)))};
  const app = await mount(true, "?view=catalog", catalog);
  try {
    const boxes = Array.from(app.document.querySelectorAll<HTMLInputElement>('input[type="checkbox"]'));
    for (const box of boxes.slice(0, 20)) await act(async () => box.click());
    assert.equal(boxes[20].disabled, true);
    assert.match(app.document.body.textContent!, /최대 20개/);
    await act(async () => boxes[0].click());
    assert.equal(boxes[20].disabled, false);
    await act(async () => boxes[20].click());
    await app.click("선택한 20개 수업 신청");
    const post = app.requests.filter(request => request.url.endsWith("/enroll"));
    assert.equal(post.length, 1);
    assert.deepEqual(JSON.parse(post[0].fields.get("course_keys")!), catalog.courses.slice(1).map(course => course.course_key));
  } finally {await app.dispose();}
});

test("assignment filter shows the number of matches and restores all assignments with keyboard focus", async () => {
  const value = courseResult();
  value.result.overview.latest.length = 0;
  const app = await mount(true, `?course_key=${courseKey}`, undefined, () => value);
  try {
    const filter = app.document.querySelector<HTMLSelectElement>("label select")!;
    await act(async () => {
      filter.value = "completed";
      filter.dispatchEvent(new app.document.defaultView!.Event("change", {bubbles: true}));
    });
    assert.match(app.document.body.textContent!, /전체 1개 중 0개 표시/);
    assert.match(app.document.body.textContent!, /아직 결과가 공개된 과제가 없습니다/);
    assert.equal(app.document.querySelector("[data-assignment]"), null);
    await app.click("필터 초기화");
    assert.equal(filter.value, "all");
    assert.equal(app.document.activeElement, filter);
    assert.equal(app.document.querySelector("[data-assignment] h3")?.textContent, "Hello 실습");
  } finally {await app.dispose();}
});

test("an empty course and a partial projection have distinct recovery and counts", async () => {
  const value = courseResult();
  value.result.overview.latest.length = 0;
  value.result.overview.assignments_truncated = true;
  value.result.overview.latest_truncated = true;
  const partial = await mount(true, `?course_key=${courseKey}`, undefined, () => value);
  try {
    const filter = partial.document.querySelector<HTMLSelectElement>("label select")!;
    await act(async () => {
      filter.value = "open";
      filter.dispatchEvent(new partial.document.defaultView!.Event("change", {bubbles: true}));
    });
    assert.match(partial.document.body.textContent!, /조회한 1개 중 0개 표시/);
    assert.match(partial.document.body.textContent!, /조회한 범위에서 이 조건에 해당하는 과제가 없습니다/);
    assert.equal(partial.document.querySelector("[data-assignment]"), null);
  } finally {await partial.dispose();}
  value.result.overview.assignments.length = 0;
  value.result.overview.assignments_truncated = false;
  value.result.overview.latest_truncated = false;
  const empty = await mount(true, `?course_key=${courseKey}`, undefined, () => value);
  try {
    assert.match(empty.document.body.textContent!, /전체 0개/);
    assert.match(empty.document.body.textContent!, /교수자의 과제 공개를 기다려 주세요/);
    assert.doesNotMatch(empty.document.body.textContent!, /필터 초기화/);
    assert.equal(empty.document.querySelector<HTMLSelectElement>("label select")!.disabled, true);
  } finally {await empty.dispose();}
});

test("assignment card for a score-only receipt directs the student to the published total", async () => {
  const value = courseResult();
  Object.assign(value.result.overview.latest[0], {feedback_policy: "score_only"});
  const app = await mount(true, `?course_key=${courseKey}`, undefined, () => value);
  try {
    const card = app.document.querySelector("[data-assignment]")!;
    assert.match(card.textContent!, /내 점수에서 공개된 총점을 확인하세요/);
    assert.doesNotMatch(card.textContent!, /수정 힌트/);
  } finally {await app.dispose();}
});

test("React: student home and gradebook choices survive Back; an explicit result opens practice", async () => {
  const app = await mount(true);
  const browser = app.document.defaultView!;
  async function back() {
    await act(async () => {
      const ready = new Promise<void>(resolve => browser.addEventListener("popstate", () => resolve(), {once: true}));
      browser.history.back();
      await ready;
    });
  }
  try {
    const resultFilter = () => Array.from(app.document.querySelectorAll("button")).find(b => b.textContent?.startsWith("결과 확인"))!;
    await act(async () => resultFilter().click());
    await app.click("점수 확인");
    await app.click("시험·출석 성적");
    await app.click("학습 자료");
    await back();
    assert.equal(app.document.querySelector('[aria-label="성적 종류"] [aria-pressed=true]')?.textContent, "시험·출석 성적");
    await back();
    assert.equal(resultFilter().getAttribute("aria-pressed"), "true");

    const task = app.document.querySelector<HTMLButtonElement>('button[aria-label="Hello 실습 · 평가 결과 보기"]')!;
    await act(async () => task.click());
    assert.equal(app.document.querySelector('[aria-label="성적 종류"]'), null);
    assert.equal(app.document.activeElement?.getAttribute("data-score-assignment"), "assignment_01");
    await app.click("이 수업 전체 점수 보기");
    await app.click("시험·출석 성적");
    assert.equal(new URL(browser.location.href).searchParams.has("assignment"), false);
  } finally {await app.dispose();}
});

test("React: an instructor gradebook link opens the exam tab after login and can switch back to practice", async () => {
  const app = await mount(false, `?course_key=${courseKey}&view=scores&tab=gradebook`);
  try {
    const currentTab = () => app.document.querySelector('[aria-label="성적 종류"] [aria-pressed=true]')?.textContent;
    assert.equal(currentTab(), undefined);
    const form = app.document.querySelector("form")!;
    form.querySelector<HTMLInputElement>('input[name="student_key"]')!.value = key;
    form.querySelector<HTMLInputElement>('input[name="password"]')!.value = "personal-password";
    await act(async () => form.requestSubmit());
    assert.equal(currentTab(), "시험·출석 성적");
    await app.click("실습 제출 결과");
    assert.equal(currentTab(), "실습 제출 결과");
    assert.equal(new URL(app.document.defaultView!.location.href).searchParams.has("tab"), false);
  } finally { await app.dispose(); }
});

test("React: a restored task from an older login returns home before reading any course", async () => {
  const query = "?course_key=come2201&view=scores&assignment=assignment_01#history-submission_02";
  for (const logged of [false, true]) {
    const stale = {autogradeStudentScope:"b".repeat(64), autogradeLabReport:true};
    const app = await mount(logged, query, undefined, courseResult, stale);
    try {
      const win = app.document.defaultView!;
      assert.equal(win.location.href, "https://example.test/app/student");
      assert.equal(win.history.state?.autogradeLabReport, undefined);
      assert.equal(app.requests.some(r => r.url.includes("/course/")), false);
      assert.equal(app.document.querySelector("[data-score-assignment]"), null);
      assert.equal(Boolean(app.document.querySelector('[name="student_key"]')), !logged);
    } finally { await app.dispose(); }
  }
});

test("React: a material filter and sealed search resume only in the same course and session", async () => {
  const url = `?course_key=${courseKey}&view=materials`, query = "이름 20260001";
  let saved;
  const first = await mount(true, url);
  try {
    const browser = first.document.defaultView!;
    const input = first.document.querySelector<HTMLInputElement>('input[type="search"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(browser.HTMLInputElement.prototype, "value")!.set!.call(input, query);
      input.dispatchEvent(new browser.Event("input", {bubbles: true}));
    });
    const format = first.document.querySelector<HTMLSelectElement>('select')!;
    await act(async () => {format.value = "pdf"; format.dispatchEvent(new browser.Event("change", {bubbles: true}));});
    const until = Date.now() + 2000;
    while (!browser.history.state?.autogradeStudentList?.sealedQuery && Date.now() < until) {
      await new Promise(resolve => setTimeout(resolve, 10));
    }
    saved = structuredClone(browser.history.state);
    assert.ok(saved.autogradeStudentList.sealedQuery);
    assert.doesNotMatch(JSON.stringify(saved) + browser.location.href, /20260001|synthetic_csrf|이름/);
    assert.equal(browser.localStorage.length + browser.sessionStorage.length, 0);
  } finally {await first.dispose();}

  for (const scenario of ["reload", "new session", "different course"]) {
    const state = structuredClone(saved);
    // Open the materials link intentionally, with only stale list metadata.
    // A marked history entry would instead go home before showing this list.
    if (scenario === "new session") delete state.autogradeStudentScope;
    if (scenario === "different course") state.autogradeStudentList.page = "materials/other-course";
    const app = await mount(true, url, scenario === "new session" ? {courses: [course as Course]} : undefined, courseResult, state);
    try {
      const search = app.document.querySelector<HTMLInputElement>('input[type="search"]')!;
      if (scenario === "reload") {
        const until = Date.now() + 2000;
        while (!search.value && Date.now() < until) await act(async () => {await new Promise(resolve => setTimeout(resolve, 10));});
      }
      assert.equal(search.value, scenario === "reload" ? query : "");
      assert.equal(app.document.querySelector("select")?.value, scenario === "reload" ? "pdf" : "all");
    } finally {await app.dispose();}
  }
});

test("student course links preserve section, current page and a direct parent on deep entry", async () => {
  const context = {...course, section: "01분반", year: 2026, semester: "1"} as Course;
  const app = await mount(true, "?course_key=come2201&view=scores", {courses: [context, {...context, course_key: "another", year: 2027, semester: "summer"}]});
  try {
    const {document} = app;
    const location = () => document.querySelector('nav[aria-label="현재 위치"]')!;
    const parent = () => document.querySelector<HTMLAnchorElement>("a[data-parent-link]")!;
    const courseMenu = () => document.querySelector('nav[aria-label="수업 메뉴"]')!;
    const home = document.querySelector('nav[aria-label="학생 메뉴"] a[aria-current=location]')!;
    assert.equal(home.textContent, "내 수업");
    assert.equal(courseMenu().querySelector('a[aria-current=page]')?.textContent, "내 점수");
    assert.equal(location().querySelector('[aria-current=page]')?.textContent, "내 점수");
    const labels = Array.from(document.querySelectorAll<HTMLSelectElement>('select[aria-label="현재 수업"] option'), option => option.textContent);
    assert.ok(labels.includes("설계 실습 · 2026학년도 1학기 · 01분반 · COME2201"));
    assert.ok(labels.includes("설계 실습 · 2027학년도 여름학기 · 01분반 · COME2201"));
    assert.match(location().textContent!, /설계 실습 · 2026학년도 1학기 · 01분반 · COME2201/);
    assert.doesNotMatch(document.body.textContent!, /분반분반/);
    assert.equal(parent().getAttribute("href"), "/app/student?course_key=come2201");
    const link = courseMenu().querySelector<HTMLAnchorElement>('a[href$="view=materials"]')!;
    const win = document.defaultView!;
    let preservedNativeClick = false;
    win.addEventListener("click", event => {preservedNativeClick = !event.defaultPrevented; event.preventDefault();}, {once: true});
    link.dispatchEvent(new win.MouseEvent("click", {bubbles: true, cancelable: true, ctrlKey: true}));
    assert.ok(preservedNativeClick, "modified clicks can open a separate tab");
    assert.equal(location().querySelector('[aria-current=page]')?.textContent, "내 점수");
    await act(async () => link.click());
    assert.equal(location().querySelector('[aria-current=page]')?.textContent, "학습 자료");
    assert.equal(courseMenu().querySelector('a[aria-current=page]')?.textContent, "학습 자료");
    await act(async () => parent().click());
    assert.equal(courseMenu().querySelector('a[aria-current=page]')?.textContent, "실습 과제");
    assert.equal(parent().getAttribute("href"), "/app/student");
    assert.equal(win.location.search, "?course_key=come2201");
    assert.equal(app.requests.some(request => request.url.includes("/another")), false);
  } finally {await app.dispose();}
});

test("a same-name assignment keeps its distinguishing label from selection through claim and result", async () => {
  const deadline = "마감 2035-04-03 13:50 KST", tokenLabel = "과제 37 · " + deadline;
  const name = "과제 37 · Hello 실습", full = name + " · " + deadline;
  function twoAssignments() {
    const data = courseResult();
    const first = {...data.result.overview.assignments[0], due_at: "2035-04-03T04:50:00Z", title_context: tokenLabel};
    const second = {...first, assignment_id: "assignment_02", title_context: "과제 08 · " + deadline};
    const latest = {...data.result.overview.latest[0], title_context: tokenLabel};
    const previous = {...latest, submission_id:"submission_01", version:1, score:10, received_at:latest.previous_best_at};
    return {...data, result: {...data.result, overview: {...data.result.overview,
      assignments: [first, second], latest:[latest], history:[latest, previous]}}};
  }
  const app = await mount(true, `?course_key=${courseKey}`, undefined, twoAssignments);
  try {
    const card = app.document.querySelector<HTMLElement>('[data-assignment="assignment_01"]')!;
    const issue = [...card.querySelectorAll("button")].find(button => button.textContent === "수령 코드 발급")!;
    assert.equal(card.querySelector("h3")?.textContent, name);
    assert.equal(issue.getAttribute("aria-label"), name + " · 수령 코드 발급");
    assert.equal(app.document.getElementById(issue.getAttribute("aria-describedby")!)?.textContent, deadline);
    assert.doesNotMatch(app.document.body.textContent!, /assignment_0[12]/);
    let finish!: () => void;
    const hold = new Promise<void>(resolve => {finish = resolve;});
    const fetch = globalThis.fetch;
    globalThis.fetch = async (...args) => {
      if (String(args[0]).endsWith("/claims")) await hold;
      return fetch(...args);
    };
    await act(async () => issue.click());
    assert.equal(issue.textContent, "수령 코드 발급 중…");
    assert.equal(issue.getAttribute("aria-busy"), "true");
    assert.equal(app.document.querySelectorAll('button[aria-busy="true"]').length, 1);
    await act(async () => {finish();});
    const granted = app.document.querySelector('section[aria-label="과제 수령 코드"]')!;
    assert.ok(granted.querySelector("h2")?.textContent?.startsWith(name));
    assert.ok(granted.textContent?.includes(deadline));
    assert.doesNotMatch(granted.textContent!, /과제 08|assignment_0[12]/);
    await app.click("평가 결과 보기");
    const score = app.document.querySelector('[data-score-assignment="assignment_01"]')!;
    assert.ok(score.textContent?.includes(name));
    assert.ok(score.textContent?.includes(deadline));
    assert.ok(score.querySelector("h3")?.getAttribute("aria-label")?.includes(full));
    assert.ok(score.querySelector("[data-previous-best]")?.getAttribute("aria-label")?.includes(full));
    for (const id of ["submission_01", "submission_02"]) {
      const heading = app.document.querySelector(`#history-${id} summary`)!;
      assert.ok(heading.textContent?.includes(full));
      assert.doesNotMatch(heading.textContent!, /과제 08|assignment_0[12]/);
    }
  } finally { await app.dispose(); }
});

test("React: personal login opens only the linked Python lab and never issues a code on a read", async () => {
  const query = `?course_key=${courseKey}&assignment=assignment_01`;
  const label = "마감 2035-04-03 13:50 KST · 과제 구분 assignment_01";
  let closed = false;
  function pythonLabs() {
    const data = courseResult();
    const first = {...data.result.overview.assignments[0], title_context:label,
      environment_package:"python-3.12", due_at:stamp(closed ? -10000 : 600000)};
    const second = {...first, assignment_id:"assignment_02", title_context:"다른 과제"};
    return {...data, result:{...data.result, overview:{...data.result.overview, assignments:[second,first]}}};
  }
  const app = await mount(false, query, undefined, pythonLabs);
  try {
    const browser = app.document.defaultView!;
    assert.match(app.document.body.textContent!, /로그인 후 링크의 과제가 열립니다/);
    assert.doesNotMatch(app.document.body.textContent!, /Hello 실습|Python 3.12/);
    const form = app.document.querySelector("form")!;
    form.querySelector<HTMLInputElement>('input[name="student_key"]')!.value = key;
    form.querySelector<HTMLInputElement>('input[name="password"]')!.value = "personal-password";
    await act(async () => form.requestSubmit());
    assert.equal(browser.location.search, query);
    assert.equal(app.document.activeElement?.getAttribute("data-assignment"), "assignment_01");
    assert.equal(app.document.querySelectorAll("[data-assignment]").length, 1);
    assert.match(app.document.body.textContent!, /선택한 실습 과제/);
    assert.match(app.document.body.textContent!, /Python 3.12/);
    assert.doesNotMatch(app.document.body.textContent!, /다른 과제/);
    await app.click("상태 새로고침");
    await app.refocus();
    assert.ok(app.requests.filter(row => row.url.endsWith("/assignments/assignment_01")).length >= 3);
    assert.equal(app.requests.some(row => row.url === "/student/api/home" || row.url === `/student/api/course/${courseKey}` || row.url.endsWith("/claims")), false);
    await app.click("수령 코드 발급");
    assert.equal(app.requests.find(row => row.url.endsWith("/claims"))?.fields.get("assignment_id"), "assignment_01");
    const granted = app.document.querySelector('[aria-label="과제 수령 코드"]')!;
    assert.match(granted.textContent!, /구분 [0-9A-Z]{7} · Hello 실습/);
    assert.match(granted.textContent!, /마감 2035-04-03 13:50 KST/);
    assert.doesNotMatch(granted.textContent!, /과제 구분|assignment_0/);
    closed = true;
    await app.click("상태 새로고침");
    assert.equal(app.document.querySelector('[aria-label="발급한 수령 코드"]'), null);
    assert.equal(app.document.querySelector<HTMLButtonElement>('button[aria-label$="수령 기간 마감"]')?.disabled, true);
    await app.click("평가 결과 보기");
    assert.match(app.document.querySelector("[data-score-assignment]")!.textContent!, /5 \/ 10점/);
    assert.equal(app.requests.filter(row => row.url.endsWith("/claims")).length, 1);
  } finally { await app.dispose(); }
});

test("React: missing, ambiguous, malformed and unauthorized assignment links cannot select a default course", async () => {
  for (const prefix of ["", "course_key=&", `course_key=&course_key=${courseKey}&`, "course_key=unavailable&",
      "course_key=%2F&", `course_key=${courseKey}&course_key=${courseKey}&`]) {
    const app = await mount(true, `?${prefix}assignment=assignment_01`);
    try {
      assert.equal(app.document.querySelector<HTMLSelectElement>('select[aria-label="현재 수업"]')?.value, "");
      assert.equal(app.document.querySelector("[data-assignment], [data-score-assignment]"), null);
      await app.click("상태 새로고침");
      assert.equal(app.requests.filter(row => row.url === "/student/api/bootstrap").length, 2);
      assert.equal(app.requests.some(row => row.url === "/student/api/home" || row.url.includes("/student/api/course/")), false);
    } finally { await app.dispose(); }
  }
});

test("React: an invalid, conflicting or hidden assignment never broadens the course projection", async () => {
  for (const target of ["", "missing", "wrong%2Fid", "assignment_01&assignment=assignment_01",
      "assignment_01&view=materials", "assignment_01&view=scores&view=course"]) {
    const app = await mount(true, `?course_key=${courseKey}&assignment=${target}`);
    try {
      assert.ok(app.document.querySelector("[data-unavailable-assignment]"));
      assert.doesNotMatch(app.document.body.textContent!, /Hello 실습|수령 코드 발급|공식 제출 이력/);
      assert.deepEqual(app.requests.filter(row => row.url.includes("/student/api/course/")).map(row => row.url),
        target === "missing" ? [`/student/api/course/${courseKey}/assignments/missing`] : []);
    } finally { await app.dispose(); }
  }
});

test("React: Google sign-in preserves the requested assignment and never asks for Classroom permissions", async()=>{
  const app = await mount(false,"?course_key=come2201&view=scores&assignment=assignment_01",undefined,courseResult,null,true);
  try {
    const link=app.document.querySelector<HTMLAnchorElement>('a[href^="/student/google/login"]');
    assert.equal(link?.getAttribute("href"),"/student/google/login?course_key=come2201&view=scores&assignment=assignment_01");
    assert.match(app.document.body.textContent!, /시크릿 창/);
    assert.doesNotMatch(app.document.body.textContent!, /Classroom/);
    assert.ok(app.document.querySelector('input[name="password"]'));
  } finally {await app.dispose();}
});
test("React: Google student account explains shared PC logout and has no password change form", async()=>{
  const app = await mount(true,"?view=account",undefined,courseResult,null,true);
  try {
    assert.match(app.document.body.textContent!, /Google 계정으로 로그인 중/);
    assert.equal(app.document.querySelector('input[type="password"]'), null);
  } finally {await app.dispose();}
});

test("React: explain the instructor Classroom roster only for installations using both plugins", async()=>{
  const app=await mount(false,"",undefined,courseResult,null,true,true);
  try {
    assert.match(app.document.body.textContent!, /Google Classroom/);
    assert.ok(app.document.querySelector('a[href="/student/google/login"]'));
  } finally {await app.dispose();}
});

function guidanceCourse() {
  const value = courseResult();
  const latest = value.result.overview.latest[0];
  const shared = {revision:1, updated_at:stamp(), acknowledged_at:null};
  const first = {...latest, submission_id:"bsub_first", version:1, score:10, received_at:stamp(-12000),
    feedback_policy:"details_allowed" as const, instructor_guidance:shared};
  Object.assign(latest,{submission_id:"bsub_second", feedback_policy:"details_allowed", instructor_guidance:shared,
    previous_guidance_pending:{count:1,submission_id:first.submission_id,revision:1}});
  value.result.overview.history.push({...latest},first);
  return value;
}

test("course projections retain guidance status, discard text and reject an unrelated previous submission",()=>{
  const value=guidanceCourse(), latest = value.result.overview.latest[0] as Receipt;
  Object.assign(latest.instructor_guidance!,{message:"PRIVATE TEST"});
  const parsed=parseCourse(value,courseKey,key);
  assert.equal(parsed.overview.latest[0].previous_guidance_pending!.count,1);
  assert.equal(parsed.overview.latest[0].instructor_guidance!.revision,1);
  assert.doesNotMatch(JSON.stringify(parsed),/PRIVATE TEST/);
  for(const patch of [{submission_id:latest.submission_id},{submission_id:"bsub_a/../b"},{count:2},{revision:0}]) {
    const corrupt=guidanceCourse();
    Object.assign((corrupt.result.overview.latest[0] as Receipt).previous_guidance_pending!,patch);
    assert.throws(()=>parseCourse(corrupt,courseKey,key),StudentContractError);
  }
});

test("React: home filters tasks with unread guidance, then opens only that assignment and keeps historical comments separate",async()=>{
  const value = guidanceCourse();
  const home = () => ({...homeResult(),result:{...homeResult().result,courses:[{course_key:courseKey,overview:value.result.overview}]}});
  const app=await mount(true,"",undefined,()=>value,null,false,false,home);
  try {
    await app.click("새 피드백이 있는 과제1");
    assert.match(app.document.body.textContent!,/미확인 교수자 피드백 2건/);
    const open = app.document.querySelector<HTMLButtonElement>('button[aria-label="Hello 실습 · 교수자 피드백 보기"]')!;
    await act(async()=>open.click());
    const url = new URL(app.document.defaultView!.location.href);
    assert.equal(url.searchParams.get("assignment"),"assignment_01");
    assert.equal(url.searchParams.get("view"),"scores");
    assert.ok(!url.href.includes("bsub_"));
    const card = app.document.querySelector("[data-score-assignment]")!;
    assert.ok(card.querySelector("[data-guidance=current]"));
    assert.ok(card.querySelector("[data-guidance=previous]"));
    assert.ok(app.document.querySelector("#history-bsub_first [data-guidance=history]"));
    assert.ok(!app.requests.some(item=>item.url.includes("/submissions/")));
  } finally {await app.dispose();}
});

test("React: course task opens guidance and a 403 while confirming removes the entire private surface",async()=>{
  const value = guidanceCourse();
  const row=value.result.overview.latest[0] as Receipt;
  const app=await mount(true,"?course_key=come2201",undefined,()=>value);
  try {
    await app.click("교수자 피드백 보기");
    const original=globalThis.fetch;
    globalThis.fetch=async(path,init)=>{
      if (!String(path).includes("/submissions/")) return original(path,init);
      if (init?.method==="POST") return Response.json({error:{code:"invalid_csrf"}},{status:403});
      return Response.json({ok:true,result:{
        course_key:courseKey, student_key:key, submission_id:row.submission_id, assignment_id:row.assignment_id,
        feedback_available:true, instructor_guidance:{...row.instructor_guidance,version:2,received_at:row.received_at,message:"비공개 안내"},
        result:{submission_id:row.submission_id,state:"published",published_at:row.published_at,score:5,max_score:10,rubric:{},diagnostics:[]}
      }});
    };
    await app.click("교수자 피드백 보기");
    assert.equal(app.document.querySelector("[data-guidance-message]")!.textContent,"비공개 안내");
    await app.click("확인했어요");
    assert.doesNotMatch(app.document.body.textContent!,/비공개 안내|5 \/ 10점|버전 2/);
    assert.match(app.document.body.textContent!,/로그인 또는 수강 권한/);
  } finally {await app.dispose();}
});
