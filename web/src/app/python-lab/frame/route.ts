import { createHash } from "node:crypto";

// No cookies, request content, tenant settings or user code are interpolated.
// Keep the executable payload in step with the reviewed public lab template.
// Each digest covers the UTF-8 string handed to the worker (assets are base64).
const bridge = String.raw`"use strict";
(() => {
  if (parent === self || self.origin !== "null" || !isSecureContext) return;
  const assets = {
    "pyodide.asm.wasm": [13474060, "e716dacd1ee925ba8d1275e246c0b8798311e14b411b9d0361b69d8ac3a3fefc"],
    "python_stdlib.zip": [3147652, "cd6eff78d57b2b6d5bb3b6b6f01774a4a6df9b8b5da95d003e906e78c822540f"],
    "pyodide-lock.json": [149608, "54eb5e35014e8dcc182ffb2f87bb190e3120d892c13484f5188f0e5ae2498442"]
  };
  const encoder = new TextEncoder();
  async function verify(value, length, pin) {
    if (typeof value !== "string" || value.length !== length) throw Error();
    const digest = await crypto.subtle.digest("SHA-256", encoder.encode(value));
    if (Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, "0")).join("") !== pin) throw Error();
  }
  addEventListener("message", function connect(event) {
    if (event.source !== parent || event.origin !== location.origin ||
        event.data !== "ag-python-v1" || event.ports.length !== 1) return;
    removeEventListener("message", connect);
    const port = event.ports[0];
    let job, url, reply, closed = false;
    function release() {
      if (job) { job.onerror = null; job.terminate(); job = null; }
      if (reply) { reply.onmessage = reply.onmessageerror = null; reply.close(); reply = null; }
    }
    function close() {
      if (closed) return;
      closed = true;
      release();
      if (url) URL.revokeObjectURL(url);
      port.close();
    }
    function finish(value) {
      if (!closed) try { port.postMessage(value); } finally { close(); }
    }
    addEventListener("pagehide", close, {once: true});
    port.onmessageerror = () => finish(null);
    port.onmessage = async ({data}) => {
      port.onmessage = null;
      try {
        const {worker, code, inputs} = data;
        if (typeof code !== "string" || encoder.encode(code).length > 32768 ||
            !Array.isArray(inputs) || inputs.length < 1 || inputs.length > 5 ||
            inputs.some(s => typeof s !== "string" || encoder.encode(s).length > 4096)) throw Error();
        await verify(worker, 1278817, "074f06c0f1899983a23aca9006eeeb006ce3bf16ad642a30dce34170e21f47b9");
        const payload = {assets: {}};
        for (const [name, [length, pin]] of Object.entries(assets)) {
          const value = data.assets[name];
          await verify(value, length, pin);
          payload.assets[name] = value;
        }
        if (closed) return;
        // Verify the public runtime once. Reusing an interpreter would let a
        // previous case change module state or decimal precision in the next.
        url = URL.createObjectURL(new Blob([worker], {type: "text/javascript"}));
        const results = [];
        function startCase() {
          if (closed) return;
          try {
            const current = job = new Worker(url);
            const channel = new MessageChannel();
            reply = channel.port1;
            current.onerror = reply.onmessageerror = () => {
              if (current === job) finish(null);
            };
            reply.onmessage = ({data:row}) => {
              if (current !== job) return;
              release();
              if (row?.version !== "3.12.7" || !Array.isArray(row.results) || row.results.length !== 1) {
                return finish(null);
              }
              results.push(row.results[0]);
              if (results.length === inputs.length) finish({version:"3.12.7", results});
              else startCase();
            };
            current.postMessage({payload, code, inputs:[inputs[results.length]]}, [channel.port2]);
          } catch { finish(null); }
        }
        startCase();
      } catch { finish(null); }
    };
    port.postMessage("ag-python-ready-v1");
  });
})();`;

const digest = createHash("sha256").update(bridge).digest("base64");
const policy = [
  "default-src 'none'", "base-uri 'none'", "form-action 'none'", "connect-src 'none'",
  "frame-ancestors 'self'", "sandbox allow-scripts", "worker-src blob:",
  `script-src 'sha256-${digest}' 'wasm-unsafe-eval'`,
].join("; ");

export function GET() {
  return new Response(`<!doctype html><meta charset="utf-8"><title>Python 연습</title><script>${bridge}</script>`, {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "private, no-store, max-age=0",
      "Content-Security-Policy": policy,
      "Referrer-Policy": "no-referrer",
      "X-Content-Type-Options": "nosniff",
      "X-Frame-Options": "SAMEORIGIN",
      "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    },
  });
}
