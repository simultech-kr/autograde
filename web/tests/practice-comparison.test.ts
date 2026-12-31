import test, {type TestContext} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {act, createElement} from "react";
import {JSDOM} from "jsdom";
import ts from "typescript";
import type {PracticeEditor} from "../src/features/student/PracticeEditor.tsx";
import type {PracticePackage} from "../src/features/student/practicePackage.ts";
import type {PythonRow, runPublicExamples} from "../src/features/student/pythonRunner.ts";

const starter = "n = int(input())\nprint(n + 1)";
const examples = [{name:"첫 값",input:"1\n",output:"2\n"},{name:"둘째 값",input:"8\n",output:"9\n"}];
const file = new URL("../src/features/student/PracticeEditor.tsx", import.meta.url);
const compile = (url:URL) => ts.transpileModule(readFileSync(url,"utf8"), {compilerOptions:{
  jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,esModuleInterop:true,
}}).outputText;
const component = compile(file), draftView = compile(new URL("./PracticeDraftPanel.tsx",file));
const row = (stdout:string):PythonRow => ({stdout,error:"",line:null});

async function mount(t:TestContext, cases = examples) {
  const lab: PracticePackage = {
    lesson:{id:"assigned",topic:"수업 과제",title:"경계값 연습",starter,task:"입력에 1을 더하세요.",cases},
    notices:[],runtime:{version:"3.12.7",pyodide:"0.27.7",worker:"test",assets:{}},
  };
  const dom = new JSDOM("<div id='root'></div>",{url:"https://example.test/app/student",pretendToBeVisual:true});
  const {document,HTMLDialogElement,HTMLElement} = dom.window;
  const originals = new Map<string,PropertyDescriptor|undefined>();
  for (const [key,value] of Object.entries({window:dom.window,document,HTMLElement,IS_REACT_ACT_ENVIRONMENT:true})) {
    originals.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{value,configurable:true});
  }
  HTMLDialogElement.prototype.showModal = function(){this.open=true;};
  HTMLDialogElement.prototype.close = function(){this.open=false;};
  const jobs:{inputs:string[]; signal:AbortSignal; resolve:(rows:PythonRow[])=>void}[] = [];
  const run: typeof runPublicExamples = (_runtime,code,inputs,signal) => {
    assert.equal(code,starter);
    return new Promise(resolve=>jobs.push({inputs,signal,resolve}));
  };
  const mod = {exports:{}} as {exports:{PracticeEditor:typeof PracticeEditor}};
  const require = createRequire(file);
  const panel = {exports:{}};
  new Function("require","module","exports",draftView)((id:string) => id.endsWith(".css") ? {} : require(id),panel,panel.exports);
  new Function("require","module","exports",component)((id:string) => id==="./pythonRunner.ts" ? {runPublicExamples:run}
    : id==="./PracticeDraftPanel.tsx" ? panel.exports
    : id==="../../components/MaintenanceNotice.tsx" ? {MaintenanceNotice:()=>null}
    : id==="./SubmissionDeadline.tsx" ? {SubmissionDeadline:()=>null} : id.endsWith(".css") ? {} : require(id),mod,mod.exports);
  const {createRoot} = await import("react-dom/client");
  const root = createRoot(document.getElementById("root")!);
  t.after(async()=>{
    await act(async()=>root.unmount());
    dom.window.close();
    for (const [key,value] of originals) {
      if (value) Object.defineProperty(globalThis,key,value);
      else Reflect.deleteProperty(globalThis,key);
    }
  });
  const reports:unknown[] = [], drafts:string[] = [], submissions:string[] = [];
  const renewals:{code:string; resolve:(error:string|null)=>void}[] = [];
  const render = async (disabled=false,remainingSeconds=600) => act(async()=>root.render(createElement(mod.exports.PracticeEditor,
    {lab,title:lab.lesson.title,initialCode:starter,disabled,remainingSeconds,deadline:{dueAt:null,now:0},
      onRenew:(_password,code)=>new Promise<string|null>(resolve=>renewals.push({code,resolve})),
      guidance:createElement("button",null,"질문하기"),onClose:()=>{},onDraft:code=>drafts.push(code),
      onReportRun:run=>reports.push(run),onUse:code=>submissions.push(code)})));
  await render();
  const find = (key:string)=>document.querySelector<HTMLElement>('[data-testid="practice-'+key+'"]');
  const get = (key:string)=>{const el=find(key); assert.ok(el,key); return el;};
  const click = (key:string)=>act(async()=>get("editor-"+key).click());
  const type = (key:string,value:string)=>act(async()=>{
    const target=get(key);
    Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype,"value")!.set!.call(target,value);
    target.dispatchEvent(new dom.window.Event("input",{bubbles:true}));
  });
  await click("compare");
  return {find,get,click,type,render,jobs,reports,drafts,submissions,renewals,
    select:(key:string,value:string)=>act(async()=>{
      const target = get(key) as HTMLSelectElement;
      target.value=value;
      target.dispatchEvent(new dom.window.Event("change",{bubbles:true}));
    }),
    blur:()=>act(async()=>{dom.window.dispatchEvent(new dom.window.Event("blur"));}),
  };
}

test("Compare accepts arbitrary inputs together, reports only by choice, and invalidates both results on edits", async t=>{
  const {get,find,click,type,jobs,reports,drafts,submissions} = await mount(t);
  assert.equal(get("editor-compare").getAttribute("aria-pressed"),"true");
  const a = get("compare-input-a") as HTMLTextAreaElement;
  assert.equal(a.labels?.[0].textContent,"입력 A");
  assert.equal(a.value,"1\n");
  assert.equal((get("compare-input-b") as HTMLTextAreaElement).value,"8\n");
  await type("compare-input-a","40");
  await type("compare-input-b","41");
  assert.equal(find("compare-expected-a"),null);
  await click("run");
  assert.deepEqual(jobs[0].inputs,["40","41"]);
  assert.ok(a.readOnly);
  assert.ok((get("compare-preset-b") as HTMLSelectElement).disabled);
  await act(async()=>jobs[0].resolve([row("41\n"),row("42\n")]));
  assert.equal(get("editor-results").textContent,"출력 다름 · 채점 안 함");
  assert.equal(get("compare-output-a").textContent,"41\n");
  assert.equal(get("compare-output-b").textContent,"42\n");
  assert.deepEqual([reports,drafts,submissions],[[],[],[]]);
  assert.equal(window.sessionStorage.length+window.localStorage.length,0);
  await act(async()=>get("compare-output-b").parentElement!.querySelector("button")!.click());
  assert.deepEqual(reports,[{kind:"browser",source:starter,stdin:"41",stdout:"42\n"}]);
  await type("compare-input-a","41");
  assert.equal(find("compare-output-b"),null);
  await click("run");
  await act(async()=>jobs[1].resolve([row("42\r\n"),row("42\n")]));
  assert.equal(get("editor-results").textContent,"출력 같음 · 채점 안 함");
  await type("editor-code","print(2)");
  assert.equal(find("compare-output-a"),null);
  assert.equal(find("compare-output-b"),null);
});

test("Renewal suspends guidance and comparison without including private stdin in the renewal",async t=>{
  const {get,find,click,type,render,renewals,jobs} = await mount(t);
  await type("compare-input-b","private");
  await render(false,90);
  await click("renew");
  (get("editor-password") as HTMLInputElement).value="example-password";
  await click("renew-submit");
  assert.equal(renewals[0].code,starter);
  assert.equal(find("editor-guidance"),null);
  assert.ok((get("compare-input-a") as HTMLTextAreaElement).readOnly);
  await click("run");
  assert.equal(jobs.length,0);
  await act(async()=>renewals[0].resolve(null));
  assert.ok(get("editor-guidance"));
  assert.equal((get("compare-input-b") as HTMLTextAreaElement).value,"private");
});

test("Only exact public inputs have references. Presets retain manual text and errors belong to their side", async t=>{
  const {get,find,click,type,select,jobs} = await mount(t,[examples[0]]);
  assert.equal(get("compare-expected-a").textContent,"2\n");
  assert.equal(find("compare-expected-b"),null);
  await type("compare-input-b","1");
  assert.equal(find("compare-expected-b"),null);
  await type("compare-input-b","1\n");
  assert.equal(get("compare-expected-b").textContent,"2\n");
  await type("compare-input-b","oops");
  await select("compare-preset-b","0");
  assert.equal(get("compare-expected-b").textContent,"2\n");
  await select("compare-preset-b","");
  await click("run");
  assert.deepEqual(jobs[0].inputs,["1\n","oops"]);
  await act(async()=>jobs[0].resolve([row("3\n"),{stdout:"",error:"ValueError: <script>bad</script>",line:1}]));
  assert.match(get("compare-output-a").parentElement!.textContent!,/예제와 다름/);
  assert.equal(get("editor-results").textContent,"실행 오류 · 채점 안 함");
  assert.equal(find("compare-error-a"),null);
  assert.match(get("compare-error-b").textContent!,/ValueError/);
  assert.equal(document.querySelector("script"),null);
  await select("compare-preset-b","0");
  assert.equal(find("compare-error-b"),null);
});

test("Compare explains only the selected public pair and keeps labels out of the report", async t=>{
  const {get,click,jobs,type,reports} = await mount(t);
  await type("compare-input-b","8");
  await click("run");
  await act(async()=>jobs[0].resolve([row("2"),row("<img src=outside>")]));
  assert.equal(document.querySelectorAll("mark").length, 2);
  assert.equal(get("compare-expected-a").querySelector("mark")!.dataset.note, "줄바꿈");
  assert.equal(get("compare-output-a").querySelector("mark")!.dataset.note, "출력 끝");
  assert.equal(get("compare-output-a").textContent, "2");
  assert.equal(get("compare-output-b").textContent, "<img src=outside>");
  assert.equal(document.querySelector("img"), null);
  assert.equal(get("compare-output-b").parentElement!.querySelector("mark"), null);
  assert.match(get("difference").textContent!, /첫 차이 1행 2열.*마지막 줄바꿈/);
  await act(async()=>get("compare-output-a").parentElement!.querySelector("button")!.click());
  assert.deepEqual(reports,[{kind:"browser",source:starter,stdin:"1\n",stdout:"2"}]);
  await type("compare-input-b","8\n");
  assert.equal(document.querySelector("mark"), null);
});

test("Long public mismatch points to both characters, respects focus, and clears on edit or error", async t=>{
  const prefix = "😃\n" + "가".repeat(409);
  const output = prefix + "가\n";
  const {get,click,jobs,type,find} = await mount(t,[{...examples[0],output}]);
  await click("examples");
  get("editor-code").focus();
  await click("run");
  await act(async()=>jobs[0].resolve([row(prefix+"!\n")]));
  assert.equal(document.activeElement,get("editor-code"));
  assert.match(get("difference").textContent!, /첫 차이 2행 410열/);
  assert.deepEqual([...get("editor-case").querySelectorAll("mark")].map(m=>m.textContent), ["가","!"]);
  assert.equal(get("editor-case").querySelector('pre[aria-label="예상 출력"]')!.textContent,output);
  await click("first-failure");
  assert.equal(document.activeElement,get("editor-case"));
  await type("editor-code",starter+"\n");
  assert.equal(find("difference"),null);
  assert.equal(document.querySelector("mark"),null);
  await type("editor-code",starter);
  await click("run");
  await act(async()=>jobs[1].resolve([{stdout:"<img>",error:"NameError: a",line:1}]));
  assert.equal(find("difference"),null);
  assert.equal(document.querySelector("mark,img"),null);
  assert.match(get("editor-case").textContent!,/NameError/);
  await click("run");
  await act(async()=>jobs[2].resolve([row(output)]));
  assert.equal(find("editor-first-failure"),null);
  assert.equal(get("editor-case").dataset.state,"pass");
  assert.equal(document.querySelector("mark"),null);
});

test("Compare enforces a separate 4 KiB limit on each input and discards worker results on switching or hiding", async t=>{
  const {get,find,click,type,jobs,blur,render} = await mount(t);
  assert.equal(get("editor-guidance").textContent,"질문하기");
  assert.equal(get("editor-guidance").nextElementSibling?.tagName,"DETAILS");
  await type("compare-input-b","한".repeat(1366));
  assert.equal(get("compare-input-b").getAttribute("aria-invalid"),"true");
  await click("run");
  assert.equal(jobs.length,0);
  await type("compare-input-b","x".repeat(4096));
  await click("run");
  await click("custom");
  assert.ok(jobs[0].signal.aborted);
  await act(async()=>jobs[0].resolve([row("late"),row("late")]));
  assert.equal(find("editor-output"),null);
  await click("compare");
  await click("run");
  await blur();
  assert.ok(jobs[1].signal.aborted);
  await act(async()=>jobs[1].resolve([row("late"),row("late")]));
  await render(true);
  assert.equal(find("editor-guidance"),null);
  await render();
  assert.equal(find("compare-output-a"),null);
  assert.equal(find("compare-output-b"),null);
});
