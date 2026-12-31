// Private faculty tool. Only the prebuilt archives and the public lesson array
// can leave the page as handouts. Never embed edited source in those files.
const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const editor = $("code");
const selected = {count:70, streak:70, best:3};
const states = new Map();
let current, lesson, state, pending;
const codeOf = key => key === "starter" ? lesson.starter : current[key];
const mode = () => ["starter","negative","solution"].find(key => editor.value === codeOf(key));
function node(tag, text, css) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (css) el.className = css;
  return el;
}

function openDialog(title, ...items) {
  $("dialogTitle").textContent = title;
  $("body").replaceChildren(...items);
  $("modal").showModal();
  $("modal").scrollTop = 0;
}
$("close").onclick = () => $("modal").close();
$("readme").onclick = () => openDialog("문제 전문과 힌트",node("pre",lesson.task));
$("notices").onclick = () => {
  openDialog("실행 환경과 라이선스",node("p", "Python " + runtimeData.version +
    " · Pyodide " + runtimeData.pyodide + " · 코드는 이 브라우저에서 실행됩니다."),
    ...runtimeData.notices.map(item => {
      const detail = node("details");
      detail.append(node("summary",item.title),node("pre",item.url + "\n\n" + item.text));
      return detail;
    }));
};

// Keep a rapid series of exports below the browser's download burst limit.
// Reopening the dialog must not reset the limit.
let recent = [];
function paceDownloads() {
  const now = performance.now();
  recent = recent.filter(start => now - start < 1400);
  const waiting = recent.length >= 3;
  for (const el of all("#practice,#starter,#instructor,#save")) el.disabled = waiting;
  const status = $("downloadStatus");
  if (status) {
    status.hidden = !waiting;
    status.textContent = waiting ? "브라우저의 연속 다운로드 제한을 피하기 위해 잠시 기다려 주세요." : "";
  }
}
function download(name, mime, ...parts) {
  const url = URL.createObjectURL(new Blob(parts, {type:mime}));
  const link = node("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  recent.push(performance.now());
  paceDownloads();
  setTimeout(paceDownloads, 1450);
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
$("export").onclick = () => {
  openDialog("수업용 파일 받기",$("downloads").content.cloneNode(true));
  paceDownloads();
  $("selected").textContent = lesson.title;
  const prefix = "Autograde-Python-" + current.kind + "-" + current.value + "-";
  for (const key of ["instructor","starter"]) {
    $(key).onclick = () => download(prefix + key + ".zip","application/zip",
      Uint8Array.from(atob(current[key]), c => c.charCodeAt(0)));
  }
  $("practice").onclick = () => download(prefix + "practice.html","text/html;charset=utf-8",
    payload.before, current.studentJson, payload.tail, payload.footer);
};
$("save").onclick = () => {
  download("main.py","text/plain;charset=utf-8",editor.value);
  state.saved = editor.value;
  updateMode();
};

// The third public case exposes the misconception demonstrated by the negative.
function showExample() {
  const example = lesson.cases[2];
  $("exampleName").textContent = example.name;
  const values = example.input.trim().split(" ").map(Number);
  const k = current.value;
  let indices = values.map((_,i) => i).filter(i => values[i] >= k);
  let why = k + "점과 같은 점수도 횟수에 포함합니다.";
  if (current.kind === "streak") {
    let run = [];
    indices = [];
    values.forEach((score,i) => {
      if (score >= k) run.push(i);
      else run = [];
      if (run.length > indices.length) indices = [...run];
    });
    why = "기록이 끊긴 뒤의 마지막 " + indices.length + "회가 가장 긴 구간입니다.";
  } else if (current.kind === "best") {
    indices = values.map((_,i) => i).sort((i,j) => values[j] - values[i]).slice(0,k);
    const sum = indices.reduce((acc,i) => acc + values[i],0);
    why = "상위 " + k + "개 합계 " + sum + "을 " + k + "로 나눈 몫을 구합니다.";
  }
  $("scores").replaceChildren(...values.map((v,i) => {
    const included = indices.includes(i), el = node("b",v,included ? "hit" : "");
    el.append(node("span",included ? " 포함 " : " 제외 ","sr"));
    return el;
  }));
  $("why").textContent = why;
  $("expected").textContent = example.output.trim();
}

function choose(kind,value) {
  if (pending) return;
  const variants = payload.rows.filter(row => row.kind === kind);
  value = value ?? selected[kind];
  current = variants.find(row => row.value === value);
  selected[kind] = value;
  lesson = JSON.parse(current.studentJson)[0];
  if (!states.has(current)) {
    states.set(current, {source:current.negative,best:null,previous:null,result:null,saved:null});
  }
  state = states.get(current);
  for (const el of all("[data-kind]")) el.setAttribute("aria-pressed",el.dataset.kind === kind);
  $("paramLabel").textContent = kind === "best" ? "반영 개수" : "기준 점수";
  $("parameter").replaceChildren(...variants.map(row =>
    new Option(row.value + (kind === "best" ? "개" : "점"),row.value,false,row === current)));
  $("task").textContent = lesson.task.split("\n\n")[1];
  showExample();
  editor.value = state.source;
  editor.scrollTop = editor.scrollLeft = 0;
  draw();
}

function updateMode() {
  const key = mode();
  for (const el of all("[data-code]")) el.setAttribute("aria-pressed",key === el.dataset.code);
  state.dirty = !key && editor.value !== state.saved;
  $("file").textContent = state.dirty ? "main.py · 수정 중" : "main.py";
  if (!state.result && !pending) {
    $("editorHint").textContent = state.dirty ? "편집한 코드는 따로 저장하세요." : "코드 수정은 모의 채점에만 적용됩니다.";
  }
}
function edit() {
  state.source = editor.value;
  updateMode();
  if (state.result || $("score").textContent !== "미실행") {
    state.result = null;
    draw();
  }
}
editor.oninput = edit;
window.addEventListener("beforeunload", event => {
  if ([...states.values()].some(item => item.dirty)) {
    event.preventDefault();
    event.returnValue = "";
  }
});
for (const el of all("[data-kind]")) el.onclick = () => choose(el.dataset.kind);
$("parameter").onchange = () => choose(current.kind,Number($("parameter").value));
for (const el of all("[data-code]")) el.onclick = () => {
  const next = codeOf(el.dataset.code);
  if (editor.value === next) return;
  if (state.dirty && !confirm("직접 수정한 코드가 사라집니다. 선택한 예시로 바꿀까요?")) return;
  editor.value = next;
  editor.scrollTop = editor.scrollLeft = 0;
  edit();
};

function describe(test, index, item, reveal) {
  const detail = node("details");
  const summary = node("summary");
  const points = item ? (item.passed ? "통과 · " + test.weight + "점" : "확인 필요 · 0점") : test.weight + "점";
  summary.append(node("strong",points,item ? (item.passed ? "pass" : "fail") : ""),
    node("span",(test.public ? "공개 " : "비공개 ") + (index + 1)), "　" + test.title);
  const info = node("div",null,"feedback");
  info.append(node("p",test.evaluation));
  if (item && !item.passed) {
    const problem = item.error ? (item.line ? item.line + "행 · " : "") + item.error :
      item.stdout.trim() === test.output.trim() ? "출력의 공백과 마지막 줄바꿈을 확인하세요." : "";
    if (problem) info.append(node("p",problem,"fail"));
    info.append(node("p","힌트 · " + test.hint));
  }
  // Private cases disclose a learning objective and feedback, never raw I/O.
  if (test.public) {
    const io = "입력  " + test.input.trim() + "\n기대  " + test.output.trim();
    info.append(node("pre",io + (item ? "\n실제  " + (item.stdout || "(출력 없음)") : "")));
  }
  detail.open = reveal;
  detail.append(summary,info);
  return detail;
}

function draw(message) {
  const result = state.result;
  const high = result ? state.previous : state.best;
  updateMode();
  $("actual").replaceChildren();
  if (result) {
    const row = result.checks[2];
    const value = row.error ? "오류" : !row.stdout ? "없음" :
      /^\d{1,6}\n$/.test(row.stdout) ? row.stdout.trim() : "출력 확인";
    $("actual").replaceChildren("실제 출력",node("strong",value,row.passed ? "pass" : "fail"));
    const link = node("a",result.total === 100 ? "결과 보기" : "수정 힌트 보기");
    link.href = "#results";
    $("editorHint").replaceChildren(node("strong",result.total + "점"),link);
  }
  $("score").textContent = result ? result.total + "점" : "미실행";
  $("best").textContent = high == null ? "" : "이전 최고 " + high + "점";
  let failed = result ? result.checks.findIndex(row => !row.passed) : -1;
  $("status").textContent = message || (!result ?
    "각 항목을 펼치면 평가 기준을 볼 수 있습니다. 이 점수는 서버에 기록되지 않습니다." :
    failed < 0 ? "5개 모두 통과했습니다. 수업용 파일을 받아 포털에서 검증하세요." :
    result.checks.filter(row => row.passed).length + "개 통과 · " +
    current.tests[failed].title + " 항목부터 확인하세요.");
  $("cases").replaceChildren(...current.tests.map((t,i) => describe(t,i,result?.checks[i],i === failed)));
}

function busy(value) {
  editor.readOnly = value;
  for (const el of all("[data-kind],[data-code],#parameter")) el.disabled = value;
  $("run").hidden = value;
  $("stop").hidden = !value;
  $("cases").setAttribute("aria-busy",value);
}
$("stop").onclick = () => pending?.abort();
$("run").onclick = async () => {
  if (pending) return;
  const control = new AbortController();
  pending = control;
  const source = editor.value;
  state.result = null;
  draw();
  busy(true);
  try {
    const checks = [];
    let total = 0;
    for (const test of current.tests) {
      $("score").textContent = (checks.length + 1) + " / 5";
      $("editorHint").textContent = "Python 실행 중 · " + $("score").textContent;
      $("status").textContent = "Python 실행 중 · " + test.title;
      const [output] = await runWorkshopPython(source,[test.input],control.signal);
      const passed = !output.error && output.stdout.replace(/\r\n/g,"\n") === test.output;
      if (passed) total += test.weight;
      checks.push({...output,passed});
    }
    if (control.signal.aborted || editor.value !== source) return draw("코드가 변경되었습니다. 다시 실행하세요.");
    state.previous = state.best;
    state.best = Math.max(state.best ?? 0,total);
    state.result = {total,checks};
    draw();
  } catch (error) {
    draw(error.message || "실행에 실패했습니다. 원본 HTML을 Chrome에서 다시 열어 주세요.");
    $("score").textContent = control.signal.aborted ? "중지됨" : "실행 실패";
  } finally {
    pending = null;
    updateMode();
    busy(false);
  }
};
choose("count");
