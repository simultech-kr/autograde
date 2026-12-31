const data=JSON.parse(id("lab-data").textContent);
const code=id("code"), duration=id("duration");
const initial=`minutes = int(input())
extra = max(0, minutes - 30)
blocks = extra // 10
print(min(blocks * 500, 3000))`;
const improved=initial.replace("blocks = extra // 10","blocks = extra // 10\nif extra % 10:\n    blocks += 1");
const publicInputs=data.cases.map(test=>test.input);
let task=null, runs=0, best=0, last=null;

function setStatus(label,kind=""){
  id("status").className=kind;
  id("status").textContent=label;
}
function result(row,expected){
  if(!row)return ["—","대기",""];
  const output=row.stdout.trimEnd();
  if(row.error)return ["오류","확인 필요","failed"];
  const match=output===expected.trimEnd();
  const shown=output.length>24?output.slice(0,23)+"…":output||"출력 없음";
  return [shown,match?"통과":"수정 필요",match?"passed":"failed"];
}
function draw(rows){
  const table=id("checks");
  table.replaceChildren();
  const failed=[];
  for(const [i,test] of data.cases.entries()){
    const row=table.insertRow(), head=document.createElement("th");
    head.scope="row";head.textContent=test.input.trim()+"분";row.append(head);
    const [actual,label,kind]=result(rows?.[i],test.output);
    row.insertCell().textContent=won(Number(test.output));
    row.insertCell().textContent=actual;
    const verdict=row.insertCell();
    verdict.className=kind;verdict.textContent=label;
    if(kind==="failed")failed.push(i);
  }
  return failed;
}
function currentTime(){
  const text=duration.value.trim(), n=Number(text);
  return /^\d{1,4}$/.test(text)&&n>=1&&n<=1440?n:null;
}
function timeView(){
  const n=currentTime(), output=id("custom"), why=id("why");
  duration.setAttribute("aria-invalid",String(!n));
  output.textContent="—";output.className="";
  if(!n){
    id("right").textContent="—";
    why.textContent="1부터 1,440까지의 정수를 입력하세요.";
    return;
  }
  const {correct,extra,whole,remainder}=bicycleFees(n);
  id("right").textContent=won(correct);
  const row=last?.get(n+"\n");
  if(task && !last){
    why.textContent="선택한 시간으로 실행 중입니다.";
    return;
  }
  if(row){
    const [text,label,kind]=result(row,String(correct));
    output.textContent=kind==="passed"?won(correct):/^\d{1,6}$/.test(text)?text+"원":text;
    output.className=kind;
    if(row.error){
      why.textContent=errorText(row);return;
    }
    why.textContent=label+" · ";
  }else why.textContent="코드 실행 후 내 출력이 표시됩니다. ";
  if(!extra)why.textContent+="30분까지는 무료입니다.";
  else if(correct===3000)why.textContent+="최대 요금은 3,000원입니다.";
  else if(remainder)why.textContent+="초과 "+extra+"분에서 남은 "+remainder+"분도 한 구간으로 셉니다.";
  else why.textContent+="초과 "+extra+"분은 정확히 "+whole+"구간입니다.";
}
function errorText(row){
  return (row.line?row.line+"행 · ":"")+row.error;
}
function clearResults(){
  last=null;
  draw(null);timeView();
  id("apply").hidden=true;
  id("hint").className="";
}
function edit(){
  clearResults();
  setStatus("수정됨 · 실행 전");
  id("hint").textContent="다시 실행하면 수정한 코드의 결과를 볼 수 있습니다.";
}
function lock(locked){
  code.readOnly=locked;
  id("run").disabled=locked;
  id("run").hidden=locked;
  id("mobile-run").disabled=false;
  id("mobile-run").textContent=locked?"실행 중지":"이 시간으로 코드 실행";
  id("stop").hidden=!locked;
  id("restart").disabled=locked;
  duration.disabled=locked;
  for(const b of id("minutes").children)b.disabled=locked;
}
function resetEditor(){
  task?.abort();task=null;
  lock(false);code.value=initial;runs=0;best=0;
  clearResults();setStatus("실행 전");
  id("hint").textContent="먼저 실행해 보세요. 31분일 때와 41분일 때 어떤 값이 빠질까요?";
  id("progress").textContent="시간을 고른 뒤 코드를 실행하세요. 추가 입력은 통과 수에 포함되지 않습니다.";
}
async function run(){
  if(task||index!==0||!id("debrief").hidden||modal.open)return;
  const source=code.value,n=currentTime();
  clearResults();
  if(!n){
    setStatus("입력 확인","failed");
    id("hint").textContent="추가 입력을 확인한 뒤 코드를 실행해 주세요.";
    duration.focus();return;
  }
  if(!source.trim()||source.includes("\0")||source.length>24000||new TextEncoder().encode(source).length>32768){
    setStatus("코드 확인","failed");
    id("hint").textContent="빈 코드는 실행할 수 없습니다. 최대 24,000자, UTF-8 32 KiB까지 입력하세요.";
    code.focus();return;
  }
  const inputs=Array.from(new Set([...publicInputs,n+"\n"]));
  const controller=new AbortController();
  task=controller;lock(true);timeView();setStatus("실행 중…");
  id("hint").textContent="브라우저에서 Python을 실행합니다. 최대 12초까지 기다려 주세요.";
  try{
    const rows=await runBatch(source,inputs,controller.signal);
    if(task!==controller||source!==code.value)return;
    last=new Map(inputs.map((key,i)=>[key,rows[i]]));
    const misses=draw(rows), count=publicInputs.length-misses.length;
    timeView();
    const previous=runs?best:null;
    runs++;best=Math.max(best,count);
    setStatus(count+" / 3 통과",misses.length?"failed":"passed");
    id("progress").textContent=runs+"회차 "+count+"/3 통과"+(previous===null?"":" · 이전 최고 "+previous+"/3")+
      " · 추가 입력은 제외합니다.";
    const issue=misses[0];
    if(issue===undefined){
      id("hint").textContent="공개 예제 3개를 통과했습니다. 추가 입력도 확인하고 모의 학생의 재제출 기록을 살펴보세요.";
      if(id("custom").className==="failed")id("hint").textContent="공개 예제는 모두 통과했지만 "+n+"분의 출력이 다릅니다. 추가 입력의 기대 요금을 확인하세요.";
    }else{
      const row=rows[issue];
      id("hint").textContent=row.error?errorText(row):data.cases[issue].hint;
      id("hint").className="failed";
      id("apply").hidden=source!==initial||count!==2||rows.some(row=>row.error);
    }
  }catch(error){
    if(task!==controller)return;
    setStatus(controller.signal.aborted?"실행 중지":"실행 확인","failed");
    id("hint").textContent=error.message;
  }finally{
    if(task===controller){task=null;lock(false);timeView();}
  }
}
id("run").onclick=run;
id("mobile-run").onclick=()=>task?task.abort():run();
id("stop").onclick=()=>task?.abort();
id("apply").onclick=()=>{
  if(task||code.value!==initial)return;
  code.value=improved;edit();
  id("hint").textContent="나머지가 있으면 한 구간을 더하도록 두 줄을 넣었습니다. 다시 실행해 보세요.";
  code.focus();code.setSelectionRange(improved.indexOf("if extra"),improved.indexOf("print"));
};
id("restart").onclick=()=>{
  if(task||!window.confirm("작성한 코드와 연습 기록을 지우고 처음 코드로 돌아갈까요?"))return;
  resetEditor();code.focus();
};
code.addEventListener("input",edit);
code.addEventListener("keydown",e=>{
  if((e.ctrlKey||e.metaKey)&&e.key==="Enter"&&!e.isComposing&&!e.repeat){e.preventDefault();run();}
});
duration.addEventListener("practicechange",timeView);
duration.addEventListener("keydown",e=>{
  if(e.key==="Enter"&&!e.isComposing&&!e.repeat){e.preventDefault();run();}
});
for(const item of data.notices){
  const notice=document.createElement("details"), title=document.createElement("summary"), pre=document.createElement("pre");
  title.textContent=item.title;pre.textContent=item.url+"\n"+item.text;
  pre.lang="en";pre.tabIndex=0;
  notice.append(title,pre);id("credits").append(notice);
}
new MutationObserver(()=>{if(pages[0].hidden)task?.abort();}).observe(pages[0],{attributes:true,attributeFilter:["hidden"]});
window.addEventListener("pagehide",resetEditor);
window.addEventListener("pageshow",event=>{if(event.persisted)resetEditor();});
select(id("minutes"),3);resetEditor();id("live").inert=false;
if(location.hash==="#history")go(2);
