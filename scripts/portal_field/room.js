const $ = id => document.getElementById(id);
const clock = ms => new Date(ms).toLocaleString("ko-KR", {dateStyle:"short", timeStyle:"medium"});
const outcomes = {passed:"통과", failed:"확인 필요", missing:"미수집", recheck:"재점검"};
const findings = {ok:"통과", unsupported:"지원 확인", timeout:"시간 초과", runtime:"실행 오류", mismatch:"결과 불일치", skipped:"미실시"};
const nextSteps = {
  unsupported:"최신 Chrome에서 원본을 열고 실행 기능이 허용되어 있는지 실습실 담당자와 확인하세요.",
  timeout:"다른 탭과 프로그램을 닫고 다시 점검하세요. 한 단계가 12초를 넘기면 중단됩니다.",
  runtime:"원본 HTML을 Chrome에서 다시 열고 같은 문제가 반복되면 담당자와 브라우저 설정을 확인하세요.",
  mismatch:"같은 회차의 파일을 다시 받아 실행하세요. 계속 다르면 해당 PC의 수업 사용을 보류하세요.",
  ok:"이 파일에서 두 실행을 확인했습니다. 학교망 접속과 제출은 수업 진행 확인에서 기록하세요."
};
const tests = [
  ["publish","교수자 과제 공개","담당 교수가 직접 예제를 수정하고 정답·오답을 검증합니다. 학생 미리보기에서 비공개 입력이 없는지 보고 시험 분반에 공개합니다."],
  ["login","학교망 접속과 과제 수령","실습실 PC에서 모의 학생으로 로그인합니다. 학생 포털에서 분반과 문제를 확인하고 실습 파일을 받아 실행합니다."],
  ["submit","동시 제출과 재제출","여러 좌석에서 함께 제출해 접수번호와 채점 결과를 확인합니다. 모의 계정으로 60 → 100 → 60점을 만들고 최신 60점과 이전 최고 100점을 구별합니다."],
  ["turnover","로그아웃과 좌석 교대","실습을 종료하고 포털에서 로그아웃합니다. 내려받은 파일을 정리한 뒤 다른 모의 계정으로 로그인해 뒤로 가기와 열린 탭, 다운로드 폴더에서 이전 학생 정보가 보이지 않는지 확인합니다."],
  ["reconcile","점수와 제출 파일 대조","학기 과제 정산에서 최신 제출과 공개 최고점 기준으로 각각 같은 줄의 점수 CSV·제출물 ZIP·대조 도구를 받습니다. 대조 도구로 3차 60점과 2차 100점의 원본을 확인한 뒤 서로 다른 기준의 점수표를 넣어 경고를 확인합니다."],
  ["restore","백업 복원 확인","전산 담당자와 모의 수업 백업을 별도 시험 환경에 복원합니다. 과제와 점수, 제출 파일이 일치하는지 확인합니다. 운영 서버의 자료를 덮어쓰지 마세요."]
];
const observations = {unseen:"미확인", solo:"독립 수행", helped:"도움 후 수행", blocked:"실패"};
const stats = {added:"새 결과", replaced:"갱신", duplicate:"중복", older:"이전 결과", conflict:"시각 충돌", invalid:"형식 오류", wrongRoom:"다른 회차", clock:"시각 오류"};
let state = null, filter = "all", dirty = false, doing = false, ready = false, selected = 0;
let quickJob = null;
function note(id, text, warn = false) {
  $(id).textContent = text;
  $(id).dataset.kind = warn ? "warn" : "info";
}
function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}
function change() {
  dirty = true;
  $("verify").hidden = true;
  note("saved", "이 탭을 닫기 전에 점검 기록을 저장하세요. 자동 저장되지 않습니다.", true);
}
function guard(event) {
  if (!dirty) return;
  event.preventDefault();
  event.returnValue = true;
}
function deliver(file, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(file);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
function usable() {
  return state && !FieldModel.summary(state).expired;
}
function updateControls() {
  const expired = !usable();
  $("expired").hidden = !expired;
  for (const id of ["download","import","forget","import-network"]) $(id).disabled = doing || expired;
  for (const id of ["leave","save","open","count","print","verify","next"]) $(id).disabled = doing;
  $("quick").disabled = doing && !quickJob;
  for (const control of $("questions").querySelectorAll("select")) control.disabled = expired || doing;
  $("create").querySelector("button").disabled = doing;
}
function lock(value) {
  doing = value;
  updateControls();
}
const views = ["seat-view", "network-view", "task-view"];
const nextLabel = ["학교망 연결 →", "모의 수업 →", "← 좌석별 실행"];
function view(id) {
  for (const key of views) {
    $(key).setAttribute("aria-pressed", String(key === id));
    $($(key).getAttribute("aria-controls")).hidden = key !== id;
  }
  $("switch").textContent = nextLabel[views.indexOf(id)];
  totals();
}
function ask() {
  $("questions").replaceChildren();
  for (const [key, title, help] of tests) {
    const block = document.createElement("div");
    block.className = "question";
    const label = node("label", title);
    label.htmlFor = key;
    const copy = document.createElement("div");
    const description = node("p", help);
    description.id = key + "-help";
    copy.append(label, description);
    const select = document.createElement("select");
    select.id = key;
    select.setAttribute("aria-describedby", description.id);
    for (const [id, name] of Object.entries(observations)) select.add(new Option(name, id));
    select.dataset.choice = select.value = state.observations[key];
    select.onchange = () => {
      if (!usable() || doing || !Object.hasOwn(observations, select.value)) {
        select.value = state.observations[key];
        updateControls();
        return;
      }
      state.observations[key] = select.dataset.choice = select.value;
      change();
      totals();
    };
    block.append(copy,select);
    $("questions").append(block);
  }
}
function totals() {
  const n = FieldModel.summary(state);
  const link = FieldNetwork.status(state.network);
  for (const name of Object.keys(outcomes)) $(name).textContent = n[name];
  $("total").textContent = state.room.count;
  $("seat-count").textContent = n.failed || n.recheck ? "확인 필요 " + (n.failed+n.recheck) + "석" :
    "통과 " + n.passed + "/" + state.room.count + "석";
  $("network-count").textContent = FieldReadiness.names[link];
  $("manual-count").textContent = n.blocked ? "실패 " + n.blocked + "건" :
    n.helped ? "도움 후 수행 " + n.helped + "건" : "독립 수행 " + n.solo + "/" + tests.length;
  $("seat-view").dataset.alert = String(Boolean(n.failed || n.recheck));
  $("network-view").dataset.alert = String(["conflict","failed","warning"].includes(link));
  $("task-view").dataset.alert = String(Boolean(n.blocked || n.helped));
  const todo = FieldReadiness.recommend(n, link, state.observations, ready);
  $("priority").dataset.kind = todo.kind;
  $("decision").textContent = todo.title;
  $("reason").textContent = todo.detail;
  $("next").hidden = !todo.target || (todo.target === "download" && !$("seats").hidden)
    || (todo.target === "network" && !$("network").hidden) || todo.target === "save";
  $("next").textContent = todo.button || "";
  $("next").onclick = () => follow(todo.target);
  note("status", "모의 수업  ·  " + Object.entries(observations)
    .map(([id, title]) => title + " " + n[id]).join("  ·  "));
  updateControls();
}
function follow(target) {
  if (!state || doing || !target) return;
  if (target === "network") {
    view("network-view");
    $("import-network").focus();
  } else if (Object.hasOwn(state.observations, target)) {
    view("task-view");
    $(target).focus();
  } else {
    view("seat-view");
    if (target === "download") return $("download").focus();
    filter = target;
    filterMap();
    document.querySelector('[data-filter="' + filter + '"]').focus();
  }
}
function showDesk(seat, row) {
  selected = seat;
  const pending = state.rechecks.find(p => p.seat === seat);
  $("desk-title").textContent = seat + "번 좌석";
  note("when", pending ? "재점검 필요  ·  " + FieldReadiness.repeat[pending.reason] :
    row ? clock(row.checked) + "  ·  " + (row.elapsed / 1000).toFixed(1) + "초" : "결과를 가져오지 않은 좌석입니다.");
  $("findings").replaceChildren();
  if (row && !pending) {
    $("findings").append(node("dt","예제 3개 실행"),node("dd",findings[row.examples]),
      node("dt","새 실행 환경과 한글 출력"),node("dd",findings[row.isolation]));
  }
  note("advice", pending ? "이전 결과는 통과 집계에서 제외했습니다. " +
    (usable() ? "기기 시각을 맞추고 " + clock(pending.after) + " 이후에 같은 좌석에서 다시 점검하세요." : "새 회차에서 다시 점검하세요.") :
    row ? nextSteps[row.examples === "ok" ? row.isolation : row.examples] :
    "해당 PC에서 학생 PC용 파일을 열어 " + seat + "번으로 점검한 뒤 JSON 파일을 이 화면으로 가져오세요.", !!pending);
  $("forget").hidden = !!pending || !row || !usable();
  $("detail").showModal();
}
function filterMap() {
  for (const button of document.querySelectorAll("[data-filter]"))
    button.setAttribute("aria-pressed",String(button.dataset.filter === filter));
  let visible = 0;
  for (const desk of $("map").children) {
    desk.hidden = filter !== "all" && desk.dataset.tone !== filter;
    if (!desk.hidden) visible++;
  }
  $("empty").hidden = visible !== 0;
}
function draw() {
  totals();
  const rows = new Map(state.reports.map(row => [row.seat, row]));
  $("map").replaceChildren();
  for (let seat = 1; seat <= state.room.count; seat++) {
    const row = rows.get(seat);
    const tone = FieldModel.tone(state, seat);
    const desk = document.createElement("button");
    desk.dataset.tone = tone;
    desk.dataset.seat = seat;
    desk.setAttribute("aria-label", seat + "번 좌석 · " + outcomes[tone]);
    desk.append(node("strong",String(seat).padStart(2, "0")),node("span",outcomes[tone]));
    desk.onclick = () => showDesk(seat, row);
    $("map").append(desk);
  }
  filterMap();
  const waiting = [];
  for (const reason of ["clock","conflict","legacy"]) {
    const seats = state.rechecks.filter(p => p.reason === reason).map(p => p.seat);
    if (seats.length) waiting.push(seats.join(", ") + "번 좌석 · " + FieldReadiness.repeat[reason]);
  }
  note("pending", waiting.join("\n"));
  const incoming = ready || rows.size > 0 || waiting.length > 0;
  $("download").classList.toggle("primary", !incoming);
  $("import").classList.toggle("primary", incoming);
  note("tip", !usable() ? "종료된 점검" : incoming ? "좌석별 결과 모으기" : "학생 PC에 점검 파일 전달");
  note("guide", !usable() ? "이 기록은 열람과 인쇄만 가능합니다." : incoming ?
    "결과 JSON 여러 개를 선택하거나 이 상자에 놓으세요. 오류를 해결한 좌석만 다시 가져와도 됩니다." :
    "모든 좌석에서 같은 HTML을 엽니다. PC마다 번호를 입력하고 점검한 뒤 결과 JSON을 모으세요.");
}
function begin(record, fresh) {
  state = record;
  note("trial-result", "");
  ready = false;
  $("verify").hidden = true;
  filter = "all";
  dirty = false;
  $("setup").hidden = true;
  $("live").hidden = false;
  const r = state.room;
  note("info", r.count + "석  ·  회차 " + r.id + "  ·  " + clock(r.created + 8*3600000) + "까지");
  note("saved", "");
  note("transfer", "");
  note("network-message", "");
  if (fresh) change();
  ask();
  draw();
  renderNetwork();
  view("seat-view");
  window.addEventListener("beforeunload", guard);
  $("title").focus();
}
async function stationTemplate() {
  const packed = Uint8Array.from(atob($("bundle").textContent), c => c.charCodeAt(0));
  const digest = await crypto.subtle.digest("SHA-256", packed);
  const actual = Array.from(new Uint8Array(digest), v => v.toString(16).padStart(2,"0")).join("");
  if (actual !== TEMPLATE_HASH) throw new Error();
  const unpacked = new Blob([packed]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Response(unpacked).text();
}
function stopQuick() {
  if (!quickJob) return;
  quickJob.abort();
  quickJob = null;
  $("quick").textContent = "이 PC 점검";
  note("trial-result", "점검을 중지했습니다.");
  lock(false);
}
window.addEventListener("pagehide", stopQuick);
$("quick").onclick = async () => {
  if (quickJob) return stopQuick();
  if (doing || state) return;
  if (!window.AbortController) return note("trial-result", nextSteps.unsupported, true);
  const job = new AbortController();
  quickJob = job;
  lock(true);
  $("quick").textContent = "점검 중지";
  note("trial-result","학생 PC용 실행 파일을 확인하고 있습니다.");
  try {
    // Only read the bundled, hash-checked runtime. Never run imported records.
    const template = await stationTemplate();
    if (job.signal.aborted) return;
    const runtime = template.split('<script type="application/json" id="runtime">')[1].split("</" + "script>",1)[0];
    const run = pythonProbes(JSON.parse(runtime));
    const {examples,isolation} = await run(job.signal, phase => {
      if (!job.signal.aborted) note("trial-result", phase === "examples" ?
        "1/2  ·  Python으로 자전거 요금 예제 3개를 실행합니다." : "2/2  ·  새 실행 환경에서 한글과 줄바꿈을 확인합니다.");
    });
    if (job.signal.aborted) return;
    const result = examples === "ok" ? isolation : examples;
    if (result === "ok") {
      note("trial-result", "이 PC에서 통과했습니다. 30분 0원 · 31분 500원 · 41분 1,000원  /  새 환경과 한글 출력 정상");
      $("trial-result").dataset.kind = "ok";
    } else note("trial-result", findings[result] + "  ·  " + nextSteps[result], true);
  } catch {
    if (!job.signal.aborted) note("trial-result","실행 자료를 확인할 수 없습니다. 검토한 원본 HTML을 다시 열어 주세요.",true);
  } finally {
    if (quickJob === job) {
      quickJob = null;
      $("quick").textContent = "이 PC 점검";
      lock(false);
    }
  }
};
async function station() {
  if (!usable() || doing) return;
  lock(true);
  note("transfer","실습 파일을 확인하고 있습니다.");
  try {
    const [prefix, suffix, extra] = (await stationTemplate()).split("@@ROOM@@");
    if (!prefix || !suffix || extra !== undefined || !usable()) throw new Error();
    const name = "Autograde-PC-" + state.room.id + ".html";
    deliver(new Blob([prefix,JSON.stringify(state.room),suffix], {type:"text/html;charset=utf-8"}),name);
    ready = true;
    draw();
    note("transfer", "다운로드 목록에서 " + name + "을 확인하세요. 이 HTML만 각 좌석에 전달하세요. 점검 기록은 교수자가 보관하세요.");
  } catch {
    note("transfer", "점검 파일을 만들 수 없습니다. 최신 Chrome에서 원본을 다시 열고 점검 회차와 PC 시각을 확인하세요.", true);
  } finally {
    lock(false);
  }
}
async function read(file, limit) {
  if (!file || file.size > limit || !file.size) return "";
  try { return new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer()); }
  catch { return ""; }
}
function renderNetwork() {
  const report = state.network;
  const status = FieldNetwork.status(report);
  $("network-title").textContent = FieldReadiness.names[status];
  $("network-result").dataset.kind = status;
  $("network-time").textContent = report ? "점검 시각  ·  " + clock(Date.parse(report.checked_at)) : "";
  $("instructions").open = !report;
  $("routes").replaceChildren();
  if (!report || status === "conflict") {
    note("network-scope", !report ? "연결 점검 결과 JSON 한 개를 선택하세요. 좌석별 실행 결과와 별도로 관리합니다." :
      "같은 시각에 서로 다른 기록이 있습니다. 더 최근에 점검한 파일을 받을 때까지 판정을 보류합니다.");
    return;
  }
  const {checks} = report;
  const keys = Object.keys(stationText.LABELS).filter(k => k !== "python_browser");
  const pass = keys.filter(k => checks[k] === "ok").length;
  note("network-scope", "연결 " + pass + "/" + keys.length + "개 통과  ·  Chrome Python " +
    (report.scope === "routes" || checks.python_browser === "not_checked" ? "미검사" :
      checks.python_browser === "ok" ? "실행 통과" : "확인 필요"));
  if (report.scope === "routes") {
    $("routes").append(node("dt","Chrome에서 예제 실행"),node("dd","--lab을 지정해 별도로 점검하세요."));
  }
  if (checks.certificate) keys.unshift("certificate");
  if (checks.python_browser) keys.push("python_browser");
  keys.sort((a,b) => Number(checks[a] === "ok") - Number(checks[b] === "ok"));
  for (const key of keys) {
    const code = checks[key];
    const title = node("dt", stationText.LABELS[key] || "공개 HTTPS 인증서");
    const tip = stationText.TIPS[code] || (code.startsWith("tls_") ? stationText.TIPS.tls_error :
      "주소, 포트와 프록시 경로를 확인하세요.");
    const result = node("dd", code === "ok" ? tip : tip + " (" + code + ")");
    title.dataset.issue = result.dataset.issue = String(code !== "ok");
    $("routes").append(title, result);
  }
}
async function loadNetwork(file) {
  if (!usable() || doing || !file) return;
  lock(true);
  try {
    const raw = await read(file,4096);
    if (!usable()) return draw();
    const received = FieldNetwork.parse(raw,state.room);
    const order = FieldNetwork.compare(received,state.network);
    if (order === "older" || order === "same") {
      note("network-message", order === "older" ? "이전 기록입니다. 더 최근 결과를 유지했습니다." : "이미 가져온 결과입니다.", order === "older");
      return;
    }
    if (order === "conflict") {
      state.network = {schema:"autograde.station-conflict.v1",checked_at:received.checked_at};
      note("network-message","결과가 충돌합니다. 지금 다시 점검한 파일을 가져오세요.",true);
    } else {
      state.network = received;
      note("network-message","이 회차에 연결 결과를 반영했습니다. 이전 결과는 대체됩니다.");
    }
    change();
    renderNetwork();
    totals();
  } catch (error) {
    const problem = error.message === "clock" ? "회차 또는 PC 시각이 맞지 않습니다. 지금 다시 점검하세요." :
      "Autograde-Station.pyz에서 받은 원본 JSON 하나를 선택하세요.";
    note("network-message", "가져오지 못했습니다. " + problem + (state.network ? " 아래는 기존 기록입니다." : ""), true);
  } finally {
    lock(false);
  }
}
$("import-network").onclick = () => $("station-file").click();
$("station-file").onchange = event => {
  const file = event.target.files[0];
  event.target.value = "";
  loadNetwork(file);
};
async function loadFiles(files) {
  if (!usable() || doing || !files.length) return;
  if (files.length > 240) {
    note("transfer","한 번에 최대 240개까지 가져옵니다. 파일을 나누어 선택하세요.",true);
    return;
  }
  lock(true);
  note("transfer", "좌석과 회차를 확인하고 있습니다.");
  try {
    const texts = await Promise.all(files.map(file => read(file, 2048)));
    const retrySeats = new Set();
    const pending = JSON.stringify(state.rechecks);
    const counts = FieldModel.merge(state, texts, Date.now(), retrySeats);
    if (counts.added || counts.replaced || pending !== JSON.stringify(state.rechecks)) change();
    const reasons = [];
    if (counts.wrongRoom) reasons.push("다른 회차의 결과는 해당 회차에서 여세요.");
    if (counts.invalid) reasons.push("학생 PC에서 저장한 결과 JSON을 선택하세요.");
    if (retrySeats.size) reasons.push("회차와 PC 시각을 확인하고 " +
      [...retrySeats].sort((a,b) => a-b).join(", ") + "번 좌석을 다시 점검하세요.");
    const feedback = Object.entries(stats).filter(([k]) => counts[k]).map(([k,v]) => v+" "+counts[k]+"건");
    note("transfer",feedback.join(" · ") + "  " + reasons.join(" "), reasons.length > 0);
    draw();
  } finally {
    lock(false);
  }
}
$("create").onsubmit = event => {
  event.preventDefault();
  if (state || doing) return;
  const value = $("count").value;
  if (!/^\d{1,3}$/.test(value) || !Number(value) || Number(value)>120) {
    note("error","좌석 수를 1부터 120 사이의 정수로 입력하세요.");
    $("count").focus();
    return;
  }
  begin(FieldModel.create(Number(value)),true);
};
$("open").onclick = () => $("record").click();
$("record").onchange = async event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file || state || doing) return;
  lock(true);
  try {
    const saved = FieldModel.restore(await read(file,65536));
    begin(saved,false);
  } catch {
    note("error","점검 기록을 열 수 없습니다. 교수자가 저장한 JSON 파일과 PC 시각을 확인하세요.");
  } finally {
    lock(false);
  }
};
$("save").onclick = () => {
  if (!state || doing) return;
  const name = "Autograde-Check-" + state.room.id + ".json";
  deliver(new Blob([JSON.stringify(state,null,2)+"\n"],{type:"application/json"}),name);
  $("verify").hidden = false;
  note("saved","‘저장 파일 확인’에서 방금 받은 " + name + "을 선택하면 현재 기록과 대조합니다.");
};
$("verify").onclick = () => $("proof").click();
$("proof").onchange = async event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file || doing || !state) return;
  lock(true);
  try {
    const saved = FieldModel.restore(await read(file,65536));
    if (JSON.stringify(saved) !== JSON.stringify(state)) throw new Error();
    dirty = false;
    $("verify").hidden = true;
    note("saved","저장한 파일과 현재 기록이 일치합니다. ‘저장한 점검 이어서 열기’로 이 파일을 다시 열 수 있습니다.");
  } catch {
    note("saved","현재 기록과 일치하지 않거나 읽을 수 없습니다. 최신 점검 기록을 다시 저장한 뒤 확인하세요.",true);
  } finally {
    lock(false);
  }
};
$("leave").onclick = () => {
  if (doing || (dirty && !confirm("저장하지 않은 기록은 사라집니다. 처음으로 돌아갈까요?"))) return;
  state = null;
  window.removeEventListener("beforeunload",guard);
  $("map").replaceChildren();
  $("questions").replaceChildren();
  $("live").hidden = true;
  $("setup").hidden = false;
  note("error","");
  $("home").focus();
};
$("print").onclick = () => window.print();
$("forget").onclick = () => {
  if (!usable() || doing || !confirm(selected+"번 좌석을 미수집 상태로 되돌릴까요?")) return;
  if (FieldModel.remove(state, selected)) {
    $("detail").close();
    change();
    draw();
  }
};
$("close").onclick = () => $("detail").close();
$("download").onclick = station;
$("import").onclick = () => $("files").click();
$("files").onchange = event => {
  const files = Array.from(event.target.files);
  event.target.value = "";
  loadFiles(files);
};
for (const type of ["drop","dragover"]) window.addEventListener(type,e => e.preventDefault());
$("drop").ondragover = () => { if (usable()) $("drop").classList.add("over"); };
$("drop").ondragleave = () => $("drop").classList.remove("over");
$("drop").ondrop = e => {
  $("drop").classList.remove("over");
  loadFiles(Array.from(e.dataTransfer.files));
};
for (const id of views) $(id).onclick = () => view(id);
$("switch").onclick = () => {
  const active = views.findIndex(id => $(id).getAttribute("aria-pressed") === "true");
  const next = views[(active + 1) % views.length];
  view(next);
  $(next).focus();
};
for (const button of document.querySelectorAll("[data-filter]")) button.onclick = () => {
  filter = button.dataset.filter;
  filterMap();
};
$("notices").ontoggle = () => {
  if (!$("notices").open || $("notices").children.length > 1) return;
  for (const item of JSON.parse($("licenses").textContent)) {
    const license = document.createElement("details");
    const content = node("pre",item.url+"\n\n"+item.text);
    content.tabIndex = 0;
    license.append(node("summary",item.title),content);
    $("notices").append(license);
  }
};
setInterval(() => { if (state && !usable() && $("expired").hidden) draw(); },10000);
if (window.crypto?.subtle && window.DecompressionStream) {
  $("boot").hidden = true;
  $("setup").hidden = false;
} else {
  note("boot","이 브라우저에서 점검 파일을 만들 수 없습니다. 원본 HTML 파일을 최신 Chrome으로 여세요.");
}
