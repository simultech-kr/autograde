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
  content(group,"small",name+" · "+endingLabel(value));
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
// Student delivery check
// Rebuild the trusted examples locally. Never unzip or execute a selected file,
// trust its name, or send it to a server. Invalidate evidence on every edit.
const verifyButton=el("student-verify"), proofPicker=el("student-proof-file");
let proofRequest=null;
function proofMessage(status="",text=""){
  const node=el("student-proof");
  node.dataset.status=status;
  node.dataset.outcome=status==="verified"?"ok":status && status!=="checking"?"issue":"";
  node.textContent=text;
}
function syncDelivery(){
  const ready=snapshotMatches(checked) && reviewed===checked && el("approve").checked;
  if(!ready){
    proofRequest=null;
    proofPicker.value="";
    proofMessage();
  }
  verifyButton.disabled=!ready || !!generating || proofRequest?.checking===true;
}
verifyButton.onclick=()=>{
  if(verifyButton.disabled)return;
  proofRequest={source:checked,checking:false};
  proofMessage();
  proofPicker.value="";
  proofPicker.click();
};
proofPicker.onchange=async()=>{
  const op=proofRequest, file=proofPicker.files[0];
  proofPicker.value="";
  const valid=()=>op && proofRequest===op && snapshotMatches(op.source) &&
    reviewed===op.source && el("approve").checked;
  if(!file || !valid() || op.checking)return;
  op.checking=true;
  syncDelivery();
  proofMessage("checking","파일을 열거나 실행하지 않고 내용을 대조하고 있습니다.");
  try{
    if(!file.size || file.size>25*1024*1024){
      proofMessage("mismatch","학생용 ZIP을 확인할 수 없습니다. 빈 파일이나 25 MiB를 넘는 파일은 전달하지 마세요.");
      return;
    }
    const chosen=new Uint8Array(await file.arrayBuffer());
    if(!valid())return;
    function same(bytes){
      if(bytes.length!==chosen.length)return false;
      for(let i=0;i<bytes.length;i++)if(bytes[i]!==chosen[i])return false;
      return true;
    }
    const d=op.source.draft;
    if(same(assignmentArchive(d,d.negative_score))){
      proofMessage("private","교수자용 ZIP입니다. 정답과 비공개 테스트가 있으니 학생에게 보내지 마세요. 위의 ‘학생용 연습 ZIP 받기’를 사용하세요.");
      return;
    }
    const expected=await studentPracticeZip(d);
    if(!valid())return;
    if(same(expected)){
      proofMessage("verified","학생용 파일 일치 · "+d.title+" · 공개 연습 예제 "+d.tests.filter(practice).length+
        "개. 확인한 파일은 "+file.name+"입니다. 이 파일 한 개만 전달하세요.");
    }else{
      proofMessage("mismatch","현재 과제의 학생용 ZIP과 다릅니다. 다른 과제이거나 압축 방식이 다를 수 있습니다. 위에서 새로 받은 학생용 ZIP을 선택하세요.");
    }
  }catch{
    if(valid())proofMessage("mismatch","파일을 확인하지 못했습니다. 학생용 연습 ZIP을 다시 받고 대조하세요.");
  }finally{
    if(proofRequest===op){
      proofRequest=null;
      syncDelivery();
    }
  }
};

// Recheck two saved handouts, independently of the open draft or a prior check.
// Only parse the instructor archive. The second file is opaque, even if mislabelled.
(()=>{
  const open=content(el("open").parentNode,"button","저장한 ZIP 두 개 대조");
  open.id="pair-open";
  const dialog=content(document.body,"dialog");
  dialog.id="pair";
  dialog.setAttribute("aria-labelledby","pair-title");
  const panel=content(dialog,"div");
  panel.className="stack";
  const head=content(panel,"div");
  head.className="strip";
  content(head,"h2","학생에게 보낼 ZIP 확인").id="pair-title";
  const close=content(head,"button","닫기");
  close.id="pair-close";
  close.onclick=()=>dialog.close();
  content(panel,"p","직접 만든 과제의 두 파일을 선택하세요. 이 PC에서만 대조하며 코드를 실행하거나 현재 작업을 바꾸지 않습니다.").className="small";
  function picker(id,label){
    const input=content(content(panel,"label",label),"input");
    input.type="file";
    input.id="pair-"+id;
    input.accept=".zip";
    input.autocomplete="off";
    return input;
  }
  const teacher=picker("teacher","1. 교수자용 ZIP · 정답 포함, 학생 공유 금지");
  teacher.autofocus=true;
  const info=content(panel,"div");
  info.setAttribute("aria-live","polite");
  const student=picker("student","2. 학생용 연습 ZIP · 전달하려는 파일");
  const status=content(panel,"p");
  status.id="pair-status";
  status.setAttribute("role","status");
  const save=content(panel,"button","확인한 학생용 ZIP 저장");
  save.id="pair-save";
  save.className="primary";
  content(panel,"p","대조 범위는 문제, 시작 코드, 공개 연습 예제와 실행 환경입니다. 비공개 채점 기준만 바꾸면 학생용 파일은 같을 수 있습니다. 공개 내용은 직접 읽어 보고 공식 채점은 포털에서 검증하세요.").className="small";
  let generation=0, original=null, expected=null, verified=null;
  function report(state,text){
    status.dataset.state=state;
    status.className=["error","private","mismatch"].includes(state)?"note":"";
    status.textContent=text;
    if(state && state!=="reading")status.scrollIntoView({block:"nearest"});
  }
  function clearCandidate(){
    ++generation;
    verified=null;
    save.hidden=true;
    report("","");
  }
  function reset(){
    clearCandidate();
    original=expected=null;
    info.replaceChildren();
    student.value="";
    student.disabled=true;
  }
  const same=(a,b)=>a.length===b.length && a.every((value,i)=>value===b[i]);
  const fits=file=>file && file.size>0 && file.size<=25*1024*1024;
  teacher.onchange=async()=>{
    reset();
    const file=teacher.files[0], op=generation;
    if(!fits(file))return report("error","이 편집기에서 받은 25 MiB 이하의 교수자용 ZIP을 선택하세요.");
    report("reading","교수자용 ZIP에서 공개할 부분을 확인하고 있습니다.");
    let bytes,d;
    try{
      bytes=new Uint8Array(await file.arrayBuffer());
      if(op!==generation)return;
      d=await readAssignmentArchive(bytes);
      if(!same(bytes,assignmentArchive(d,d.negative_score)))throw new Error();
    }catch{
      if(op===generation)report("error","과제 편집기의 ‘교수자용 ZIP 받기’로 저장한 원본을 선택하세요. 학생용 파일과 포털에서 재출력한 파일은 사용할 수 없습니다.");
      return;
    }
    if(op!==generation)return;
    try{
      validate(d);
      const rebuilt=await studentPracticeZip(d);
      if(op!==generation)return;
      original=bytes;
      expected=rebuilt;
      const lesson=publicMaterial(d);
      content(info,"h3",lesson.title);
      content(info,"p","총 "+pointsText(total(d))+"점 · 공개 연습 "+lesson.cases.length+"개 · 비공개 평가 "+
        d.tests.filter(t=>!t.public).length+"개");
      const preview=content(info,"details");
      content(preview,"summary","학생에게 보이는 문제와 코드 읽기");
      content(preview,"pre",lesson.task);
      content(preview,"h3","시작 코드");
      content(preview,"pre",lesson.starter);
      for(const c of lesson.cases){
        content(preview,"h3",c.name);
        content(preview,"pre","입력\n"+c.input+"\n예상 출력\n"+c.output);
      }
      student.disabled=false;
      report("ready","과제명을 확인하고 학생용 ZIP을 선택하세요.");
    }catch(err){
      if(op===generation)report("error",err.message || "공개할 내용을 과제 편집기에서 확인하세요.");
    }
  };
  student.onchange=async()=>{
    clearCandidate();
    const op=generation, file=student.files[0];
    if(!expected || !fits(file))return report("error","25 MiB 이하의 학생용 연습 ZIP을 선택하세요.");
    report("reading","학생용 파일을 대조하고 있습니다.");
    try{
      const bytes=new Uint8Array(await file.arrayBuffer());
      if(op!==generation)return;
      if(same(bytes,original))return report("private","교수자용 파일입니다. 정답이 포함되어 있으니 학생에게 보내지 마세요.");
      if(!same(bytes,expected))return report("mismatch","학생용 원본과 다릅니다. 전달을 중지하세요. 과제나 압축 방식이 다를 수 있습니다. 편집기에서 교수자용 ZIP을 열어 두 파일을 다시 받으세요.");
      const hash=new Uint8Array(await crypto.subtle.digest("SHA-256",expected));
      if(op!==generation)return;
      const name="Autograde-Student-"+Array.from(hash.slice(0,5),n=>n.toString(16).padStart(2,"0")).join("")+".zip";
      verified={bytes:expected,name};
      report("verified","학생용 파일 일치 · 아래 버튼으로 "+name+" 한 개만 저장해 전달하세요.");
      save.hidden=false;
      save.scrollIntoView({block:"nearest"});
    }catch{
      if(op===generation)report("error","학생용 ZIP을 읽지 못했습니다. 원본을 다시 선택하세요.");
    }
  };
  save.onclick=()=>{
    if(verified && dialog.open)saveFile(new Blob([verified.bytes],{type:"application/zip"}),verified.name);
  };
  const clear=()=>{reset();teacher.value="";};
  dialog.onclose=clear;
  addEventListener("pagehide",()=>{dialog.close();clear();});
  open.onclick=()=>{clear();dialog.showModal();};
  if(location.hash==="#delivery")open.click();
})();
