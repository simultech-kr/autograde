import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {dirname, resolve} from "node:path";
import {fileURLToPath} from "node:url";
import test, {type TestContext} from "node:test";
import {JSDOM} from "jsdom";
import {act,createElement} from "react";
import ts from "typescript";
import type {LabReport} from "../src/features/student/LabReport.tsx";
import type {PracticeEditor} from "../src/features/student/PracticeEditor.tsx";
import {allowedStudentPath,studentRequest} from "../src/features/student/client.ts";
import {
  encodedBlocks, newBlock, parseReport, parseSource, reportIssue, reportJSON, reportPath,
  type Block, type BrowserRun, type OfficialRun, type Report,
} from "../src/features/student/report.ts";

const scope = {student:"s01",course:"python",assignment:"python01"};
const identity = {student_key:scope.student,course_key:scope.course,assignment_id:scope.assignment};
const now = "2026-06-01T02:30:00Z";
const official:OfficialRun = {kind:"submission",submission_id:"submission_01",version:1,received_at:now,
  source:"print(42)\n",score:7,max_score:10};
const browser:BrowserRun = {kind:"browser",source:"print(input())\n",stdin:"한글\n",stdout:"한글\n"};
const template:Block[] = ["관찰","개선"].map((title,i)=>({id:"part_"+i,title,prompt:"이유를 설명하세요.",required:true,markdown:"",evidence:null}));
const snapshot:Report = {title:"합성 과제 보고서",template_version:1,head:"",commit:"",editable:true,history:[],submissions:[official],blocks:template};
const payload = (fields:object) => ({ok:true,result:{...identity,schema_version:1,...fields}});

test("Report reads and writes require exact course, student, assignment and commit scope", async () => {
  const path = reportPath(scope);
  assert.equal(path,"/student/api/course/python/assignments/python01/report");
  assert.ok(allowedStudentPath(path));
  assert.ok(!allowedStudentPath(path+"/.."));
  await assert.rejects(studentRequest(path));
  assert.deepEqual(parseReport(payload(snapshot),scope).blocks,template);
  for (const field of ["student_key","assignment_id","course_key"]) {
    assert.throws(()=>parseReport(payload({...snapshot,[field]:"different"}),scope));
    assert.throws(()=>parseSource(payload({evidence:official,[field]:"different"}),scope,official.submission_id));
  }
  assert.throws(()=>parseReport(payload(snapshot),scope,"a".repeat(40)));
  assert.throws(()=>parseReport(payload({...snapshot,blocks:[template[0],template[0]]}),scope));
  assert.throws(()=>parseSource(payload({evidence:official}),scope,"other"));
});

test("Only submission references survive an edit, browser evidence is explicit and bounded by UTF-8 bytes", () => {
  const extra = newBlock();
  assert.match(extra.id,/^extra_[a-f0-9]{32}$/);
  const blocks = [{...template[0],evidence:official},{...extra,evidence:browser}];
  const encoded = encodedBlocks(blocks);
  assert.match(encoded,/^[A-Za-z0-9_-]+$/);
  assert.equal(Buffer.from(encoded,"base64url").toString("utf8"),reportJSON(blocks));
  const [first,second] = JSON.parse(reportJSON(blocks));
  assert.deepEqual(first.evidence,{kind:"submission",submission_id:official.submission_id});
  assert.deepEqual(second.evidence,browser);
  assert.equal(reportIssue(blocks),"");
  assert.match(reportIssue([{...extra,markdown:"가".repeat(2731)}]),/8 KiB/);
  assert.match(reportIssue([{...extra,evidence:{...browser,stdin:"a".repeat(4097)}}]),/입출력/);
  assert.match(reportIssue(Array(5).fill(blocks[0])),/4개/);
  const tooLarge = Array(7).fill({...extra,markdown:"a".repeat(8000)});
  assert.match(reportIssue(tooLarge),/47 KiB/);
  assert.throws(()=>encodedBlocks(tooLarge));
});

// The app is a Next.js project. Exercise the real TSX components in jsdom
// with the same CSS-module shim used by the portal integration tests.
function component<T>(name:string,runner?:object):T {
  const req = createRequire(import.meta.url), cache = new Map<string, unknown>();
  function load(path:string):unknown {
    if (path.endsWith(".css")) return {};
    if (runner && path.endsWith("/pythonRunner.ts")) return runner;
    if (cache.has(path)) return cache.get(path);
    const src = ts.transpileModule(readFileSync(path,"utf8"),{compilerOptions:{
      module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,target:ts.ScriptTarget.ES2022,esModuleInterop:true,
    }}).outputText;
    const module = {exports:{}};
    cache.set(path,module.exports);
    new Function("require","module","exports",src)((p:string) => p.startsWith(".")
      ? load(resolve(dirname(path),/\.(tsx?|css)$/.test(p) ? p : p+".ts")) : req(p),module,module.exports);
    return module.exports;
  }
  const module = load(fileURLToPath(new URL("../src/features/student/"+name+".tsx",import.meta.url))) as Record<string,T>;
  return module[name];
}

async function mount(t:TestContext, fetcher:typeof fetch) {
  const dom = new JSDOM("<div id='app'></div>",{url:"https://example.test/app/student",pretendToBeVisual:true});
  const {document}=dom.window;
  const previous = new Map<string,PropertyDescriptor|undefined>();
  for (const [key,value] of Object.entries({window:dom.window,document,HTMLElement:dom.window.HTMLElement,
    navigator:dom.window.navigator,getComputedStyle:dom.window.getComputedStyle.bind(dom.window),
    IS_REACT_ACT_ENVIRONMENT:true,fetch:fetcher})) {
    previous.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{configurable:true,value});
  }
  dom.window.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
  dom.window.HTMLDialogElement.prototype.close=function(){this.open=false;};
  const {createRoot}=await import("react-dom/client");
  const root=createRoot(document.getElementById("app")!);
  t.after(async()=>{
    await act(async()=>root.unmount());
    dom.window.close();
    for (const [key,value] of previous) {
      if (value) Object.defineProperty(globalThis,key,value);
      else Reflect.deleteProperty(globalThis,key);
    }
  });
  function get(name:string,index=0) {
    const el=document.querySelectorAll<HTMLElement>('[data-testid="'+name+'"]')[index];
    assert.ok(el,name);
    return el;
  }
  return {document,root,get,
    click:async (name:string,i=0) => act(async()=>get(name,i).click()),
    set:async (name:string,value:string,i=0) => act(async()=>{
      const el=get(name,i);
      const select=el instanceof dom.window.HTMLSelectElement;
      const proto=select ? dom.window.HTMLSelectElement.prototype : dom.window.HTMLTextAreaElement.prototype;
      Object.getOwnPropertyDescriptor(proto,"value")!.set!.call(el,value);
      el.dispatchEvent(new dom.window.Event(select?"change":"input",{bubbles:true}));
    }),
  };
}

test("Student editor renders safe Markdown, saves revisions, connects two evidence sources and preserves conflicts",async t=>{
  let doc=snapshot, conflict=false, saves=0;
  const versions=new Map<string,Block[]>();
  const seen:string[]=[];
  const app=await mount(t,async(url,options)=>{
    assert.equal(url,reportPath(scope));
    assert.equal(options?.method,"POST");
    assert.equal(options?.cache,"no-store");
    const fields=new URLSearchParams(String(options.body)), action=fields.get("action")!;
    assert.equal(fields.get("csrf"),"csrf1");
    seen.push(action);
    if (action==="source") {
      assert.equal(fields.get("submission_id"),official.submission_id);
      return Response.json(payload({evidence:official}));
    }
    if (action==="version") {
      const commit=fields.get("commit")!;
      return Response.json(payload({...doc,commit,blocks:versions.get(commit)}));
    }
    if (action==="save") {
      assert.equal(fields.get("base"),doc.head);
      assert.equal(fields.get("template_version"),"1");
      if (conflict) return Response.json({error:{code:"conflict"}},{status:409});
      const blocks:Block[]=JSON.parse(Buffer.from(fields.get("blocks")!,"base64url").toString("utf8"));
      for (const block of blocks) if (block.evidence?.kind==="submission") {
        assert.deepEqual(block.evidence,{kind:"submission",submission_id:official.submission_id});
        block.evidence=official;
      }
      const commit=String(++saves).repeat(40);
      versions.set(commit,blocks);
      doc={...doc,blocks,commit,head:commit,history:[{commit,saved_at:now,version:saves},...doc.history]};
    }
    return Response.json(payload(doc));
  });
  const {click,set,get,root,document}=app;
  const Report=component<typeof LabReport>("LabReport");
  let depth=0;
  const markers:boolean[]=[];
  const onWorkChange=(pending:boolean)=>{ markers.push(pending); };
  const render=async (visible=true,closed=false) => act(async()=>root.render(createElement(Report,{
    onWorkChange,
    ...scope,title:"실습 문제",csrf:"csrf1",disabled:false,closed,visible,remainingSeconds:300,
    run:browser,onMutationStart:()=>{depth++;},onMutationEnd:()=>{depth--;},onDenied:()=>assert.fail("unexpected denial"),
  })));
  await render();
  await click("report-open");
  assert.deepEqual(seen,["load"]);
  assert.deepEqual(markers,[]);
  assert.ok(document.querySelector("dialog[open]"));
  await set("report-markdown","**안전** <img src='remote'><script>alert(1)</script>");
  await render(false);
  assert.deepEqual(markers,[true]);
  await render();
  await click("report-preview");
  assert.ok([...document.querySelectorAll("strong")].some(n=>n.textContent==="안전"));
  assert.equal(document.querySelector("img,script"),null);
  await click("report-preview");
  await click("report-down");
  await act(async()=>{await new Promise(resolve=>setTimeout(resolve,1520));});
  assert.equal(saves,1);
  assert.deepEqual(markers,[true,false]);
  assert.equal(doc.blocks[0].title,"개선");
  assert.match(doc.blocks[1].markdown,/안전/);
  await click("report-evidence");
  await click("report-link");
  await click("report-evidence");
  await click("report-browser");
  await click("report-add");
  await click("report-save");
  assert.deepEqual(doc.blocks[0].evidence,official);
  assert.deepEqual(doc.blocks[1].evidence,browser);
  assert.equal(doc.blocks.length,3);
  assert.match(get("report-editor").textContent!,/서버 미검증/);
  assert.equal(depth,0);
  await click("report-versions");
  await set("report-history","1".repeat(40));
  assert.equal(document.querySelector("textarea"),null);
  await click("report-restore");
  assert.equal(doc.blocks.length,2);
  assert.equal(doc.history.length,3);
  assert.equal(get("report-saved").dataset.commit,doc.head);
  await click("report-export");
  assert.match(document.querySelector("[role=alert]")!.textContent!,/공용 PC/);
  await act(async()=>document.querySelector<HTMLButtonElement>("[role=alert] button")!.click());
  await render(false);
  assert.equal(document.querySelector("dialog[open]"),null);
  await render();
  await set("report-markdown","보존할 내용");
  await click("report-close");
  assert.match(document.querySelector("[role=alert]")!.textContent!,/사라집니다/);
  await act(async()=>document.querySelector<HTMLButtonElement>("[role=alert] button")!.click());
  conflict=true;
  await click("report-save");
  assert.match(document.querySelector("[role=alert]")!.textContent!,/덮어쓰지/);
  assert.equal((get("report-markdown") as HTMLTextAreaElement).value,"보존할 내용");
  assert.equal(markers.at(-1),true);
  await render(false);
  assert.equal(markers.at(-1),true);
  assert.ok((get("report-save") as HTMLButtonElement).disabled);
  assert.ok(!window.localStorage.length && !window.sessionStorage.length);
  assert.equal(depth,0);
});

test("Practice input only transfers to the report on explicit selection of a successful run",async t=>{
  const {root,click,set,document}=await mount(t,async()=>assert.fail("unexpected network"));
  const Editor=component<typeof PracticeEditor>("PracticeEditor",{runPublicExamples:async()=>[{stdout:browser.stdout,error:"",line:null}]});
  const selected:BrowserRun[]=[];
  await act(async()=>root.render(createElement(Editor,{
    title:"실습",initialCode:browser.source,disabled:false,remainingSeconds:600,deadline:{dueAt:null,now:0},
    lab:{lesson:{id:"assigned",topic:"수업 과제",title:"실습",starter:browser.source,task:"실습",cases:[{name:"예제",input:"1",output:"1"}]},
      notices:[],runtime:{version:"3.12.7",pyodide:"0.27.7",worker:"test",assets:{}}},
    onUse:()=>assert.fail("unexpected submit"),onDraft:()=>{},onClose:()=>{},onRenew:async()=>null,onReportRun:run=>selected.push(run),
  })));
  await click("practice-editor-custom");
  await set("practice-editor-input",browser.stdin);
  await click("practice-editor-run");
  assert.deepEqual(selected,[]);
  await click("practice-editor-report");
  assert.deepEqual(selected,[browser]);
  assert.match(document.body.textContent!,/이 탭에 코드와 입출력을 임시 보관/);
  await set("practice-editor-input","다른 값");
  assert.equal(document.querySelector("[data-testid=practice-editor-report]"),null);
});

test("Edits made during a save survive the acknowledgement and a deadline conflict never signs a student out", async t=>{
  let acknowledge!:(value:Response) => void;
  const firstSave=new Promise<Response>(resolve=>{acknowledge=resolve;});
  let count=0;
  const app=await mount(t,async(_url,options)=>{
    const fields=new URLSearchParams(String(options!.body));
    if (fields.get("action")==="load") return Response.json(payload(snapshot));
    if (++count===1) return firstSave;
    assert.equal(fields.get("base"),"1".repeat(40));
    return Response.json({error:{code:"report_closed",message:"마감"}},{status:403});
  });
  const Report=component<typeof LabReport>("LabReport");
  let denied=false;
  await act(async()=>app.root.render(createElement(Report,{
    ...scope,title:"실습 문제",csrf:"csrf1",disabled:false,closed:false,visible:true,remainingSeconds:300,
    run:null,onMutationStart:()=>{},onMutationEnd:()=>{},onDenied:()=>{denied=true;},
  })));
  await app.click("report-open");
  await app.set("report-markdown","첫 초안");
  await app.click("report-save");
  await app.set("report-markdown","계속 입력한 내용");
  const commit="1".repeat(40);
  await act(async()=>acknowledge(Response.json(payload({...snapshot,commit,head:commit,
    blocks:[{...template[0],markdown:"첫 초안"},template[1]],history:[{commit,version:1,saved_at:now}]}))));
  assert.equal((app.get("report-markdown") as HTMLTextAreaElement).value,"계속 입력한 내용");
  await app.click("report-save");
  assert.equal(count,2);
  assert.equal(denied,false);
  assert.equal((app.get("report-markdown") as HTMLTextAreaElement).value,"계속 입력한 내용");
  assert.ok((app.get("report-markdown") as HTMLTextAreaElement).readOnly);
  assert.match(app.document.querySelector("[role=alert]")!.textContent!,/복사/);
});
