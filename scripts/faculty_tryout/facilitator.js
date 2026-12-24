// Only the Mac app's four closed-choice tasks. The report never echoes filenames or arbitrary JSON.
const tasks=[
  ["restore","문제 이어서 만들기","첫 수업에서 덧셈 문제 설명을 고쳐 저장하고 초안 ZIP을 받으세요. 새 수업에서 한 번만 가져온 뒤 편집하거나 공개하기 전에 확인하세요."],
  ["publish","학생에게 과제 열기","같은 문제를 검증하고 공개하세요. 브라우저 실습 설정에서 연습 ZIP 공유와 웹 공식 제출을 모두 허용하고 학생 화면을 여세요."],
  ["retry","피드백으로 답안 개선하기","수정 연습용 첫 답안을 제출하고 평가 항목을 펼치세요. 음수 입력에서 달라지는 출력을 찾아 코드를 고친 뒤 다시 제출하세요."],
  ["semester","성적표와 코드 대조하기","수정한 답안이 반영되는 기준을 선택하세요. 같은 조회 화면에서 전체 학생 CSV와 제출물 ZIP을 받아 점수와 답안을 대조하세요."]
];
const words={alone:"독립 수행",helped:"도움 후 수행",incomplete:"미완료",unanswered:"미기록"};
function validateSession(raw){
  const row=JSON.parse(raw);
  // The app writes indented UTF-8 JSON. A round trip also rejects duplicate keys.
  if(JSON.stringify(row,null,2)!==raw.replaceAll("\r\n","\n").trim())return null;
  const shape=(obj,keys)=>obj!==null&&typeof obj==="object"&&!Array.isArray(obj)&&
    Object.keys(obj).length===keys.length&&keys.every(k=>Object.hasOwn(obj,k));
  if(!shape(row,["schema","synthetic_class","production_approved","tasks","settlement_policies","counts"])||
    row.schema!=="autograde.faculty-rehearsal.v1"||row.synthetic_class!==true||row.production_approved!==false||
    !Array.isArray(row.tasks)||row.tasks.length!==tasks.length||!shape(row.counts,Object.keys(words)))return null;
  const counts={alone:0,helped:0,incomplete:0,unanswered:0};
  for(const [i,t] of row.tasks.entries()){
    if(!shape(t,["task","label","verified_at_check","observation"])||
      t.task!==tasks[i][0]||t.label!==tasks[i][1]||typeof t.verified_at_check!=="boolean"||
      ![null,"alone","helped","incomplete"].includes(t.observation)||
      (t.verified_at_check&&i>0&&!row.tasks[i-1].verified_at_check)||
      (!t.verified_at_check&&["alone","helped"].includes(t.observation)))return null;
    counts[t.observation??"unanswered"]++;
  }
  if(Object.keys(counts).some(k=>row.counts[k]!==counts[k]))return null;
  const policies=row.settlement_policies;
  if(!Array.isArray(policies)||!["[]",'["latest"]','["best"]','["latest","best"]'].includes(JSON.stringify(policies))||
    row.tasks[3].verified_at_check!==(policies.length>0))return null;
  return row;
}
function writeReport(record){
  id("read-error").textContent="";
  id("clear-session").hidden=!record;
  id("print-session").textContent=record?"결과 인쇄 · PDF 저장":"점검 순서 인쇄";
  const rows=id("observations");
  rows.replaceChildren();
  const part=(parent,tag,txt,style="")=>{
    const child=document.createElement(tag);
    child.className=style;child.textContent=txt;parent.append(child);
    return child;
  };
  tasks.forEach((task,i)=>{
    const result=record?.tasks[i], li=part(rows,"li","");
    part(li,"span","0"+(i+1),"number");
    const info=part(li,"div","");
    part(info,"h3",task[1]);part(info,"p",task[2]);
    if(!result)return;
    const status=result.observation??"unanswered";
    const state=part(li,"div","","state");
    part(state,"b",words[status]).dataset.result=status;
    part(state,"small",result.verified_at_check?"앱 확인 완료":"앱 확인 전");
  });
  const counts=record?.counts;
  const summary=id("record-overview");
  summary.textContent=record?"":"진행자용 순서";
  if(record)Object.keys(words).forEach(k=>part(summary,"span",words[k]+" "+counts[k]));
  const next=record&&["incomplete","unanswered","helped"].map(key=>
    record.tasks.findIndex(t=>(t.observation??"unanswered")===key)).find(i=>i>=0);
  const policy=record?.settlement_policies.map(key=>key==="best"?"공개 최고점":"최신 제출");
  id("settlement-rule").textContent=record?"정산 파일 대조 · "+(policy.join("과 ")||"확인 전"):"";
  if(!record){
    id("priority").textContent="먼저 덧셈 과제를 준비하세요";
    id("followup").textContent="새 수업에서 ‘직접 해 보기 → 점검 시작’을 누르세요. 단계마다 ‘실제 결과 확인’을 누른 뒤 진행자가 관찰한 수행 방식을 기록하세요.";
  }else if(next===undefined){
    id("priority").textContent="네 단계를 모두 독립적으로 수행했습니다";
    id("followup").textContent="학교 시험 분반에서 교수자가 직접 과제를 등록하고 학생의 결과를 확인해 보세요.";
  }else{
    const row=record.tasks[next];
    id("priority").textContent=(next+1)+"단계부터 다시 확인하세요 · "+tasks[next][1];
    id("followup").textContent=row.observation==="helped"?"도움을 받은 단계입니다. 안내를 가리고 같은 작업을 다시 해 보세요.":
      row.observation==="incomplete"?"완료하지 못한 단계입니다. 아래 순서로 다시 진행해 보세요.":
      row.verified_at_check?"앱은 결과를 확인했습니다. 진행자가 수행 방식을 선택하고 점검 기록을 다시 저장하세요.":
      "수행 방식이 기록되지 않았습니다. 진행자가 결과를 확인한 뒤 다시 저장하세요.";
  }
}
let readNumber=0;
function resetReport(){
  readNumber++;
  id("session-json").value="";
  writeReport(null);
}
function reviewMode(enabled){
  resetReport();
  id("debrief").hidden=!enabled;
  id("open-debrief").hidden=enabled;
  document.querySelector("main>nav").hidden=enabled;
  document.querySelector("main>footer").hidden=enabled;
  pages.forEach((p,i)=>{p.hidden=enabled||i!==index;});
  id(enabled?"record-title":"open-debrief").focus();
  window.scrollTo(0,0);
}
id("open-debrief").onclick=()=>reviewMode(true);
id("return-tour").onclick=()=>reviewMode(false);
id("read-session").onclick=()=>id("session-json").click();
id("clear-session").onclick=()=>{resetReport();id("read-session").focus();};
id("print-session").onclick=()=>window.print();
id("session-json").onchange=async event=>{
  const file=event.target.files[0];
  if(!file)return;
  resetReport();
  const current=readNumber;
  try{
    if(!/\.json$/i.test(file.name)||file.size>8192)throw Error();
    const record=validateSession(await file.text());
    if(!record)throw Error();
    if(current===readNumber)writeReport(record);
  }catch{
    if(current===readNumber)id("read-error").textContent="이 파일을 확인할 수 없습니다. Mac의 ‘직접 해 보기’에서 저장한 원본 Python-시연-점검 JSON을 다시 선택하세요.";
  }
};
window.addEventListener("pagehide",resetReport);
