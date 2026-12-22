// Extension of the instructor editor. A running check owns its own draft snapshot.
// Changes, cancellation and pagehide must not allow a stale student download.
let checking=null, checked=null, generating=null, repair=null, reviewed=null, adjustment=null;
const roles=[["solution","정답"],["negative","예시 오답"],["starter","시작 코드"]];
const studio=el("studio");
const studentButton=el("student-export");
const message=el("studio-message");
function content(parent,tag,text) {
  const node=document.createElement(tag);
  if(text!==undefined)node.textContent=text;
  parent.append(node);
  return node;
}
function snapshotMatches(snapshot){
  return snapshot && version===snapshot.version && JSON.stringify(current())===snapshot.json;
}
function snapshot(){
  const draft=refresh();
  if(correction){fix(correction);return null;}
  return {draft,version,json:JSON.stringify(draft)};
}
function syncPractice(){
  const ready=snapshotMatches(checked);
  el("studio-check").disabled=!!correction;
  el("studio-preview").hidden=!ready;
  studentButton.disabled=!(ready && reviewed===checked && el("approve").checked) || !!generating;
  el("student-next").textContent=generating?"학생용 ZIP을 만들고 있습니다.":!ready?
    "모의 채점 통과 후 공개할 내용을 확인하세요.":reviewed!==checked?"학생용 문제 미리보기를 열어 공개 범위를 확인하세요.":
    !el("approve").checked?"공개할 내용을 확인했다면 위 확인란을 선택하세요.":"문제 설명과 시작 코드, 공개 연습 예제만 들어갑니다.";
}
function busy(state){
  el("studio-start").disabled=state;
  el("studio-stop").hidden=!state;
}
function cancelPractice(){
  if(checking)checking.abort();
  checking=null;
  busy(false);
}
function resetPractice(){
  cancelPractice();
  checked=reviewed=generating=repair=null;
  adjustment=null;
  el("studio-apply").hidden=true;
  message.textContent="";
  el("studio-body").replaceChildren();
  el("studio-repair").hidden=true;
  el("studio-summary").textContent="";
  el("student-saved").textContent="";
  el("studio-notices").open=false;
  el("studio-credits").replaceChildren();
  syncPractice();
}
function finishNotice(text,ok){
  for(const node of [message,el("studio-summary")]){
    node.dataset.outcome=ok?"ok":"issue";
    node.textContent=text;
  }
}
function showIO(group,name,value){
  content(group,"small",name+(value===""?" · 빈 문자열":value.endsWith("\n")?" · 마지막 줄바꿈 있음":" · 마지막 줄바꿈 없음"));
  const pre=content(group,"pre",value);
  pre.tabIndex=0;
}
function showResults(d,marks){
  const body=el("studio-body"), maximum=total(d);
  const metrics=content(body,"div");
  metrics.className="trial-metrics";
  for(const {name,points,results} of marks){
    const cell=content(metrics,"div");
    content(cell,"span",name);
    content(cell,"strong",score(points));
    content(cell,"small",results.filter(r=>r.match).length+" / "+d.tests.length+"개 통과");
  }
  const [right,wrong,start]=marks;
  const first=right.results.findIndex(r=>!r.match);
  const crashed=wrong.results.findIndex(r=>r.error);
  let reason="",focus=-1;
  if(first!==-1){
    reason="정답이 "+(first+1)+"번 테스트를 통과하지 못했습니다. 출력과 줄바꿈을 대조하세요.";
    repair="solution"; focus=first;
  }else if(crashed!==-1){
    reason="예시 오답이 "+(crashed+1)+"번에서 실행 오류로 종료됩니다. 실행할 수 있는 오답으로 수정하세요.";
    repair="negative";focus=crashed;
  }else if(wrong.results.every(r=>r.match)){
    reason="예시 오답도 만점입니다. 차이를 구별할 테스트를 추가하세요.";
    repair="add";
  }else if(start.results.every(r=>r.match)){
    reason="시작 코드가 이미 만점입니다. 풀이가 포함됐는지 확인하세요.";
    repair="starter";
  }else if(pointsText(wrong.points)!==pointsText(d.negative_score)){
    reason="오답 예상 "+score(d.negative_score)+" · 실행 결과 "+score(wrong.points)+"입니다. 오답 또는 예상 점수를 수정하세요.";
    repair="expected";focus=wrong.results.findIndex(r=>!r.match);
  }
  el("studio-repair").hidden=!repair;
  for(const [i,test] of d.tests.entries()){
    const panel=content(body,"details");
    panel.open=i===focus;
    const head=content(panel,"summary");
    content(head,"strong",(i+1)+". "+test.title);
    content(head,"small",score(test.weight)+" · "+(practice(test)?"공개 연습":test.public?"공개":"비공개"));
    const details=content(panel,"div");
    details.className="case";
    showIO(details,"입력",test.input);
    showIO(details,"예상 출력",test.output);
    for(const {name,results} of marks){
      const result=results[i];
      const status=result.match?"통과":result.error?"실행 오류":"출력 불일치";
      const label=content(details,"h3",name+" · "+status+(result.line?" ("+result.line+"행)":""));
      label.dataset.outcome=result.match?"ok":"issue";
      if(result.error)content(details,"pre",result.error);
      else if(!result.match)showIO(details,"실제 출력",result.stdout);
    }
    if(test.evaluation)content(details,"p","평가 요소 · "+test.evaluation);
    if(test.hint)content(details,"p","힌트 · "+test.hint);
  }
  if(repair==="expected"){
    adjustment=pointsText(wrong.points);
    el("studio-apply").textContent="예상 점수를 "+adjustment+"점으로 변경";
    el("studio-apply").hidden=false;
  }
  if(lessons.some(l=>l.key==="bicycle" && d.negative===l.negative))
    content(body,"p","이 문제의 검증용 오답과 자전거 시연의 첫 제출은 서로 다른 코드입니다.").className="small";
  finishNotice(reason || "모의 채점 통과 · 정답 "+score(maximum)+" · 예시 오답 "+score(wrong.points),!reason);
  return !reason;
}
async function runPractice(){
  if(checking)return;
  const before=snapshot();
  if(!before)return;
  resetPractice();
  el("approve").checked=false;
  refresh();
  const op=checking=new AbortController();
  busy(true);
  const marks=[];
  try{
    for(const [role,name] of roles){
      message.dataset.outcome="";
      message.textContent=name+" 실행 중 · "+(marks.length+1)+" / 3";
      const raw=await simulate(before.draft[role],before.draft.tests,op.signal);
      if(checking!==op || !snapshotMatches(before))return;
      let points=0;
      const results=raw.map((row,i)=>{
        const test=before.draft.tests[i];
        const match=!row.error && row.stdout.replace(/\r\n/g,"\n")===test.output.replace(/\r\n/g,"\n");
        if(match)points+=test.weight;
        return {...row,match};
      });
      marks.push({name,points,results});
    }
    if(showResults(before.draft,marks))checked=before;
  }catch(err){
    if(checking===op)finishNotice(err.message || "실행에 실패했습니다. Chrome에서 다시 시도하세요.",false);
  }finally{
    if(checking===op){cancelPractice();syncPractice();}
  }
}
el("studio-start").onclick=runPractice;
el("studio-stop").onclick=()=>{
  cancelPractice();
  finishNotice("실행을 중지했습니다. 작성한 내용은 그대로 남아 있습니다.",false);
};
studio.addEventListener("close",()=>{if(checking)el("studio-stop").click();});
el("studio-close").onclick=()=>studio.close();
el("studio-check").onclick=()=>{
  if(correction)return fix(correction);
  el("studio-name").textContent=el("title").value;
  if(!message.textContent)message.textContent="직접 작성했거나 신뢰할 수 있는 과제만 실행하세요.";
  studio.showModal();
  studio.scrollTop=0;
};
el("studio-repair").onclick=()=>{
  studio.close();
  step(repair==="starter"?"problem":repair==="add"||repair==="expected"?"grading":"keys",el(repair));
};
el("studio-apply").onclick=()=>{
  if(adjustment===null || checking || repair!=="expected")return;
  el("expected").value=adjustment;
  edited();
  message.dataset.outcome="";
  message.textContent="예상 점수를 수정했습니다. 세 코드를 다시 실행해 확인하세요.";
  el("studio-start").focus();
};
el("studio-preview").onclick=()=>{
  studio.close();
  el("preview").click();
};
el("studio-notices").ontoggle=()=>{
  const credits=el("studio-credits");
  if(!el("studio-notices").open || credits.childElementCount)return;
  for(const item of data.notices){
    const box=content(credits,"details");
    content(box,"summary",item.title);
    content(box,"pre",item.url+"\n\n"+item.text).tabIndex=0;
  }
};
el("preview").addEventListener("click",()=>{
  if(snapshotMatches(checked) && el("sample").open)reviewed=checked;
  syncPractice();
});
el("approve").addEventListener("change",syncPractice);
studentButton.onclick=async()=>{
  syncPractice();
  if(studentButton.disabled)return;
  const op=generating=checked;
  el("student-saved").textContent="";
  syncPractice();
  try{
    const bytes=await studentPracticeZip(op.draft);
    if(op!==generating || !snapshotMatches(op) || !el("approve").checked)return;
    // Derive the filename from public fields only. No course key, account, or hidden test identifiers.
    const tag=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)).slice(0,5),
      n=>n.toString(16).padStart(2,"0")).join("");
    if(op!==generating || !snapshotMatches(op) || !el("approve").checked)return;
    const subject=Array.from(op.draft.title.normalize("NFC").replace(/[^\p{L}\p{N}]+/gu,"-"))
      .slice(0,28).join("").replace(/^-|-$/g,"")||"Practice";
    const filename="Autograde-Student-"+subject+"-"+tag+".zip";
    saveFile(new Blob([bytes],{type:"application/zip"}),filename);
    el("student-saved").textContent="학생에게는 "+filename+"만 전달하세요. 교수자용 ZIP은 따로 보관하세요.";
  }catch(err){
    if(op===generating)el("student-saved").textContent=err.message || "학생용 파일을 저장하지 못했습니다.";
  }finally{
    if(op===generating)generating=null;
    syncPractice();
  }
};
addEventListener("pagehide",()=>{if(studio.open)studio.close();resetPractice();});
