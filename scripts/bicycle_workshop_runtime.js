// The enclosing page supplies the verified student runtimeData. Never interpolate
// Python source or input into a script, a document, or a worker URL.
const runWorkshopPython = (() => {
  "use strict";
  const unavailable = "Python 실행 환경을 준비하지 못했습니다. 원본 HTML 파일을 Chrome에서 다시 열어 주세요.";
  const stopped = () => new DOMException("실행을 중지했습니다. 코드를 확인하고 다시 실행하세요.", "AbortError");
  let active = null;

  // Each input gets a new opaque-origin frame, private reply port and interpreter.
  // The parent retains the deadline even if Python never yields.
  function executeOne(code, lines, input, signal) {
    return new Promise((resolve, reject) => {
      const frame = document.createElement("iframe");
      frame.hidden = true;
      frame.title = "일회용 Python 실행 환경";
      frame.setAttribute("sandbox", "allow-scripts");
      const {port1, port2} = new MessageChannel();
      let done = false;
      const timer = setTimeout(() => finish(null, new DOMException(
        "12초가 지나 실행을 멈췄습니다. 반복문의 종료 조건을 확인하세요.", "TimeoutError"
      )), 12000);

      function finish(result, failure) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        signal?.removeEventListener("abort", stop);
        window.removeEventListener("pagehide", stop);
        frame.onload = frame.onerror = null;
        port1.onmessage = port1.onmessageerror = null;
        port1.close();
        port2.close();
        frame.remove();
        if (failure) reject(failure);
        else resolve(result);
      }
      function stop() { finish(null, stopped()); }
      function fail() { finish(null, new Error(unavailable)); }

      signal?.addEventListener("abort", stop, {once: true});
      window.addEventListener("pagehide", stop, {once: true});
      frame.onerror = port1.onmessageerror = fail;
      port1.onmessage = ({data}) => {
        const results = data?.results;
        if (data?.version !== runtimeData.version || !Array.isArray(results) || results.length !== 1) {
          return fail();
        }
        const row = results[0];
        if (!row || typeof row.stdout !== "string" || row.stdout.length > 8192 ||
            typeof row.error !== "string" || row.error.length > 512 ||
            !(row.line === null || (Number.isSafeInteger(row.line) && row.line > 0 && row.line <= 24001))) {
          return fail();
        }
        finish({stdout: row.stdout, error: row.error, line: row.line,
          lineText: row.line === null ? "" : lines[row.line - 1] ?? ""});
      };
      frame.onload = () => {
        frame.onload = null;
        if (done) return;
        try {
          frame.contentWindow.postMessage({
            worker: runtimeData.worker, payload: {assets: runtimeData.assets, trace: false},
            code, inputs: [input]
          }, "*", [port2]);
        } catch {
          fail();
        }
      };
      try {
        frame.srcdoc = runtimeData.bridge;
        document.body.append(frame);
      } catch {
        fail();
      }
    });
  }

  // Python exceptions are ordinary results. Only cancellation, timeout, bad
  // requests and runtime failures reject the entire batch.
  return async function runWorkshopPython(source, inputs, signal) {
    if (signal != null && !(signal instanceof AbortSignal)) throw new Error("실행 중지 설정을 확인하세요.");
    if (signal?.aborted) throw stopped();
    if (active && !active.signal?.aborted) throw new Error("현재 실행을 마치거나 중지한 뒤 다시 실행하세요.");
    if (typeof source !== "string" || !source.trim()) throw new Error("실행할 코드를 먼저 작성하세요.");
    if (source.length > 24000) throw new Error("코드는 24,000자 이내로 작성하세요.");
    if (!Array.isArray(inputs) || !inputs.length || inputs.length > 32) {
      throw new Error("입력 예제를 1개에서 32개까지 선택하세요.");
    }
    const batch = Array.from(inputs);
    if (batch.some(item => typeof item !== "string" || item.length > 24000)) {
      throw new Error("각 입력은 24,000자 이내의 문자열로 작성하세요.");
    }
    if (!window.Worker || !window.WebAssembly || !window.MessageChannel ||
        !runtimeData?.assets || !runtimeData.worker || !runtimeData.bridge || !runtimeData.version) {
      throw new Error(unavailable);
    }
    const current = {signal};
    active = current;
    try {
      const lines = source.split(/\r\n?|\n/);
      const results = [];
      for (const input of batch) {
        if (signal?.aborted) throw stopped();
        results.push(await executeOne(source, lines, input, signal));
      }
      return results;
    } finally {
      if (active === current) active = null;
    }
  };
})();
