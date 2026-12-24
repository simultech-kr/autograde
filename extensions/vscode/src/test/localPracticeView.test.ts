import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import * as path from "node:path";
import test, { type TestContext } from "node:test";
import { runInNewContext } from "node:vm";
import { writeWorkspaceMarker } from "../bundle";
import { normalizeAssignments } from "../helpers";
import type { LocalPracticeInput, LocalPracticeResult } from "../localPractice";
import type { NativeTaskRunner } from "../nativePractice";
import type { PracticeScope } from "../localPracticeView";

interface Document {uri:{scheme:string;authority:string;fsPath:string};isDirty:boolean;getText():string}
let trusted = true, html = "", closed = false, visible = true;
let visibility: (() => void) | undefined;
let handler: ((value: unknown) => Promise<void>) | undefined;
const documents: Document[] = [];
const stub = {
  workspace: {get isTrusted() { return trusted; }, textDocuments: documents}, ViewColumn: {One:1},
  window: {activeTextEditor: undefined, createWebviewPanel() {
    let dispose: (() => void) | undefined;
    closed = false; visible = true;
    return {get visible() {return visible;}, reveal() {visible = true; visibility?.();},
      onDidChangeViewState(fn: () => void) {visibility = fn;},
      dispose() {closed = true; html = ""; dispose?.();},
      onDidDispose(fn: () => void) { dispose = fn; },
      webview: {get html() {return html;}, set html(value: string) {html = value;},
        onDidReceiveMessage(fn: typeof handler) {handler = fn;}}};
  }},
};
interface Loader {_load(name:string,parent:unknown,main:boolean):unknown}
const loader = require("node:module") as Loader, original = loader._load;
loader._load = function(name, parent, main) {return name === "vscode" ? stub : original.call(this, name, parent, main);};
const {LocalPracticeView} = require("../localPracticeView") as typeof import("../localPracticeView");
loader._load = original;

async function fixture(t: TestContext, pinned = true, real = false, baseUrl = "https://school.test", executeNativeTask?: NativeTaskRunner) {
  const base = await mkdtemp(path.join(tmpdir(), "practice-view-"));
  const root = path.join(base, "assignment");
  await mkdir(root);
  await writeWorkspaceMarker(root, {schemaVersion:1, serviceBaseUrl:baseUrl, assignmentId:"a"});
  const state = {scope: {baseUrl,assignmentId:"a",generation:1,scheme:"file",authority:"",rootPath:root,
    environmentPackage:pinned ? "python-3.12" : undefined} as PracticeScope | undefined};
  trusted = true; documents.length = 0;
  const requests: LocalPracticeInput[] = [];
  const view = new LocalPracticeView({currentScope:()=>state.scope, validateRoot:async () => {}, executeNativeTask,
    run:real ? undefined : async (input):Promise<LocalPracticeResult> => {
      requests.push(input);
      return {status:"completed",stdout:"<script>data</script>\n",stderr:"",exitCode:0};
    }});
  t.after(async () => {view.dispose(); documents.length = 0; await rm(base, {recursive:true,force:true});});
  return {view, state, root, base, requests};
}
function dirty(file: string, content: string): Document {
  return {uri:{scheme:"file",authority:"",fsPath:file}, isDirty:true, getText:()=>content};
}
function nonce() {return /<script nonce="([^"]+)"/.exec(html)?.[1];}

test("local action uses live buffers and project modules without saving, fetching, or recording grades", async t => {
  const {view,root,base,requests} = await fixture(t);
  const main = path.join(root, "main.py");
  await writeFile(main, "saved");
  await mkdir(path.join(root, "lib"));
  await writeFile(path.join(root, "lib", "helper.py"), "helper");
  await mkdir(path.join(root, "other"));
  await writeWorkspaceMarker(path.join(root, "other"), {schemaVersion:1,serviceBaseUrl:"https://school.test",assignmentId:"b"});
  await writeFile(path.join(root,"other","student.py"), "another project");
  documents.push(dirty(main, "edited"), dirty(path.join(base, "private.py"), "outside"), {...dirty(main,"other authority"), uri:{scheme:"vscode-remote",authority:"elsewhere",fsPath:main}});
  const savedFetch = globalThis.fetch;
  let fetches = 0;
  globalThis.fetch = async () => {fetches++; throw new Error("unexpected network call");};
  try {
    await view.show();
    assert.equal(requests.length, 0);
    assert.match(html,/먼저 값을 입력/);
    assert.match(html,/main\.py<\/code> 한 파일만 채점/);
    assert.doesNotMatch(html,/다시 실행|실행 오류|표준오류/);
    await handler?.({action:"run",entry:"main.py",stdin:"",nonce:nonce()});
    assert.equal(requests.length, 1);
    assert.deepEqual(requests[0], {entrypoint:"main.py", files:[{path:"lib/helper.py",content:"helper"},{path:"main.py",content:"edited"}],stdin:""});
    assert.equal(await readFile(main, "utf8"), "saved");
    assert.match(html,/실행 완료/);
    assert.match(html,/&lt;script&gt;data&lt;\/script&gt;/);
    assert.doesNotMatch(html,/접수번호|이번 제출 점수/);
    await handler?.({action:"run",entry:"main.py",stdin:"21\n",nonce:nonce()});
    assert.equal(requests.length,2); assert.equal(requests[1]?.stdin,"21\n");
    await handler?.({action:"run",entry:"../private.py",stdin:"",nonce:nonce()});
    await handler?.({action:"run",entry:"main.py",stdin:"",nonce:"previous"});
    assert.equal(requests.length,2); assert.equal(fetches,0);
  } finally { globalThis.fetch = savedFetch; }
});

test("trust, changed assignment or invalid marker prevent a local run and release private panel contents", async t => {
  const {view,root,state,requests} = await fixture(t);
  await writeFile(path.join(root, "main.py"), "print('hi')");
  trusted = false; await assert.rejects(view.show(), /신뢰/); assert.equal(requests.length,0);
  trusted = true;
  await view.show();
  await handler?.({action:"run",entry:"main.py",stdin:"private",nonce:nonce()});
  assert.equal(requests.length,1);
  const old = state.scope!;
  state.scope = {...old,generation:2}; view.reconcile(); assert.ok(closed); assert.equal(html,"");
  state.scope = {...old,assignmentId:"other"}; await view.show();
  assert.equal(requests.length,1); assert.match(html,/과제가 다릅니다/); assert.doesNotMatch(html,/private/);
});

test("unpinned Python runs locally and ambiguous projects request an entry before execution", async t => {
  const {view,root,requests} = await fixture(t,false);
  await writeFile(path.join(root,"one.py"), "a");
  await writeFile(path.join(root,"two.py"), "b");
  await view.show(); assert.equal(requests.length,0); assert.match(html,/실행할 Python 파일을 선택/);
  await handler?.({action:"run",entry:"two.py",stdin:"",nonce:nonce()});
  assert.equal(requests[0]?.entrypoint,"two.py");
});

test("a native-only assignment requires a separate user action for host execution", async t => {
  const {view,root,requests} = await fixture(t,false);
  await writeFile(path.join(root,"main.cpp"), "int main() {}");
  await view.show(); assert.equal(requests.length,0); assert.match(html,/터미널에서 컴파일·실행/); assert.match(html,/현재 사용자 계정 권한/);
  assert.doesNotMatch(html,/서버 실습|서버 실행/);
});

test("selecting a Python file that was removed never substitutes an unrelated main.py", async t => {
  const {view,root,requests} = await fixture(t);
  await writeFile(path.join(root,"main.py"), "print('wrong program')");
  const chosen = path.join(root,"choice.py");
  await writeFile(chosen, "print('chosen')");
  await view.show();
  await rm(chosen);
  await handler?.({action:"run",entry:"choice.py",stdin:"",nonce:nonce()});
  assert.match(html,/선택한 Python 파일이 사라졌습니다/);
  assert.doesNotMatch(html,/choice\.py/);
  assert.equal(requests.length,0);
  await handler?.({action:"run",entry:"main.py",stdin:"",nonce:nonce()});
  assert.equal(requests[0]?.entrypoint,"main.py");
});

test("draft input survives switching tabs within a session, never another session or a stale document", async t => {
  const {view,state,root,requests} = await fixture(t);
  await writeFile(path.join(root,"main.py"), "print(input())");
  await writeFile(path.join(root,"second.py"), "print(input())");
  await view.show();
  const first = nonce();
  const draft = {action:"draft",entry:"second.py",stdin:"\nprivate</textarea><script>",nonce:first};
  await handler?.(draft);
  visible = false; visibility?.();
  assert.equal(html, "");
  await handler?.({...draft, action:"run"});
  visible = true; visibility?.();
  assert.notEqual(nonce(),first);
  assert.match(html,/option selected>second\.py/);
  assert.match(html,/\n\nprivate&lt;\/textarea&gt;&lt;script&gt;<\/textarea>/);
  assert.doesNotMatch(html,/private<\/textarea>|setState|localStorage|sessionStorage/);
  await handler?.({...draft, action:"run"});
  await view.show();
  assert.match(html,/private&lt;/);
  assert.equal(requests.length,0);
  const priorHandler = handler;
  state.scope = {...state.scope!,generation:2};
  view.reconcile();
  assert.ok(closed);
  await view.show();
  assert.doesNotMatch(html,/private|option selected>second\.py/);
  await priorHandler?.({...draft,action:"run",nonce:nonce()});
  assert.equal(requests.length,0);
});

test("webview validates multibyte input before dispatch and hides stale results", async t => {
  const {view,root,requests} = await fixture(t);
  await writeFile(path.join(root,"main.py"), "print(input())");
  await view.show();
  const events = new Map<string, () => void>();
  const fields = Object.fromEntries(["stdin","run","entry","bytes","problem","status","result"].map(id => [id,{
    value:id === "entry" ? "main.py" : "", textContent:"", hidden:false, disabled:false, invalid:"",
    setAttribute(name:string, value:string) {if (name === "aria-invalid") this.invalid=value;},
    addEventListener(name:string, fn:() => void) {events.set(id+"."+name, fn);},
  }]));
  const posted: {action:string;stdin:string}[] = [];
  const source = /<script nonce="[^"]+">([\s\S]+?)<\/script>/.exec(html)![1]!;
  runInNewContext(source,{TextEncoder,document:{getElementById:(id:string)=>fields[id]},
    acquireVsCodeApi:()=>({postMessage:(value:typeof posted[number])=>posted.push(value)})},{timeout:1000});
  for (const [stdin,message] of [["한".repeat(21846),/64 KiB/], ["A\0B",/NUL/]] as const) {
    fields.stdin!.value=stdin;
    events.get("stdin.input")!();
    assert.equal(fields.stdin!.invalid,"true");
    assert.ok(fields.run!.disabled && fields.result!.hidden && !fields.problem!.hidden);
    assert.match(fields.problem!.textContent,message);
    events.get("run.click")!();
    assert.equal(posted.length,0);
    await handler?.({action:"run",entry:"main.py",stdin,nonce:nonce()});
    assert.equal(requests.length,0);
    assert.match(html,message);
  }
  fields.stdin!.value="가\n나";
  events.get("stdin.input")!();
  assert.equal(fields.stdin!.invalid,"false");
  assert.match(fields.bytes!.textContent,/^7 /);
  assert.ok(!fields.run!.disabled && fields.problem!.hidden);
  assert.deepEqual(posted.map(message=>message.action),["draft"]);
  events.get("run.click")!();
  assert.equal(posted[1]?.action,"run");
  assert.equal(posted[1]?.stdin,"가\n나");
});

test("selecting a public example fills escaped fields but only the run button executes, and edits clear the comparison", async t => {
  const {view,root,state,requests} = await fixture(t);
  const sample = {title:'"><script>oops</script>',input:'\nA"</textarea><script>\n',output:"<script>data</script>\n"};
  state.scope = {...state.scope!,practiceExamples:[sample]};
  await writeFile(path.join(root,"main.py"),"print(input())");
  await view.show();
  assert.match(html,/id="practice-example"/);
  assert.match(html,/data-input="\nA&quot;&lt;\/textarea&gt;&lt;script&gt;\n"/);
  assert.match(html,/&lt;script&gt;oops&lt;\/script&gt;/);
  assert.doesNotMatch(html,/<script>|id="comparison"|localStorage|sessionStorage|setState/);
  const events = new Map<string, () => void>();
  const fields = Object.fromEntries(["stdin","run","entry","bytes","problem","status","result","practice-example","expected-output","expected","comparison"].map(id => [id,{
    value:id === "entry" ? "main.py" : "", textContent:"", hidden:false, disabled:false, selectedOptions:[{dataset:sample}],
    setAttribute() {}, remove() {this.hidden=true;},
    addEventListener(name:string, fn:() => void) {events.set(id+"."+name, fn);},
  }]));
  const posted: Record<string,unknown>[] = [];
  const start = () => {
    const source = /<script nonce="[^"]+">([\s\S]+?)<\/script>/.exec(html)![1]!;
    runInNewContext(source,{TextEncoder,document:{getElementById:(id:string)=>fields[id]},
      acquireVsCodeApi:()=>({postMessage:(value:typeof posted[number])=>posted.push(value)})},{timeout:1000});
  };
  start();
  fields["practice-example"]!.value="0";
  events.get("practice-example.change")!();
  assert.equal(fields.stdin!.value,sample.input);
  assert.equal(fields["expected-output"]!.textContent,sample.output);
  assert.equal(fields.expected!.hidden,false);
  assert.deepEqual(posted.map(data=>data.action),["draft"]);
  await handler?.(posted.shift());
  assert.equal(requests.length,0);
  visible=false; visibility?.(); visible=true; visibility?.();
  assert.match(html,/id="expected-output">\n&lt;script&gt;data&lt;\/script&gt;\n<\/pre>/);
  assert.match(html,/selected>공개 예제 1/);
  assert.equal(requests.length,0);
  start();
  events.get("run.click")!();
  const run = posted.shift()!;
  assert.equal(run.example,0);
  assert.equal(run.action,"run");
  for (const change of [{example:"0"},{example:1},{example:-1},{example:0.5},{stdin:"wrong"},{output:"arbitrary"},{nonce:"old"}]) {
    await handler?.({...run,...change});
  }
  assert.equal(requests.length,0);
  await handler?.(run);
  assert.deepEqual(requests,[{entrypoint:"main.py",files:[{path:"main.py",content:"print(input())"}],stdin:sample.input}]);
  assert.match(html,/id="comparison" data-match="true"/);
  assert.match(html,/점수에 반영되지 않습니다/);
  start();
  fields.comparison!.hidden=false;
  fields.result!.hidden=false;
  fields.stdin!.value="manual";
  events.get("stdin.input")!();
  assert.ok(fields.result!.hidden && fields.comparison!.hidden && fields.expected!.hidden);
  assert.equal(fields["practice-example"]!.value,"");
  const draft = posted.shift()!;
  assert.equal(draft.action,"draft");
  assert.equal(Object.hasOwn(draft,"example"),false);
  await handler?.(draft);
  visible=false; visibility?.(); visible=true; visibility?.();
  assert.match(html,/manual<\/textarea>/);
  assert.doesNotMatch(html,/id="comparison"|id="result"|selected>공개/);
  await handler?.({...draft,action:"run",nonce:nonce()});
  assert.match(html,/id="result"/);
  assert.doesNotMatch(html,/id="comparison"/);
  start();
  fields.stdin!.value="NUL\0";
  events.get("stdin.input")!();
  const invalidate = posted.shift()!;
  assert.deepEqual(Object.keys(invalidate).sort(),["action","nonce"]);
  await handler?.(invalidate);
  visible=false; visibility?.(); visible=true; visibility?.();
  assert.doesNotMatch(html,/id="result"|manual<\/textarea>/);
});

test("a malformed stdout byte cannot pass as a valid Unicode replacement character", async t => {
  const {view,root,state} = await fixture(t,true,true);
  state.scope = {...state.scope!,practiceExamples:[{title:"유니코드",input:"",output:"\uFFFD"}]};
  const main = path.join(root,"main.py");
  await writeFile(main,"import sys\nsys.stdout.buffer.write(bytes([255]))\n");
  await view.show();
  const run = () => handler?.({action:"run",entry:"main.py",stdin:"",example:0,nonce:nonce()});
  await run();
  assert.match(html,/id="comparison" data-match="false"/);
  assert.match(html,/UTF-8로 읽을 수 없는/);
  documents.push(dirty(main, "print(chr(65533),end='')"));
  await run();
  assert.match(html,/id="comparison" data-match="true"/);
});

test("example comparisons require a current Python assignment and a successful process exit", async t => {
  const {view,root,state} = await fixture(t,true,true);
  const sample = {title:"반복 연습",input:"",output:"42"};
  state.scope = {...state.scope!,practiceExamples:[sample]};
  const main = path.join(root,"main.py");
  await writeFile(main,"print(42)");
  await view.show();
  const run = () => handler?.({action:"run",entry:"main.py",stdin:"",example:0,nonce:nonce()});
  await run();
  assert.match(html,/id="comparison" data-match="false"/);
  assert.match(html,/마지막 줄바꿈/);
  documents.push(dirty(main, 'print(42,end="")\nraise Exception("failed")'));
  await run();
  assert.match(html,/실행 오류/);
  assert.doesNotMatch(html,/id="comparison"/);
  documents[0]=dirty(main,'print(42,end="")');
  await run();
  assert.match(html,/id="comparison" data-match="true"/);
  state.scope = {...state.scope!,practiceExamples:[{...sample}]};
  view.reconcile();
  assert.equal(closed,false);
  state.scope = {...state.scope!,practiceExamples:[{...sample,output:"42\n"}]};
  view.reconcile();
  assert.ok(closed);
  assert.equal(html,"");
  state.scope = {...state.scope!,environmentPackage:undefined};
  await view.show();
  assert.doesNotMatch(html,/id="practice-example"|반복 연습/);
  await run();
  assert.doesNotMatch(html,/id="comparison"|id="result"/);
});

test("opening an input exercise never triggers EOF; running it shows an actionable error and allows a fresh retry", async t => {
  const {view,root} = await fixture(t,true,true);
  const main = path.join(root,"main.py");
  await writeFile(main,"minutes = int(input())\nprint(minutes)");
  await view.show();
  assert.doesNotMatch(html,/EOFError|표준오류|실행 오류/);
  await handler?.({action:"run",entry:"main.py",stdin:"",nonce:nonce()});
  assert.match(html,/EOFError/); assert.match(html,/입력이 부족합니다/);
  await handler?.({action:"run",entry:"main.py",stdin:"31분",nonce:nonce()});
  assert.match(html,/정수 형식을 확인/);
  documents.push(dirty(main,"minutes = int(input())\nprint(minutes + 10)"));
  await handler?.({action:"run",entry:"main.py",stdin:"31",nonce:nonce()});
  assert.match(html,/실행 완료/); assert.match(html,/<pre>41\n<\/pre>/);
  assert.doesNotMatch(html,/EOFError|ValueError|입력이 부족합니다/);
});

test("native runs revalidate the entry and require saved code before dispatching compiler and program", async t => {
  const stages: string[] = [];
  const {view,root} = await fixture(t,false,false,"https://school.test", async step => {
    stages.push(step.phase);
    return 0;
  });
  const file = path.join(root, "main.c");
  await writeFile(file, "int main(void) {return 0;}");
  await view.show(); assert.deepEqual(stages, []);
  await handler?.({action:"runNative",entry:"../main.c",nonce:nonce()});
  documents.push(dirty(file,"edits"));
  await handler?.({action:"runNative",entry:"main.c",nonce:nonce()});
  assert.deepEqual(stages, []); assert.match(html,/저장한 뒤/);
  documents.length = 0;
  await handler?.({action:"runNative",entry:"main.c",nonce:nonce()});
  if (stages.length === 0) {
    assert.match(html,/MSVC|GCC|Xcode/);
  } else {
    assert.deepEqual(stages, ["compile", "run"]); assert.match(html,/종료 코드 0/);
  }
});

test("only explicit true in student assignment metadata opts a course into server practice", () => {
  const rows = [undefined, false, "true", true].map((value, i) => ({id:String(i),title:"A",remote_practice_enabled:value,environment_package:"python-3.12"}));
  const assignments = normalizeAssignments({assignments: rows});
  assert.deepEqual(assignments.map(a => a.remotePracticeEnabled), [false,false,false,true]);
  assert.ok(assignments.every(a => a.environmentPackage === "python-3.12"));
});

test("real bundled Python runs an edited answer and stdin through the panel while the grading server receives zero requests", async t => {
  const routes: string[] = [];
  const server = createServer((request,response) => { routes.push(request.url ?? ""); response.writeHead(503).end(); });
  await new Promise<void>(resolve => server.listen(0,"127.0.0.1",resolve));
  t.after(() => new Promise<void>(resolve => server.close(() => resolve())));
  const baseUrl = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  const {view,root} = await fixture(t,true,true,baseUrl);
  const main = path.join(root, "main.py");
  await writeFile(main, 'print("old result")');
  await writeFile(path.join(root,"helper.py"),"def twice(n): return 2 * n");
  documents.push(dirty(main, "import sys\nfrom helper import twice\nprint(sys.version_info[:2], twice(int(sys.stdin.read().strip() or 2)))"));
  await view.show();
  assert.doesNotMatch(html,/표준출력|실행 완료/);
  await handler?.({action:"run",entry:"main.py",stdin:"",nonce:nonce()});
  assert.match(html, /<pre>\(3, 12\) 4\n<\/pre>/);
  await handler?.({action:"run", entry:"main.py", stdin:"21\n", nonce:nonce()});
  assert.match(html, /<pre>\(3, 12\) 42\n<\/pre>/);
  assert.equal(await readFile(main,"utf8"), 'print("old result")');
  assert.deepEqual(routes, []);
});
