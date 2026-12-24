const byId=id=>document.getElementById(id);
const data=JSON.parse(byId("runtime").textContent);
const editor=byId("source");
const starter="def rental_fee(minutes):\n    extra_minutes = max(0, minutes - 30)\n    blocks = extra_minutes // 10\n    return min(blocks * 500, 3000)\n\n\nminutes = int(input())\nprint(rental_fee(minutes))\n";
const corrected=starter.replace("extra_minutes // 10","(extra_minutes + 9) // 10");
const encoder=new TextEncoder();
let attempts=0, best=0, task=null, generation=0, pending=null;
const recent=[];

function text(tag,body,className=""){
  const el=document.createElement(tag);
  el.textContent=body;
  if(className) el.className=className;
  return el;
}

function historyView(){
  const logs=byId("history");
  logs.replaceChildren(...recent.map(row=>text("span",row.number+"차　"+row.pass+" / 3")));
  if(!attempts) logs.textContent="예제를 실행하면 최근 결과와 가장 많이 통과한 기록을 비교할 수 있습니다.";
  else logs.append(text("span","최고　"+best+" / 3"));
}

function showCases(rows){
  const grid=byId("cases");
  grid.replaceChildren();
  let passed=0;
  data.cases.forEach((exercise,i)=>{
    const row=rows?.[i], line=text("div","","case");
    const expected=exercise.output.trimEnd();
    const actual=row?.stdout.trimEnd();
    const ok=row && !row.error && actual===expected;
    if(ok) passed++;
    const display=!row?"—":row.error?"오류":actual===""?"출력 없음":
      (actual.length>30 ? actual.slice(0,29)+"…" : actual);
    line.append(text("span",exercise.input.trim()+"분"),text("span","기대 "+expected+"원"),
      text("span","출력 "+display),text("b",row?(ok?"통과":"수정 필요"):"대기",row?(ok?"ok":"miss"):""));
    if(row?.error) line.append(text("p",(row.line?row.line+"행 · ":"")+row.error));
    else if(row && !ok) line.append(text("p",[
      "30분까지는 요금이 없습니다. 무료 시간을 뺀 값이 0보다 작은지 확인하세요.",
      "50분에서 30분을 빼면 유료 시간은 20분입니다. 10분씩 두 구간인지 확인하세요.",
      "31분은 유료 시간 1분입니다. 1 // 10은 0입니다. 나머지가 있으면 한 구간을 더 세세요."
    ][i]));
    grid.append(line);
  });
  return passed;
}

function status(message,state=""){
  byId("result").textContent=message;
  byId("result").className=state;
}

function invalidate(){
  showCases(null);
  status(attempts?"코드 수정됨 · 다시 실행":"실행 전");
  byId("apply").hidden=true;
  byId("more").hidden=true;
  byId("file-error").hidden=true;
}

function initialize(){
  generation++;
  editor.value=starter;
  recent.length=0;attempts=0;best=0;
  byId("file").value="";
  historyView();invalidate();
}

function lock(active){
  for(const id of ["restore","save","pick","file","run"]) byId(id).disabled=active;
  editor.readOnly=active;
  byId("run").hidden=active;
  byId("stop").hidden=!active;
}

function validate(source){
  if(!source.trim() || source.includes("\0") || source.length>24000 || encoder.encode(source).length>32768)
    throw new Error("비어 있지 않은 UTF-8 Python 코드인지 확인하세요. 최대 24,000자, 32 KiB입니다.");
}

async function run(){
  if(task || document.querySelector("dialog[open]")) return;
  const code=editor.value;
  generation++;
  invalidate();
  try{validate(code);}catch(error){status(error.message,"miss");return;}
  const job=new AbortController();
  task=job;lock(true);
  status("Python 실행 중…");
  try{
    const rows=await runBatch(code,data.cases.map(c=>c.input),job.signal);
    if(task!==job || job.signal.aborted || editor.value!==code) return;
    const pass=showCases(rows);
    recent.unshift({pass,number:++attempts});
    if(recent.length>3) recent.pop();
    best=Math.max(best,pass);
    historyView();
    status(pass+" / 3 통과",pass===3?"ok":"miss");
    byId("apply").hidden=!(code===starter && pass===2 && rows.every(row=>!row.error));
    if(pass===3){
      byId("more").textContent="공개 예제를 모두 통과했습니다. 파일 저장으로 main.py를 받아 다시 열어 보세요. 포털의 공식 채점에서는 추가 항목도 확인합니다.";
      byId("more").hidden=false;
    }
  }catch(error){
    if(task===job) status(job.signal.aborted?"실행을 중지했습니다.":error.message,"miss");
  }finally{
    if(task===job){task=null;lock(false);}
  }
}
byId("run").onclick=run;
byId("stop").onclick=()=>task?.abort();
editor.oninput=invalidate;
editor.onkeydown=e=>{
  if((e.metaKey || e.ctrlKey) && e.key==="Enter" && !e.isComposing){
    e.preventDefault();if(!e.repeat) run();
  }
};
byId("apply").onclick=()=>{
  if(task || editor.value!==starter) return;
  editor.value=corrected;
  invalidate();
  const start=corrected.indexOf("(extra_minutes + 9)");
  editor.focus();
  editor.setSelectionRange(start,start+"(extra_minutes + 9) // 10".length);
  status("한 줄 수정됨 · 다시 실행");
  byId("more").textContent="3행에서 9를 더한 뒤 10으로 나눕니다. 유료 시간이 1분이면 1구간, 10분이면 1구간, 11분이면 2구간입니다. 예제를 다시 실행해 보세요.";
  byId("more").hidden=false;
};

byId("restore").onclick=()=>byId("reset").showModal();
byId("confirm-restore").onclick=()=>{
  byId("reset").close();initialize();editor.focus();
};
byId("open-record").onclick=()=>byId("record").showModal();
document.querySelectorAll("[data-close]").forEach(button=>{
  button.onclick=()=>button.closest("dialog").close();
});

function fileError(message){
  byId("file-error").hidden=false;
  byId("file-error").textContent=message;
}
byId("save").onclick=()=>{
  try{validate(editor.value);}catch(error){fileError(error.message);return;}
  const url=URL.createObjectURL(new Blob([editor.value],{type:"text/x-python;charset=utf-8"}));
  const a=document.createElement("a");
  a.href=url;a.download="main.py";a.click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
};

byId("pick").onclick=()=>byId("file").click();
byId("file").onchange=async event=>{
  const file=event.target.files[0];
  event.target.value="";
  if(!file || task) return;
  const version=++generation, before=editor.value;
  byId("file-error").hidden=true;
  try{
    if(!/\.py$/i.test(file.name) || file.size>32768) throw new Error();
    const code=new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer()).replace(/\r\n?/g,"\n");
    validate(code);
    if(version!==generation || editor.value!==before || document.querySelector("dialog[open]")) return;
    pending={code,before};
    byId("preview").textContent=code;
    byId("import").showModal();
  }catch{
    if(version===generation) fileError("파일을 열지 못했습니다. UTF-8 .py 파일인지, 24,000자와 32 KiB 이내인지 확인하세요.");
  }
};
byId("import").onclose=()=>{pending=null;byId("preview").textContent="";};
byId("confirm-import").onclick=()=>{
  if(!task && pending && pending.before===editor.value){
    editor.value=pending.code;
    invalidate();
    status("파일 열림 · 실행 전");
  }
  byId("import").close();editor.focus();
};

for(const item of data.notices){
  const notice=document.createElement("details");
  notice.append(text("summary",item.title),text("pre",item.url+"\n"+item.text));
  byId("notices").append(notice);
}
window.addEventListener("pagehide",()=>{
  task?.abort();task=null;lock(false);
  document.querySelectorAll("dialog[open]").forEach(dialog=>dialog.close());
  pending=null;
  byId("preview").textContent="";
  initialize();
});
initialize();
