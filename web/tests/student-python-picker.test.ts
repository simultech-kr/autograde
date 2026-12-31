import test, {type TestContext} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {JSDOM} from "jsdom";
import {act, createElement} from "react";
import ts from "typescript";
import type {PythonSubmission} from "../src/features/student/PythonSubmission.tsx";

const file = new URL("../src/features/student/PythonSubmission.tsx", import.meta.url);
const code = ts.transpileModule(readFileSync(file,"utf8"), {compilerOptions:{
  jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,esModuleInterop:true,
}}).outputText;

async function mount(t:TestContext) {
  const dom = new JSDOM("<div id='root'></div>", {pretendToBeVisual:true});
  const {document,HTMLElement} = dom.window;
  document.hasFocus = () => true;
  const originals = new Map<string,PropertyDescriptor|undefined>();
  for (const [key,value] of Object.entries({window:dom.window,document,HTMLElement,IS_REACT_ACT_ENVIRONMENT:true})) {
    originals.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{value,configurable:true});
  }
  const mod = {exports:{}} as {exports:{PythonSubmission:typeof PythonSubmission}};
  const require = createRequire(file);
  new Function("require","module","exports",code)((id:string) =>
    id==="./PracticeLaunch.tsx" ? {} : id==="./SubmissionDeadline.tsx" ? {SubmissionDeadline:()=>null}
      : id.endsWith(".css") ? {} : require(id), mod,mod.exports);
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
  const attempts:string[] = [];
  await act(async()=>root.render(createElement(mod.exports.PythonSubmission, {
    student:"20260001", course:"py", assignment:"task", title:"입력과 출력", revision:"a".repeat(64), csrf:"test",
    deadline:{dueAt:null,now:0}, grading:"100점", disabled:false, resubmission:false,
    begin:(_id,preview)=>{attempts.push(preview); return false;}, finish:()=>{}, forget:()=>{},
    onAccepted:()=>{}, onDenied:()=>{}, onFailure:()=>{},
  })));
  const find = (key:string)=>document.querySelector<HTMLInputElement>('[data-testid="web-submission-'+key+'"]');
  const click = (key:string)=>act(async()=>find(key)!.click());
  await click("open");
  const input = find("file")!;
  // Emulate a native picker: selecting the same path emits cancel until
  // its value is cleared, even when an external editor has saved new bytes.
  let selected:File | undefined;
  Object.defineProperties(input,{
    files:{get:()=>selected ? [selected] : []},
    value:{get:()=>selected?.name ?? "",set:(value:string)=>{assert.equal(value,""); selected=undefined;}},
  });
  const pick = (next:File)=>act(async()=>{
    const same = selected?.name === next.name;
    if (!same) selected = next;
    input.dispatchEvent(new dom.window.Event(same ? "cancel" : "change",{bubbles:true}));
  });
  const name = ()=>document.querySelector("bdi")?.textContent;
  return {document,find,click,input,pick,name,attempts};
}

test("reselecting the same Python path reads the revised bytes and requires a fresh confirmation", async t=>{
  const {find,click,input,pick,name,attempts} = await mount(t);
  const filename = "실습 답안.py";
  await pick(new File(["print(1)"],filename));
  assert.equal(input.value,"");
  assert.equal(name(),filename);
  assert.equal(find("preview")?.textContent,"print(1)");
  await click("confirm");
  assert.equal(find("send")?.disabled,false);
  await click("pick"); // Cancelling a picker retains the preview but not its authorization.
  assert.equal(find("preview")?.textContent,"print(1)");
  assert.equal(find("confirm")?.checked,false);
  await click("confirm");
  await pick(new File(["print(2)\r\n"],filename));
  assert.equal(find("preview")?.textContent,"print(2)\r\n");
  assert.equal(name(),filename);
  assert.equal(find("confirm")?.checked,false);
  assert.equal(find("send")?.disabled,true);
  await click("send");
  assert.deepEqual(attempts,[]);
  await click("confirm");
  await click("send");
  assert.deepEqual(attempts,["print(2)\r\n"]);
});

test("closing the panel keeps the file preview but requires another confirmation", async t=>{
  const {find,click,pick,attempts} = await mount(t);
  const code = "print('first')\r\n";
  await pick(new File([code],"main.py"));
  await click("confirm");
  assert.equal(find("send")?.disabled,false);
  await click("open");
  assert.equal(find("open")?.getAttribute("aria-expanded"),"false");
  assert.equal(find("confirm")?.checked,false);
  assert.equal(find("send")?.disabled,true);
  await click("send");
  await click("open");
  assert.equal(find("preview")?.textContent,code);
  assert.equal(find("confirm")?.checked,false);
  assert.equal(find("send")?.disabled,true);
  await click("send");
  assert.deepEqual(attempts,[]);
  await click("confirm");
  await click("send");
  assert.deepEqual(attempts,[code]);
});

test("a failed replacement removes the old answer, and a late read cannot override a newer selection", async t=>{
  const {document,find,click,pick,name,attempts} = await mount(t);
  await pick(new File(["print(1)"],"main.py"));
  await click("confirm");
  const broken = new File(["print(2)"],"main.py");
  broken.arrayBuffer = async()=>{throw new DOMException("file changed","NotReadableError");};
  await pick(broken);
  assert.match(document.querySelector('[role="alert"]')!.textContent!,/파일을 읽지 못했습니다/);
  assert.equal(name(),undefined);
  for (const key of ["preview","confirm","send"]) assert.equal(find(key),null);
  const slow = new File(["print(3)"],"main.py");
  const old = await slow.arrayBuffer();
  const delayed = Promise.withResolvers<ArrayBuffer>();
  slow.arrayBuffer = ()=>delayed.promise;
  await pick(slow);
  await pick(new File(["print(4)"],"새 답안.py"));
  await act(async()=>delayed.resolve(old));
  assert.equal(document.querySelector('[role="alert"]'),null);
  assert.equal(name(),"새 답안.py");
  assert.equal(find("preview")?.textContent,"print(4)");
  assert.equal(find("confirm")?.checked,false);
  assert.deepEqual(attempts,[]);
});
