"use strict";
const $=id=>document.getElementById(id);
const source=$("source");
const text=(tag,value,cls="")=>{
  const node=document.createElement(tag);
  node.textContent=value;
  node.className=cls;
  return node;
};
const action=(label,fn,cls="")=>{
  const b=text("button",label,cls);
  b.onclick=fn;
  return b;
};
const exercise=JSON.parse($("exercise").textContent);
$("exercise").remove();
let data, lab, active=null, undo=null, best=null, count=0, log=[];
const latest=()=>log[0];
const normalized=value=>value.replace(/\r\n/g,"\n");
const changed=()=>source.value!==(latest()?.code??exercise.partial);
const error=message=>{
  $("notice").hidden=!message;
  $("notice").textContent=message;
};
function show(title,content,actions=[]){
  $("heading").textContent=title;
  $("body").replaceChildren(...content);
  $("actions").replaceChildren(...actions);
  if(!$("dialog").open) $("dialog").showModal();
  $("close").focus();
}
const closeDialog=()=>$("dialog").close();
$("close").onclick=closeDialog;
function download(name,blob){
  const link=document.createElement("a");
  link.download=name;
  link.href=URL.createObjectURL(blob);
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
}
$("guide").onclick=()=>show("Python 실습 진행 순서",[
  text("h3","1. 공개 실습으로 시작하기"),
  text("p","학생용 실습 받기를 눌러 HTML을 저장하세요. 학생과 함께 볼 때는 내려받은 실습 파일만 새 탭에서 열어 공유하세요. 이 교수자 화면과 원본 파일에는 정답과 비공개 채점 기준이 들어 있습니다."),
  text("h3","2. 교수자 화면에서 고쳐 보기"),
  text("p","화면 공유를 멈추고 예시 답안을 실행하세요. 40분과 41분의 차이를 설명한 뒤 코드를 수정하거나 예시 코드 선택에서 수정본을 불러오세요. 코드를 바꾸고 다시 실행하면 직전 점수와 이전 최고점이 표시됩니다."),
  text("p","학생용 실습에서 저장한 시연용 main.py는 풀이 열기로 선택하세요. 미리보기에서 코드를 검토한 뒤 편집기에 적용하세요. 별도로 실행을 눌러야 채점합니다. 출처가 불분명한 코드나 실명 자료는 사용하지 마세요."),
  text("h3","3. 실제 채점 서버와 비교하기"),
  text("p","코드 저장으로 main.py를 내려받습니다. Mac 모의 수업에서 990003의 첫 제출 결과가 나온 뒤 직접 수정해 채점하기 → Python 파일 가져오기 → 편집기에 적용 → 수정 답안 재제출을 선택하세요."),
  text("p","이 파일은 브라우저에서 모의 채점만 합니다. 네트워크 전송과 로그인은 없습니다. 코드와 점수는 새로 고침하면 사라지고, 다운로드한 파일은 디스크에 남습니다.")
]);
$("licenses").onclick=()=>{
  if(!data) return;
  const nodes=[text("p","Python "+data.version+" · Pyodide "+data.pyodide+" · 로컬 브라우저에서 실행")];
  for(const notice of data.notices){
    const item=document.createElement("details");
    item.append(text("summary",notice.title),text("p",notice.url),text("pre",notice.text));
    nodes.push(item);
  }
  show("실행 환경과 오픈소스 고지",nodes);
};
$("public").onclick=()=>show("학생에게 전달할 실습 파일",[
  text("p","공개 예제 3개와 시작 코드가 들어 있는 HTML 한 개를 저장합니다. 인터넷 없이 Chrome에서 열어 Python 코드를 작성하고 실행할 수 있습니다."),
  text("p","이 탭에 작성한 코드와 기록, 정답, 비공개 테스트는 전달되지 않습니다.")
],[action("학생용 HTML 저장",()=>{
  closeDialog(); download("Autograde-Python-Lab.html",lab);
},"primary")]);
$("save").onclick=()=>show("main.py 저장",[
  text("p","현재 편집기의 코드만 저장합니다. 공용 PC에서는 다른 사용자가 파일을 열어볼 수 있습니다. 개인 저장 장치를 선택하고 다운로드 폴더에 남은 복사본을 확인하세요.")
],[action("파일 저장",()=>{
  closeDialog();download("main.py",new Blob([source.value],{type:"text/plain;charset=utf-8"}));
},"primary")]);

function controls(){
  const running=Boolean(active), empty=!source.value.trim();
  source.readOnly=running;
  for(const name of ["choose","reset","undo","save","minutes","open"]) $(name).disabled=running;
  $("run").disabled=running||empty;
  $("try").disabled=running||empty;
  $("save").disabled=running||empty;
  $("stop").hidden=!running;
  $("run").hidden=running;
  $("undo").hidden=undo===null;
  $("run").textContent=count?"다시 채점하기":"실행하고 채점하기";
  $("runHelp").textContent=running?"Python 실행 중…":empty?"작성한 코드가 없습니다.":"이 탭에서만 실행합니다.";
  $("draft").textContent=changed()?"수정됨 · 실행 필요":count?"제출 "+count+" 코드":"첫 답안 예시";
  $("badge").textContent=count?"제출 "+count+(changed()?" · 수정 전 결과":" · 최신"):"5개 항목 · 각 20점";
  for(const b of $("history").querySelectorAll("button")) b.disabled=running;
}
function replaceCode(code){
  if(active) return;
  closeDialog();
  if(source.value!==code) undo=source.value;
  source.value=code;
  source.scrollTop=0;
  clearProbe();
  error("");
  controls();
  source.focus();
}
// A file read can outlive the picker or a reset. Never apply or execute it
// automatically, or allow a late completion to replace a newer draft.
let readId=0;
$("open").onclick=()=>{
  readId++;
  $("fileInput").click();
};
$("fileInput").onchange=async event=>{
  const file=event.target.files[0];
  event.target.value="";
  if(!file||active) return;
  const id=++readId, draft=source.value;
  const current=()=>id===readId&&!active&&!$("dialog").open&&source.value===draft;
  if(!/^.+\.py$/iu.test(file.name)||/[\p{Cc}\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/u.test(file.name))
    return error("Python 풀이 파일 한 개를 선택하세요. 확장자는 .py입니다.");
  if(file.size>96000) return error("UTF-8로 저장한 24,000자 이하의 파일을 선택하세요.");
  let code;
  try{
    code=new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer()).replace(/\r\n?/g,"\n");
  }catch{
    if(current()) error("파일을 읽지 못했습니다. UTF-8로 저장한 뒤 다시 선택하세요.");
    return;
  }
  if(!current()) return;
  if(!code.trim()||code.length>source.maxLength)
    return error("코드가 비어 있거나 24,000자를 넘습니다. 파일을 확인하세요.");
  if(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff]/u.test(code))
    return error("제어 문자가 있는 파일입니다. 일반 텍스트로 저장하세요.");
  if(code===draft) return error("편집기에 이미 같은 코드가 있습니다.");
  error("");
  show("이 풀이로 편집기를 바꿀까요?",[
    text("p",file.name+" · 캠퍼스 자전거 대여료 계산하기"),
    text("p","시연용 코드인지 먼저 확인하세요. 적용해도 즉시 실행되지는 않습니다. 다시 편집하기 전까지 교체 취소로 돌아갈 수 있습니다."),
    text("pre",code)
  ],[action("편집기에 적용",()=>{
    if(id===readId&&!active&&source.value===draft) replaceCode(code);
    else {closeDialog();error("편집기 상태가 바뀌었습니다. 파일을 다시 열어 주세요.");}
  },"primary")]);
};
$("dialog").addEventListener("close",()=>{
  if(!$("dialog").open){
    $("body").replaceChildren();
    $("actions").replaceChildren();
  }
});
$("undo").onclick=()=>{
  const previous=undo;
  if(previous!==null) replaceCode(previous);
  undo=null;
  controls();
};
$("choose").onclick=()=>show("예시 코드 선택",[
  text("p","편집기 내용이 교체됩니다. 실행하려면 채점 버튼을 누르세요. 다시 편집하기 전에는 교체 취소로 이전 코드로 돌아갈 수 있습니다.")
],[action("시작 코드",()=>replaceCode(data.lessons[0].starter)),
    action("첫 답안",()=>replaceCode(exercise.partial)),
    action("수정본",()=>replaceCode(exercise.solution),"primary")]);
source.oninput=()=>{undo=null;error("");clearProbe();controls();};
source.onkeydown=event=>{
  if((event.ctrlKey||event.metaKey)&&event.key==="Enter"){
    event.preventDefault();
    $("run").click();
  }
};
$("reset").onclick=()=>show("이번 시연을 초기화할까요?",[
  text("p","이 탭의 작성 중인 코드와 제출 이력을 지우고 첫 예시로 돌아갑니다. 다른 탭과 다운로드한 파일은 남습니다.")
],[action("초기화",()=>{
  readId++;
  closeDialog();
  source.value=exercise.partial;
  $("minutes").value="41";
  clearProbe();
  best=null;count=0;log=[];undo=null;
  $("history").replaceChildren();$("checks").replaceChildren();$("stats").replaceChildren();
  $("past").hidden=$("results").hidden=true;
  $("pending").hidden=false;
  $("body").replaceChildren();$("actions").replaceChildren();
  error("");controls();source.focus();
},"primary")]);

function summary(receipt){
  const {score,number,previous,high}=receipt;
  const delta=score-previous;
  const nodes=[text("b",score+" / 100점")];
  if(number>1){
    nodes.push(text("span","직전 대비 "+(delta>0?"+":"")+delta+"점",delta>0?"pass":delta<0?"fail":""),
               text("span","이전 최고 "+high+"점"));
  }else nodes.push(text("span","첫 제출"));
  return nodes;
}
function lineAt(n){
  if(!n||n>source.value.split("\n").length) return;
  const lines=source.value.split("\n");
  const offset=lines.slice(0,n-1).reduce((sum,l)=>sum+l.length+1,0);
  source.focus();
  source.setSelectionRange(offset,offset+lines[n-1].length);
  source.scrollTop=Math.max(0,(n-3)*parseFloat(getComputedStyle(source).lineHeight));
}
function checkDetails(cases){
  const nodes=[];
  let firstFail=true;
  for(const [i,result] of cases.entries()){
    const item=exercise.tests[i];
    const detail=document.createElement("details");
    const label=document.createElement("summary");
    label.append(text("span",result.pass?"통과":"수정",result.pass?"flag pass":"flag fail"),
                 text("span",(i+1)+". "+(item.public?item.title:"비공개 평가")));
    detail.append(label,text("p",item.evaluation+" ("+item.weight+"점)"));
    if(item.public){
      if(result.error){
        detail.append(text("p",(result.line?"main.py "+result.line+"행 · ":"")+result.error,"fail"));
      }else{
        detail.append(text("p","입력 "+item.input.trim()+"분 · 예상 "+item.output.trim()+
          " · 출력 "+(result.stdout.trim().slice(0,130)||"없음")));
        if(!result.pass && result.stdout.trim()===item.output.trim())
          detail.append(text("p","출력 뒤 줄바꿈 한 번만 남기고 앞뒤 공백을 확인하세요.","fail"));
      }
    }
    if(!result.pass){
      detail.open=firstFail;
      firstFail=false;
      detail.append(text("p",item.hint,"hint"));
    }
    nodes.push(detail);
  }
  return nodes;
}
function history(){
  $("past").hidden=false;
  $("total").textContent=count+"회";
  $("history").replaceChildren(...log.map(r=>{
    const row=text("div","","row record");
    const delta=r.previous===null?"첫 제출":(r.score>r.previous?"+":"")+(r.score-r.previous)+"점";
    row.append(text("span","제출 "+r.number),text("strong",r.score+"점"),
      text("span",delta),text("span",r.high===null?"이전 최고 없음":"이전 최고 "+r.high+"점"),
      action("코드와 결과",()=>show("제출 "+r.number+" · "+r.score+"점",
        [text("pre",r.code),...checkDetails(r.cases)],
        [action("편집기에 불러오기",()=>replaceCode(r.code),"primary")]),"text"));
    return row;
  }));
}
function record(code,rows){
  let score=0;
  const cases=rows.map((r,i)=>{
    const task=exercise.tests[i];
    const pass=!r.error&&normalized(r.stdout)===normalized(task.output);
    if(pass) score+=task.weight;
    // Keep hidden input/output out of the visible review and history.
    return task.public?{pass,stdout:r.stdout.slice(0,260),error:r.error,line:r.line}:{pass};
  });
  const r={number:++count,code,cases,score,high:best,previous:latest()?.score??null};
  best=Math.max(best??0,score);
  log.unshift(r);
  log.length=Math.min(log.length,20);
  $("pending").hidden=true;
  $("results").hidden=false;
  $("stats").replaceChildren(...summary(r));
  const failed=cases.find(x=>x.line&&x.error);
  if(failed) $("stats").append(action(failed.line+"행으로 이동",()=>{
    if(source.value!==r.code) error("수정 전 코드의 오류입니다. 현재 코드를 다시 실행하세요.");
    else lineAt(failed.line);
  },"text"));
  $("checks").replaceChildren(...checkDetails(cases));
  history();
  if(matchMedia("(max-width:920px)").matches) document.querySelector(".feedback").scrollIntoView({block:"start"});
}

function clearProbe(){
  $("minutes").removeAttribute("aria-invalid");
  $("response").textContent="1~1,440분 중 한 값을 입력하세요. 40분과 41분을 비교해 보세요.";
}
function probe(){
  if(active) return;
  const raw=$("minutes").value.trim(), m=Number(raw);
  if(!/^[0-9]{1,4}$/.test(raw)||m<1||m>1440){
    $("minutes").setAttribute("aria-invalid","true");
    $("response").textContent="1부터 1,440까지의 정수를 입력하세요. 쉼표와 단위는 빼 주세요.";
    $("minutes").focus();
    return;
  }
  $("minutes").removeAttribute("aria-invalid");
  $("response").textContent="실행 중…";
  run(m);
}
function probeResult(m,row){
  const expected=Math.min(3000,Math.ceil(Math.max(m-30,0)/10)*500);
  const pass=!row.error&&normalized(row.stdout)===expected+"\n";
  const actual=row.error?(row.line?"main.py "+row.line+"행 · ":"")+row.error:
    "출력 "+(row.stdout.trim().slice(0,130)||"없음");
  const newline=!pass&&!row.error&&row.stdout.trim()===String(expected)?" · 줄바꿈과 공백을 확인하세요.":"";
  $("response").textContent=(pass?"일치":"불일치")+" · 예상 "+expected+" · "+actual+newline;
}
$("minutes").oninput=clearProbe;
$("minutes").onkeydown=event=>{if(event.key==="Enter")$("try").click();};
$("try").onclick=probe;
// Load only the dedicated sandbox bridge and WASM assets from the checked public
// file. Python output is untrusted text, and only the active private port can finish.
function run(minutes=null){
  if(active || !source.value.trim()) return;
  readId++;
  const inputs=minutes===null?exercise.tests.map(t=>t.input):[minutes+"\n"];
  error("");
  const code=source.value;
  if(!window.Worker||!window.MessageChannel||!window.WebAssembly){
    clearProbe();error("Chrome에서 이 파일을 다시 여세요. Worker와 WebAssembly가 필요합니다.");return;
  }
  const frame=document.createElement("iframe");
  frame.hidden=true;
  frame.title="일회용 Python 실행 환경";
  frame.setAttribute("sandbox","allow-scripts");
  const {port1,port2}=new MessageChannel();
  function finish(rows,message){
    if(active?.frame!==frame)return;
    clearTimeout(active.timer);
    port1.close();port2.close();frame.remove();active=null;
    if(!rows){
      clearProbe();
      error(message+" 제출 이력과 점수는 바뀌지 않았습니다.");
    }else if(minutes===null) record(code,rows);
    else probeResult(minutes,rows[0]);
    controls();
  }
  const failed=()=>finish(null,"실행 환경을 시작하지 못했습니다. 파일을 Chrome에서 다시 열어 주세요.");
  const timer=setTimeout(()=>finish(null,"12초가 지나 중지했습니다. 반복문 종료 조건을 확인하세요."),12000);
  active={frame,timer,stop:()=>finish(null,"실행을 중단했습니다.")};
  controls();
  port1.onmessageerror=failed;
  port1.onmessage=({data:response})=>{
    const rows=response?.results;
    if(response?.version!==data.version||!Array.isArray(rows)||rows.length!==inputs.length||
        !rows.every(row=>row&&typeof row.stdout==="string"&&row.stdout.length<=8192&&
          typeof row.error==="string"&&row.error.length<=512&&
          (row.line===null||(Number.isSafeInteger(row.line)&&row.line>0&&row.line<=24001)))) return failed();
    finish(rows);
  };
  frame.onload=()=>{
    if(active?.frame!==frame)return;
    try{
      frame.contentWindow.postMessage({worker:data.worker,payload:{assets:data.assets},code,inputs},"*",[port2]);
    }catch{failed();}
  };
  frame.srcdoc=data.bridge;
  document.body.append(frame);
}
$("stop").onclick=()=>active?.stop();
$("run").onclick=()=>run();
function init(){
  const bytes=Uint8Array.from(atob(exercise.lab),c=>c.charCodeAt(0));
  delete exercise.lab;
  lab=new Blob([bytes],{type:"text/html;charset=utf-8"});
  const html=new TextDecoder("utf-8",{fatal:true}).decode(bytes);
  const prefix='<script type="application/json" id="data">';
  const start=html.indexOf(prefix)+prefix.length;
  data=JSON.parse(html.slice(start,html.indexOf("<\/script>",start)));
  source.value=exercise.partial;
  for(const item of data.lessons[0].cases){
    $("samples").append(text("span",item.input.trim()+"분 → "+Number(item.output).toLocaleString("ko-KR")+"원"));
  }
  $("public").disabled=false;
  clearProbe();
  controls();
}
try{init();}catch{
  for(const id of ["choose","run","public","save","reset","licenses","try","open"]) $(id).disabled=true;
  error("실습 파일을 읽을 수 없습니다. 원본을 다시 받아 Chrome에서 열어 주세요.");
}
