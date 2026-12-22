const el = id => document.getElementById(id);
const selected = {csv:null,zip:null};
const scopes = {all:"분반 전체",page:"이 페이지",student:"학생 한 명"};
const labels = {latest:"최신 제출",best:"공개 최고점"};
const bound = settings.expected || null;
const messages = {
  unsupported:["이 환경에서는 대조할 수 없습니다","원본 파일을 최신 Chrome으로 열어 주세요. 계속되면 실습실 담당자에게 브라우저 실행 정책을 확인해 달라고 요청하세요."],
  select:["CSV와 ZIP을 한 개씩 선택하세요","점수표는 CSV, 제출물은 ZIP 형식입니다. 두 파일을 함께 놓거나 한 개씩 선택하세요."],
  limits:["파일 크기나 구성 항목이 한도를 넘습니다","포털의 학기 과제 정산에서 일부 과제나 한 페이지를 선택해 다시 받으세요."],
  archive:["제출물 ZIP을 읽을 수 없습니다","파일이 손상되었거나 압축 형식이 다릅니다. 학기 과제 정산에서 받은 원본 ZIP을 선택하세요."],
  pair:["점수 CSV와 제출물 ZIP이 다릅니다","반영 기준, 대상 학생과 과제, 기준 시각이 같은 자료인지 확인하세요. 엑셀에서 다시 저장한 CSV도 원본과 달라질 수 있습니다."],
  manifest:["제출 기록을 확인할 수 없습니다","포털의 학기 과제 정산에서 새로 조회하고 같은 줄에 있는 자료를 다시 받으세요."],
  grades:["점수와 제출 기록이 맞지 않습니다","점수, 배점, 합계 또는 제출 버전이 다릅니다. 성적 반영을 보류하고 교수자 포털에서 제출 기록을 확인하세요."],
  missing:["제출 기록이나 파일이 빠졌습니다","과제별 ZIP을 잘못 선택했는지 확인하세요. 학기 과제 정산에서 원본을 다시 받아도 반복되면 담당자에게 알려 주세요."],
  source:["제출 파일이 기록과 다릅니다","파일 경로, 크기 또는 내용이 일치하지 않습니다. 이 ZIP으로 성적을 확정하지 말고 포털에서 같은 기준으로 다시 받으세요."],
  wrong_csv:["이 점수표는 대조 도구의 기준과 다릅니다","정산 화면의 같은 줄에서 받은 CSV와 대조 도구를 선택하세요. CSV는 편집하거나 다시 저장하기 전의 원본이어야 합니다."],
  wrong_zip:["서버에서 만든 제출물 ZIP과 다릅니다","같은 정산 화면에서 받은 원본 ZIP을 선택하세요. 압축을 다시 하거나 내용을 바꾸면 일치하지 않습니다."],
  read:["파일을 읽지 못했습니다","다운로드가 끝났는지 확인하고 다시 선택하세요. 계속되면 원본 대조 도구를 Chrome으로 다시 여세요."],
  timeout:["검사 시간이 2분을 넘었습니다","다른 프로그램을 닫거나 포털에서 정산 범위를 줄여 다시 시도하세요."]
};
let job = null;
const demos = document.querySelectorAll("[data-example]");
function clearResult() {
  if (job) {
    job.worker.terminate();
    URL.revokeObjectURL(job.url);
    clearTimeout(job.timer);
    job = null;
  }
  el("progress").hidden = el("stop").hidden = el("proof").hidden = el("feedback").hidden = true;
  el("progress").after(el("feedback"));
  for (const id of ["outcome","origin","message","review","version","explanation","follow","attention","students","assignments","submissions","files"])
    el(id).textContent = "";
  for (const d of demos) d.setAttribute("aria-pressed","false");
  el("start").hidden = false;
  el("start").disabled = !(selected.csv && selected.zip);
}
function clearFiles() {
  for (const key of ["csv","zip"]) {
    selected[key] = null;
    el(key).value = "";
    el(key+"-state").textContent = "파일 선택";
    el("choose-"+key).classList.remove("ready");
  }
  clearResult();
}
function show(tone, title, info, origin="") {
  el("feedback").dataset.tone = tone;
  el("origin").textContent = origin;
  el("outcome").textContent = title;
  el("message").textContent = info;
  el("feedback").hidden = false;
}
function fail(code, example) {
  const [title,message] = Object.hasOwn(messages,code) ? messages[code] : messages.read;
  show("failed",title,message,example?"모의 분반 · 점수표와 제출물 확인":"파일 선택 확인");
  if (example === "mixed" && code === "pair")
    el("message").textContent = "최신 제출 점수표와 공개 최고점 ZIP을 섞었습니다. 같은 기준으로 받은 두 파일을 선택해야 합니다.";
}
function reveal(result, example) {
  const r = result;
  const title = !r.verified ? "점수표 일치 · 파일별 검증값 없음" :
    bound ? "포털에서 받은 두 원본과 일치합니다" : "점수표와 제출 기록이 일치합니다";
  const scope = bound ? scopes[bound.scope]+" · 서버 기준 대조" : example ? "모의 분반" : "선택한 파일끼리 대조";
  const fileNote = r.files ? "선택된 제출 파일의 경로, 크기와 SHA-256이 기록과 일치합니다." : "이 기준으로 선택된 제출 파일은 없습니다.";
  show(r.verified ? "ok":"limited", title, r.verified ? fileNote +
    (bound || example ? "" : " 서버 원본과 비교하려면 같은 정산 화면에서 대조 도구도 받으세요.") :
    "점수표, 제출 기록과 버전 폴더를 확인했습니다. 이 ZIP에는 파일별 검증값이 없어 코드 변경이나 일부 파일 누락까지 판별할 수 없습니다.",
    scope + "  ·  " + labels[r.policy]);
  for (const [key,unit] of [["students","명"],["assignments","개"],["submissions","건"],["files","개"]])
    el(key).textContent = r[key].toLocaleString("ko-KR")+unit;
  const issues = [];
  if (r.emptySubmissions) issues.push("제출 파일이 없는 접수 " + r.emptySubmissions + "건은 포털에서 접수 이력을 확인하세요.");
  if (r.noPoints) issues.push("배점이 0인 과제 " + r.noPoints + "개는 과제 설정을 확인하세요.");
  el("attention").textContent = issues.join(" ");
  el("follow").textContent = issues.length || r.review || r.unsettled || r.unscored ? "성적 반영 전 확인할 항목" : "정산 상태";
  el("review").textContent = "미제출 " + r.missing + "건 · 점수 없음 " + r.unscored +
    "건(미제출 포함) · 점검 필요 " + r.review + "건 · 합계 미확정 " + r.unsettled + "명";
  el("version").textContent = r.policy === "best" ?
    "최근 제출보다 앞선 버전이 " + r.earlier + "건 선택됐습니다. 공개된 점수 중 가장 높은 점수의 답안을 보관합니다." :
    "가장 최근 접수한 답안을 기준으로 대조했습니다. 미확정 점수는 0점으로 계산하지 않습니다.";
  if (example) {
    const mark = r.policy === "latest" ? "3차 제출 · 60점" : "2차 제출 · 100점";
    const outcome = r.policy === "latest" ? "마지막으로 낸 답안을 선택했습니다." : "가장 높은 공개 점수를 받은 답안을 선택했습니다.";
    el("explanation").textContent = mark + "　" + outcome + " 미제출 학생 한 명의 합계는 비워 둡니다.";
  }
  el("proof").hidden = false;
}
function begin(csv, zip, example="") {
  clearResult();
  if (!csv || !zip) return;
  if (example) document.querySelector('[data-example="'+example+'"]').setAttribute("aria-pressed","true");
  if (!csv.size || !zip.size) { fail("read",example); return; }
  if (csv.size > 25*1024*1024 || zip.size > 100*1024*1024) { fail("limits",example); return; }
  const url = URL.createObjectURL(new Blob(["("+analysisWorker.toString()+")()"], {type:"text/javascript"}));
  let worker;
  try { worker = new Worker(url); }
  catch { URL.revokeObjectURL(url); fail("unsupported",example); return; }
  const task = job = {worker, url};
  function finish(reason, result) {
    if (job !== task) return;
    clearResult();
    if (example) {
      el("demo").after(el("feedback"));
      document.querySelector('[data-example="'+example+'"]').setAttribute("aria-pressed","true");
    }
    if (reason || !result) fail(reason,example);
    else reveal(result,example);
    el("outcome").focus({preventScroll:true});
    el("feedback").scrollIntoView({block:"nearest"});
  }
  task.timer = setTimeout(()=>finish("timeout"),120000);
  el("progress").hidden = el("stop").hidden = false;
  el("start").hidden = true;
  el("meter").removeAttribute("value");
  show("busy","두 파일을 확인하고 있습니다","선택한 파일은 이 기기에서만 처리됩니다.");
  worker.onerror = e => { e.preventDefault(); finish("read"); };
  worker.onmessage = ({data}) => {
    if (job !== task) return;
    if (data.phase === "zip") {
      el("meter").max = data.total;
      el("meter").value = data.done;
      el("message").textContent = "ZIP 내용 확인 중 · " + data.done + " / " + data.total;
    } else if (data.phase === "review") {
      el("meter").removeAttribute("value");
      el("message").textContent = "과제별 배점, 제출 기록과 파일을 대조하고 있습니다.";
    } else if (data.phase === "failed" || data.phase === "result") finish(data.reason,data.result);
  };
  worker.postMessage({csv,zip,expected:bound});
}
function select(files, required) {
  clearResult();
  const changes = {};
  for (const file of files) {
    const match = /\.(csv|zip)$/i.exec(file.name);
    const key = match?.[1].toLowerCase();
    if (!key || key in changes || (required && required !== key)) {
      clearFiles();
      fail("select");
      return;
    }
    changes[key] = file;
  }
  for (const [key,file] of Object.entries(changes)) {
    selected[key] = file;
    el(key+"-state").textContent = "선택됨 · "+Math.ceil(file.size/1024).toLocaleString("ko-KR")+" KiB";
    el("choose-"+key).classList.add("ready");
  }
  el("start").disabled = !(selected.csv && selected.zip);
}
for (const key of ["csv","zip"]) {
  el("choose-"+key).onclick = () => el(key).click();
  el(key).onchange = e => {
    const list = Array.from(e.target.files);
    e.target.value = "";
    if (list.length) select(list,key);
  };
}
for (const type of ["dragover","drop"]) window.addEventListener(type,e=>e.preventDefault());
el("pick").ondragover = () => el("pick").classList.add("over");
el("pick").ondragleave = () => el("pick").classList.remove("over");
el("pick").ondrop = e => {
  el("pick").classList.remove("over");
  select(Array.from(e.dataTransfer.files));
};
el("start").onclick = () => begin(selected.csv,selected.zip);
el("stop").onclick = () => {
  clearResult();
  show("stopped","대조를 중지했습니다","다시 시작하거나 선택을 지워 주세요.");
};
el("reset").onclick = () => { clearFiles(); el("choose-csv").focus(); };
window.addEventListener("pagehide",clearFiles);
if (settings.examples && !bound) {
  el("demo").hidden = false;
  const sample = id=>new Blob([Uint8Array.from(atob(settings.examples[id]),c=>c.charCodeAt(0))]);
  for (const demo of demos) demo.onclick = () => {
    const example=demo.dataset.example;
    clearFiles();
    begin(sample((example==="mixed"?"latest":example)+".csv"),
      sample((example==="mixed"?"best":example)+".zip"), example);
  };
}
if (location.protocol !== "file:") {
  el("intro").textContent = "Chrome에서 내려받은 HTML 원본을 직접 여세요. 포털이나 미리보기 화면에서는 대조할 수 없습니다.";
} else if (!window.crypto?.subtle || !window.Worker || !window.DecompressionStream) {
  el("intro").textContent = messages.unsupported[1];
} else {
  el("intro").textContent = bound ?
    scopes[bound.scope]+" · "+labels[bound.policy]+" 기준입니다. 이 도구와 함께 받은 두 파일을 서버에서 만든 원본과 비교합니다." :
    "점수표와 제출 코드가 같은 정산 기준으로 저장됐는지 이 기기에서 확인합니다.";
  el("workspace").hidden = false;
}
