import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {registerHooks} from "node:module";
import {test, type TestContext} from "node:test";
import {runInNewContext} from "node:vm";
import {NextRequest} from "next/server.js";
import {GET} from "../src/app/python-lab/frame/route.ts";
import {runPublicExamples} from "../src/features/student/pythonRunner.ts";

const assets = {"pyodide.asm.wasm":"wasm", "python_stdlib.zip":"stdlib", "pyodide-lock.json":"lock"};
const runtime = {worker:"reviewed", assets:{...assets, extra:"private"}, pyodide:"0.27.7", version:"3.12.7", csrf:"private"};
const row = {stdout:"500\n", error:"", line:null};
const good = {version:runtime.version, results:[row]};

function setup(t: TestContext) {
  const prompts: unknown[] = [];
  let removed = 0;
  let timeout: (() => void) | null = null;
  const channel = new MessageChannel();
  // The fake iframe does not perform a structured transfer, so leave port2
  // in the test's hands until the invocation finishes.
  const frame = {
    onload: null as null | (() => void),
    onerror: null as null | (() => void),
    setAttribute(name:string, value:string) {assert.deepEqual([name, value], ["sandbox","allow-scripts"]);},
    contentWindow: {
      postMessage(data:unknown, origin:string, ports:MessagePort[]) {
        prompts.push([data, origin]);
        assert.deepEqual(ports, [channel.port2]);
      },
    },
    remove() {removed++;},
  };
  const parent = Object.assign(new EventTarget(), {
    isSecureContext:true, WebAssembly, Worker:class {}, MessageChannel,
    setTimeout(callback:() => void, ms:number) {assert.equal(ms,12000); timeout=callback; return 1;},
    clearTimeout(id:number) {assert.equal(id,1); timeout=null;},
  });
  const document = {
    createElement(name:string) {assert.equal(name,"iframe"); return frame;},
    body: {
      append(node:HTMLIFrameElement) {
        assert.equal(node.src,"/app/python-lab/frame");
        assert.equal(node.referrerPolicy,"no-referrer");
        assert.equal(node.hidden,true);
        frame.onload?.();
      },
    },
  };
  const values = {window:parent, document, MessageChannel:class {constructor(){return channel;}}};
  for (const [key, value] of Object.entries(values)) {
    const old = Object.getOwnPropertyDescriptor(globalThis,key);
    Object.defineProperty(globalThis,key,{value, configurable:true});
    t.after(() => {if (old) Object.defineProperty(globalThis,key,old); else Reflect.deleteProperty(globalThis,key);});
  }
  t.after(() => {channel.port1.close(); channel.port2.close();});
  return {
    parent, frame, prompts, remote: channel.port2, expire() {timeout?.();},
    cleaned() {
      assert.equal(removed,1); assert.equal(timeout,null);
      assert.equal(frame.onload,null); assert.equal(frame.onerror,null);
      assert.equal(channel.port1.onmessage,null);
    },
  };
}

test("the /app proxy delegates CSP only for the exact read-only frame URL", async () => {
  // Match the extensionless next/server import used by Next's bundler.
  const hook=registerHooks({resolve(specifier, context, next) {
    return next(specifier === "next/server" ? "next/server.js" : specifier, context);
  }});
  try {
    const {proxy} = await import("../src/proxy.ts");
    for (const path of ["/python-lab/frame", "/python-lab/frame/other", "/student", "/"]) {
      for (const method of ["GET", "POST"]) {
        const req = new NextRequest("https://school.example/app"+path, {method, nextConfig:{basePath:"/app"}});
        const headers = proxy(req).headers;
        if (path === "/python-lab/frame" && method === "GET") {
          assert.equal(headers.get("Content-Security-Policy"), null);
          assert.equal(headers.get("X-Frame-Options"), null);
        } else {
          assert.equal(headers.get("X-Frame-Options"), "DENY");
          const csp = headers.get("Content-Security-Policy")!;
          assert.match(csp, /frame-ancestors 'none'/);
          assert.match(csp, /connect-src 'self'/);
          assert.doesNotMatch(csp, /blob:|wasm-unsafe-eval/);
        }
      }
    }
  } finally { hook.deregister(); }
});

test("practice route permits only its pinned bridge and disposable workers inside the opaque frame", async () => {
  const response = GET(), csp = response.headers.get("Content-Security-Policy")!;
  const markup = await response.text();
  const scripts = [...markup.matchAll(/<script>([^]*?)<\/script>/g)];
  assert.equal(scripts.length,1);
  const pin = createHash("sha256").update(scripts[0][1]).digest("base64");
  assert.deepEqual(csp.split("; "), [
    "default-src 'none'", "base-uri 'none'", "form-action 'none'", "connect-src 'none'",
    "frame-ancestors 'self'", "sandbox allow-scripts", "worker-src blob:",
    "script-src 'sha256-"+pin+"' 'wasm-unsafe-eval'",
  ]);
  assert.equal(response.headers.get("X-Frame-Options"), "SAMEORIGIN");
  assert.equal(response.headers.get("Referrer-Policy"), "no-referrer");
  assert.match(response.headers.get("Cache-Control")!, /no-store/);
  assert.equal(response.headers.has("Set-Cookie"),false);
});

test("bridge checks the exact parent origin, accepts a single handshake and rejects changed worker bytes", async () => {
  const script = (await GET().text()).split("<script>")[1].split("</script>")[0];
  const parent={}, location={origin:"https://school.example"};
  const events: Record<string, (event:unknown)=>void> = {};
  let spawned=0;
  const replies:unknown[]=[];
  const port = {onmessage:null as null|((event:unknown)=>Promise<void>), close(){}, postMessage(value:unknown){replies.push(value);}};
  runInNewContext(script, {
    parent, self:{origin:"null"}, location, isSecureContext:true, crypto, TextEncoder, Blob, URL,
    Worker:class {constructor(){spawned++;}},
    addEventListener(name:string, callback:(event:unknown)=>void) {events[name]=callback;},
    removeEventListener(name:string) {delete events[name];},
  });
  const hello={source:parent, origin:location.origin, data:"ag-python-v1", ports:[port]};
  for (const change of [{source:{}}, {origin:"null"}, {origin:"https://other.example"}, {data:"other"}, {ports:[]}]) {
    events.message({...hello,...change});
    assert.deepEqual(replies,[]);
  }
  events.message(hello);
  assert.deepEqual(replies,["ag-python-ready-v1"]);
  assert.equal(events.message,undefined);
  await port.onmessage!({data:{worker:"x".repeat(1278817),code:"print(1)",inputs:[""],assets}});
  assert.equal(port.onmessage,null);
  assert.equal(spawned,0);
  assert.deepEqual(replies,["ag-python-ready-v1",null]);
});

test("only a successful private handshake receives source and public input, never metadata or credentials", async t => {
  const h=setup(t);
  const command = runPublicExamples(runtime, "print(500)", ["31\n"], new AbortController().signal);
  assert.deepEqual(h.prompts, [["ag-python-v1","*"]]);
  const sent = new Promise(resolve=>{h.remote.onmessage=({data})=>resolve(data);});
  h.remote.postMessage("ag-python-ready-v1");
  assert.deepEqual(await sent, {worker:runtime.worker, assets, code:"print(500)", inputs:["31\n"]});
  h.remote.postMessage({...good, results:[{...row, trace:"private"}]});
  assert.deepEqual(await command,[row]);
  h.cleaned();
});

for (const reason of ["wrong handshake","version","count","line","error","stdout","malformed","timeout","abort","pagehide","reload","error event"]) {
  test("runner discards the active frame and ports on " + reason, async t => {
    const h=setup(t), c=new AbortController();
    const result=runPublicExamples(runtime, "print(500)", ["31\n"], c.signal);
    switch (reason) {
      case "wrong handshake": h.remote.postMessage(good); break;
      case "timeout": h.expire(); break;
      case "abort": c.abort(); break;
      case "pagehide": h.parent.dispatchEvent(new Event("pagehide")); break;
      case "reload": h.frame.onload!(); break;
      case "error event": h.frame.onerror!(); break;
      default: {
        h.remote.postMessage("ag-python-ready-v1");
        const change = reason==="line" ? {line:32770}
          : reason==="stdout" ? {stdout:"z".repeat(8193)} : {error:"e".repeat(513)};
        h.remote.postMessage(reason==="malformed" ? null : reason==="version" ? {...good, version:"3.11"}
          : reason==="count" ? {...good, results:[]} : {...good, results:[{...row,...change}]});
      }
    }
    await assert.rejects(result, reason==="timeout" ? /12초/ : ["abort","pagehide"].includes(reason) ? {name:"AbortError"} : /시작하지/);
    h.cleaned();
  });
}

test("invalid inputs, insecure contexts and prior aborts never create a frame", async t => {
  const h=setup(t), c=new AbortController();
  for (const code of [" ", "가".repeat(11000)]) {
    await assert.rejects(runPublicExamples(runtime,code,[""],c.signal), /코드/);
  }
  for (const inputs of [[],["x".repeat(4097)], Array(6).fill("")]) {
    await assert.rejects(runPublicExamples(runtime,"pass",inputs,c.signal), /공개 예제/);
  }
  h.parent.isSecureContext=false;
  await assert.rejects(runPublicExamples(runtime,"pass",[""],c.signal), /브라우저/);
  c.abort();
  await assert.rejects(runPublicExamples(runtime,"pass",[""],c.signal), {name:"AbortError"});
  assert.deepEqual(h.prompts,[]);
});

test("each public input gets a new worker and late replies cannot start another case", async () => {
  // Substitute the pin values in this test's script only. The course rehearsal
  // loads the real frame with the complete, pinned binaries over HTTPS.
  const original = (await GET().text()).split("<script>")[1].split("</script>")[0];
  const fixture = {...assets, worker:"test worker"};
  let script = original;
  for (const [key,value] of Object.entries(fixture)) {
    const pattern = key === "worker" ? /verify\(worker, \d+, "[a-f0-9]{64}"/
      : new RegExp(JSON.stringify(key).replaceAll(".", "\\.") + ': \\[\\d+, "[a-f0-9]{64}"');
    const prefix = key === "worker" ? "verify(worker, " : JSON.stringify(key) + ": [";
    script = script.replace(pattern, prefix + value.length + ', "' + createHash("sha256").update(value).digest("hex") + '"');
  }
  for (const action of ["complete","pagehide","invalid"]) {
    const parent={}, location={origin:"https://school.example"};
    const events:Record<string,(event?:unknown)=>void> = {};
    const replies:unknown[]=[], values:string[][]=[];
    let live=0;
    type Reply = (event:unknown)=>void;
    const handlers:Reply[]=[];
    const port={onmessage:null as null|((event:unknown)=>Promise<void>), close(){},
      postMessage(value:unknown){replies.push(structuredClone(value));}};
    runInNewContext(script, {
      parent, self:{origin:"null"}, location, isSecureContext:true, crypto, TextEncoder, Blob, URL,
      MessageChannel:class {
        port1={onmessage:null as Reply|null,close(){}};
        port2=this.port1;
      },
      Worker:class {
        constructor(){live++;}
        terminate(){live--;}
        postMessage(data:{inputs:string[]}, [channel]:{onmessage:Reply}[]){
          assert.equal(live,1);
          values.push(Array.from(data.inputs));
          handlers.push(channel.onmessage);
        }
      },
      addEventListener(name:string, handler:Reply){events[name]=handler;},
      removeEventListener(name:string){delete events[name];},
    });
    events.message({source:parent,origin:location.origin,data:"ag-python-v1",ports:[port]});
    await port.onmessage!({data:{worker:fixture.worker, assets, code:"print(1)", inputs:["a","b","a"]}});
    assert.deepEqual(values, [["a"]]);
    if (action === "pagehide") {
      events.pagehide();
      handlers[0]({data:good});
      assert.deepEqual(replies,["ag-python-ready-v1"]);
      assert.equal(values.length,1);
    } else if (action === "invalid") {
      handlers[0]({data:{version:runtime.version, results:[row,row]}});
      assert.deepEqual(replies,["ag-python-ready-v1",null]);
      assert.equal(values.length,1);
    } else {
      for (const key of [0,1,2]) {
        handlers[key]({data:{version:runtime.version,results:[{...row,stdout:String(key)}]}});
        handlers[key]({data:null});
      }
      assert.deepEqual(values,[["a"],["b"],["a"]]);
      assert.deepEqual(replies,["ag-python-ready-v1",
        {version:runtime.version, results:[0,1,2].map(key=>({...row,stdout:String(key)}))}]);
    }
    assert.equal(live,0);
  }
});
