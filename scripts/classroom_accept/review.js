const $ = id => document.getElementById(id);
const scope = "live", steps = ["order","server","seats","review","complete"];
const make = (tag, text) => {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  return el;
};
const set = (id, message, tone = "") => {
  $(id).textContent = message;
  $(id).dataset.tone = tone;
};
const exact = (value, fields) => value && typeof value === "object" && !Array.isArray(value) &&
  Object.keys(value).length === fields.split(" ").length && fields.split(" ").every(key=>Object.hasOwn(value,key));
const hex = (value, size=64) => typeof value === "string" && value.length === size && /^[0-9a-f]+$/.test(value);
const timestamp = value => {
  if (typeof value !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(value)) return NaN;
  const ms = Date.parse(value);
  return Number.isFinite(ms) && new Date(ms).toISOString() === value.replace("Z",".000Z") ? ms : NaN;
};
const time = value => new Date(value).toLocaleString("ko-KR", {hour12:false});
const nonce = () => [...crypto.getRandomValues(new Uint8Array(16))].map(n=>n.toString(16).padStart(2,"0")).join("");
const remaining = (start, duration) => {
  if (!start) return 0;
  const wall = Date.now()-start.wall, ticks = performance.now()-start.tick;
  if (wall < 0 || ticks < 0) return 0;
  return Math.max(0,duration-start.age-Math.max(wall,ticks));
};
const watch = (age=0) => ({wall:Date.now(),tick:performance.now(),age:Math.max(0,age)});
const format = ms => Math.floor(ms/60000)+"분 "+String(Math.floor(ms/1000)%60).padStart(2,"0")+"초";
let step, ticket, edition, status, receipt, result, elapsed, started, diagnostic, record;
let seats = {}, generation = 0;
const boxes = () => [...$("review").querySelectorAll("input[type=checkbox]")];
const valid = () => result?.ok && remaining(elapsed,900000)>0;
const connected = () => valid() && seats.A?.ok && seats.B?.ok && seats.A.run !== seats.B.run;
function error(message="") {
  set("alert",message);
  if (message) $("alert").focus();
}
function go(id) {
  generation++;
  error();
  step = id;
  for (const part of [...steps,"expired"]) $(part).hidden = part !== id;
  [...$("steps").children].forEach((el,i) => {
    el.classList.toggle("done", i<steps.indexOf(id));
    if (i===steps.indexOf(id)) el.setAttribute("aria-current","step");
    else el.removeAttribute("aria-current");
  });
  const head = $(id).querySelector("h2");
  head.tabIndex=-1;
  head.focus({preventScroll:true});
  window.scrollTo(0,0);
}
function command(id,text) {
  const line=make("div"), code=make("code",text), copy=make("button","복사");
  line.className="command";
  code.tabIndex=0;
  copy.onclick=async()=>{
    try { await navigator.clipboard.writeText(text); copy.textContent="복사됨"; }
    catch {
      const range=document.createRange();
      range.selectNodeContents(code);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
      copy.textContent="선택됨";
      code.focus();
    }
  };
  line.append(code,copy);
  $(id).replaceChildren(line);
}
function input(id,title,onRead,onClear,limit=4096,paste=false) {
  const wrap=$(id), row=make("div"), label=make("label",title), picker=make("input"), note=make("p");
  row.className="row";
  label.className="pick";
  picker.type="file"; picker.accept=".json,application/json";
  picker.setAttribute("aria-label",title);
  label.append(picker);row.append(label);
  note.setAttribute("role","status");
  wrap.replaceChildren(row,note);
  let task=0;
  async function apply(read) {
    const seq=++task, run=generation;
    const current=()=>seq===task && run===generation && wrap.contains(picker);
    error();onClear();
    note.textContent="확인 중…";note.dataset.tone="";
    try {
      const raw=await read();
      if (!current()) return;
      ensure(raw.length>0 && new TextEncoder().encode(raw).length<=limit,"파일 크기와 종류를 확인하세요.");
      note.textContent=onRead(raw);
      note.dataset.tone=id==="opsIn" && !diagnostic?.passed?"bad":"ok";
    } catch (e) {
      if (!current()) return;
      onClear();note.dataset.tone="bad";
      note.textContent=e instanceof Error && /^(?:[가-힣]|IDE 경로|Next\.js)/.test(e.message) ? e.message : "파일을 확인할 수 없습니다. 해당 단계의 JSON 원본을 선택하세요.";
    }
  }
  picker.onchange=()=>{
    const file=picker.files[0];picker.value="";
    if (file) apply(()=>{
      ensure(file.size>0 && file.size<=limit,"파일 크기와 종류를 확인하세요.");
      return file.text();
    });
  };
  if (paste) {
    const details=make("details"), text=make("textarea"), button=make("button","입력 확인");
    text.maxLength=limit;text.placeholder="터미널에서 출력된 JSON 한 줄";text.spellcheck=false;
    text.setAttribute("aria-label",title+" 대신 결과 붙여넣기");
    details.append(make("summary","파일 대신 결과 붙여넣기"),text,button);
    button.onclick=()=>{const raw=text.value;text.value="";details.open=false;apply(()=>raw);};
    wrap.append(details);
  }
}
function json(raw,pretty=false) {
  const body=raw.trim(), value=JSON.parse(body);
  ensure(value && typeof value==="object" && !Array.isArray(value) &&
    JSON.stringify(value,null,pretty?2:0)===body && /^[\x20-\x7e\n]+$/.test(body),
    "도구에서 만든 JSON 원본을 수정하지 말고 다시 선택하세요.");
  return value;
}
function match() {
  $("prepare").disabled=true;
  set("matched","");
  if (!status || !receipt) return;
  if (status.dispatch_sha256!==receipt.dispatch_sha256 ||
      timestamp(status.issued_at)<timestamp(receipt.issued_at)-300000) {
    set("matched","두 파일의 발급 정보가 다릅니다. 같은 verified 폴더의 파일을 선택하세요.","bad");
    return;
  }
  edition=receipt.edition;
  set("matched",names[edition]+" · "+targets[receipt.target]+" · "+time(status.issued_at)+" 발급 상태 기준","ok");
  $("prepare").disabled=false;
}
function orderInputs(){
  input("statusIn","발급 상태 열기", raw=>{
    const r=json(raw,true);
    ensure(exact(r,"schema state issued_at request_sha256 dispatch_sha256") && r.schema==="autograde.dispatch-status.v1"
      && hex(r.request_sha256) && hex(r.dispatch_sha256) && timestamp(r.issued_at)<=Date.now()+300000,
      "이번 요청의 verified/status.json과 PC 시각을 확인하세요.");
    ensure(r.state==="active","유효한 발급 상태를 확인할 수 없습니다. 공급사에 상태를 다시 요청하세요.");
    status=r;match();return "발급 당시 유효 · "+time(r.issued_at);
  },()=>{status=null;match();});
  input("receiptIn","수령 내역 열기", raw=>{
    const r=json(raw,true);
    ensure(exact(r,"schema ok release target edition action verified_signatures recipient_matched dispatch_sha256 receiver_sha256 issued_at runner_image verified_files prepared_server_files installed service_started production_approved redistribution_approved")
      && r.schema==="autograde.school-receipt.v1" && r.release===version && r.action==="prepare" && r.ok===true
      && typeof r.target==="string" && typeof r.edition==="string" && Object.hasOwn(targets,r.target) && Object.hasOwn(names,r.edition)
      && r.verified_signatures===3 && r.verified_files===11 && r.recipient_matched===true && hex(r.dispatch_sha256)
      && r.receiver_sha256===cfg.receiver && r.runner_image===cfg.images[r.target.split("-")[1]]
      && r.prepared_server_files===(r.edition==="standard"?503:504) && timestamp(r.issued_at)<=Date.now()+300000
      && [r.installed,r.service_started,r.production_approved,r.redistribution_approved].every(v=>v===false),
      "이번 버전의 verified/classroom/receipt.json을 선택하세요. 준비가 끝난 요청만 사용할 수 있습니다.");
    receipt=r;match();return names[r.edition]+" · "+targets[r.target];
  },()=>{receipt=null;match();});
}
function clearServer() {
  result=elapsed=started=diagnostic=record=null;seats={};
  $("goSeats").disabled=true;
  for (const id of ["serverState","stations","manual","approvals","opsState","opsIn","summary","clock"]) $(id).replaceChildren();
}
function serverStep(){
  clearServer(); ticket=nonce();
  go("server");
  set("identity",names[edition]+" · "+targets[receipt.target]+" · "+version+" · 점검 "+ticket.slice(0,8));
  $("identity").hidden=false;
  command("serverCmd","python3.12 -ISB Lab.pyz --expect "+edition+" --target "+receipt.target+" --ticket "+ticket+" --save");
  input("reportIn","서버 report.json 열기", raw=>{
    const row=json(raw);
    const room=row.room;delete row.room;
    const r=parse(JSON.stringify(row));
    ensure(r.target===null || r.target===receipt.target,"수령한 서버 기종과 점검 결과가 다릅니다. 원래 서버에서 점검하세요.");
    ensure(r.ok ? hex(room) : room===null,"이번 점검의 Lab.pyz가 만든 report.json을 사용하세요.");
    if (!r.ok) {
      const issue=fixes[r.installation] || pkgFixes[r.packages];
      const list=[...new Set([...(r.https||[]), ...(r.internal||[])])].map(k=>checks[k][0]);
      throw Error(issue ? issue.join(" · ") : "접속 확인 실패 · "+(list.join(", ")||"설치 주소와 실행 상태를 확인하세요."));
    }
    const age=Date.now()-timestamp(r.checked_at);
    ensure(age<900000,"서버 점검이 만료됐습니다. 새 번호로 다시 점검하세요.");
    result={...r,room}; elapsed=watch(age);
    $("goSeats").disabled=false;clock();
    set("serverState","설치 파일과 패키지 일치 · 내부 8/8 · HTTPS 8/8","ok");
    return "서버 확인 완료 · "+time(r.checked_at);
  },clearServer,4096,true);
}
const tips = {
  connection:"DNS와 허용 포트, 프록시 경로를 확인하세요.",tls:"인증서 이름과 체인, PC 시각을 확인하세요.",
  timeout:"연결이 지연됩니다. 교내망과 서버 상태를 확인하세요.",response:"포털·API의 경로와 로그인 정책을 확인하세요.",
  assets:"화면 파일이 다르거나 누락됐습니다. 서버와 캐시를 확인한 후 서버부터 다시 점검하세요."
};
const systems = {windows:"Windows",macos:"Mac",linux:"Linux"};
function station(key) {
  const card=make("article"), select=make("select"), line=make("div"), panel=make("div");
  select.setAttribute("aria-label","좌석 "+key+" 실행 환경");
  for (const [value,text] of [["python3.12","Mac · Ubuntu"],["py -3.12","Windows · Python Launcher"],["python","Windows · Python 3.12"]]) {
    select.add(new Option(text,value));
  }
  line.id="cmd"+key;panel.id="in"+key;
  card.append(make("h3","좌석 "+key),select,line,panel); $("stations").append(card);
  const reset=()=>{delete seats[key];$("goReview").disabled=true;};
  function configure(){
    reset();
    command(line.id,select.value+" -ISB Seat.pyz "+key+" --match "+result.room);
    input(panel.id,"좌석 "+key+" 결과 열기",raw=>{
      const row=json(raw);
      ensure(valid(),"점검 기한이 지났습니다. 서버 점검부터 다시 진행하세요.");
      ensure(exact(row,"schema seat room checked_at os run checks ok production_approved")
        && row.schema==="autograde.seat-result.v1" && row.production_approved===false
        && hex(row.run,32) && typeof row.os==="string" && Object.hasOwn(systems,row.os)
        && exact(row.checks,Object.keys(checks).join(" "))
        && Object.values(row.checks).every(v=>typeof v==="string" && (v==="ok"||Object.hasOwn(tips,v))),
        "좌석에서 생성한 seat-"+key+" 결과 파일을 선택하세요.");
      ensure(row.seat===key,"좌석이 다릅니다. "+key+"번 자리에서 받은 결과를 선택하세요.");
      ensure(row.room===result.room,"다른 회차의 결과입니다. 새 room.json과 이번 명령으로 점검하세요.");
      const at=timestamp(row.checked_at), issued=timestamp(result.checked_at);
      ensure(at>=issued-60000 && at<issued+900000 && at<=Date.now()+60000,"좌석과 서버 시각을 맞추고 다시 실행하세요.");
      ensure(!Object.values(seats).some(s=>s.run===row.run),"동일한 실행 기록입니다. 두 번째 PC에서 따로 실행하세요.");
      const failed=Object.entries(row.checks).filter(([,v])=>v!=="ok");
      ensure(row.ok===(!failed.length),"좌석 결과가 일치하지 않습니다. 다시 점검하세요.");
      if (failed.length) {
        const issues=new Map();
        for (const [name,code] of failed) {
          if (!issues.has(code)) issues.set(code,[]);
          issues.get(code).push(checks[name][0]);
        }
        throw Error([...issues].map(([code,names])=>names.join(", ")+" · "+tips[code]).join(" / "));
      }
      seats[key]=row;
      $("goReview").disabled=!connected();
      return systems[row.os]+" · 8/8 통과 · "+time(at);
    },reset,4096,true);
  }
  select.onchange=configure; configure();
}
function seatStep(){
  if (!valid()) return clock();
  invalidate(); seats={};
  $("stations").replaceChildren();
  go("seats");
  station("A");station("B");
}
function invalidate(){
  started=diagnostic=null;
  set("begin","5분 점검 시작");
  $("opsIn").replaceChildren(); $("opsIn").hidden=true;
  $("opsState").replaceChildren();
  for (const b of boxes().slice(-2)) b.checked=false;
  set("opsClock","");
}
function reviewStep(){
  if (!connected()) return clock();
  go("review");
  $("manual").replaceChildren();$("approvals").replaceChildren();
  const rows=[...routine];
  const last=rows.splice(2,2);
  rows.unshift(["서로 다른 실습실 PC","좌석 A와 B를 서로 다른 컴퓨터에서 실행했습니다. 공용 PC의 요청 파일과 결과를 회수했습니다."]);
  rows.unshift(["같은 수업 서버","설치한 학교 서버와 두 좌석에서 사용할 포털·채점 API 주소를 대조했습니다."]);
  if (edition==="google") rows.push(["Google 연동","허용한 기능별로 Google 로그인과 Classroom 조회를 시험하고 사용하지 않는 기능은 꺼 두었습니다."]);
  rows.push(...last);
  for(const [i,[label,detail]] of rows.entries()){
    const el=make("label"), box=make("input"), span=make("span");
    el.className="check"; box.type="checkbox";box.autocomplete="off";box.onchange=progress;
    span.append(make("b",label),make("small",detail));el.append(box,span);
    $(i<rows.length-2?"manual":"approvals").append(el);
  }
  invalidate(); progress();
}
function opsValid(){
  return !!diagnostic?.passed && remaining(started,300000)>0 &&
    timestamp(result.checked_at)<=Date.parse(diagnostic.checkedAt)+60000 &&
    Date.parse(diagnostic.checkedAt)>=started.wall && Date.now()-Date.parse(diagnostic.checkedAt)<300000;
}
function progress(){
  if (step!=="review") return false;
  const all=boxes(),admin=all.at(-2), teacher=all.at(-1);
  admin.disabled=!opsValid(); if(admin.disabled) admin.checked=false;
  teacher.disabled=!admin.checked; if(teacher.disabled) teacher.checked=false;
  const done=all.filter(x=>x.checked).length;
  const passed=connected() && done===all.length && opsValid();
  $("download").disabled=!passed;
  set("verdict",passed?"모든 점검을 확인했습니다. 기한 안에 기록을 저장하세요.":
    "직접 확인 "+done+" / "+all.length+" · "+(opsValid()?"남은 항목을 확인하세요.":"운영 진단 7개 통과가 필요합니다."),passed?"ok":"");
  return passed;
}
function clock(){
  if (!result || step==="complete") return;
  const left=remaining(elapsed,900000);
  if (!left) {
    clearServer(); go("expired");set("clock","점검 만료","bad");return;
  }
  set("clock","남은 시간 "+format(left),left<120000?"bad":"");
  if (step!=="review" || !started) return;
  const ops=remaining(started,300000);
  if(ops<=0){
    invalidate();set("opsClock","진단 시간이 끝났습니다. 새로 시작하세요.","bad");progress();
  }else set("opsClock","진단 "+format(Math.min(ops,left)));
}
$("begin").onclick=()=>{
  if (!connected()) return clock();
  invalidate();started=watch();const current=started;
  set("begin","5분 점검 다시 시작");clock();progress();
  $("opsIn").hidden=false;
  input("opsIn","상세 진단 JSON 열기",raw=>{
    ensure(connected() && current===started && remaining(started,300000)>0,"새 진단 점검을 시작하세요.");
    const data=readReadiness(raw,cfg.manifests[edition],Date.now());
    ensure(!["expired","pending"].includes(data.state) && Date.parse(data.checkedAt)>=started.wall
      && Date.parse(data.checkedAt)>=timestamp(result.checked_at)-60000,
      "진단 시작 후 같은 서버에서 Python 예제 채점을 포함해 다시 점검하고 새 파일을 받으세요.");
    diagnostic=data;
    const problems=data.items.filter(i=>i.state!=="ok");
    for(const item of problems){
      const message=make("p",item.label+" · "+item.advice);
      message.dataset.tone="bad";$("opsState").append(message);
    }
    progress();
    return data.passed?"운영 진단 7/7 통과":"운영 진단에 조치가 필요합니다. 해결 후 다시 점검하세요.";
  },()=>{diagnostic=null;$("opsState").replaceChildren();progress();},1048576);
};
function download(){
  const link=make("a");
  link.href=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)+"\n"],{type:"application/json"}));
  link.download="Autograde-lab-"+ticket.slice(0,8)+".json";
  document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
}
$("download").onclick=()=>{
  clock();
  if(!progress()) return;
  record={schema:"autograde.classroom-review.v1",release:version,edition,target:receipt.target,
    dispatch_sha256:receipt.dispatch_sha256,status_at:status.issued_at,ticket,room:result.room,
    server_at:result.checked_at,server_routes:Object.keys(checks),seats:[seats.A,seats.B],
    readiness_at:diagnostic.checkedAt,operations:diagnostic.items.map(item=>item.key),
    manual:boxes().map(b=>b.parentElement.querySelector("b").textContent),
    saved:new Date().toISOString(),production_approved:false,redistribution_approved:false};
  go("complete");set("clock","기록 생성","ok");
  $("summary").replaceChildren(make("b","현장 확인 · "+time(record.saved)),make("p",[
    "서버 내부·HTTPS 각 8/8   ·   운영 진단 7/7",
    ...record.seats.map(s=>"좌석 "+s.seat+"   "+systems[s.os]+"   8/8   "+time(s.checked_at)),
    "점검 번호 "+ticket, "담당자 확인 "+record.manual.length+"건",...record.manual.map(n=>"✓ "+n)
  ].join("\n")));
  download();
};
$("again").onclick=download;
$("print").onclick=()=>window.print();
$("orderAgain").onclick=()=>{if(leave())init();};
$("prepare").onclick=()=>{if(status && receipt && !$("prepare").disabled) serverStep();};
$("goSeats").onclick=seatStep;
$("goReview").onclick=reviewStep;
$("newTicket").onclick=serverStep;
$("restart").onclick=serverStep;
$("serverAgain").onclick=()=>{if(confirm("두 좌석의 결과를 지우고 서버부터 다시 점검할까요?"))serverStep();};
$("seatsAgain").onclick=()=>{if(confirm("좌석 결과와 수업 확인 내용을 지울까요?"))seatStep();};
const leave = ()=>step==="order" || step==="complete" || confirm("점검 내용이 사라집니다. 계속할까요?");
$("back").onclick=e=>{if(!leave())e.preventDefault();};
$("reset").onclick=()=>{if(leave())init();};
function init(){
  status=receipt=edition=ticket=null;
  clearServer();match();$("identity").hidden=true;
  for (const id of ["identity","serverCmd","reportIn","verdict","opsClock"]) $(id).replaceChildren();
  set("labPin",cfg.lab);set("seatPin",cfg.seat);set("clock","점검 전");
  orderInputs();go("order");
}
window.addEventListener("pageshow",e=>{if(e.persisted)init();});
document.addEventListener("visibilitychange",clock);
setInterval(clock,1000);
init();
