// Persist only the locally selected task identifiers, never the working evidence.
const taskIds = ["publisher","login","turnover","draft","grade","code","resubmit",
  "extension","due","scores","restart","history","gradebook","restore","google"];
let practice = [], practiceBoxes = [], missingOnly = false;
const lessonComplete = () => practiceBoxes.length > 0 && practiceBoxes.every(box=>box.checked);
const countPractice = () => practiceBoxes.filter(box=>box.checked).length;
function resetLesson() {
  practice = [];practiceBoxes = [];missingOnly = false;
  $("practice").replaceChildren();$("lessonIn").replaceChildren();
  $("saveLessonBottom").disabled=$("saveLesson").disabled=true;
  $("remainingTasks").setAttribute("aria-pressed","false");
  set("practiceState","");
}
function displayPractice() {
  const done=countPractice(), all=practice.length;
  set("lessonCount",done+" / "+all+" 확인");
  set("practiceState","사전 검수 "+done+" / "+all+" 확인",lessonComplete()?"ok":"bad");
  $("saveLessonBottom").disabled=$("saveLesson").disabled=!done;
  $("remainingTasks").setAttribute("aria-pressed",String(missingOnly));
  set("remainingTasks",missingOnly?"전체 보기":"미확인만 보기");
  for (const box of practiceBoxes) box.parentElement.hidden=missingOnly && box.checked;
  for (const group of $("practice").children) group.hidden=!group.querySelector("label:not([hidden])");
  set("practiceNote",lessonComplete()
    ?"사전 검수를 마쳤습니다. 서버 점검 시각부터 15분 안에 두 좌석 연결과 운영 진단을 확인하세요."
    :"미확인 "+(all-done)+"개 · 연결만 시험할 수 있습니다. 현장 기록을 저장하려면 먼저 사전 검수를 마치세요.");
}
function savePractice(){
  if (step!=="lesson" || !countPractice()) return;
  const row = {schema:"autograde.classroom-practice.v1", release:version,edition,target:receipt.target,
    dispatch_sha256:receipt.dispatch_sha256,request_sha256:status.request_sha256,
    completed:practiceBoxes.filter(b=>b.checked).map(b=>b.value),
    saved:new Date().toISOString(), production_approved:false,redistribution_approved:false};
  const link=make("a");
  link.href=URL.createObjectURL(new Blob([JSON.stringify(row,null,2)+"\n"],{type:"application/json"}));
  link.download="Autograde-practice-"+row.request_sha256.slice(0,8)+".json";
  document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
}
function restorePractice(raw){
  const row=json(raw,true);
  ensure(exact(row,"schema release edition target dispatch_sha256 request_sha256 completed saved production_approved redistribution_approved")
    && row.schema==="autograde.classroom-practice.v1" && row.release===version && row.edition===edition
    && row.target===receipt.target && row.dispatch_sha256===receipt.dispatch_sha256
    && row.request_sha256===status.request_sha256 && row.production_approved===false && row.redistribution_approved===false,
    "같은 수령 요청에서 저장한 사전 점검표를 선택하세요.");
  const saved=typeof row.saved==="string"?Date.parse(row.saved):NaN;
  ensure(Number.isFinite(saved) && new Date(saved).toISOString()===row.saved && saved<=Date.now()+300000
    && saved>=timestamp(status.issued_at)-300000 && Array.isArray(row.completed) && row.completed.length>0
    && new Set(row.completed).size===row.completed.length
    && row.completed.every(id=>practiceBoxes.some(b=>b.value===id)),
    "점검표의 항목이나 저장 시각이 다릅니다. 저장한 원본을 다시 선택하세요.");
  const before=countPractice();
  for (const b of practiceBoxes) if(row.completed.includes(b.value)) b.checked=true;
  missingOnly=false;displayPractice();
  return time(saved)+" 저장본에서 "+(countPractice()-before)+"개 항목을 추가했습니다. 설정이 달라졌다면 다시 확인하세요.";
}
function lessonStep(){
  clearServer();ticket=null;go("lesson");
  $("identity").hidden=false;
  set("identity",names[edition]+" · "+targets[receipt.target]+" · "+version+" · 수령 "+status.request_sha256.slice(0,8));
  set("clock","사전 검수");
  if (!practiceBoxes.length) {
    practice=routine.filter((_,i)=>i!==2 && i!==3);
    // GOOGLE
    ensure(practice.length===(edition==="google"?15:14),"점검 항목과 설치판을 확인하세요.");
    let group;
    const sections={0:"수업 접속과 좌석 교대",3:"Python 실습과 보고서",7:"개인 마감과 점수 공개",11:"운영 이력과 복원",14:"외부 계정 연동"};
    for (const [i,[label,detail]] of practice.entries()){
      if (sections[i]){
        group=make("div");group.append(make("h3",sections[i]));
        if (i===7) {
          const hint=make("p","별도의 ‘마감 후 공개’ 과제를 준비하세요. 분반 마감 전 두 학생 모두 제출하고, 채점 뒤에도 점수가 보이지 않는지 확인하세요. 첫 학생만 45분 연장하고 두 마감 시각에 각각 결과를 확인하세요.");
          hint.className="lessonHelp";group.append(hint);
        }
        $("practice").append(group);
      }
      const el=make("label"), box=make("input"), span=make("span");
      el.className="check";box.type="checkbox";box.autocomplete="off";box.value=taskIds[i];
      box.onchange=()=>{
        const next=missingOnly && box.checked && document.activeElement===box;
        displayPractice();
        if(next)(practiceBoxes.find(b=>!b.checked)||$("remainingTasks")).focus();
      };
      span.append(make("b",label),make("small",detail));el.append(box,span);
      practiceBoxes.push(box);group.append(el);
    }
  }
  input("lessonIn","점검표 이어서 열기",restorePractice,()=>{});
  displayPractice();
}
function editLesson(){
  if (!result || confirm("서버와 좌석 점검 결과를 초기화하고 사전 검수로 돌아갈까요? 기존 사전 검수 표시는 유지합니다.")) lessonStep();
}
$("saveLessonBottom").onclick=$("saveLesson").onclick=savePractice;
$("returnPractice").onclick=editLesson;
$("remainingTasks").onclick=()=>{missingOnly=!missingOnly;displayPractice();};
$("lessonBack").onclick=()=>{if(leave())init();};
$("lessonNext").onclick=()=>{if(step==="lesson" && receipt && status)serverStep();};
$("editLesson").onclick=editLesson;
