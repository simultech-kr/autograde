import test from "node:test";
import assert from "node:assert/strict";
import * as path from "node:path";
import type {ExtensionContext} from "vscode";
import type {ClassroomCommandContext} from "../classroomCommands";
import type {ShareAction, ShareSignal} from "../screenShare";

const loader = require("node:module") as {_load(...x: unknown[]): unknown};
const original = loader._load;
let ui: Record<string, unknown>;
loader._load = function(name, ...args) { return name === "vscode" ? ui : original.call(this,name,...args); };
let View: typeof import("../screenShareView").ScreenShareView;
const frame = "/9j/AA==", sdp = "m=video 9 UDP 96\r\na=sendonly\r\na=candidate:1 1 udp 123 127.0.0.1 40000 typ relay\r\n";
const flush = () => new Promise<void>(done=>setImmediate(done));
function fixture(choice: string | undefined, approvedInstructor = "Kim") {
  const controls: {message?: (v: unknown)=>void, disposed?: ()=>void} = {};
  const actions: string[] = [], bridge: string[] = [];
  let scope: ClassroomCommandContext | undefined = {assignmentId:"a",baseUrl:"https://class.test",clientSessionId:"client123",generation:3};
  let visible = false;
  const panel = {visible:true, webview:{onDidReceiveMessage(fn:(v:unknown)=>void){controls.message=fn;},
    postMessage:async()=>true, html:""}, dispose(){controls.disposed?.();},
    onDidDispose(fn:()=>void){controls.disposed=fn;},onDidChangeViewState(){}};
  ui = { ThemeColor:class{}, StatusBarAlignment:{Left:1},ViewColumn:{Beside:2},
    window:{createStatusBarItem:()=>({show(){visible=true;},hide(){visible=false;},dispose(){}}),
      showInformationMessage:async()=>choice,showWarningMessage:async()=>undefined,createWebviewPanel:()=>panel},
    commands:{executeCommand:async(_:string,operation:string)=>{
      bridge.push(operation); return operation==="preview"? frame: operation==="start"? sdp:"active"; }}};
  // The host module is isolated in this Node test process; install its mock before import.
  delete require.cache[require.resolve("../screenShareView")];
  View = require("../screenShareView").ScreenShareView;
  const share = {share_id:"share1",status:"requested" as const,course_key:"come",instructor_name:"Kim",expires_at:new Date(Date.now()+60000).toISOString()};
  const client = { async screenShareSignal(_:ClassroomCommandContext,action:ShareAction):Promise<ShareSignal>{
    actions.push(action);
    return {share: action==="approve" ? {...share,status:"approved",instructor_name:approvedInstructor} : share,
      ...(action==="approve"? {ice_servers:[{urls:["turn:127.0.0.1:3478"],username:"a",credential:"b"}]}:{})};
  }};
  const view=new View(client,()=>scope,true);
  return {view,actions,bridge,controls,lostScope:()=>{scope=undefined; view.reconcile();},visible:()=>visible};
}
test("declining the initial request calls no capture or WebRTC bridge", async () => {
  const f=fixture("거절");
  try { await f.view.show(); await flush(); assert.deepEqual(f.actions,["poll","decline"]); assert.deepEqual(f.bridge,[]); }
  finally {f.view.dispose();}
});

test("local packaged built-ins probe once without capturing, including a Dev-labelled package; remote and development copies stay inactive", async () => {
  const appRoot = path.resolve("synthetic-editor");
  const env = {appRoot, appName:"Autograde IDE", remoteName:undefined as string | undefined};
  const calls: unknown[][] = [];
  let response: string | undefined = "supported";
  ui = {env, ExtensionMode:{Production:1}, commands:{executeCommand:async (...args:unknown[]) => {calls.push(args); return response;}}};
  delete require.cache[require.resolve("../screenShareView")];
  const {isScreenShareSupported} = require("../screenShareView") as typeof import("../screenShareView");
  const context = {extensionMode:1, extension:{id:"autograde.autograde-vscode"}, extensionUri:{scheme:"file"},
    extensionPath:path.join(appRoot, "extensions", "autograde")};
  const supported = (changes = {}) => isScreenShareSupported({...context, ...changes} as unknown as ExtensionContext);
  assert.equal(await supported(), true);
  env.appName = "Autograde IDE Dev";
  assert.equal(await supported(), true);
  assert.deepEqual(calls, Array(2).fill(["_autograde.controlOwnWindowShare", "supported", "", ""]));
  for (const remote of ["wsl", "ssh-remote", "dev-container", "tunnel"]) {
    env.remoteName = remote;
    assert.equal(await supported(), false);
  }
  env.remoteName = undefined;
  for (const changes of [{extensionMode:2}, {extensionMode:3}, {extension:{id:"autograde.other"}},
    {extensionPath:path.join(appRoot, "user-extensions", "autograde")}, {extensionUri:{scheme:"vscode-remote"}}]) {
    assert.equal(await supported(changes), false);
  }
  env.appName = "Visual Studio Code";
  assert.equal(await supported(), false);
  assert.equal(calls.length, 2);
  env.appName = "Autograde IDE";
  response = undefined;
  assert.equal(await supported(), false);
  ui.commands = {executeCommand:async () => {throw new Error("command unavailable");}};
  assert.equal(await supported(), false);
});
test("preview remains local; approval closes the preview, starts one sender and loss of identity stops it", async () => {
  const f=fixture("이 창 미리보기");
  try {
    await f.view.show(); await flush();
    assert.deepEqual(f.actions,["poll"]); assert.deepEqual(f.bridge,["preview"]);
    f.controls.message!({action:"ready"}); await flush();
    assert.deepEqual(f.actions,["poll"]);
    f.controls.message!({action:"approve"}); f.controls.message!({action:"approve"}); await flush();
    assert.equal(f.visible(),true); assert.deepEqual(f.bridge,["preview","start"]); assert.deepEqual(f.actions,["poll","approve","offer"]);
    f.lostScope(); await flush(); assert.equal(f.visible(),false); assert.deepEqual(f.bridge,["preview","start","stop"]); assert.equal(f.actions.at(-1),"stop");
  } finally {f.view.dispose();}
});
test("changing the recipient after the preview stops the session before a sender starts", async () => {
  const f = fixture("이 창 미리보기", "Lee");
  try {
    await f.view.show(); await flush();
    f.controls.message!({action:"approve"}); await flush();
    assert.deepEqual(f.bridge, ["preview", "stop"]);
    assert.deepEqual(f.actions, ["poll", "approve", "stop"]);
    assert.equal(f.visible(), false);
  } finally { f.view.dispose(); }
});
test.after(()=>{loader._load=original;});
