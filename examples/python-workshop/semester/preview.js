(() => {
"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("data").textContent);
$("data").remove();
const roles = ["negative", "starter", "solution"];
const lessonList = $("lesson");
const code = $("code");
const records = new Map();
let lesson, state, active;
const element = (tag, text = "", style = "") => {
  const node = document.createElement(tag);
  node.textContent = text;
  if (style) node.className = style;
  return node;
};
const plain = text => text.replace(/\*\*/g,"").replace(/\x60/g,"");
const normalized = text => text.replace(/\r\n/g,"\n");
/* @DESCRIPTION@ */
function displayCode() {
  code.value = state.source;
  code.scrollTop = code.scrollLeft = 0;
  updateEditor();
}
function updateEditor() {
  state.source=code.value;
  const role=roles.find(key=>lesson[key]===state.source);
  for(const key of roles) $(key).setAttribute("aria-pressed",String(key===role));
  $("origin").textContent=role ? {negative:"수정 전",starter:"학생 시작 코드",solution:"정답 예시"}[role] : "직접 편집 중";
  $("lines").textContent=state.source.split("\n").map((_,i)=>i+1).join("\n");
  $("lines").scrollTop=code.scrollTop;
  show();
}
function choose(key){
  lesson=data.lessons.find(row=>row.key===key);
  lessonList.value=key;
  if(!records.has(key)) records.set(key,{source:lesson.negative,runs:0,high:null,last:null});
  state=records.get(key);
  $("task").open=false;
  instructions();
  displayCode();
}
/* @REVIEW@ */
function show(message=""){
  const out=$("results");
  const last=state.last;
  const current=last && state.source===last.source;
  const previous=current?last.previous:state.high;
  const points=current?last.points:null;
  $("score").dataset.score=points??"";
  $("best").dataset.best=previous??"";
  $("score").textContent=points===null?"—":points+"점";
  $("best").textContent=previous===null?"—":previous+"점";
  $("count").textContent=current?last.passed.length+" / "+lesson.tests.length:"—";
  $("run").textContent=active?"실행 중…":state.runs?"다시 채점해 보기":"채점해 보기";
  out.replaceChildren();
  $("status").textContent=message || (current
    ? state.runs+"차 실행 · "+(points===100?"모든 항목을 통과했습니다.":"수정할 항목 "+(lesson.tests.length-last.passed.length)+"개")
    : last?"코드가 바뀌었습니다. 다시 실행해 점수를 확인하세요.":"코드를 실행해 아래 항목을 확인하세요.");
  if(!current){
    if(!last) out.append(element("p","공개 예제는 통과해도 다른 입력에서 틀릴 수 있습니다. 실패한 항목의 힌트를 읽고 코드를 수정해 보세요."));
    lesson.tests.forEach((item,index)=>{
      const d=element("details");
      const head=element("summary");
      head.append(element("span",(index+1)+". "+item.title),element("span",item.weight+"점"));
      d.append(head,element("p",item.evaluation),element("small",item.public?"공개 연습":"비공개 테스트"));
      out.append(d);
    });
    return;
  }
  if(last.before) out.append(comparison(last));
  const entries=lesson.tests.map((test,i)=>row(test,last.results[i],i,last.passed.includes(i)));
  if(points<100) entries.find(d=>d.className==="failed").open=true;
  entries.sort((a,b)=>a.className.localeCompare(b.className));
  out.append(...entries);
}
/* @GRADE@ */
function lock(running){
  code.readOnly=running;
  for(const id of [...roles,"run","lesson","clear-all"]) $(id).disabled=running;
  $("stop").hidden=!running;
  $("tip").hidden=running;
}
/* @RUNNER@ */
for(const item of data.lessons){
  const option=element("option",item.key.slice(0,2)+" · "+item.topic+" — "+item.title);
  option.value=item.key;
  lessonList.append(option);
}
// The offline launcher may select a lesson. Read once, before any editing.
// A URL can select only a catalog entry, never code, a file or an action.
const requested=location.hash.slice(1);
const entry=data.lessons.find(item=>item.key===requested)?.key ?? "02-signal";
if(requested && requested!==entry) {
  const notice=element("p","이 링크의 실습을 찾지 못해 반복문 예제를 열었습니다. 실습 선택에서 회차를 확인하세요.");
  notice.setAttribute("role","status");
  $("lead").before(notice);
  lessonList.addEventListener("change",()=>notice.remove(),{once:true});
}
lessonList.onchange=()=>choose(lessonList.value);
for(const role of roles) $(role).onclick=()=>{
  if(!roles.some(k=>state.source===lesson[k]) && !confirm("편집 중인 코드를 교체할까요? 직접 작성한 코드는 사라집니다.")) return;
  state.source=lesson[role];
  displayCode();
};
$("run").onclick=run;
$("stop").onclick=()=>active?.finish(null,"실행을 중지했습니다. 코드를 수정하고 다시 실행하세요.");
code.oninput=updateEditor;
code.onscroll=()=>{$("lines").scrollTop=code.scrollTop;};
code.onkeydown=e=>{
  if(e.isComposing || active) return;
  if((e.ctrlKey || e.metaKey) && e.key==="Enter"){e.preventDefault();run();}
};
$("clear-all").onclick=()=>{
  if(!confirm("10개 실습의 편집 내용과 모의 점수를 모두 지울까요?")) return;
  records.clear();
  choose(entry);
};
$("python").textContent="Python "+data.version;
$("credits").append(element("p","Python "+data.version+" · Pyodide "+data.pyodide+
  " · 최대 12초, 출력 8,192바이트. 확인한 연습 코드만 실행하세요. 한 번의 실행에서 인터프리터를 공유하므로 서버의 공식 채점과 다를 수 있습니다."));
for(const n of data.notices) $("credits").append(element("h3",n.title),element("p",n.url),element("pre",n.text));
choose(entry);
lock(false);
document.querySelector("main").hidden=false;
$("loading").remove();
})();
