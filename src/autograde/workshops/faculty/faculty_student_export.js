// Insert after the editor's checked public projection and ZIP32 writer.
// The build supplies the verified student shell split around its entire JSON data block.
async function studentPracticeZip(d) {
  const invalidLesson = () => { throw new Error("과제와 공개 연습 예제 설정을 다시 확인하세요."); };
  const invalidRuntime = () => { throw new Error("학생용 실행 환경을 확인할 수 없습니다. 원본 편집기를 다시 여세요."); };
  if (!d || !Array.isArray(d.tests) || d.tests.length < 1 || d.tests.length > 50) invalidLesson();

  // Snapshot simple values before any asynchronous work. In particular, do not
  // serialize an imported lesson, a test object, or the instructor's runtime data wholesale.
  const tests = Array.from(d.tests, t => {
    if (!t || !["title", "input", "output", "weight", "public"].every(key => Object.hasOwn(t, key)) ||
        typeof t.public !== "boolean" ||
        (Object.hasOwn(t, "practice") && typeof t.practice !== "boolean") ||
        (t.practice === true && !t.public)) invalidLesson();
    return {title:t.title, input:t.input, output:t.output, weight:t.weight, public:t.public,
            practice:Object.hasOwn(t, "practice") && t.practice,
            hint:Object.hasOwn(t, "hint") ? t.hint : "", evaluation:Object.hasOwn(t, "evaluation") ? t.evaluation : ""};
  });
  const draft = {title:d.title, task:d.task, starter:d.starter, solution:d.solution, negative:d.negative, tests};
  checkProblem(draft);
  checkTests(draft);
  if (utf8.encode(draft.starter).length > 32768) throw new Error("시작 코드가 32 KiB를 넘습니다.");
  const program = code => code.split("\n").filter(line => !line.trimStart().startsWith("#")).join("\n").trim();
  if (program(draft.starter) === program(draft.solution)) {
    throw new Error("시작 코드에 정답이 포함되어 있는지 확인하세요.");
  }
  const lesson = publicMaterial(draft);
  if (!lesson.cases.length) throw new Error("학생에게 공개할 연습 예제를 한 개 이상 선택하세요.");

  // Only the reviewed runtime's public files belong in this ZIP. The original
  // lesson array, draft bank, tests, scores and other instructor fields stay out.
  const validText = (value, max) => typeof value === "string" && value.length > 0 && value.length <= max;
  const base64 = (value, max) => validText(value, max) && value.length % 4 === 0 && /^[A-Za-z0-9+/]+={0,2}$/.test(value);
  if (typeof data === "undefined" || !data || !Array.isArray(data.studentShell) || data.studentShell.length !== 2 ||
      !validText(data.worker, 4 << 20) || !validText(data.bridge, 65536) ||
      !validText(data.version, 64) || !validText(data.pyodide, 64) ||
      !Array.isArray(data.notices) || !data.notices.length || data.notices.length > 64) invalidRuntime();
  const assets = {};
  for (const key of ["pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
    if (!data.assets || !base64(data.assets[key], 16 << 20)) invalidRuntime();
    assets[key] = data.assets[key];
  }
  const notices = Array.from(data.notices, item => {
    if (!item || !validText(item.title, 512) || !validText(item.url, 2048) ||
        !validText(item.text, 1 << 20)) invalidRuntime();
    return {title:item.title, url:item.url, text:item.text};
  });
  const [head, tail] = Array.from(data.studentShell, part => {
    if (!base64(part, 1 << 20)) invalidRuntime();
    try {
      const bytes = Uint8Array.from(atob(part), ch => ch.charCodeAt(0));
      return new TextDecoder("utf-8", {fatal:true}).decode(bytes);
    } catch { invalidRuntime(); }
  });
  if (!head.startsWith("<!doctype html>") || !head.includes("Content-Security-Policy") ||
      !head.includes("connect-src 'none'") || /<script\b/i.test(head) ||
      !tail.trimStart().startsWith("<" + "script>") || !tail.trimEnd().endsWith("</html>") ||
      tail.includes('id="data"') || /공개 예제 \d+개를 통과했습니다/.test(tail)) invalidRuntime();

  const payload = {lessons:[lesson], worker:data.worker, bridge:data.bridge, assets, notices,
                   version:data.version, pyodide:data.pyodide};
  // A JSON script block still has HTML end-tag and comment parsing rules.
  const json = JSON.stringify(payload).replace(/</g, "\\u003c");
  const raw = new Blob([head, '<' + 'script type="application/json" id="data">', json, '<\/script>', tail]);
  if (raw.size > 24 * 1024 * 1024) invalidRuntime();
  const bytes = new Uint8Array(await raw.arrayBuffer());
  let packed;
  if (typeof CompressionStream === "function") {
    // Older browsers may support gzip but not ZIP's raw DEFLATE. STORE is a valid fallback.
    let stream;
    try { stream = new CompressionStream("deflate-raw"); } catch { /* STORE */ }
    if (stream) {
      const compressed = await new Response(raw.stream().pipeThrough(stream)).arrayBuffer();
      if (compressed.byteLength < bytes.length) packed = new Uint8Array(compressed);
    }
  }
  return singleZip("Autograde-Python-Lab.html", bytes, packed);
}
