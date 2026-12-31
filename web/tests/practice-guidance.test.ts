import test, {type TestContext} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {JSDOM} from "jsdom";
import {act, createElement} from "react";
import ts from "typescript";
import type {CourseData, Receipt} from "../src/features/student/model.ts";

// Load the real TSX panel and its authenticated client without a Next build.
const file = new URL("../src/features/student/SubmissionGuidance.tsx", import.meta.url);
const require = createRequire(file);
const component = {} as typeof import("../src/features/student/SubmissionGuidance.tsx");
const compiled = ts.transpileModule(readFileSync(file, "utf8"), {compilerOptions:{
  jsx:ts.JsxEmit.ReactJSX, module:ts.ModuleKind.CommonJS, target:ts.ScriptTarget.ES2022, esModuleInterop:true,
}}).outputText;
new Function("require", "exports", compiled)((path:string) => path.endsWith(".css") ? {} : require(path), component);

const stamp = "2026-11-20T00:00:00Z", student = "20260001", course = "python01";
const summary = {revision:1, updated_at:stamp, acknowledged_at:null};
const latest:Receipt = {assignment_id:"lab", assignment_key:"lab", title:"반복문 실습", submission_id:"bsub_new",
  state:"published", score:5, max_score:10, version:2, received_at:stamp, published_at:stamp, code_version:"a".repeat(64),
  feedback_policy:"details_allowed", instructor_guidance:summary,
  previous_guidance_pending:{submission_id:"bsub_old", count:1, revision:2}};
const older = {...latest, submission_id:"bsub_old", version:1};
function reply(message:string, revision = 1, confirmed = false) {
  return Response.json({ok:true, result:{course_key:course, student_key:student, assignment_id:latest.assignment_id,
    submission_id:latest.submission_id, feedback_available:true,
    result:{...latest, rubric:{}, diagnostics:[]}, instructor_guidance:{...summary, message, revision,
      version:latest.version, received_at:stamp, acknowledged_at:confirmed ? stamp : null}}});
}

async function fixture(t:TestContext, fetcher:typeof fetch) {
  const dom = new JSDOM("<main></main>", {url:"https://example.test/app/student"});
  const document = dom.window.document;
  const original = new Map<string,PropertyDescriptor|undefined>();
  for (const [key,value] of Object.entries({window:dom.window, document, fetch:fetcher, IS_REACT_ACT_ENVIRONMENT:true})) {
    original.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{configurable:true,writable:true,value});
  }
  const {createRoot} = await import("react-dom/client");
  const root = createRoot(document.querySelector("main")!);
  t.after(async () => {
    await act(async () => root.unmount());
    dom.window.close();
    for (const [key,desc] of original) {
      if (desc) Object.defineProperty(globalThis,key,desc);
      else Reflect.deleteProperty(globalThis,key);
    }
  });
  const events:string[] = [];
  async function render(row:Receipt = latest, options:{receipt?:Receipt; stale?:boolean; session?:string; history?:boolean} = {}) {
    const data:CourseData = {course:{course_key:course, code:course, name:"Python", section:"01"},
      student_key:student, csrf:options.session ?? "proof", server_time:stamp, api_base_url:"https://example.test",
      overview:{latest:[row], history:[older], assignments:[], limit:100, history_truncated:false,
        latest_truncated:false, assignments_truncated:false}, links:{assignments:"/assignments"}};
    await act(async () => root.render(createElement(component.SubmissionGuidance,{
      practice:true, data, receipt:options.receipt ?? row, history:options.history, stale:options.stale,
      onMutationStart:() => {events.push("start"); return true;}, onMutationEnd:() => events.push("end"),
      onDenied:() => events.push("denied"), onGuidanceChange:() => events.push("updated"),
    })));
  }
  async function click(action:string) {
    const button = document.querySelector<HTMLButtonElement>("[data-guidance-"+action+"]");
    assert.ok(button && !button.disabled);
    await act(async () => button.click());
  }
  await render();
  return {document, render, click, events};
}

test("practice shows the latest published version only, with no historical or pending fallback", async t => {
  let requests = 0;
  const app = await fixture(t,async () => {requests++; return reply("조회하지 않은 내용");});
  const panel = app.document.querySelector("[data-guidance=practice]");
  assert.match(panel!.textContent!,/최신 공식 제출 버전 2/);
  assert.equal(panel!.querySelector("[data-guidance-open]")?.textContent,"교수자 피드백 보기");
  assert.equal(app.document.querySelectorAll("[data-guidance]").length,1);
  for (const options of [{receipt:older},{history:true},{stale:true}]) {
    await app.render(latest,options);
    assert.equal(app.document.querySelector("[data-guidance]"),null);
  }
  for (const patch of [{state:"queued"},{state:"graded"},{feedback_policy:"score_only" as const},
      {published_at:null},{score:null},{instructor_guidance:undefined}]) {
    await app.render({...latest,...patch});
    assert.equal(app.document.querySelector("[data-guidance]"),null);
  }
  assert.equal(requests,0);
});

test("practice re-reads edited guidance but only acknowledges the new text after a second action", async t => {
  const changes:string[] = [];
  const app = await fixture(t,async (url,init) => {
    const post = init?.method === "POST";
    assert.equal(url,"/student/api/course/python01/submissions/bsub_new" + (post ? "/guidance/acknowledge" : ""));
    if (post) {
      changes.push(String(init?.body));
      if (changes.length === 1) return Response.json({error:{code:"guidance_changed"}},{status:409});
    }
    return changes.length ? reply("수정한 내용",2,post) : reply("첫 내용");
  });
  await app.click("open");
  assert.equal(app.document.querySelector("[data-guidance-message]")?.textContent,"첫 내용");
  assert.deepEqual(changes,[]);
  await app.click("ack");
  assert.deepEqual(changes,["csrf=proof&revision=1"]);
  assert.equal(app.document.querySelector("[data-guidance-message]")?.textContent,"수정한 내용");
  await app.click("ack");
  assert.deepEqual(changes,["csrf=proof&revision=1","csrf=proof&revision=2"]);
  assert.deepEqual(app.events,["start","end","start","updated","end"]);
  assert.equal(app.document.querySelector("[data-guidance-ack]"),null);
  await app.render({...latest,instructor_guidance:{...summary,revision:3}});
  assert.equal(app.document.querySelector("[data-guidance-message]"),null);
  assert.equal(app.document.defaultView!.localStorage.length + app.document.defaultView!.sessionStorage.length,0);
});

test("practice aborts outstanding requests on privacy loss or seat change and discards late replies", async t => {
  let signal:AbortSignal|undefined;
  let release!:(value:Response) => void;
  const app = await fixture(t,async (_,init) => {
    signal = init?.signal ?? undefined;
    return await new Promise<Response>(resolve => {release=resolve;});
  });
  for (const options of [{stale:true},{session:"next"}]) {
    await app.render();
    await app.click("open");
    assert.equal(signal?.aborted,false);
    await app.render(latest,options);
    assert.equal(signal?.aborted,true);
    await act(async () => {release(reply("이전 세션 내용"));});
    assert.equal(app.document.querySelector("[data-guidance-message],[data-guidance-ack]"),null);
  }
  assert.deepEqual(app.events,[]);
});

test("practice removes the displayed text when access is withdrawn during acknowledgment", async t => {
  let status = 404;
  const app = await fixture(t,async (_,init) => init?.method === "POST" ?
    Response.json({error:{code:"unavailable"}},{status}) : reply("철회 대상"));
  for (status of [404,403,401]) {
    await app.render(latest,{session:"proof"+status});
    await app.click("open");
    await app.click("ack");
    assert.equal(app.document.querySelector("[data-guidance-message],[data-guidance-ack]"),null);
    assert.deepEqual(app.events.splice(0),["start",status===404 ? "updated":"denied","end"]);
  }
});
