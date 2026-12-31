// Installed only in the guided local edition. It never persists an answer, identity or file name.
const bicycleLesson=lessons.find(item=>item.key==="bicycle");
let pairedTitle=null, activeTeaching=false, visitedTeaching=false;
const privateBox=el("teach-safe"), enterLesson=el("teach-enter");
function gates(){
  enterLesson.disabled=!privateBox.checked;
  const coach=document.querySelector(".teach-coach");
  coach.inert=!privateBox.checked;
  if(privateBox.checked)coach.href="professor/Coaching.html";
  else coach.removeAttribute("href");
}
function showCover(){
  activeTeaching=false;
  privateBox.checked=false;
  gates();
  // Return to the public projection without erasing work or allowing a previous approval to outlive it.
  for(const dialog of document.querySelectorAll("dialog[open]"))dialog.close();
  el("teach-edit").hidden=true;
  el("teach-cover").hidden=false;
  el("approve").checked=false;
  resetPractice();
  closeDraftDialog();
  step("problem");
  if(visitedTeaching){
    enterLesson.textContent="과제 편집 이어가기";
    el("teach-resume").textContent="편집 내용은 이 탭에 남아 있습니다. 배포 전에 다시 모의 채점하세요.";
    el("teach-title").focus({preventScroll:true});
  }
  window.scrollTo(0,0);
}
function enterTeaching(){
  if(!privateBox.checked)return;
  activeTeaching=visitedTeaching=true;
  el("teach-edit").hidden=false;
  el("teach-cover").hidden=true;
  privateBox.checked=false;
  gates();
  refresh();
  el("teach-heading").focus({preventScroll:true});
  window.scrollTo(0,0);
}
privateBox.onchange=gates;
function resetCoverApproval(){
  if(activeTeaching)return;
  privateBox.checked=false;
  gates();
}
document.querySelector(".teach-run").addEventListener("click",resetCoverApproval);
document.addEventListener("visibilitychange",()=>{
  if(document.hidden)resetCoverApproval();
});
enterLesson.onclick=enterTeaching;
el("teach-home").onclick=showCover;
addEventListener("pagehide",showCover);
addEventListener("pageshow",event=>{if(event.persisted)showCover();else gates();});
el("title").addEventListener("input",()=>{
  const box=el("task");
  if(pairedTitle===null || box.value.split("\n",1)[0]!=="# "+pairedTitle)return;
  const rest=box.value.slice(2+pairedTitle.length);
  const next="# "+el("title").value+rest;
  if(next.length<=box.maxLength)box.value=next;
});
function canHandOut(){
  return activeTeaching && !correction && snapshotMatches(checked) && reviewed===checked;
}
function guideLesson(){
  const name=el("title").value;
  const first=el("task").value.split("\n",1)[0];
  pairedTitle=first==="# "+name ? name : null;
  el("teach-pair").textContent=pairedTitle!==null?"과제명과 설명의 첫 제목이 함께 변경됩니다.":
    first.startsWith("# ")?"설명에 따로 쓴 첫 제목은 유지됩니다. 학생 화면에서 두 제목을 확인하세요.":"";
  const ready=activeTeaching && !correction && !!snapshotMatches(checked);
  const confirmed=!!canHandOut();
  const approval=el("approve");
  if(!confirmed)approval.checked=false;
  approval.disabled=!confirmed;
  el("download").disabled=!confirmed||!approval.checked;
  const currentStep=!ready?1:!confirmed?2:!approval.checked?3:4;
  el("teach-step").textContent="배포 준비 "+currentStep+" / 4";
  el("teach-action").textContent=correction?"수정할 항목을 확인하세요.":currentStep===1?
    "모의 채점에서 세 코드를 실행하세요.":currentStep===2?"학생에게 공개할 내용을 미리 보세요.":
    currentStep===3?"공개 범위 확인란을 선택하세요.":"보낼 대상에 맞는 ZIP을 받으세요.";
  el("studio-check").dataset.next=!correction&&!ready?"yes":"no";
  el("preview").dataset.next=ready&&!confirmed?"yes":"no";
  el("preview").textContent=ready?"학생용 문제 미리보기":"작성 중인 문제 미리보기";
  el("teach-done").textContent=ready?"공개 범위 확인으로 이동":"편집으로 돌아가기";
  el("teach-stops").hidden=confirmed;
  el("teach-stops").textContent=ready?"미리보기를 확인한 뒤 파일을 받을 수 있습니다.":
    "편집을 계속하려면 ‘작업본 저장’을 사용하세요. 파일 배포에는 모의 채점과 미리보기가 필요합니다.";
}
el("teach-jump").onclick=()=>{
  const next=correction?"fix":!snapshotMatches(checked)?"studio-check":
    reviewed!==checked?"preview":!el("approve").checked?"approve":"student-export";
  el(next).focus({preventScroll:true});
  el(next).scrollIntoView({block:"center"});
};
el("teach-done").onclick=()=>el("sample").close();
el("sample").addEventListener("close",()=>{
  if(canHandOut()&&!el("sample").open){
    const next=el("approve");
    next.focus({preventScroll:true});
    next.scrollIntoView({block:"center"});
  }
});
el("teach-file-check").onclick=()=>el("draft-verify").click();
function syncInstructorProof(status,text){
  const area=el("teach-file-status");
  const archive=el("draft-state").dataset.kind==="zip";
  el("teach-file-check").hidden=!(archive && status==="pending");
  area.textContent=archive && (status==="pending" || status==="verified")?text:"";
}
el("studio-summary").setAttribute("aria-live","polite");
replace(bicycleLesson);
showCover();
