import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {act, createElement, type ComponentType} from "react";
import {JSDOM} from "jsdom";
import ts from "typescript";
import type {PracticePackage} from "../src/features/student/practicePackage.ts";
import type {PythonRow, runPublicExamples} from "../src/features/student/pythonRunner.ts";
import type {PracticeEditor} from "../src/features/student/PracticeEditor.tsx";

const starter = "x = int(input())\nprint(0)\n";
const lab: PracticePackage = {
  lesson:{id:"assigned",topic:"수업 과제",title:"경계값 연습",starter,
    task:"# 경계값 연습\n\n## 문제\n**정수**를 입력하세요.\n|입력|출력|\n|---|---|\n|31|500|\n<img src='outside'>",
    cases:[{name:"무료",input:"30\n",output:"0\n"},{name:"유료",input:"31\n",output:"500\n"}]},
  notices:[{title:"test",text:"<script>untrusted</script>",url:"https://example.test"}],
  runtime:{version:"3.12.7",pyodide:"0.27.7",worker:"test",assets:{}},
};
const compile = (file:string) => ts.transpileModule(readFileSync(new URL("../src/features/student/"+file, import.meta.url), "utf8"),
  {compilerOptions:{jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,esModuleInterop:true}}).outputText;
const component = compile("PracticeEditor.tsx"), deadlineView = compile("SubmissionDeadline.tsx");
const row = (stdout: string): PythonRow => ({stdout,error:"",line:null});
type Job = {code:string; inputs:string[]; signal:AbortSignal; resolve:(rows:PythonRow[]) => void; reject:(error:Error) => void};
type Renewal = {code:string; password:string; resolve:(error:string|null) => void; reject:(error:Error) => void};

async function withEditor(check:(app: Awaited<ReturnType<typeof mount>>) => Promise<void>) {
  const app = await mount();
  try {await check(app);} finally {await app.dispose();}
}

async function mount() {
  const dom = new JSDOM("<div id='root'></div>", {url:"https://example.test/app/student",pretendToBeVisual:true});
  const {document} = dom.window;
  const originals = new Map<string,PropertyDescriptor|undefined>();
  for (const [key,value] of Object.entries({window:dom.window,document,HTMLElement:dom.window.HTMLElement,
    getComputedStyle:dom.window.getComputedStyle.bind(dom.window),
    navigator:dom.window.navigator,IS_REACT_ACT_ENVIRONMENT:true})) {
    originals.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{value,configurable:true});
  }
  const dialogs = dom.window.HTMLDialogElement.prototype;
  dialogs.showModal = function(){ this.open=true; };
  dialogs.close = function(){ this.open=false; };
  const downloads:string[] = [];
  dom.window.HTMLAnchorElement.prototype.click = function() { downloads.push(this.download); };
  const jobs:Job[] = [], used:string[] = [], drafts:string[] = [];
  const renewals:Renewal[] = [];
  let closed=0;
  const run: typeof runPublicExamples = (runtime,code,inputs,signal) => {
    assert.equal(runtime,lab.runtime);
    return new Promise((resolve,reject)=>jobs.push({code,inputs,signal,resolve,reject}));
  };
  const module = {exports:{}} as {exports:{PracticeEditor:ComponentType<Parameters<typeof PracticeEditor>[0]>}};
  const require = createRequire(new URL("../src/features/student/PracticeEditor.tsx", import.meta.url));
  const deadline = {exports:{}};
  new Function("require","module","exports",deadlineView)((id:string) => id.endsWith(".css") ? {} : require(id),deadline,deadline.exports);
  new Function("require","module","exports",component)((id:string) => id==="./pythonRunner.ts" ? {runPublicExamples:run}
    : id==="./SubmissionDeadline.tsx" ? deadline.exports : id.endsWith(".css") ? {} : require(id),module,module.exports);
  const {createRoot} = await import("react-dom/client");
  const root = createRoot(document.getElementById("root")!);
  const render = async (disabled=false, remainingSeconds=600, dueAt:string|null=null, now=0) => act(async () => root.render(createElement(module.exports.PracticeEditor,
    {lab,title:lab.lesson.title,initialCode:starter,disabled,remainingSeconds,deadline:{dueAt,now},onUse:code=>{used.push(code);},
      onRenew:(password,code)=>new Promise<string|null>((resolve,reject)=>renewals.push({password,code,resolve,reject})),
      onDraft:code=>{drafts.push(code);},onClose:()=>{closed++;}})));
  await render();
  const get = (suffix:string) => {
    const node = document.querySelector<HTMLElement>('[data-testid="practice-editor-'+suffix+'"]');
    assert.ok(node,suffix);
    return node;
  };
  const dialog=document.querySelector("dialog")!;
  const field=get("code") as HTMLTextAreaElement;
  return {render,dialog,field,jobs,used,drafts,downloads,get,renewals,closed:()=>closed,
    click:async (key:string) => act(async () => get(key).click()),
    press:async (text:string) => act(async () => {
      const button=[...document.querySelectorAll("button")].find(b=>b.textContent===text);
      assert.ok(button,text); button.click();
    }),
    input:async (text:string, target = field) => act(async () => {
      Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype,"value")!.set!.call(target,text);
      target.dispatchEvent(new dom.window.Event("input",{bubbles:true}));
    }),
    shortcut:async (target = field, metaKey = false) => act(async () => {
      target.dispatchEvent(new dom.window.KeyboardEvent("keydown",{key:"Enter",ctrlKey:!metaKey,metaKey,bubbles:true,cancelable:true}));
    }),
    blur:async () => act(async () => {dom.window.dispatchEvent(new dom.window.Event("blur"));}),
    async dispose() {
      await act(async()=>root.unmount());
      dom.window.close();
      for (const [key,value] of originals) {
        if (value) Object.defineProperty(globalThis,key,value);
        else Reflect.deleteProperty(globalThis,key);
      }
    },
  };
}

test("Custom input runs one local case without a verdict, draft, export or submission", () =>
  withEditor(async app => {
    await app.click("run");
    await act(async()=>app.jobs[0].resolve([row("0\n"),row("500\n")]));
    assert.match(app.get("results").textContent!,/2 \/ 2 통과/);
    await app.click("custom");
    const stdin = app.get("input") as HTMLTextAreaElement;
    assert.equal(document.activeElement,stdin);
    assert.equal(app.get("custom").getAttribute("aria-pressed"),"true");
    assert.equal(app.get("examples").getAttribute("aria-pressed"),"false");
    assert.equal(stdin.labels?.[0].textContent,"표준 입력");
    assert.equal(app.dialog.querySelector('[data-testid="practice-editor-case"]'),null);
    await app.input("-4 2\n0\n",stdin);
    await app.shortcut(stdin,true);
    const job = app.jobs[1];
    assert.deepEqual(job.inputs,["-4 2\n0\n"]);
    assert.equal(job.code,starter);
    assert.ok(stdin.readOnly);
    assert.ok((app.get("use") as HTMLButtonElement).disabled);
    await act(async()=>job.resolve([row("<script>unsafe()</script>\n")]));
    assert.equal(app.get("output").textContent,"<script>unsafe()</script>\n");
    assert.equal(app.dialog.querySelector("script"),null);
    assert.equal(app.get("results").textContent,"실행 완료 · 채점 안 함");
    assert.doesNotMatch(app.dialog.textContent!,/통과|예상 출력/);
    assert.deepEqual(app.drafts,[]);
    assert.deepEqual(app.downloads,[]);
    assert.deepEqual(app.used,[]);
    assert.equal(window.sessionStorage.length + window.localStorage.length,0);
    await app.input("99",stdin);
    assert.equal(app.dialog.querySelector('[data-testid="practice-editor-output"]'),null);
    await app.click("run");
    await act(async()=>app.jobs[2].resolve([row("0\n")]));
    await app.input("print(42)\n");
    assert.equal(app.dialog.querySelector('[data-testid="practice-editor-output"]'),null);
    assert.deepEqual(app.drafts,["print(42)\n"]);
    await app.click("use");
    assert.deepEqual(app.used,["print(42)\n"]);
  }));

test("The 4 KiB input limit includes non-ASCII bytes and leaves public examples and submission independent", () =>
  withEditor(async app => {
    await app.click("custom");
    const stdin = app.get("input") as HTMLTextAreaElement;
    const max = "가".repeat(1365)+"\n";
    await app.input(max+"x",stdin);
    assert.equal(stdin.getAttribute("aria-invalid"),"true");
    assert.ok((app.get("run") as HTMLButtonElement).disabled);
    assert.ok(!(app.get("use") as HTMLButtonElement).disabled);
    assert.match(app.dialog.querySelector("[role=alert]")!.textContent!,/4 KiB/);
    await app.shortcut(stdin);
    await app.shortcut();
    assert.equal(app.jobs.length,0);
    await app.input(max,stdin);
    assert.equal(stdin.getAttribute("aria-invalid"),"false");
    await app.shortcut(stdin);
    assert.deepEqual(app.jobs[0].inputs,[max]);
    await app.click("examples");
    assert.ok(app.jobs[0].signal.aborted);
    await app.click("run");
    assert.deepEqual(app.jobs[1].inputs,["30\n","31\n"]);
    await act(async()=>app.jobs[0].resolve([row("old-output")]));
    assert.doesNotMatch(app.dialog.textContent!,/old-output/);
    await act(async()=>app.jobs[1].resolve([row("0\n"),row("500\n")]));
    assert.match(app.get("results").textContent!,/2 \/ 2 통과/);
    await app.click("custom");
    assert.doesNotMatch(app.dialog.textContent!,/통과|old-output/);
  }));

test("Empty direct stdin, error line navigation, stop and blur do not leak old output", () =>
  withEditor(async app => {
    await app.click("custom");
    await app.click("run");
    assert.deepEqual(app.jobs[0].inputs,[""]);
    await act(async()=>app.jobs[0].resolve([{stdout:"",error:"EOFError: no input",line:1}]));
    assert.match(app.dialog.textContent!,/input\(\) 호출/);
    assert.equal(app.get("results").textContent,"실행 오류");
    await app.press("main.py 1행 보기");
    assert.equal(document.activeElement,app.field);
    assert.equal(app.field.selectionStart,0);
    assert.equal(app.field.selectionEnd,starter.indexOf("\n"));
    await app.click("run");
    await app.click("stop");
    assert.ok(app.jobs[1].signal.aborted);
    await app.click("run");
    await app.blur();
    assert.ok(app.jobs[2].signal.aborted);
    await act(async()=>{for(const job of app.jobs.slice(1)) job.resolve([row("late result")]);});
    assert.doesNotMatch(app.dialog.textContent!,/late result|EOFError|통과/);
    assert.deepEqual(app.used,[]);
  }));

test("Practice editor opens inert text, runs only public inputs, invalidates edited results and hands off only on request", () =>
  withEditor(async app => {
    assert.equal(app.dialog.open,true);
    assert.match(app.dialog.textContent!, /공용 PC에서는 실습을 닫은 뒤 포털에서 로그아웃/);
    assert.equal(app.field.value,starter);
    assert.equal(app.jobs.length,0);
    assert.equal(app.dialog.querySelector("img,script,a"),null);
    assert.equal(app.dialog.querySelector("table td")?.textContent,"31");
    await app.shortcut();
    assert.equal(app.jobs.length,1);
    assert.deepEqual(app.jobs[0].inputs,["30\n","31\n"]);
    assert.equal(app.jobs[0].code,starter);
    assert.ok(app.field.readOnly);
    await act(async()=>app.jobs[0].resolve([row("0\r\n"),row("500")]));
    assert.match(app.get("results").textContent!,/1 \/ 2 통과/);
    assert.match(app.dialog.textContent!,/마지막 줄바꿈/);
    const fixed="print(500 if int(input()) > 30 else 0)\n";
    await app.input(fixed);
    assert.deepEqual(app.drafts,[fixed]);
    assert.doesNotMatch(app.dialog.textContent!,/마지막 줄바꿈|1 \/ 2 통과/);
    await app.click("run");
    await act(async()=>app.jobs[1].resolve([row("0\n"),row("500\n")]));
    assert.match(app.get("results").textContent!,/2 \/ 2 통과/);
    assert.deepEqual(app.used,[]);
    await app.click("use");
    assert.deepEqual(app.used,[fixed]);
    assert.equal(window.localStorage.length+window.sessionStorage.length,0);
  }));

test("Stop, blur and session revalidation drop stale workers without losing the current draft", () =>
  withEditor(async app => {
    await app.input("print('수정')");
    await app.click("run");
    await app.click("stop");
    assert.ok(app.jobs[0].signal.aborted);
    await app.click("run");
    await act(async()=>app.jobs[0].resolve([row("0\n"),row("500\n")]));
    assert.doesNotMatch(app.get("results").textContent!,/통과/);
    await app.blur();
    assert.ok(app.jobs[1].signal.aborted);
    assert.equal(app.dialog.open,false);
    await app.render(true);
    await app.render();
    assert.equal(app.closed(),0);
    assert.equal(app.dialog.open,true);
    assert.equal(app.field.value,"print('수정')");
    await app.click("run");
    await act(async()=>app.jobs[2].resolve([{...row(""),error:"NameError: <img src=x>",line:1},row("500\n")]));
    assert.match(app.dialog.textContent!,/철자/);
    assert.equal(app.dialog.querySelector("img"),null);
    await app.click("run");
    await act(async()=>app.jobs[3].reject(new Error("실행 제한 시간")));
    assert.match(app.dialog.textContent!,/실행 제한 시간/);
    await app.click("run");
    await app.click("close");
    assert.ok(app.jobs[4].signal.aborted);
    assert.equal(app.closed(),1);
    assert.deepEqual(app.used,[]);
  }));

test("Shared PC download and destructive reset require separate confirmation. Large UTF-8 drafts are never truncated", () =>
  withEditor(async app => {
    await app.click("save");
    assert.match(app.dialog.textContent!,/공용 PC/);
    await app.press("취소");
    assert.deepEqual(app.downloads,[]);
    await app.click("save");
    await app.press("파일 저장");
    assert.deepEqual(app.downloads,["main.py"]);
    const text="가".repeat(11000);
    await app.input(text);
    assert.equal(app.field.value,text);
    await app.click("run"); await app.click("use");
    assert.deepEqual(app.jobs,[]);
    assert.deepEqual(app.used,[]);
    await app.press("시작 코드로");
    await app.press("취소");
    assert.equal(app.field.value,text);
    await app.press("시작 코드로");
    await app.press("시작 코드로 바꾸기");
    assert.equal(app.field.value,starter);
    assert.equal(app.drafts.at(-1),starter);
  }));

test("The submission clock shows exact KST separately, announces urgency once and keeps the editor focused", () =>
  withEditor(async app => {
    const due = "2026-12-17T04:50:03+00:00";
    const end = Date.parse(due);
    const clock = app.get("deadline");
    assert.match(clock.textContent!,/제출 마감 미설정/);
    assert.equal(clock.querySelector("time, [role=timer]"), null);
    app.field.focus();
    await app.render(false,1800,due,end-120001);
    assert.match(clock.textContent!, /13:50:03 KST.*2분 01초 남음/);
    assert.equal(clock.querySelector("time")?.dateTime, due);
    assert.equal(clock.querySelector("[role=timer]")?.getAttribute("aria-live"), "off");
    const message=clock.querySelector("[role=status]")!;
    assert.equal(message.textContent, "");
    await app.render(false,1799,due,end-120000);
    assert.match(message.textContent!, /제출 전 확인하기.*공식 제출/);
    const urgent=message.firstChild;
    await app.render(false,1798,due,end-1);
    assert.match(clock.textContent!, /0분 01초 남음/);
    assert.equal(message.firstChild,urgent);
    assert.match(app.get("time").textContent!, /로그인.*29분 58초/);
    await app.render(false,1798,due,end-90_000_000);
    assert.match(clock.textContent!, /1일 1시간 남음/);
    assert.equal(message.textContent, "");
    assert.equal(document.activeElement,app.field);
    assert.deepEqual([app.used,app.renewals,app.downloads],[[],[],[]]);
  }));

test("The timer stays visible. Warning and renewal never interrupt typing, run code or save a file", () =>
  withEditor(async app => {
    const timer=app.get("time");
    assert.equal(timer.getAttribute("role"),"timer");
    assert.equal(timer.getAttribute("aria-live"),"off");
    assert.match(timer.textContent!,/10분 00초/);
    app.field.focus();
    await app.render(false,181);
    assert.equal(app.dialog.querySelector('[data-testid="practice-editor-renew"]'),null);
    await app.render(false,180);
    assert.match(app.get("renew").textContent!,/로그인 연장/);
    assert.equal(app.dialog.querySelector("form"),null);
    await app.render(false,121);
    assert.equal(app.dialog.querySelector("[role=alert]"),null);
    await app.render(false,120);
    const alert=app.dialog.querySelector("[role=alert]")!;
    assert.match(alert.textContent!,/로그인 종료.*main.py/);
    await app.render(false,119);
    assert.equal(app.dialog.querySelector("[role=alert]"),alert);
    assert.match(timer.textContent!,/1분 59초/);
    assert.equal(document.activeElement,app.field);
    assert.deepEqual(app.renewals,[]);
    assert.deepEqual(app.downloads,[]);
    await app.click("run");
    assert.equal((app.get("renew") as HTMLButtonElement).disabled,true);
    await app.render(false,97);
    assert.ok(!app.jobs[0].signal.aborted);
    await app.click("stop");
    assert.ok(app.jobs[0].signal.aborted);
    await app.click("save");
    assert.deepEqual(app.downloads,[]);
    await app.press("파일 저장");
    assert.deepEqual(app.downloads,["main.py"]);
    assert.deepEqual(app.used,[]);
  }));

test("Explicit renewal keeps the draft on error, wipes each password and prevents concurrent actions", () =>
  withEditor(async app => {
    const code="print('남길 코드')";
    await app.input(code);
    await app.render(false,104);
    await app.click("renew");
    const password=app.get("password") as HTMLInputElement;
    assert.equal(document.activeElement,password);
    assert.equal(password.type,"password");
    assert.equal(password.autocomplete,"off");
    assert.equal(password.name,"");
    password.value="test password";
    await app.render(false,103);
    assert.equal(password.value,"test password");
    await act(async()=>{
      app.get("renew-submit").click();
      assert.equal(password.value,"");
      password.value="duplicate";
      app.get("renew-submit").click();
    });
    assert.equal(password.value,"");
    assert.equal(app.renewals.length,1);
    assert.equal(app.renewals[0].password,"test password");
    assert.equal(app.renewals[0].code,code);
    assert.equal(app.field.readOnly,true);
    for (const key of ["close","renew","renew-submit","renew-cancel","run","use","save"]) {
      assert.ok((app.get(key) as HTMLButtonElement).disabled,key);
    }
    await app.shortcut();
    assert.deepEqual(app.jobs,[]);
    await act(async()=>app.renewals[0].resolve("다시 입력해 주세요."));
    assert.match(app.dialog.textContent!,/다시 입력해 주세요/);
    assert.equal(document.activeElement,password);
    assert.equal(app.field.value,code);
    assert.equal(password.value,"");
    password.value="next";
    await app.click("renew-submit");
    await act(async()=>app.renewals[1].reject(new Error("SENSITIVE")));
    assert.doesNotMatch(app.dialog.textContent!,/SENSITIVE/);
    assert.equal(password.value,"");
    password.value="final";
    await app.click("renew-submit");
    await act(async()=>app.renewals[2].resolve(null));
    await app.render(false,600);
    assert.equal(app.dialog.querySelector("input"),null);
    assert.equal(password.value,"");
    assert.equal(app.field.value,code);
    assert.equal(window.localStorage.length+window.sessionStorage.length,0);
    assert.deepEqual(app.downloads,[]);
    assert.deepEqual(app.used,[]);
    assert.equal(app.closed(),0);
  }));

test("Cancel, leaving the form, blur, disabled, hidden and expiry clear passwords without submitting", () =>
  withEditor(async app=>{
    for (const event of ["renew-cancel","escape","field","blur","disabled","visibility","expired"]) {
      await app.render(false,119);
      await app.click("renew");
      const password=app.get("password") as HTMLInputElement;
      password.value="sensitive";
      switch (event) {
        case "escape":
          await act(async()=>{
            password.dispatchEvent(new window.KeyboardEvent("keydown",{key:"Escape",bubbles:true,cancelable:true}));
          });
          assert.equal(app.dialog.open,true);
          assert.equal(app.closed(),0);
          break;
        case "field":
          await act(async()=>app.field.focus());
          assert.equal(password.value,"");
          await app.click("renew-cancel"); break;
        case "blur": await app.blur(); break;
        case "disabled": await app.render(true,115); break;
        case "visibility": await act(async()=>{document.dispatchEvent(new window.Event("visibilitychange"));}); break;
        case "expired": await app.render(false,0); break;
        default: await app.click(event);
      }
      assert.equal(password.value,"",event);
      assert.equal(app.dialog.querySelector("input"),null);
      if (event==="blur" || event==="visibility" || event==="expired" || event==="disabled") {
        assert.equal(app.dialog.open,false);
        await app.render(true,115);
      }
    }
    assert.deepEqual(app.renewals,[]);
    assert.deepEqual(app.used,[]);
    assert.deepEqual(app.downloads,[]);
  }));
