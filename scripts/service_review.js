"use strict";
const releases = @SETTINGS@;
const $ = id => document.getElementById(id);
const fields = ["before","after"];
const views = {before:null, after:null};
let kitOK = false;
let version = 0;
const ticket = {before:0, after:0};
const choose = () => releases.kits[$("edition").value];
const route = () => $("direction").value === "upgrade" ? releases.pair : [...releases.pair].reverse();
const names = {"standard":"표준판","google":"Google 연동판"};
const table = document.querySelector("table");

function show(state, text) {
  $("status").dataset.state = state;
  $("status").textContent = text;
}
function resetViews() {
  for (const id of fields) {
    ticket[id]++;
    views[id] = null;
    $(id).value = "";
    $(id).disabled = !kitOK;
    $(id+"Info").textContent = "";
  }
  table.hidden = true;
  table.tBodies[0].replaceChildren();
  $("route").textContent = names[$("edition").value] + " · " + route().join(" → ") + " · 기관 전체 기록";
  if (kitOK) show("ready","유지보수 ZIP이 일치합니다. 전환 전과 후의 점검 결과를 각각 선택하세요.");
}
function resetKit() {
  version++; kitOK = false;
  $("kit").value = "";
  resetViews();
  $("expected").textContent = "선택할 파일  " + choose().filename;
  $("digest").textContent = choose().sha256;
  show("empty","설치판을 확인하고 공급자가 전달한 유지보수 ZIP을 선택하세요.");
}
async function verify() {
  const run = ++version;
  const file = $("kit").files[0];
  if (!file) return resetKit();
  kitOK = false;
  resetViews();
  show("checking","유지보수 ZIP을 대조하고 있습니다.");
  try {
    const known = choose();
    if (file.size !== known.bytes) throw Error();
    const raw = await file.arrayBuffer();
    const hash = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",raw)))
      .map(n => n.toString(16).padStart(2,"0")).join("");
    if (version !== run) return;
    if (hash !== known.sha256) throw Error();
    kitOK = true;
    resetViews();
  } catch {
    if (run !== version) return;
    $("kit").value = "";
    show("error","유지보수 묶음을 확인하지 못했습니다. 설치판과 ZIP 원본, 브라우저의 파일 검사 지원을 확인하세요.");
  }
}
function requireValue(ok) {
  if (!ok) throw Error();
}
function keys(obj, expected) {
  return obj && typeof obj === "object" && !Array.isArray(obj)
    && JSON.stringify(Object.keys(obj).sort()) === JSON.stringify([...expected].sort());
}
function parse(text, id) {
  // Output is a closed set of ASCII keys, enums, a UTC timestamp and counters.
  // Refuse duplicate fields and escaped keys before reading any values into the view.
  requireValue(!text.includes("\\"));
  const row = JSON.parse(text);
  requireValue(keys(row, ["schema","release","checked_at","platform","edition","production_approved",
    "counts","events","scope","log","status"]));
  requireValue(row.schema === "autograde.grading-check.v2" && row.scope === "institution"
    && row.production_approved === false && ["ubuntu","macos"].includes(row.platform)
    && ["not_needed","complete","tail","unavailable"].includes(row.log)
    && row.edition === $("edition").value && row.release === route()[fields.indexOf(id)]);
  const counts = row.counts;
  requireValue(keys(counts, releases.counts) && keys(row.events, releases.events));
  requireValue((text.match(/"\s*:/g)||[]).length === Object.keys(row).length+releases.counts.length+releases.events.length);
  requireValue([...Object.values(counts),...Object.values(row.events)].every(n => Number.isInteger(n) && n>=0 && n<=1000));
  const {waiting,running,worker_interrupted:worker,sandbox_execution_failed:sandbox,other_failures:other} = counts;
  const interrupted = worker + sandbox;
  const detailed = Object.values(row.events).reduce((a,b)=>a+b,0);
  requireValue(counts.latest + counts.older + counts.blocked === interrupted && counts.repeated <= interrupted
    && counts.budget_exhausted + detailed <= sandbox && (row.log === "not_needed") === (detailed === 0)
    && counts.published === 0 && counts.graded === 0 && waiting+running+interrupted+other <= 1000);
  requireValue(row.status === (interrupted ? "interrupted" : other ? "review" : "clear"));
  const time = row.checked_at;
  requireValue(typeof time === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(time)
    && new Date(time).toISOString().replace(".000Z","Z") === time);
  return {time, platform:row.platform, counts, totals:[waiting,running,interrupted,other]};
}
function compare() {
  table.hidden = true;
  table.tBodies[0].replaceChildren();
  const {before, after} = views;
  if (!before || !after) {
    show("partial",before ? "전환 후의 점검 파일을 선택하세요." : "전환 전의 점검 파일을 선택하세요.");
    return;
  }
  if (before.platform !== after.platform || before.time >= after.time) {
    show("error","서버 운영체제와 점검 시각을 확인하세요. 같은 서버에서 전환 후 더 늦게 생성한 기록이 필요합니다.");
    return;
  }
  ["채점 대기","채점 진행","채점 중단","기타 실패"].forEach((name,index)=>{
    const a=before.totals[index], b=after.totals[index], delta=b-a;
    const tr=table.tBodies[0].insertRow();
    const head=document.createElement("th");
    head.scope="row";
    head.textContent=name;
    tr.append(head);
    for (const value of [a,b,delta>0?"+"+delta:delta]) tr.insertCell().textContent=String(value);
    if (a || b) tr.className="changed";
  });
  table.hidden=false;
  if (releases.counts.some(key => before.counts[key] !== after.counts[key])) {
    show("attention","건수 또는 중단 세부 분류가 바뀌었습니다. 수업을 재개하기 전에 전환 기록과 백업을 대조하세요.");
  } else if (after.totals.some(Boolean)) {
    show("attention","집계는 같지만 미해결 접수가 있습니다. 대기·진행 중인 작업과 실패 원인을 확인하세요.");
  } else {
    show("match","두 기록의 집계가 일치합니다. 대기·진행·중단·기타 실패는 모두 0건입니다. 다음으로 백업과 학생 화면을 대조하세요.");
  }
}
async function inspect(id) {
  const turn=++ticket[id];
  const file=$(id).files[0];
  views[id]=null;
  $(id+"Info").textContent="";
  table.hidden=true;
  table.tBodies[0].replaceChildren();
  if (!kitOK) return;
  if (!file) return compare();
  try {
    requireValue(file.size>0 && file.size<=16384);
    const raw=await file.text();
    if (turn !== ticket[id] || !kitOK) return;
    const report=parse(raw,id);
    views[id]=report;
    $(id+"Info").textContent=(report.platform==="macos"?"Mac":"Ubuntu")+" · "+report.time.replace("T"," ").replace("Z"," UTC");
    compare();
  } catch {
    if (turn !== ticket[id]) return;
    $(id).value="";
    $(id+"Info").textContent="점검 파일을 다시 선택하세요.";
    show("error","점검 파일을 확인할 수 없습니다. 전환 방향, 설치판과 점검기 3판의 기관 전체 JSON인지 확인하세요.");
  }
}
$("edition").addEventListener("change",resetKit);
$("direction").addEventListener("change",resetViews);
$("kit").addEventListener("change",verify);
for (const id of fields) $(id).addEventListener("change",()=>inspect(id));
function clearAll() {
  $("edition").value="standard";
  $("direction").value="upgrade";
  resetKit();
}
$("reset").addEventListener("click",clearAll);
window.addEventListener("pageshow",clearAll);
window.addEventListener("pagehide",clearAll);
clearAll();
