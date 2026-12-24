(() => {
"use strict";
const $=id=>document.getElementById(id);
const data=JSON.parse($("data").textContent);
$("data").remove();
const lessonList=$("lesson");
const demonstrations=new Set(data.examples.map(item=>item.key));
data.lessons.push(...data.examples);
const roles=["negative","starter","solution"];
const records=new Map();
let code=$("code"),lesson,state,active,reviewing=false,downloading=false,awaitingScore=false;
const element=(tag,text="",style="")=>{
  const node=document.createElement(tag);
  node.textContent=text;
  if(style) node.className=style;
  return node;
};
const plain=text=>text.replace(/\*\*/g,"").replace(/\x60/g,"");
const normalized=text=>text.replace(/\r\n/g,"\n");
const labelFor=item=>(demonstrations.has(item.key)?"시연":item.key.slice(0,2))+" · "+item.topic;
const prefix=()=>lesson.key==="custom"?"직접 만든 과제":labelFor(lesson);
const resetNotice=()=>{ $("banner").textContent=""; $("delivery").textContent=""; };
const current=()=>state.last?.source===state.source?state.last:null;

/* @DESCRIPTION@ */
/* @REVIEW@ */
/* @GRADE@ */
/* @RUNNER@ */
/* @ARCHIVE@ */
/* @READER@ */
/* @ASSESSMENT@ */
/* @AUTHOR@ */

function lock(busy){
  if(busy) awaitingScore=true;
  code.readOnly=busy;
  for(const id of ["run","lesson","clear-all","negative","starter","undo"]) $(id).disabled=busy;
  for(const id of ["solution","load"]){
    $(id).hidden=!reviewing;
    $(id).disabled=busy || !reviewing;
  }
  $("switch").disabled=busy && !reviewing;
  $("open-author").disabled=busy;
  $("negative").hidden=lesson.key==="custom" && !reviewing;
  $("download").disabled=downloading;
  $("stop").hidden=!busy;
  $("tip").hidden=busy;
}

function choose(key){
  lesson=data.lessons.find(item=>item.key===key);
  lessonList.value=key;
  if(!records.has(key)) records.set(key,{source:key==="custom"?lesson.starter:lesson.negative,high:null,runs:0,last:null,undo:null});
  // A private review is disposable. It cannot replace the work on the projector.
  const original=records.get(key);
  state=reviewing?{...original,undo:null}:original;
  $("task").open=false;
  $("chapter").textContent="PYTHON   /   "+prefix();
  $("download").textContent=key==="custom" || demonstrations.has(key)?"학생용 ZIP":prefix().slice(0,2)+" 학생용 ZIP";
  $("download").hidden=!lesson.handout;
  $("trial").textContent=key==="custom" || demonstrations.has(key)?"모의 채점 · "+pointsText(total(lesson))+"점 만점":"모의 채점 · 성적 미반영";
  $("download").setAttribute("aria-label",prefix()+" 학생용 ZIP 받기");
  instructions();
  resetNotice();
  displayCode();
  lock(false);
}

function updateEditor(){
  state.source=code.value;
  const role=roles.find(key=>(reviewing || key!=="solution") && lesson[key]===state.source);
  for(const key of roles) $(key).setAttribute("aria-pressed",String(key===role));
  $("origin").textContent=role?{negative:"수정 전",starter:"학생 시작 코드",solution:"정답 예시"}[role]:"직접 편집";
  $("lines").textContent=state.source.split("\n").map((_,i)=>i+1).join("\n");
  $("lines").scrollTop=code.scrollTop;
  $("undo").hidden=state.undo===null;
  show();
}

function displayCode(){
  // Fresh controls prevent browser undo from restoring another lesson or a private answer.
  const next=code.cloneNode(false);
  next.value=state.source;
  next.oninput=updateEditor;
  next.onscroll=()=>{$("lines").scrollTop=next.scrollTop;};
  next.onkeydown=event=>{
    if(event.isComposing || active) return;
    if((event.ctrlKey || event.metaKey) && event.key==="Enter"){
      event.preventDefault();
      run();
    }
  };
  code.replaceWith(next);
  code=next;
  updateEditor();
}

function replace(source){
  if(active || source===state.source) return;
  if(!roles.some(key=>lesson[key]===state.source) &&
    !confirm("현재 편집 내용을 교체할까요? 직전 코드 한 개만 복원할 수 있습니다.")) return;
  state.undo=state.source;
  state.source=source;
  displayCode();
  code.focus({preventScroll:true});
}
function publicResults(out,last){
  const tests=lesson.tests;
  const publicTests=tests.map((test,i)=>practice(test)?i:null).filter(i=>i!==null);
  const groups=[["공개 예제",publicTests],["추가 평가",tests.map((_,i)=>i).filter(i=>!practice(tests[i]))]];
  for(const [label,indices] of groups){
    const line=element("div","","group");
    const passed=last?indices.filter(i=>last.passed.includes(i)).length:null;
    const result=last?passed+" / "+indices.length+" 통과":indices.length+"개";
    line.append(element("span",label),element("strong",result,last && passed<indices.length?"missing":""));
    out.append(line);
  }
  if(last?.before){
    const delta=last.points-last.before.points;
    out.append(element("p","직전 "+pointsText(last.before.points)+"점 → 이번 "+pointsText(last.points)+"점  ("+(delta>0?"+":"")+pointsText(delta)+"점)","delta"));
  }
  const issue=last && publicTests.find(i=>!last.passed.includes(i));
  if(issue!=null && last.results[issue].error){
    const r=last.results[issue];
    out.append(element("p",(r.line?r.line+"행 · ":"")+r.error,"error"));
  }
  const prompt=element("div","","prompt");
  prompt.append(element("strong",allPass(last)?"풀이를 설명해 보세요":"함께 생각해 보기"),element("p",lesson.prompt));
  out.append(prompt);
  // No private names, input, output, evaluations, traces or hints enter the classroom view.
  for(const i of publicTests){
    const test=tests[i];
    const item=element("details","","public");
    const header=element("summary");
    header.append(element("span","공개 예제 "+(i+1)+" · "+test.title));
    item.append(header);
    const io=element("div","","io");
    const pairs=[["입력",test.input],["예상 출력",test.output]];
    if(last) pairs.push(["실제 출력",last.results[i].stdout]);
    for(const [label,text] of pairs){
      const box=element("div");
      box.append(element("small",label),element("pre",text || "(출력 없음)"));
      io.append(box);
    }
    item.append(io);
    item.open=issue===i;
    out.append(item);
  }
}
function privateResults(out,last){
  if(!last){
    if(state.last) out.append(element("p","수정한 답안을 다시 채점하세요."));
    lesson.tests.forEach((test,i)=>{
      const detail=element("details");
      const heading=element("summary");
      heading.append(element("span",(test.public?"공개 ":"비공개 ")+(i+1)+" · "+test.title),element("span",test.weight+"점"));
      detail.append(heading,element("p",test.evaluation));
      out.append(detail);
    });
    return;
  }
  if(last.before) out.append(comparison(last));
  const entries=lesson.tests.map((t,i)=>row(t,last.results[i],i,last.passed.includes(i)));
  const failed=entries.find(d=>d.className==="failed");
  if(failed) failed.open=true;
  entries.sort((a,b)=>a.className.localeCompare(b.className));
  out.append(...entries);
}

function show(message=""){
  const last=current();
  const prior=last?last.previous:state.high;
  const previous=prior===null?null:Number(pointsText(prior));
  const points=last?Number(pointsText(last.points)):null;
  $("score").dataset.score=points??"";
  $("best").dataset.best=previous??"";
  $("score").textContent=points===null?"—":points+"점";
  $("best").textContent=previous===null?"—":previous+"점";
  $("count").textContent=last?last.passed.length+" / "+lesson.tests.length:"—";
  $("run").textContent=active?"실행 중…":state.runs?"다시 채점하기":"채점해 보기";
  const publicPass=last&&lesson.tests.every((t,i)=>!practice(t)||last.passed.includes(i));
  $("status").textContent=message || (last
    ? allPass(last)?"모든 항목을 통과했습니다.":!lesson.tests.some(practice)?"실패한 평가 항목이 있습니다.":publicPass?"공개 예제는 통과했지만 추가 평가에서 놓친 경우가 있습니다.":"공개 예제의 출력부터 확인하세요."
    : state.last?"코드를 변경했습니다. 다시 채점해 보세요.":"코드를 실행해 점수와 통과 항목을 확인하세요.");
  const out=$("results");
  out.replaceChildren();
  if(reviewing) privateResults(out,last); else publicResults(out,last);
  if(awaitingScore && !active && last && !message && matchMedia("(max-width:880px)").matches){
    $("review").focus({preventScroll:true});
    $("review").scrollIntoView({block:"start"});
  }
  if(!active) awaitingScore=false;
}

function changeMode(enabled){
  if(active) active.finish(null,"");
  reviewing=enabled;
  document.body.classList.toggle("private",reviewing);
  $("mode").textContent=reviewing?"검토 중":"강의 화면";
  $("switch").textContent=reviewing?"강의로 돌아가기":"교수자 검토";
  $("private-warning").hidden=!reviewing;
  choose(lesson.key);
  window.scrollTo(0,0);
  $("switch").focus();
}
let requestAuthor=false;
function requestPrivate(author){
  requestAuthor=author;
  $("mode-description").textContent=author?
    "과제 작성 화면에 정답과 비공개 채점 기준이 보입니다. 선택한 실습을 수정하거나 이전 과제를 불러올 수 있습니다.":
    "교수자 검토에서는 정답과 비공개 입력, 예상 출력이 보입니다. 현재 강의의 코드와 점수는 그대로 두고 복사본에서 검토합니다.";
  $("enter").textContent=author?"공유 중지 확인 후 작성":"공유 중지 확인 후 검토";
  $("confirm-review").showModal();
}
$("switch").onclick=()=>reviewing?changeMode(false):requestPrivate(false);
$("open-author").onclick=()=>reviewing?authoring.open():requestPrivate(true);
$("stay").onclick=()=>$("confirm-review").close();
$("enter").onclick=()=>{
  if(!$("confirm-review").open) return;
  $("confirm-review").close();
  changeMode(true);
  if(requestAuthor)authoring.open(true);
};
document.addEventListener("keydown",event=>{
  if(event.key==="Escape" && reviewing && !$("import").open && !$("author").open){
    event.preventDefault();
    changeMode(false);
  }
});

const importer=$("import"), fileInput=$("source-file");
let reading=0;
function clearFile(){
  reading++;
  $("apply").disabled=true;
  $("file-status").textContent="";
  $("sample").textContent="";
  $("sample").hidden=true;
  fileInput.value="";
}
$("load").onclick=()=>{
  if(!reviewing || active) return;
  clearFile();
  $("course").textContent=prefix()+" · "+lesson.title;
  importer.showModal();
};
fileInput.onchange=async()=>{
  const id=++reading;
  $("sample").hidden=true;
  $("sample").textContent="";
  $("apply").disabled=true;
  const file=fileInput.files[0];
  if(!file || !reviewing || !importer.open) return;
  if(!/\.py$/i.test(file.name) || !file.size || file.size>96000){
    $("file-status").textContent="내용이 있는 .py 파일을 선택하세요. 최대 24,000자까지 읽을 수 있습니다.";
    return;
  }
  $("file-status").textContent="파일을 확인하고 있습니다.";
  try{
    const bytes=await file.arrayBuffer();
    if(id!==reading || !reviewing || !importer.open) return;
    const text=new TextDecoder("utf-8",{fatal:true}).decode(bytes).replace(/\r\n?/g,"\n");
    if(!text.trim() || text.length>24000 || /[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]/.test(text)) throw new Error();
    $("sample").textContent=text;
    $("sample").hidden=false;
    $("file-status").textContent="적용해도 자동 실행되지 않습니다. 코드를 검토한 후 직접 채점하세요.";
    $("apply").disabled=false;
  }catch{
    if(id===reading) $("file-status").textContent="UTF-8 텍스트와 글자 수, 숨은 제어 문자를 확인한 뒤 다시 선택하세요.";
  }
};
$("apply").onclick=()=>{
  if(!reviewing || !importer.open || $("apply").disabled) return;
  const text=$("sample").textContent;
  importer.close();
  clearFile();
  replace(text);
};
$("cancel-file").onclick=()=>importer.close();
importer.onclose=()=>{if(!importer.open) clearFile();};
window.addEventListener("pagehide",()=>{
  authoring.close();
  importer.close();
  clearFile();
  $("confirm-review").close();
  if(reviewing) changeMode(false);
});

const decode=base64=>{
  const s=atob(base64);
  const bytes=new Uint8Array(s.length);
  for(let i=0;i<s.length;i++) bytes[i]=s.charCodeAt(i);
  return bytes;
};
$("download").onclick=async()=>{
  if(downloading || !lesson.handout) return;
  const selected=lesson;
  const h=selected.handout;
  downloading=true;
  $("download").disabled=true;
  $("delivery").textContent=prefix()+" · 학생용 파일을 확인하고 있습니다.";
  try{
    const blob=h.blob || new Blob([decode(h.start),decode(data.publicBody),decode(h.end)],{type:"application/zip"});
    const hash=await crypto.subtle.digest("SHA-256",await blob.arrayBuffer());
    const actual=Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,"0")).join("");
    if(selected!==lesson) return;
    if(actual!==h.digest) throw new Error();
    const link=document.createElement("a");
    const url=URL.createObjectURL(blob);
    link.href=url;
    link.download=h.name;
    try{link.click();}finally{setTimeout(()=>URL.revokeObjectURL(url),10000);}
    $("delivery").textContent=h.name+" · 다운로드 목록을 확인하세요. 이 ZIP 한 개만 학생에게 전달합니다.";
  }catch{
    if(selected===lesson) $("delivery").textContent="학생용 ZIP 확인에 실패했습니다. Chrome에서 원본 교수자 파일을 다시 열어 주세요.";
  }finally{
    downloading=false;
    $("download").disabled=false;
  }
};

for(const item of data.lessons){
  const option=element("option",labelFor(item)+" — "+item.title);
  option.value=item.key;
  lessonList.append(option);
}
lessonList.onchange=()=>{
  const key=lessonList.value;
  if(reviewing && !confirm("회차를 바꾸면 현재 검토 복사본은 지워집니다. 다음 회차로 이동할까요?")){
    lessonList.value=lesson.key;
    return;
  }
  choose(key);
};
for(const role of roles) $(role).onclick=()=>{
  if(reviewing || (role!=="solution" && (role!=="negative" || lesson.key!=="custom"))) replace(lesson[role]);
};
$("undo").onclick=()=>{
  if(!active && state.undo!==null){
    state.source=state.undo;
    state.undo=null;
    displayCode();
    code.focus({preventScroll:true});
  }
};
$("run").onclick=run;
$("return-code").onclick=()=>{
  code.focus({preventScroll:true});
  $("edit").scrollIntoView({block:"start"});
};
$("stop").onclick=()=>active?.finish(null,"실행을 중지했습니다. 코드를 수정하고 다시 실행하세요.");
$("clear-all").onclick=()=>{
  if(!confirm("작성한 과제와 임시 초안, 모든 편집 내용과 모의 점수를 지울까요? 필요한 초안은 먼저 저장하세요.")) return;
  authoring.reset();
  records.clear();
  changeMode(false);
  choose("02-signal");
};
$("python").textContent="Python "+data.version;
$("credits").append(element("p","Python "+data.version+" · Pyodide "+data.pyodide+
  " · 최대 12초, 출력 8,192바이트. 확인한 연습 코드만 실행하세요. 한 번의 실행에서 인터프리터를 공유하므로 서버의 공식 채점과 다를 수 있습니다."));
for(const n of data.notices) $("credits").append(element("h3",n.title),element("p",n.url),element("pre",n.text));
const requested=location.hash.slice(1);
const entry=data.lessons.find(item=>item.key===requested)?.key??"02-signal";
choose(entry);
if(requested && requested!==entry) $("banner").textContent="요청한 실습을 찾지 못해 02 반복문을 열었습니다.";
document.querySelector("main").hidden=false;
$("loading").remove();
})();
