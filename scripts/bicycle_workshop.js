// The builder runs this script with payload, lesson, runtimeData and runWorkshopPython in scope.
const byId = id => document.getElementById(id);
const all = selector => Array.from(document.querySelectorAll(selector));
const edit = byId("source");
const modal = byId("popup");
const body = byId("modalBody");
const text = (id, value) => { byId(id).textContent = value; };
const show = (id, visible) => { byId(id).hidden = !visible; };
function node(tag, value, style) {
  const el = document.createElement(tag);
  if (value != null) el.textContent = value;
  if (style) el.className = style;
  return el;
}
function button(label, handler, id, style) {
  const el = node("button", label, style);
  if (id) el.id = id;
  el.onclick = handler;
  return el;
}
function press(group, selected) {
  for (const item of all(group)) item.setAttribute("aria-pressed", String(item === selected));
}
function dialog(title, ...content) {
  text("modalTitle", title);
  body.replaceChildren(...content);
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  byId("dismiss").focus({preventScroll:true});
}
function close() {
  cancelTrial();
  modal.close();
  body.replaceChildren();
}
byId("dismiss").onclick = close;
modal.oncancel = () => { cancelTrial(); body.replaceChildren(); };
function confirmChange(title, message, label, id, action) {
  const actions = node("div", null, "row buttons");
  actions.append(button("취소", close), button(label, () => { close(); action(); }, id, "primary"));
  dialog(title, node("p", message), actions);
}

const attempts = [];
const latest = () => attempts[0];
const maxSaved = 50;
let activeRun = null;
let baseline = lesson.partial;
let focusedCase = 0;
let older, newer;
const originalGuess = byId("guess").textContent;

function selectPage(id) {
  if (activeRun) return;
  for (const tab of all("[data-panel]")) {
    const selected = tab.dataset.panel === id;
    show(tab.dataset.panel, selected);
    if (selected) tab.setAttribute("aria-current","page");
    else tab.removeAttribute("aria-current");
  }
  if (id === "compare") displayHistory();
  if (id === "materials" && !byId("portalPhoto").hasAttribute("src")) {
    choosePhoto(document.querySelector("[data-photo=queue]"));
  }
  document.querySelector(".skip").href = "#" + id;
  document.querySelector("#" + id + " h1").focus({preventScroll:true});
  window.scrollTo(0, 0);
}
for (const el of all("[data-panel],[data-go]")) el.onclick = () => selectPage(el.dataset.panel || el.dataset.go);
byId("compareNow").onclick = () => selectPage("compare");
for (const el of all("[data-choice]")) {
  el.onclick = () => {
    press("[data-choice]", el);
    text("guess", {
      "0": "무료인 시간은 25분까지입니다. 초과한 1분을 올림하면 한 단위가 됩니다.",
      "700": "맞습니다. 초과한 1분도 한 단위입니다. 코드도 700을 출력할까요?",
      "1400": "초과한 시간은 1분입니다. 두 번째 단위 요금은 41분부터 붙습니다."
    }[el.dataset.choice]);
  };
}
byId("rules").onclick = () => {
  const blocks = lesson.task.split("\n\n").slice(1).map(block => {
    const heading = block.startsWith("## ");
    return node(heading ? "h3" : "p", block.replace(/^## /, "").replaceAll(String.fromCharCode(96), "").replace(/^- /gm, "• "));
  });
  dialog("자전거 대여료 계산", ...blocks);
};

// An ad hoc run is never a submission. It uses the editor snapshot, not the last graded source.
let trial = null;
function cancelTrial() {
  trial?.abort();
  trial = null;
}
function openTrial(initial) {
  const source = edit.value;
  const field = node("div", null, "trialField");
  const label = node("label", "대여 시간(분)");
  const input = node("input");
  input.id = label.htmlFor = "minutes";
  input.inputMode = "numeric";
  input.autocomplete = "off";
  input.value = initial;
  input.setAttribute("aria-describedby", "trialHelp");
  const help = node("p", "1~1,440분 중 정수를 입력하세요. 지금 편집 중인 코드로 한 번 실행합니다. 점수와 풀이 기록은 바뀌지 않습니다.");
  help.id = "trialHelp";
  const result = node("div");
  result.id = "tryResult";
  result.setAttribute("role", "status");
  const presets = node("div", null, "row options");
  const submit = button("한 번 실행", execute, "runTrial", "primary");
  function clear() {
    result.replaceChildren();
    input.removeAttribute("aria-invalid");
    press("#modalBody .options button", Array.from(presets.children).find(b => b.value === input.value));
  }
  for (const minutes of ["25","26","40","41"]) {
    const pick = button(minutes + "분", () => { input.value = minutes; clear(); });
    pick.value = minutes;
    presets.append(pick);
  }
  function lock(busy) {
    input.disabled = busy;
    for (const el of presets.children) el.disabled = busy;
    submit.textContent = busy ? "실행 중지" : "한 번 실행";
  }
  async function execute() {
    if (trial) {
      cancelTrial();
      lock(false);
      result.replaceChildren(node("p", "실행을 중지했습니다.", "notice"));
      return;
    }
    const raw = input.value.trim();
    if (!/^\d{1,4}$/.test(raw) || Number(raw) < 1 || Number(raw) > 1440) {
      result.replaceChildren(node("p", "1부터 1440까지의 정수만 입력하세요.", "notice"));
      input.setAttribute("aria-invalid", "true");
      input.focus();
      return;
    }
    const control = trial = new AbortController();
    const minutes = Number(raw);
    const extra = Math.max(0,minutes-25);
    const units = Math.ceil(extra/15);
    const expected = Math.min(units*700,4200);
    const item = {stdin: minutes + "\n", expected: expected + "\n"};
    lock(true);
    result.replaceChildren(node("p", "현재 코드로 실행하고 있습니다."));
    try {
      const [row] = await runWorkshopPython(source, [item.stdin], control.signal);
      if (trial !== control) return;
      const passed = !row.error && row.stdout.replace(/\r\n/g,"\n") === item.expected;
      const why = !extra ? "25분까지는 무료입니다." :
        "초과 " + extra + "분을 올림하면 " + units + "단위입니다." +
        (units > 6 ? " 최대 요금 4,200원을 적용합니다." : "");
      const tip = node("div", null, passed ? "guide" : "notice");
      tip.append(node("strong", passed ? "기대 출력과 같습니다." : "출력을 다시 확인하세요."),
        node("div", row.error || why));
      if (!row.error && !passed && row.stdout.trim() === String(expected)) {
        tip.append(node("div","공백(·), 줄바꿈(↵), 탭(⇥)을 확인하세요."));
      }
      result.replaceChildren(ioGrid({item, result:row, passed}), tip);
    } catch (error) {
      if (trial === control) result.replaceChildren(node("p", error.message, "notice"));
    } finally {
      if (trial === control) {
        trial = null;
        lock(false);
      }
    }
  }
  field.append(label, input, submit);
  input.oninput = clear;
  input.onkeydown = event => {
    if (event.key === "Enter" && !event.isComposing && !event.repeat) {
      event.preventDefault();
      execute();
    }
  };
  dialog("입력값 직접 테스트", help, presets, field, result);
  clear();
  input.select();
}
byId("tryInput").onclick = () => openTrial("26");
byId("concept").onclick = () => openTrial("40");

function changeSource(source, status) {
  edit.value = source;
  edit.scrollTop = edit.scrollLeft = 0;
  edit.setSelectionRange(0,0);
  updateEditor(status);
}
function updateEditor(status) {
  const count = edit.value.split("\n").length;
  text("numbers", Array.from({length: count}, (_,i) => i + 1).join("\n"));
  byId("numbers").scrollTop = edit.scrollTop;
  show("problem", false);
  const record = latest();
  const changed = record && record.source !== edit.value;
  show("dirty", changed);
  text("editorStatus", status || (record && !changed ? record.number + "회차 코드" : "편집 중"));
  text("runLabel", record ? "다시 실행하고 채점" : "실행하고 채점");
  if (record) updateAssistance();
}
edit.oninput = () => updateEditor();
edit.onscroll = () => { byId("numbers").scrollTop = edit.scrollTop; };
edit.onkeydown = event => {
  if (!event.isComposing && (event.metaKey || event.ctrlKey) && event.key === "Enter") {
    event.preventDefault();
    if (!activeRun && !event.repeat) run();
  }
};
function replaceSource(source, name) {
  const apply = () => {
    selectPage("work");
    baseline = source;
    changeSource(source, name);
    edit.focus();
  };
  if (source !== edit.value && edit.value !== baseline) {
    confirmChange("현재 코드를 바꿀까요?", "아직 실행하지 않은 수정 내용은 사라집니다. 필요하면 취소하고 .py 파일로 먼저 저장하세요.",
      "코드 바꾸기", "confirmReplace", apply);
  } else {
    close();
    apply();
  }
}
byId("load").onclick = () => dialog("시작할 코드 선택",
  node("p", "편집기의 코드를 교체합니다. 이미 채점한 풀이는 풀이 비교에 남습니다."),
  button("오류가 있는 예시로 돌아가기", () => replaceSource(lesson.partial, "수정 전 예시"), "partial", "opt"),
  button("학생용 빈 함수부터 작성하기", () => replaceSource(lesson.starter, "학생용 시작 코드"), "starter", "opt"),
  button("예시 정답 불러오기", () => confirmChange("예시 정답을 표시할까요?",
    "학생이 화면을 보고 있다면 정답이 공개됩니다. 현재 편집하던 코드도 교체됩니다.",
    "정답 표시", "showSolution", () => replaceSource(lesson.solution, "예시 정답")), "solution", "opt")
);
byId("reset").onclick = () => confirmChange("시연을 처음부터 시작할까요?",
  "편집 중인 코드와 이 창의 모의 점수, 풀이 기록이 모두 사라집니다. 이미 저장한 파일은 유지됩니다.",
  "시연 초기화", "confirmReset", () => {
    attempts.length = 0;
    older = newer = undefined;
    for (const id of ["records","older","newer","before","after","publicCases","feedback","testDetail",
                      "delta","best","passed","downloadStatus","live","compareHelp","problem"]) text(id, "");
    for (const id of ["historyCount","recordNumber","score"]) text(id, "0");
    press("[data-choice]", null);
    choosePhoto(document.querySelector("[data-photo=queue]"));
    text("guess", originalGuess);
    text("rightTitle", "결과 예측");
    show("prediction", true);
    show("results", false);
    baseline = lesson.partial;
    changeSource(baseline, "수정 전 예시");
    selectPage("work");
  });

function busy(running) {
  edit.readOnly = running;
  for (const el of all("#reset,#load,[data-panel],#saveCode,#rules,#tryInput,#concept,#notices,#run")) el.disabled = running;
  show("prediction", !running && !latest());
  show("progress", running);
  show("results", !running && latest());
  show("run", !running);
  show("stop", running);
  if (running) byId("stop").focus({preventScroll:true});
}
function previousBest(record) {
  return record.best == null ? "없음" : record.best + "점";
}
async function run() {
  if (activeRun || modal.open) return;
  const source = edit.value;
  const control = new AbortController();
  activeRun = control;
  busy(true);
  show("problem", false);
  text("rightTitle", "모의 채점 중");
  text("editorStatus", "실행 중");
  byId("meter").value = 0;
  let finished = false;
  try {
    const rows = [];
    for (const item of lesson.cases) {
      text("progressText", (rows.length + 1) + " / " + lesson.cases.length + "  ·  " +
        (item.public ? "공개 예제 " + item.stdin.trim() + "분" : "비공개 항목") + " 확인 중");
      const [result] = await runWorkshopPython(source, [item.stdin], control.signal);
      control.signal.throwIfAborted();
      const passed = !result.error && result.stdout.replace(/\r\n/g, "\n") === item.expected;
      rows.push({item, result, passed});
      byId("meter").value = rows.length;
    }
    const prior = latest();
    const record = {
      source, rows, number: prior ? prior.number + 1 : 1,
      best: prior ? Math.max(prior.score, prior.best ?? 0) : null,
      score: rows.reduce((s, row) => s + (row.passed ? row.item.points : 0), 0)
    };
    attempts.unshift(record);
    if (attempts.length > maxSaved) attempts.pop();
    baseline = source;
    newer = record;
    older = prior || record;
    displayScore(record);
    finished = true;
  } catch (error) {
    const message = error.name === "AbortError" || error.name === "TimeoutError" ||
      !source.trim() || source.length > 24000 ? error.message :
      "Python 실행 환경을 열지 못했습니다. 작성한 코드를 .py로 저장하고 원본 HTML을 Chrome에서 다시 여세요.";
    text("problem", message + " 새 점수는 기록되지 않았습니다.");
    show("problem", true);
    text("rightTitle", latest() ? "직전 완료 결과" : "실행 미완료");
    text("editorStatus", "실행 미완료");
  } finally {
    activeRun = null;
    busy(false);
    byId("rightTitle").focus({preventScroll:true});
    if (window.innerWidth <= 990 || finished && byId("outcome").getBoundingClientRect().top < 0) {
      byId("outcome").scrollIntoView({block:"start"});
    }
  }
}
byId("run").onclick = run;
byId("stop").onclick = () => activeRun?.abort();

function state(row) {
  return row.passed ? "pass" : "fail";
}
function displayScore(record) {
  text("rightTitle", "모의 채점 결과");
  text("recordNumber", record.number);
  text("score", record.score);
  text("historyCount", record.number);
  text("best", previousBest(record));
  text("passed", record.rows.filter(r => r.passed).length + " / " + record.rows.length);
  text("live", record.number + "회차 " + record.score + "점, 이전 최고 " + previousBest(record));
  const rows = record.rows.filter(row => row.item.public);
  byId("publicCases").replaceChildren(...rows.map((row, i) => {
    const el = button((row.passed ? "✓ " : "! ") + row.item.stdin.trim() + "분", () => displayCase(i));
    el.dataset.state = state(row);
    el.setAttribute("aria-label", row.item.stdin.trim() + "분 " + (row.passed ? "통과" : "실패") + " 결과 보기");
    return el;
  }));
  const firstError = rows.findIndex(row => !row.passed);
  displayCase(firstError < 0 ? 0 : firstError);
  updateEditor();
}
function ioGrid(row) {
  const box = node("div", null, "ios");
  const output = row.result.stdout.replace(/\r\n/g, "\n");
  const whitespace = !row.passed && !row.result.error && output.trim() === row.item.expected.trim();
  const showText = value => whitespace ? value.replaceAll(" ", "·").replaceAll("\n", "↵").replaceAll("\t", "⇥") : value.trimEnd();
  for (const [label, value] of [["입력(분)", row.item.stdin.trim()], ["기대 출력", showText(row.item.expected)],
      ["실제 출력", showText(output) || (row.result.error ? "오류" : "출력 없음")]]) {
    const part = node("div");
    const pre = node("pre", value);
    if (value.length > 25) pre.tabIndex = 0;
    part.append(node("span", label, "small"), pre);
    box.append(part);
  }
  return box;
}
const publicRow = () => latest().rows.filter(row => row.item.public)[focusedCase];
function displayCase(index) {
  focusedCase = index;
  const row = publicRow();
  const {item, result, passed} = row;
  const feedback = byId("feedback");
  const privateFail = latest().rows.some(r => !r.item.public && !r.passed);
  const allPublicPass = latest().rows.every(r => !r.item.public || r.passed);
  press("#publicCases button", all("#publicCases button")[index]);
  byId("testDetail").replaceChildren(ioGrid(row));
  feedback.classList.toggle("attention", !passed || allPublicPass && privateFail);
  feedback.replaceChildren(node("strong", item.label + " · " + (passed ? item.points + "점 획득" : "다시 확인")));
  if (result.error) {
    feedback.append(node("div", (result.line ? result.line + "행 · " : "") + result.error));
    feedback.append(node("small", "입력은 정수 한 줄입니다. 오류가 난 줄과 그 바로 앞줄을 확인하세요."));
  } else if (passed) {
    feedback.append(item.evaluation);
    if (allPublicPass && privateFail) feedback.append(node("small", "공개 예제는 통과했지만 비공개 항목에서 감점됐습니다. 남는 시간과 최대 요금을 확인하세요."));
    if (latest().score === 100) feedback.append(node("small", "다섯 항목을 모두 통과했습니다. 풀이 비교에서 수정 전후를 확인하세요."));
  } else if (result.stdout.trim() === item.expected.trim()) {
    feedback.append("값은 맞습니다. 출력은 정수 한 줄이어야 합니다. 공백(·), 줄바꿈(↵), 탭(⇥)을 확인하세요.");
  } else {
    feedback.append(item.hint);
  }
  updateAssistance();
}
const oldExpression = "extra_minutes // 15";
function canRepair() {
  return edit.value === lesson.partial && publicRow().item.stdin === "26\n" && !publicRow().passed;
}
function updateAssistance() {
  const same = latest().source === edit.value;
  const repair = same && canRepair();
  const locate = repair || !!(same && publicRow().result.line);
  show("helpActions", locate);
  show("repair", repair);
  show("locate", locate);
}
byId("locate").onclick = () => {
  const lines = edit.value.split("\n");
  const number = canRepair() ? 3 : publicRow().result.line;
  if (!number || number > lines.length) return;
  const start = canRepair() ? edit.value.indexOf(oldExpression) : lines.slice(0,number-1).join("\n").length + (number > 1 ? 1 : 0);
  const length = canRepair() ? oldExpression.length : lines[number-1].length;
  edit.focus();
  edit.setSelectionRange(start, start + length);
  edit.scrollTop = Math.max(0, number - 4) * parseFloat(getComputedStyle(edit).lineHeight);
  edit.scrollLeft = 0;
  text("live", number + "행을 선택했습니다.");
};
byId("repair").onclick = () => {
  if (!canRepair()) return;
  const diff = node("pre");
  diff.append(node("span", "− " + lesson.partial.split("\n")[2].trim(), "minus"), "\n",
              node("span", "+ " + lesson.solution.split("\n")[2].trim(), "plus"));
  dialog("3행에서 남은 시간 올림하기",
    node("p", "초과 시간이 1분이면 1을 15로 나눈 몫은 0입니다. 14를 더한 뒤 나누면 1분부터 15분까지 모두 한 단위가 됩니다."),
    diff, node("p", "초과 시간이 0분이면 14 // 15도 0입니다. 무료 구간에는 요금이 붙지 않습니다."),
    button("3행 바꾸기", () => {
      if (!canRepair()) return;
      close();
      changeSource(lesson.solution, "3행 수정 · 다시 채점하세요");
      byId("run").focus();
    }, "applyRepair", "primary"));
};

// Bound comparison work even for a pasted file with thousands of short lines.
function matchedLines(a, b) {
  const left = new Set(), right = new Set();
  const mark = (i,j) => { left.add(i); right.add(j); };
  let start = 0, endA = a.length, endB = b.length;
  while (start < endA && start < endB && a[start] === b[start]) {
    mark(start, start);
    start++;
  }
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) mark(--endA, --endB);
  const m = endA-start, n = endB-start;
  const limited = m*n > 60000;
  if (m && n && !limited) {
    const lengths = Array.from({length:m+1}, () => new Uint16Array(n+1));
    for (let i=m-1; i>=0; i--) for (let j=n-1; j>=0; j--) {
      lengths[i][j] = a[start+i] === b[start+j] ? lengths[i+1][j+1]+1 :
        Math.max(lengths[i+1][j], lengths[i][j+1]);
    }
    let i = 0, j = 0;
    while (i<m && j<n) {
      if (a[start+i] === b[start+j]) mark(start+i++, start+j++);
      else if (lengths[i+1][j] >= lengths[i][j+1]) i++;
      else j++;
    }
  }
  return {left, right, limited};
}
function listCode(id, lines, common, sign, style) {
  const fragment = document.createDocumentFragment();
  lines.forEach((line, index) => {
    const changed = !common.has(index);
    const prefix = String(index+1).padStart(2) + (changed ? " " + sign + " " : "   ");
    fragment.append(node("span", prefix + line, changed ? style : ""));
  });
  byId(id).replaceChildren(fragment);
  byId(id).scrollTop = byId(id).scrollLeft = 0;
}
function diffText(value) {
  return value === 0 ? "점수 변화 없음" : (value > 0 ? "+" : "−") + Math.abs(value) + "점";
}
function displayDiff() {
  byId("older").value = older.number;
  byId("newer").value = newer.number;
  const from = older.source.split("\n"), to = newer.source.split("\n");
  const {left, right, limited} = matchedLines(from, to);
  listCode("before", from, left, "−", "minus");
  listCode("after", to, right, "+", "plus");
  text("delta", attempts.length === 1 ? "첫 풀이 " + newer.score + "점 · 다시 실행하면 바뀐 줄을 볼 수 있습니다." :
    older === newer ? "같은 회차입니다. 서로 다른 풀이를 선택해 보세요." :
    older.score + "점 → " + newer.score + "점 · " + diffText(newer.score - older.score));
  text("compareHelp", newer.number + "회차의 이전 최고 " + previousBest(newer) + " · " +
    (limited ? "긴 코드이므로 바뀐 구간 전체를 표시합니다." :
      older.source === newer.source ? "같은 코드입니다." :
      "빠진 줄 " + (from.length-left.size) + "개, 추가된 줄 " + (to.length-right.size) + "개"));
  text("resume", newer.number + "회차 코드로 이어서 편집");
}
function displayHistory() {
  show("firstTime", !attempts.length);
  show("history", attempts.length);
  if (!attempts.length) return;
  for (const id of ["older", "newer"]) {
    const select = byId(id);
    select.replaceChildren(...attempts.map(a => new Option(a.number + "회차 · " + a.score + "점", a.number)));
    select.onchange = () => {
      const record = attempts.find(a => a.number === Number(select.value));
      if (id === "older") older = record;
      else newer = record;
      displayDiff();
    };
  }
  text("historyNote", "이전 최고점은 각 회차 이전의 모든 완료 결과로 계산합니다. 코드 비교는 최근 " + maxSaved + "회까지 가능합니다.");
  byId("records").replaceChildren(...attempts.map((record,i) => {
    const row = node("div",null,"row");
    const prior = attempts[i+1];
    row.append(node("span",record.number + "회차"), node("span", record.score + "점"),
      node("span", "이전 최고 " + previousBest(record), "muted"),
      node("span", prior ? diffText(record.score - prior.score) : record.number === 1 ? "첫 실행" : "이전 풀이 없음"),
      button(record.number + "회차 보기", () => {
        newer = record;
        older = prior || attempts[i-1] || record;
        displayDiff();
        byId("older").focus();
        byId("delta").scrollIntoView({block:"start"});
      },null,"plain"));
    return row;
  }));
  displayDiff();
}
byId("resume").onclick = () => replaceSource(newer.source, newer.number + "회차 불러옴");

// Downloads are explicit. Neither user code nor a score goes into either ZIP.
const downloads = new Set();
function release(url) {
  if (downloads.delete(url)) URL.revokeObjectURL(url);
}
function save(name, bytes, type) {
  const link = node("a");
  const url = URL.createObjectURL(new Blob([bytes], {type}));
  downloads.add(url);
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => release(url), 30000);
}
function saveZip(key, name) {
  const binary = atob(payload.exports[key]);
  const data = new Uint8Array(binary.length);
  for (let i=0; i<binary.length; i++) data[i] = binary.charCodeAt(i);
  save(name, data, "application/zip");
  text("downloadStatus", "브라우저의 다운로드 목록에서 " + name + " 파일을 확인하세요.");
}
byId("saveCode").onclick = () => {
  save("main.py", edit.value, "text/plain;charset=utf-8");
  text("editorStatus", "main.py 저장 요청");
};
byId("studentZip").onclick = () => saveZip("student", "Autograde-Python-Student-Practice.zip");

function guardPrivate(title, warning, label, id, action) {
  const checkbox = node("input");
  checkbox.type = "checkbox";
  checkbox.id = "privateCheck";
  checkbox.autocomplete = "off";
  const consent = node("label");
  consent.append(checkbox, "화면 공유를 멈췄으며 교수자만 확인합니다.");
  const proceed = button(label, () => {
    if (modal.open && checkbox.checked && !document.hidden) action();
  }, id, "primary");
  proceed.disabled = true;
  checkbox.onchange = () => { proceed.disabled = !checkbox.checked; };
  dialog(title, node("p", warning, "notice"), consent, proceed);
}
byId("instructorZip").onclick = () => guardPrivate("교수자용 과제 등록 파일",
  "예시 정답, 오답과 비공개 채점 기준이 들어 있습니다. 개인 폴더에 저장하고 학생에게 공유하지 마세요.",
  "교수자용 ZIP 저장", "savePrivate", () => {
    close();
    saveZip("instructor", "Autograde-Python-Instructor-25min-1.5.zip");
  });
byId("openPrivate").onclick = () => guardPrivate("비공개 채점 항목 열기",
  "비공개 입력과 기대 출력이 표시됩니다. 시연 중에는 학생에게 공개하지 마세요.", "비공개 항목 확인", "viewPrivate", () => {
    const record = latest();
    const list = node("div");
    list.id = "privateCases";
    for (const row of record.rows.filter(r => !r.item.public)) {
      const block = node("div");
      const title = node("h3", row.item.label + (row.passed ? " · 통과" : " · 실패"));
      title.dataset.state = state(row);
      block.append(title, ioGrid(row), node("p", row.result.error || (row.passed ? row.item.evaluation : row.item.hint)));
      list.append(block);
    }
    dialog(record.number + "회차 · 교수자 전용", list, button("확인하고 닫기", close, "privateClose", "primary"));
  });
document.addEventListener("visibilitychange", () => {
  if (document.hidden && (byId("privateCheck") || byId("privateCases"))) close();
});
window.addEventListener("pagehide", () => {
  activeRun?.abort();
  if (modal.open) close();
  downloads.forEach(release);
});

function choosePhoto(el) {
  const id = el.dataset.photo;
  press("[data-photo]", el);
  const description = {
    queue: "수강 승인 · 교수자가 학생의 신청과 수강 명단을 대조하고 승인합니다.",
    improvement: "학생 결과 · 방금 제출한 풀이의 점수와 이전 최고점을 구분해 보여 줍니다.",
    teacher: "교수자 이력 · 학생의 재제출 시점과 회차별 변화를 살펴봅니다."
  }[id];
  text("explain", description);
  byId("portalPhoto").alt = "모의 수업 포털 화면. " + description;
  byId("portalPhoto").src = payload.photos[id];
}
for (const el of all("[data-photo]")) el.onclick = () => choosePhoto(el);
byId("notices").onclick = () => {
  const notices = runtimeData.notices.map(item => {
    const detail = node("details");
    detail.append(node("summary",item.title), node("pre", item.url + "\n\n" + item.text));
    return detail;
  });
  dialog("Python 실행 환경과 고지",
    node("p", "Python " + runtimeData.version + " · Pyodide " + runtimeData.pyodide + " · 인터넷 연결 없이 이 파일에서 실행합니다."),
    ...notices);
};

changeSource(baseline, "수정 전 예시");
document.querySelector("main").hidden = false;
show("loading", false);
