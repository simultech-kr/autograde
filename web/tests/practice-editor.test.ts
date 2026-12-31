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
const draftView = compile("PracticeDraftPanel.tsx");
const maintenanceView = compile("../../components/MaintenanceNotice.tsx");
const row = (stdout: string): PythonRow => ({stdout,error:"",line:null});
type Job = {code:string; inputs:string[]; signal:AbortSignal; resolve:(rows:PythonRow[]) => void; reject:(error:Error) => void};
type Renewal = {code:string; password:string; resolve:(error:string|null) => void; reject:(error:Error) => void};

async function withEditor(check:(app: Awaited<ReturnType<typeof mount>>) => Promise<void>, google=false) {
  const app = await mount(google);
  try {await check(app);} finally {await app.dispose();}
}

async function mount(google=false) {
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
  const panel = {exports:{}};
  const maintenance = {exports:{}} as {exports:typeof import("../src/components/MaintenanceNotice.tsx")};
  new Function("require","module","exports",maintenanceView)(require,maintenance,maintenance.exports);
  new Function("require","module","exports",draftView)((id:string) => id.endsWith(".css") ? {} : require(id),panel,panel.exports);
  new Function("require","module","exports",component)((id:string) => id==="./pythonRunner.ts" ? {runPublicExamples:run}
    : id==="./PracticeDraftPanel.tsx" ? panel.exports
    : id==="../../components/MaintenanceNotice.tsx" ? maintenance.exports
    : id==="./SubmissionDeadline.tsx" ? deadline.exports : id.endsWith(".css") ? {} : require(id),module,module.exports);
  const {createRoot} = await import("react-dom/client");
  const root = createRoot(document.getElementById("root")!);
  const render = async (disabled=false, remainingSeconds=600, dueAt:string|null=null, now=0,
                        remote?:Parameters<typeof PracticeEditor>[0]["remote"], maintenanceDue=false) =>
      act(async () => root.render(createElement(maintenance.exports.MaintenanceContext.Provider,
    {value:maintenanceDue ? {heading:"오늘 23:00", message:"접수 내역 확인", urgent:true} : null}, createElement(module.exports.PracticeEditor,
    {lab,title:lab.lesson.title,initialCode:starter,disabled,remainingSeconds,deadline:{dueAt,now},remote,onUse:code=>{used.push(code);},
      googleRenewal:google ? {now,begin:()=>{}} : undefined,
      onRenew:(password,code)=>new Promise<string|null>((resolve,reject)=>renewals.push({password,code,resolve,reject})),
      onDraft:code=>{drafts.push(code);},onClose:()=>{closed++;}}))));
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

for (const scenario of ["latest", "version", "session", "blur", "long", "twice", "timeout", "manual"] as const) {
  test("Practice draft 429 recovery · " + scenario, async t => withEditor(async app => {
    t.mock.timers.enable({apis:["setTimeout","Date"],now:Date.UTC(2026,11,22)});
    t.mock.method(Math,"random",() => .5);
    t.mock.method(document,"hasFocus",() => true);
    const tick = (ms:number) => act(async () => {t.mock.timers.tick(ms);});
    const remote = {student:"s1",course:"py",assignment:"a",csrf:"test",revision:"1".repeat(64),
      head:null,onDenied:() => assert.fail(),onUpdate:() => {}};
    const first = {version:"a".repeat(32),saved_at:"2026-12-22T18:45:09.000001Z"};
    const second = {...first,version:"b".repeat(32)};
    const requests:URLSearchParams[]=[];
    t.mock.method(globalThis,"fetch",async (path:string,options:RequestInit) => {
      assert.equal(path,"/student/api/course/py/assignments/a/practice-draft");
      requests.push(new URLSearchParams(String(options.body)));
      if (requests.length === 3 || (scenario === "twice" && requests.length === 4)) {
        if (scenario === "timeout") throw new Error("lost response");
        return new Response("busy",{status:429,headers:{"Retry-After":scenario === "long" ? "60" : "4"}});
      }
      const head = requests.length===1 ? null : requests.length===2 || scenario==="manual" ? first : second;
      return Response.json({ok:true,result:{schema_version:1,student_key:"s1",course_key:"py",assignment_id:"a",
        revision:remote.revision,practice_draft:head}});
    });
    const click = (name:string) => act(async () => {
      const button = document.querySelector<HTMLButtonElement>('[data-testid="practice-'+name+'"]');
      assert.ok(button,name); button.click();
    });
    const status = () => document.querySelector('[data-testid="practice-autosave-status"]')!.textContent!;
    const edited = "print(42)\n";
    await app.render(false,600,null,0,remote);
    await click("draft-open"); await click("autosave-enable");
    assert.match(status(),/자동 저장 켜짐/);
    await app.input(edited);
    if (scenario === "manual") {
      await click("draft-open"); await click("draft-close"); await click("draft-open");
      assert.match(document.querySelector('[data-testid="practice-draft-error"]')!.textContent!,/요청이 많아/);
      await tick(4249); await click("draft-refresh");
      assert.equal(requests.length,3);
      await tick(1); await click("draft-refresh");
      assert.deepEqual(requests.map(post => post.get("action")),["status","save","status","status"]);
      assert.equal(app.field.value,edited);
      return;
    }
    await tick(2000);
    assert.equal(requests.length,3);
    assert.equal(requests[2].get("version"),first.version);
    if (scenario === "timeout" || scenario === "long") {
      assert.match(status(),/자동 저장 중지/);
    } else {
      assert.match(status(),/다시 시도/);
      if (scenario === "latest") await app.input("print(99)\n");
      if (scenario === "blur") await app.blur();
      if (scenario === "session") await app.render(false,600,null,0,{...remote,csrf:"new"});
      if (scenario === "version") await app.render(false,600,null,0,{...remote,head:second});
      await tick(4249); assert.equal(requests.length,3); await tick(1);
      if (scenario === "latest" || scenario === "twice") {
        assert.equal(requests[3].get("version"),first.version);
        assert.equal(Buffer.from(requests[3].get("source")!,"base64url").toString(),app.field.value);
        assert.match(status(),scenario === "twice" ? /자동 저장 중지/ : /자동 저장 켜짐/);
      } else if (scenario === "version") assert.match(status(),/다른 창/);
    }
    await tick(125000);
    assert.equal(requests.length,scenario==="latest" || scenario==="twice" ? 4 : 3);
    assert.equal(app.field.value,scenario==="latest" ? "print(99)\n" : edited);
    assert.equal(window.sessionStorage.length + window.localStorage.length,0);
  }));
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

test("Save shortcuts confirm main.py, keep the code and restore focus without starting a submission", () =>
  withEditor(async app => {
    const win = app.field.ownerDocument.defaultView!;
    async function press(options:KeyboardEventInit = {}, el:HTMLElement = app.field) {
      const event = new win.KeyboardEvent("keydown", {
        key:"s", ctrlKey:true, bubbles:true, cancelable:true, ...options
      });
      await act(async()=>{ el.dispatchEvent(event); });
      return event.defaultPrevented;
    }
    const status = () => app.dialog.querySelector('[data-testid="practice-save-status"]');
    const focus = () => document.activeElement;
    const code = "print('내 코드')\n";
    await app.input(code);
    app.field.focus();
    app.field.setSelectionRange(2,5);
    assert.equal(app.get("save").getAttribute("aria-keyshortcuts"),"Control+S Meta+S");
    assert.equal(await press({shiftKey:true}),false);
    assert.equal(await press({altKey:true}),false);
    assert.equal(await press({repeat:true}),true);
    assert.equal(await press({isComposing:true}),true);
    assert.equal(app.dialog.querySelector("[role=alert]"),null);
    assert.equal(await press(),true);
    assert.match(app.dialog.querySelector("[role=alert]")!.textContent!,/공식 제출.*공용 PC/);
    assert.equal(focus()?.textContent,"취소");
    assert.equal(await press({},focus() as HTMLElement),true);
    await app.press("취소");
    assert.equal(focus(),app.field);
    assert.deepEqual([app.field.selectionStart,app.field.selectionEnd],[2,5]);
    assert.deepEqual(app.downloads,[]);
    assert.equal(status(),null);
    assert.equal(await press({ctrlKey:false,metaKey:true,key:"ㄴ",code:"KeyS"}),true);
    await app.press("파일 저장");
    assert.equal(focus(),app.field);
    assert.equal(app.field.value,code);
    assert.deepEqual(app.downloads,["main.py"]);
    assert.match(status()!.textContent!,/다운로드.*공식 제출.*선택한 파일로 실습/);
    await app.input(code+"# 이후 수정");
    assert.equal(status(),null);
    await app.click("custom");
    assert.equal(await press({},app.get("input")),true);
    assert.equal(app.dialog.querySelector("[role=alert]"),null);
    await app.click("run");
    assert.equal(await press(),true);
    assert.equal(app.dialog.querySelector("[role=alert]"),null);
    await app.click("stop");
    await app.input("");
    assert.equal(await press(),true);
    assert.ok((app.get("save") as HTMLButtonElement).disabled);
    assert.deepEqual(app.downloads,["main.py"]);
    assert.deepEqual(app.used,[]);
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
    await app.render(false,391);
    assert.equal(app.dialog.querySelector('[data-testid="practice-editor-renew"]'),null);
    await app.render(false,390);
    assert.match(app.get("renew").textContent!,/로그인 연장/);
    assert.match(app.dialog.textContent!,/제출 전에 로그인을 연장/);
    assert.equal(document.activeElement,app.field);
    assert.equal(app.dialog.querySelector("form"),null);
    await app.render(false,121);
    assert.equal(app.dialog.querySelector("[role=alert]"),null);
    await app.render(false,120);
    const alert=app.dialog.querySelector("[role=alert]")!;
    assert.match(alert.textContent!,/로그인 종료.*main.py/);
    assert.doesNotMatch(app.dialog.textContent!,/제출 전에 로그인을 연장/);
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

test("Google keeps the server's three-minute window and never asks for the portal password", () =>
  withEditor(async app => {
    const link = () => app.dialog.querySelector('[data-testid="practice-google-start"]');
    for (const left of [390,181]) {
      await app.render(false,left);
      assert.equal(link(),null);
      assert.doesNotMatch(app.dialog.textContent!,/제출 전에 로그인을 연장/);
    }
    await app.render(false,180);
    assert.ok(link());
    assert.equal(app.dialog.querySelector('[data-testid="practice-editor-renew"]'),null);
    assert.deepEqual(app.renewals,[]);
  },true));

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

test("a live maintenance notice reaches an open editor without moving focus, changing drafts or submitting", async () => {
  await withEditor(async app => {
    app.field.focus();
    await app.input("print(123)");
    await app.render(false,600,null,0,undefined,true);
    const banner = app.dialog.querySelector('[data-maintenance="student"]');
    assert.match(banner?.textContent ?? "", /23:00.*접수 내역/);
    assert.equal(document.activeElement,app.field);
    assert.equal(app.field.value,"print(123)");
    await app.render();
    assert.equal(app.dialog.querySelector("[data-maintenance]"),null);
    assert.equal(app.field.value,"print(123)");
    assert.equal(app.used.length + app.jobs.length,0);
  });
});
