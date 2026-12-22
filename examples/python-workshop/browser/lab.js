(() => {
"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("data").textContent);
$("data").remove();
const assigned = data.lessons.length === 1 && data.lessons[0].id === "assigned";
const source = $("source");
const modal = $("modal");
const runtimeFailure = "Python을 시작할 수 없습니다. 원본 HTML을 Chrome에서 다시 열어 주세요.";
const limit = 12000;
const symbols = ["for","if","[ ]","{ }"];
// Only a reviewed topic can be selected by an offline classroom link.
const initialLesson = Math.max(0,data.lessons.findIndex(item=>"#"+item.id===location.hash));
let active = null, drafts, lesson, state;

function element(tag, text = "", name = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (name) node.className = name;
  return node;
}
// The teacher supplies text. Never parse it as HTML, follow a Markdown URL,
// or turn an example image into an external request.
function emphasis(node, text) {
  let cursor = 0;
  for (const token of text.matchAll(/`([^`\n]+)`|(?<![\w*])\*\*([^*\n]+)\*\*/g)) {
    node.append(text.slice(cursor, token.index),
      token[1] ? element("code", token[1]) : element("strong", token[2]));
    cursor = token.index + token[0].length;
  }
  node.append(text.slice(cursor));
}
function problemText() {
  const lines = normalized(lesson.task).trim().split("\n");
  if (lines[0].replace(/^#\s+/,"").trim() === lesson.title.trim()) lines.shift();
  return lines.join("\n").trim();
}
function problemOverview() {
  const intro = problemText().split(/\n\s*\n|\n(?=#{1,6} )/, 1)[0].replace(/^#{1,6}\s+/,"");
  const target = $("task");
  target.replaceChildren();
  if (!intro || intro.startsWith("```")) {
    target.textContent = "문제 전체와 출력 규칙을 확인한 뒤 시작 코드를 완성하세요.";
  } else {
    emphasis(target, intro);
  }
}
function instructions() {
  const article = element("article", "", "problem");
  let list = null, block = null;
  for (const line of problemText().split("\n")) {
    if (/^```/.test(line)) {
      if (block) block = null;
      else { block = element("pre"); article.append(block); }
      list = null;
    } else if (block) {
      block.append(line+"\n");
    } else if (/^[-*] /.test(line)) {
      if (!list) { list = element("ul"); article.append(list); }
      const item = element("li");
      emphasis(item,line.slice(2));
      list.append(item);
    } else {
      list = null;
      if (!line.trim()) continue;
      const heading = /^#{1,6} /.test(line);
      const part = element(heading ? "h3" : "p");
      emphasis(part, heading ? line.replace(/^#{1,6} /,"") : line);
      article.append(part);
    }
  }
  const original = element("details");
  original.append(element("summary","교수자가 작성한 원문 보기"), element("pre",lesson.task));
  article.append(original);
  return article;
}
function button(label, action, name) {
  const node = element("button", label, name);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}
function tone(node, kind, text) {
  node.dataset.tone = kind;
  node.textContent = text;
}
// Match the grader and IDE exactly. A display convention must never affect a result.
const normalized = text => text.replace(/\r\n/g,"\n");
const display = text => normalized(text).replace(/\n$/, "");
const passes = (result, item) => !result.error && normalized(result.stdout) === normalized(item.output);
const trailing = text => text.length - text.replace(/\n+$/,"").length;
function difference(item, result) {
  const expected = normalized(item.output), actual = normalized(result.stdout);
  if (expected.replace(/\n+$/,"") === actual.replace(/\n+$/,"")) {
    return "마지막 줄바꿈 수가 다릅니다. 예상 "+trailing(expected)+"회, 실제 "+trailing(actual)+
      "회입니다. print()의 end 값과 추가 줄바꿈을 확인하세요.";
  }
  if (!actual) return "출력이 없습니다. 계산한 값을 print()로 출력했는지 확인하세요.";
  if (!expected) return "출력이 없어야 합니다. 안내 문구나 디버깅용 print()를 확인하세요.";
  const lines = actual.split("\n"), wanted = expected.split("\n");
  let i = 0;
  while (lines[i] === wanted[i]) i++;
  const line = (i+1)+"번째 줄";
  if (lines[i] === undefined) return line+"부터 출력이 부족합니다. 반복 횟수를 확인하세요.";
  if (wanted[i] === undefined) return line+"부터 불필요한 출력이 있습니다. print()의 위치를 확인하세요.";
  if (lines[i].replace(/[ \t]/g,"") === wanted[i].replace(/[ \t]/g,"")) {
    return line+"의 공백 또는 탭이 다릅니다. 줄 앞뒤의 공백과 print()의 sep 값을 확인하세요.";
  }
  return item.hint || line+"부터 다릅니다. 기대 출력과 값, 대소문자, 출력 순서를 비교하세요.";
}
function showIO(id, text, fallback, kind = "") {
  const node = $(id);
  const value = text == null ? "" : normalized(text);
  tone(node,kind,assigned ? (value || fallback) : (display(value) || fallback));
  const end = $(id+"-end");
  end.hidden = !assigned || !value;
  end.textContent = end.hidden ? "" : "끝 줄바꿈 "+trailing(value)+"회";
}
const latest = () => state.history[0]?.code === state.code ? state.history[0] : null;

function reset() {
  dispose();
  modal.close();
  $("body").replaceChildren();
  $("buttons").replaceChildren();
  modal.oncancel = null;
  drafts = data.lessons.map(item => ({
    code:assigned ? item.starter : item.example, history:[], total:0, best:null, selected:0, input:item.cases[0].input,
  }));
  $("lessons").hidden = assigned;
  $("lessons").replaceChildren(...(assigned ? [] : data.lessons).map((item,i) => {
    const tab = button(item.topic, () => switchTo(i));
    tab.prepend(element("span",symbols[i]));
    return tab;
  }));
  switchTo(initialLesson);
}
function switchTo(index) {
  dispose();
  lesson = data.lessons[index];
  state = drafts[index];
  $("title").textContent = lesson.title;
  if (assigned) problemOverview();
  else $("task").textContent = lesson.task;
  $("tips").hidden = assigned;
  $("hint").textContent = lesson.hint || "";
  $("tips").open = false;
  if (assigned) {
    document.title = lesson.title + " · Python 실습실";
    document.body.classList.add("assigned");
    $("rules").textContent = "문제 전체와 출력 규칙 보기 ↗";
    $("replace").title = "시작 코드 또는 저장한 Python 파일 열기";
    $("task").scrollTop = 0;
    $("task").tabIndex = $("task").scrollHeight > $("task").clientHeight ? 0 : -1;
  }
  $("cases").replaceChildren(...lesson.cases.map((item,i) => button("", () => {
    state.selected = i;
    renderCase();
  })));
  source.value = state.code;
  source.setSelectionRange(0,0);
  source.scrollTop = source.scrollLeft = 0;
  render();
}
function lineNumbers(fault) {
  const count = source.value.split("\n").length;
  const lines = $("lines");
  if (lines.childElementCount !== count) {
    lines.replaceChildren(...Array.from({length:count}, (_,i) => element("span",String(i+1))));
  }
  lines.querySelector(".fault")?.classList.remove("fault");
  if (fault) lines.children[fault-1]?.classList.add("fault");
  lines.scrollTop = source.scrollTop;
}
function plot(input) {
  const chart = $("plot");
  chart.hidden = lesson.id !== "02-signal";
  chart.replaceChildren();
  if (chart.hidden) return;
  chart.append(element("span","70","axis"));
  const values = input.trim().split(/\s+/).slice(1).map(Number);
  chart.setAttribute("role","img");
  chart.setAttribute("aria-label","신호 기준은 70입니다. " + values.map((v,i) =>
    (i+1)+"초 "+v+(v>=70?" 성공":" 실패")).join(", "));
  for (const value of values) {
    const track = element("div","","track");
    const bar = element("div","",value>=70?"bar-col":"bar-col weak");
    bar.style.height = Math.max(value,2)+"%";
    bar.append(element("b",String(value)));
    track.append(bar);
    chart.append(track);
  }
}
function errorHint(error) {
  if (/^(IndentationError|TabError)/.test(error)) return "같은 블록은 같은 수의 공백으로 들여쓰세요.";
  if (error.startsWith("SyntaxError")) return "표시한 줄과 그 앞줄에서 콜론, 괄호, 따옴표를 확인하세요.";
  if (error.startsWith("EOFError")) return "입력 줄 수와 input()을 호출한 횟수가 맞는지 확인하세요.";
  if (error.startsWith("NameError")) return "변수의 철자와 값을 처음 지정한 위치를 확인하세요.";
  if (error.startsWith("IndexError")) return "빈 리스트를 읽거나 마지막 위치를 넘었는지 확인하세요.";
  if (error.startsWith("ValueError")) return "값의 개수와 int()에 넣은 문자열을 확인하세요.";
  return "오류 메시지를 확인하고 코드를 다시 실행하세요.";
}
function renderCase() {
  const last = latest();
  const selected = state.selected;
  const item = lesson.cases[selected];
  const result = last?.results[selected];
  const issue = result?.error;
  const ok = result && passes(result,item);
  const kind = result ? (ok ? "ok" : "warn") : "";
  Array.from($("cases").children).forEach((node,i) => {
    const pass = last && passes(last.results[i],lesson.cases[i]);
    const status = last ? (pass?"통과":"확인 필요") : "실행 전";
    node.setAttribute("aria-label","예제 "+(i+1)+" · "+status);
    node.setAttribute("aria-pressed",String(i===selected));
    tone(node,last?(pass?"ok":"warn"):"","예제 "+(i+1)+(last?(pass?" ✓":" !"):""));
  });
  $("case-title").textContent = item.name;
  $("trace").hidden = !checkedTrace(item,result);
  showIO("given",item.input,"(입력 없음)");
  showIO("expected",item.output,"(출력 없음)");
  showIO("actual",issue ? null : result?.stdout,!result ? "—" : issue ? "오류" : "(출력 없음)",kind);
  plot(item.input);
  $("issue").hidden = !issue;
  $("error").textContent = issue ? (result.line ? result.line+"행 · " : "")+issue : "";
  $("jump").hidden = !issue || !result.line;
  lineNumbers(result?.line);
  const success = last?.count === lesson.cases.length;
  const feedback = !result ? "" : issue ? errorHint(issue) : !ok ? difference(item,result) :
    success && assigned ? "공개 연습 예제를 모두 통과했습니다. main.py를 저장한 뒤 수업 IDE에서 공식 제출하세요." :
    success ? "모든 연습 예제를 통과했습니다. 다른 입력에서도 같은 규칙이 적용되는지 확인해 보세요." :
    "기대 출력과 일치합니다. 느낌표가 있는 예제를 확인하세요.";
  tone($("feedback"),kind,feedback);
}
function render() {
  const last = latest();
  const n = lesson.cases.length;
  Array.from($("lessons").children).forEach((node,i) => {
    const draft = drafts[i];
    const done = draft.history[0]?.code === draft.code && draft.history[0].count === data.lessons[i].cases.length;
    node.setAttribute("aria-current",String(state===draft));
    node.classList.toggle("done",done);
    node.firstChild.textContent = done ? "✓" : symbols[i];
  });
  $("history").disabled = !state.total;
  const success = last?.count === n;
  tone($("count"), last ? (success?"ok":"warn") : "", last ? last.count+" / "+n+" 통과" : "");
  $("run-text").textContent = state.total ? "다시 실행" : "예제 실행";
  if (last) {
    const previous = last.previous == null ? "" : " · 이전 최고 "+last.previous+" / "+n;
    $("status").textContent = "실행 "+last.number+"회"+(previous || " · 예제를 선택해 출력을 비교하세요.");
  } else if (state.total) {
    $("status").textContent = "코드를 변경했습니다. 다시 실행해 현재 결과를 확인하세요.";
  } else {
    $("status").textContent = state.code === lesson.example ? "한 곳에 오류가 있습니다. 예제를 실행해 차이를 찾으세요." :
      assigned ? "코드를 작성한 뒤 공개 예제 "+n+"개를 실행해 보세요." : "코드를 작성한 뒤 예제 실행을 누르세요.";
  }
  renderCase();
}
function changeCode(text) {
  state.code = source.value = text;
  state.selected = 0;
  render();
  source.focus();
}
source.addEventListener("scroll", () => { $("lines").scrollTop = source.scrollTop; });
source.addEventListener("input", () => {
  state.code = source.value;
  render();
});
source.addEventListener("keydown", event => {
  if (event.isComposing || source.readOnly) return;
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    $("run").click();
    return;
  }
  if (event.key === "Backspace" && !event.ctrlKey && !event.metaKey && !event.altKey &&
      source.selectionStart === source.selectionEnd) {
    const end = source.selectionStart;
    const prefix = source.value.slice(0,end).split("\n").at(-1);
    // A single backspace on a blank indent takes "else:" back to the "if".
    // Leave Tab available for keyboard navigation between controls.
    if (/^( {4})+$/.test(prefix)) source.setSelectionRange(end-4,end);
  }
  if (event.key === "Enter" && !event.shiftKey) {
    const line = source.value.slice(0,source.selectionStart).split("\n").at(-1);
    const indent = line.match(/^\s*/)[0]+(line.trimEnd().endsWith(":")?"    ":"");
    if (indent && source.value.length+indent.length+1<=source.maxLength) {
      event.preventDefault();
      // insertText keeps this indent in the browser's native undo stack.
      if (!document.execCommand("insertText",false,"\n"+indent)) {
        source.setRangeText("\n"+indent,source.selectionStart,source.selectionEnd,"end");
        source.dispatchEvent(new Event("input"));
      }
    }
  }
});
$("jump").onclick = () => {
  const index = latest()?.results[state.selected]?.line;
  if (!index) return;
  const lines = source.value.split("\n");
  const start = lines.slice(0,index-1).reduce((sum,line)=>sum+line.length+1,0);
  source.focus();
  source.setSelectionRange(start,start+(lines[index-1]?.length||0));
  source.scrollTop = Math.max(0,(index-3)*parseFloat(getComputedStyle(source).lineHeight));
};

// Each run gets a fresh frame and worker. Only the matching port can deliver
// the result. The outer timer can stop Python even during a tight loop.
function busy(value) {
  source.readOnly = value;
  for (const id of ["run","replace","history","custom","export","guide","rules","trace"]) {
    $(id).disabled = value || (id==="history" && !state.total);
  }
  $("run-text").textContent = value ? "실행 중…" : state.total ? "다시 실행" : "예제 실행";
  $("stop").hidden = !value;
  $("shortcut").hidden = value;
}
function dispose() {
  if (!active) return;
  clearTimeout(active.timer);
  active.port.close();
  active.frame.remove();
  active = null;
  busy(false);
}
function execute(inputs,callback) {
  if (active) return;
  if (!source.value.trim()) {
    callback(null,"실행할 코드를 먼저 작성하세요.");
    return;
  }
  if (!window.Worker || !window.WebAssembly || !window.MessageChannel) {
    callback(null,runtimeFailure);
    return;
  }
  busy(true);
  const frame = document.createElement("iframe");
  frame.hidden = true;
  frame.title = "일회용 Python 실행 환경";
  frame.setAttribute("sandbox","allow-scripts");
  const {port1,port2} = new MessageChannel();
  const finish = (results,error) => {
    if (active?.frame !== frame) return;
    dispose();
    callback(results,error);
  };
  const timer = setTimeout(() => finish(null,"12초가 지나 실행을 멈췄습니다. 반복문의 종료 조건을 확인하세요."),limit);
  active = {custom:modal.open,frame,port:port1,timer,stop:()=>finish(null,"실행을 중지했습니다. 코드를 수정하고 다시 실행할 수 있습니다.")};
  port1.onmessage = ({data:reply}) => {
    const results = reply?.results;
    const valid = reply?.version === data.version && Array.isArray(results) && results.length === inputs.length &&
      results.every(row => row && typeof row.stdout==="string" && row.stdout.length<=8192 &&
        typeof row.error==="string" && row.error.length<=512 &&
        (row.line===null || (Number.isSafeInteger(row.line) && row.line>0 && row.line<=24001)));
    if (valid) finish(results);
    else finish(null,runtimeFailure);
  };
  frame.onload = () => {
    if (active?.frame !== frame) return;
    try {
      frame.contentWindow.postMessage({worker:data.worker,payload:{assets:data.assets,trace:lesson.id==="02-signal" && !active.custom},code:state.code,inputs},"*",[port2]);
    } catch {
      finish(null,runtimeFailure);
    }
  };
  frame.srcdoc = data.bridge;
  document.body.append(frame);
}
$("stop").onclick = () => active?.stop();
$("run").onclick = () => {
  $("status").textContent = "Python에서 연습 예제를 실행하고 있습니다…";
  execute(lesson.cases.map(item => item.input),(results,error) => {
    if (!results) {
      $("status").textContent = error;
      return;
    }
    const matches = results.map((row,i) => passes(row,lesson.cases[i]));
    const count = matches.filter(Boolean).length;
    state.history.unshift({results,count,number:++state.total,previous:state.best,code:state.code});
    if (state.history.length>10) state.history.pop();
    state.best = Math.max(count,state.best || 0);
    state.selected = Math.max(0,matches.indexOf(false));
    render();
    if (matchMedia("(max-width:900px)").matches) $("result-title").scrollIntoView({block:"start"});
  });
};
function show(title,nodes,actions=[]) {
  $("dialog-title").textContent = title;
  $("body").replaceChildren(...nodes);
  $("buttons").replaceChildren(...actions);
  $("buttons").hidden = actions.length===0;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
const paragraph = text => element("p",text);

// The table uses the actual end-of-iteration values recorded by the interpreter.
// Expected values only identify the first divergent step. Never invent a trace.
function checkedTrace(item,result) {
  if (lesson.id!=="02-signal" || !result || result.error) return null;
  const readings = item.input.trim().split(/\s+/).slice(1).map(Number);
  const trace = result.trace;
  if (!Array.isArray(trace) || trace.length!==readings.length || trace.length>10 ||
    !trace.every((step,i)=>step && step.signal===readings[i] &&
      [step.current,step.best].every(n=>Number.isSafeInteger(n) && n>=0 && n<=9999))) return null;
  return trace;
}
$("trace").onclick = () => {
  const i = state.selected;
  const item = lesson.cases[i];
  const trace = checkedTrace(item,latest()?.results[i]);
  if (!trace) return;
  const previous = checkedTrace(item,state.history[1]?.results[i]);
  const table = element("table");
  const header = table.createTHead().insertRow();
  for (const title of ["시간","신호","current","best"]) {
    const th = element("th",title);
    th.scope = "col";
    header.append(th);
  }
  const body = table.createTBody();
  let current = 0, best = 0, first = "", changed = "";
  for (const [index,step] of trace.entries()) {
    current = step.signal>=70 ? current+1 : 0;
    best = Math.max(best,current);
    const time = (index+1)+"초";
    const row = body.insertRow();
    const when = element("th",time);
    when.scope = "row";
    row.append(when);
    row.insertCell().textContent = String(step.signal);
    for (const key of ["current","best"]) {
      const cell = row.insertCell();
      const old = previous?.[index][key];
      if (old!=null && old!==step[key]) {
        cell.textContent = old+" → "+step[key];
        if (!changed) changed = time;
      } else cell.textContent = String(step[key]);
    }
    if (step.current!==current || step.best!==best) {
      if (!first) {
        row.dataset.tone = "warn";
        first = time+"에 처음 차이가 났습니다. 신호가 "+step.signal+"일 때 연속 길이는 "+current+
          ", 최고 기록은 "+best+"입니다.";
      }
    } else if (time===changed) row.dataset.tone = "ok";
  }
  show("변수 흐름 · 예제 "+(i+1),[
    paragraph("반복을 한 번 마칠 때마다 현재 연속 길이(current)와 지금까지의 최고 기록(best)을 읽었습니다."),
    ...(changed ? [paragraph("값이 바뀐 칸에는 직전 실행 → 이번 실행 순서로 표시합니다.")] : []),
    table,paragraph(first || (changed ? changed+"부터 기록이 달라졌습니다. " : "")+
      "모든 단계에서 두 변수의 값이 예상과 일치합니다."),
  ]);
};

const cancel = () => button("취소",()=>modal.close());
function confirm(title,message,label,action) {
  show(title,[paragraph(message)],[cancel(),button(label,()=>{modal.close();action();},"solid")]);
}
const unsupportedText = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff]/;
async function readPythonFile(file) {
  if (!/\.py$/i.test(file.name) || unsupportedText.test(file.name)) {
    throw new Error("확장자가 .py인 Python 파일을 선택하세요.");
  }
  // The editor counts UTF-16 units. Include room for a leading UTF-8 BOM.
  const tooLong = "편집기에는 24,000자까지 열 수 있습니다. 코드 길이를 확인하세요.";
  if (file.size>3*source.maxLength+3) throw new Error(tooLong);
  let bytes,code;
  try { bytes = await file.arrayBuffer(); }
  catch { throw new Error("파일을 읽지 못했습니다. 파일이 있는지 확인하고 다시 선택하세요."); }
  try {
    code = new TextDecoder("utf-8",{fatal:true}).decode(bytes).replace(/\r\n?/g,"\n");
  } catch { throw new Error("UTF-8 형식으로 저장한 Python 파일을 선택하세요."); }
  if (code.length>source.maxLength) throw new Error(tooLong);
  if (unsupportedText.test(code)) throw new Error("제어 문자가 들어 있습니다. 일반 텍스트로 저장한 Python 파일을 선택하세요.");
  if (!code.trim()) throw new Error("파일이 비어 있습니다. 작성한 코드가 있는 파일을 선택하세요.");
  return code;
}
function otherLesson(code) {
  const names = new Set(Array.from(code.matchAll(/^def[ \t]+(\w+)[ \t]*\(/gm),match=>match[1]));
  const matches = data.lessons.filter(item => names.has(/^def[ \t]+(\w+)[ \t]*\(/m.exec(item.starter)?.[1]));
  return matches.length===1 && matches[0]!==lesson ? matches[0] : null;
}
function importOptions() {
  const picker = element("input");
  picker.id = "codeFile";
  picker.type = "file";
  picker.accept = ".py";
  picker.hidden = true;
  picker.autocomplete = "off";
  const open = button("저장한 Python 파일 열기 · .py",()=>picker.click());
  open.id = "importCode";
  picker.onchange = async () => {
    const file = picker.files[0];
    picker.value = "";
    if (!file || !modal.open || !picker.isConnected) return;
    const draft = state, original = source.value;
    const message = paragraph("파일을 확인하고 있습니다…");
    message.id = "importMessage";
    message.setAttribute("role","status");
    const preview = element("pre");
    preview.id = "importPreview";
    preview.tabIndex = 0;
    preview.setAttribute("aria-label","선택한 파일의 코드 미리보기");
    const warning = paragraph("지금 편집 중인 코드를 바꿉니다. 코드 선택에서 적용 직전의 내용으로 한 번 되돌릴 수 있습니다.");
    warning.id = "draftWarning";
    preview.hidden = warning.hidden = true;
    // Each selection creates its own message. Closing, resetting or choosing a
    // different file detaches it before an outstanding read can update the UI.
    const current = () => modal.open && message.isConnected && state===draft && source.value===original;
    const apply = button("편집기에 적용",()=>{
      if (!current() || apply.disabled) return;
      draft.beforeImport = original;
      modal.close();
      changeCode(preview.textContent);
    },"solid");
    apply.id = "applyImport";
    apply.disabled = true;
    show("저장한 파일 확인",[
      element("h3",lesson.title),message,preview,warning,picker,
      paragraph("파일은 이 탭에서만 읽습니다. 적용해도 자동으로 실행하거나 제출하지 않습니다."),
    ],[cancel(),button("다시 선택",()=>picker.click()),apply]);
    $("close").focus();
    try {
      const code = await readPythonFile(file);
      if (!current()) return;
      const other = otherLesson(code);
      const same = code===original;
      const note = other ? "‘"+other.title+"’ 실습의 함수가 있습니다. 현재 실습에 맞는 파일인지 확인하세요." :
        same ? "현재 코드와 같습니다." : "파일 내용을 확인한 뒤 적용하세요.";
      tone(message,other?"warn":"",file.name+" · "+note);
      preview.textContent = code;
      preview.hidden = false;
      warning.hidden = same || original===lesson.example || original===lesson.starter;
      if (other) apply.textContent = "현재 실습에 적용";
      apply.disabled = same;
    } catch (error) {
      if (current()) tone(message,"warn",error.message);
    }
  };
  return [open,picker];
}
$("replace").onclick = () => {
  show("코드 선택",[
    paragraph("현재 편집 내용이 선택한 코드로 바뀝니다. 실행 기록은 유지됩니다."),
    ...(assigned ? [] : [button("예제 코드 · 한 곳의 오류 고치기",()=>{modal.close();changeCode(lesson.example);})]),
    button(assigned ? "과제 시작 코드로 되돌리기" : "시작 코드 · 함수 직접 작성하기",()=>{
      if (assigned && state.code !== lesson.starter) {
        confirm("시작 코드로 되돌릴까요?","편집 중인 코드가 사라집니다. 필요한 경우 먼저 main.py를 저장하세요.",
          "시작 코드로 되돌리기",()=>changeCode(lesson.starter));
      } else {
        modal.close();
        changeCode(lesson.starter);
      }
    }),
    ...importOptions(),
    ...(state.beforeImport===undefined ? [] : [button("파일 열기 전 코드로 되돌리기",()=>{
      confirm("이전 코드로 되돌릴까요?","현재 편집 내용이 파일을 열기 직전의 코드로 바뀝니다.","되돌리기",()=>{
        changeCode(state.beforeImport);
        delete state.beforeImport;
      });
    })]),
  ]);
};
$("rules").onclick = () => show(lesson.title,[
  assigned ? instructions() : element("p",lesson.task,"instructions"),
  ...(assigned ? [element("h3","공개 예제 출력 비교")] : [
    element("h3","입력"),paragraph(lesson.inputRule),element("h3","출력"),paragraph(lesson.outputRule),
  ]),
  paragraph("공백과 탭, 마지막 줄바꿈 수까지 맞춰 출력하세요. Windows와 Linux의 줄바꿈 형식은 동일하게 처리합니다."),
  paragraph("print()는 기본으로 끝에 줄바꿈을 하나 추가합니다. 마지막 줄바꿈이 없어야 한다면 print(value, end='')를 사용하세요."),
]);
$("history").onclick = function history() {
  const entries = state.history.map(entry => {
    const label = "실행 "+entry.number+"회 · "+entry.count+" / "+lesson.cases.length+" 통과";
    return button(label+"　›",()=>show(label,[element("pre",entry.code),
      paragraph("이 코드를 가져오면 현재 편집 내용이 바뀝니다. 결과는 다시 실행해 확인하세요.")],
      [button("기록 목록",history),button("코드 가져오기",()=>{modal.close();changeCode(entry.code);},"solid")]));
  });
  show("실행 기록", [paragraph(lesson.title+" · 최근 10회까지 이 탭에서만 보관합니다."), ...entries]);
};
$("custom").onclick = () => {
  const input = element("textarea");
  input.rows = 5;
  input.maxLength = 24000;
  input.value = state.input;
  input.autocomplete = "off";
  input.spellcheck = false;
  input.setAttribute("aria-label","직접 입력할 데이터");
  input.oninput = () => {
    state.input = input.value;
    output.textContent = "입력이 바뀌었습니다. 다시 실행하세요.";
  };
  const output = element("pre","직접 입력은 연습 통과 횟수와 실행 기록에 반영되지 않습니다.","output");
  output.setAttribute("role","status");
  const run = button("입력 실행",()=>{
    if (active) {
      active.stop();
      return;
    }
    run.textContent = "실행 중지";
    input.readOnly = true;
    output.textContent = "실행 중…";
    execute([input.value],(results,error) => {
      input.readOnly = false;
      run.textContent = "입력 실행";
      const result = results?.[0];
      output.textContent = error || (result.error ? (result.line ? result.line+"행 · " : "")+
        result.error+"\n"+errorHint(result.error) : display(result.stdout) || "(출력 없음)");
    });
  },"solid");
  show("직접 입력", [paragraph(assigned ? "문제에서 요구한 형식에 맞춰 입력하세요. 필요한 줄바꿈도 직접 넣으세요." : lesson.inputRule),
    input,element("h3","내 출력"),output],[run]);
  input.focus();
};
modal.addEventListener("close",()=>{
  if (modal.open) return;
  if (active?.custom) dispose();
  $("body").replaceChildren();
  $("buttons").replaceChildren();
});
$("export").onclick = () => confirm("main.py 저장",
  "공용 PC에서는 다음 사용자가 저장한 코드를 볼 수 있습니다. 개인 저장 장치를 선택하고, 다운로드 폴더에 남은 복사본을 확인하세요.",
  "파일 저장",()=>{
    const file = new Blob([source.value],{type:"text/plain;charset=utf-8"});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = "main.py";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  });
$("guide").onclick = () => {
  const licenses = element("details");
  licenses.append(element("summary","실행 환경과 오픈소스 고지"));
  for (const notice of data.notices) {
    licenses.append(element("h3",notice.title),paragraph(notice.url),element("pre",notice.text,"output"));
  }
  show("Python 실습실 사용 안내",[
    element("h3","1. 예상하고 실행하기"),paragraph(assigned ?
      "과제 설명을 읽고 main.py를 작성하세요. 예제 실행을 누르면 교수자가 지정한 공개 입력으로 코드를 실행합니다." :
      "편집창의 예제에는 오류가 하나 있습니다. 첫 예제의 출력을 예상한 뒤 예제 실행을 눌러 세 입력을 확인하세요."),
    element("h3","2. 고치고 비교하기"),paragraph(assigned ?
      "느낌표가 표시된 예제의 기대 출력과 내 출력을 비교하세요. 공백이나 마지막 줄바꿈 수가 달라도 결과가 달라집니다. 다시 실행하면 이번 통과 수와 이전 최고 기록을 확인할 수 있습니다." :
      "느낌표가 표시된 예제의 출력과 힌트를 살펴보세요. 반복문 예제의 변수 흐름 보기에서 처음 차이가 나는 순간을 찾을 수 있습니다. 코드를 수정하고 다시 실행하면 이번 통과 수와 이전 최고 기록이 표시됩니다."),
    paragraph("Enter로 줄을 바꾸면 들여쓰기가 유지됩니다. 들여쓰기 직후 Backspace로 공백 네 칸을 지울 수 있습니다."),
    element("h3","3. 직접 풀어 보기"),paragraph("코드 선택에서 시작 코드를 고르거나 직접 입력으로 다른 값을 시험하세요. 이 연습은 서버에 제출되지 않습니다. 공식 제출과 성적 확인은 수업 IDE에서 진행하세요."),
    element("h3","4. 저장한 코드 이어서 풀기"),paragraph("저장으로 받은 main.py를 열려면 "+(assigned ? "" : "같은 주제를 고른 뒤 ")+"코드 선택 → 저장한 Python 파일 열기를 누르세요. 파일 내용을 확인하고 편집기에 적용한 뒤 실행하세요."),
    paragraph("이 탭을 닫기 전 실습 종료를 누르세요. 저장한 파일은 별도로 정리하세요."),
    paragraph("Python "+data.version+" · Pyodide "+data.pyodide+" · 최대 12초, 출력 8,192바이트. 외부 패키지 설치를 지원하지 않습니다. 본인이 작성하거나 확인한 연습 코드만 실행하세요."),licenses,
  ]);
};
$("clear").onclick = () => {
  dispose();
  render();
  confirm("실습을 종료할까요?",(assigned ? "이 과제의 " : "네 실습의 ")+"작성 코드와 직접 입력, 실행 기록을 모두 지웁니다. PC에 저장한 파일은 남습니다.",
    "전체 초기화",()=>{reset();$("status").textContent="모든 실습을 초기화했습니다. 새로 연습할 수 있습니다.";window.scrollTo(0,0);});
};
$("version").textContent = data.version;
if (navigator.platform.includes("Mac")) $("shortcut").textContent = "⌘ + Enter";
window.addEventListener("pagehide",reset);
window.addEventListener("pageshow",event=>{if (event.persisted) reset();});
reset();
})();
