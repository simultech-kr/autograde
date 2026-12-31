import type { PythonRuntime } from "./practicePackage.ts";

export type PythonRow = {stdout: string; error: string; line: number | null};

const cannotRun = "브라우저에서 Python을 시작하지 못했습니다. Chrome에서 다시 시도하거나 연습 ZIP을 이용하세요.";
const timedOut = "12초가 지나 연습을 중지했습니다. 반복문의 종료 조건을 확인한 뒤 다시 실행하세요.";

function checkedRows(data: unknown, count: number): PythonRow[] {
  const reply = data as {version?: unknown; results?: unknown};
  const rows = reply?.results;
  if (reply?.version !== "3.12.7" || !Array.isArray(rows) || rows.length !== count) throw new Error(cannotRun);
  return Array.from(rows, row => {
    if (!row || typeof row.stdout !== "string" || row.stdout.length > 8192 ||
        typeof row.error !== "string" || row.error.length > 512 ||
        (row.line !== null && !(Number.isSafeInteger(row.line) && row.line > 0 && row.line <= 32769))) {
      throw new Error(cannotRun);
    }
    return {stdout: row.stdout, error: row.error, line: row.line};
  });
}

/** One isolated frame per invocation and a fresh worker per input. Only public input is
 * transferred. Expected answers stay with the portal for local comparison. */
export async function runPublicExamples(runtime: PythonRuntime, code: string, inputs: string[], signal: AbortSignal): Promise<PythonRow[]> {
  signal.throwIfAborted();
  if (!window.isSecureContext || !window.Worker || !window.MessageChannel || !window.WebAssembly ||
      runtime.version !== "3.12.7" || runtime.pyodide !== "0.27.7") {
    throw new Error(cannotRun);
  }
  const encoder = new TextEncoder();
  if (!code.trim()) throw new Error("코드를 작성한 뒤 실행하세요.");
  if (encoder.encode(code).length > 32768) throw new Error("코드 크기를 UTF-8 기준 32 KiB 이하로 줄여 주세요.");
  if (!inputs.length || inputs.length > 5 || inputs.some(input => encoder.encode(input).length > 4096)) {
    throw new Error("공개 예제의 개수나 입력 크기를 확인해 주세요.");
  }
  const frame = document.createElement("iframe");
  frame.hidden = true;
  frame.title = "일회용 Python 연습 환경";
  frame.setAttribute("sandbox", "allow-scripts");
  frame.referrerPolicy = "no-referrer";
  frame.src = "/app/python-lab/frame";
  const {port1, port2} = new MessageChannel();
  return new Promise<PythonRow[]>((resolve, reject) => {
    let sentPort = false, started = false, finished = false;
    const timeout = window.setTimeout(() => end(new Error(timedOut)), 12_000);
    const abort = () => end(new DOMException("연습을 중지했습니다.", "AbortError"));
    const fail = () => end(new Error(cannotRun));

    function end(outcome: PythonRow[] | Error) {
      if (finished) return;
      finished = true;
      window.clearTimeout(timeout);
      window.removeEventListener("pagehide", abort);
      signal.removeEventListener("abort", abort);
      frame.onload = null;
      frame.onerror = null;
      port1.onmessage = null;
      port1.onmessageerror = null;
      port1.close();
      port2.close();
      frame.remove();
      if (Array.isArray(outcome)) resolve(outcome);
      else reject(outcome);
    }
    window.addEventListener("pagehide", abort, {once: true});
    signal.addEventListener("abort", abort, {once: true});
    frame.onerror = port1.onmessageerror = fail;
    port1.onmessage = ({data}) => {
      if (finished) return;
      try {
        if (!started) {
          if (!sentPort || data !== "ag-python-ready-v1") return fail();
          started = true;
          const assets = {
            "pyodide.asm.wasm": runtime.assets["pyodide.asm.wasm"],
            "python_stdlib.zip": runtime.assets["python_stdlib.zip"],
            "pyodide-lock.json": runtime.assets["pyodide-lock.json"],
          };
          port1.postMessage({worker: runtime.worker, assets, code, inputs: [...inputs]});
        } else {
          end(checkedRows(data, inputs.length));
        }
      } catch { fail(); }
    };
    frame.onload = () => {
      if (finished) return;
      if (sentPort || !frame.contentWindow) return fail();
      sentPort = true;
      // The frame has an opaque origin. The wildcard only sends an empty
      // handshake with a private port; code never goes through window events.
      try { frame.contentWindow.postMessage("ag-python-v1", "*", [port2]); }
      catch { fail(); }
    };
    try { document.body.append(frame); }
    catch { fail(); }
  });
}
