import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import * as path from "node:path";
import test, { type TestContext } from "node:test";
import { writeWorkspaceMarker } from "../bundle";
import { normalizeAssignments } from "../helpers";
import type { LocalPracticeInput, LocalPracticeResult } from "../localPractice";
import type { NativeTaskRunner } from "../nativePractice";
import type { PracticeScope } from "../localPracticeView";

interface Document {uri:{scheme:string;authority:string;fsPath:string};isDirty:boolean;getText():string}
let trusted = true, html = "", closed = false;
let handler: ((value: unknown) => Promise<void>) | undefined;
const documents: Document[] = [];
const stub = {
  workspace: {get isTrusted() { return trusted; }, textDocuments: documents}, ViewColumn: {One:1},
  window: {activeTextEditor: undefined, createWebviewPanel() {
    let dispose: (() => void) | undefined;
    closed = false;
    return {reveal() {}, dispose() {closed = true; html = ""; dispose?.();},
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
  await view.show(); assert.equal(requests.length,1);
  const old = state.scope!;
  state.scope = {...old,generation:2}; view.reconcile(); assert.ok(closed); assert.equal(html,"");
  state.scope = {...old,assignmentId:"other"}; await view.show();
  assert.equal(requests.length,1); assert.match(html,/과제가 다릅니다/);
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
  assert.match(html, /<pre>\(3, 12\) 4\n<\/pre>/);
  await handler?.({action:"run", entry:"main.py", stdin:"21\n", nonce:nonce()});
  assert.match(html, /<pre>\(3, 12\) 42\n<\/pre>/);
  assert.equal(await readFile(main,"utf8"), 'print("old result")');
  assert.deepEqual(routes, []);
});
