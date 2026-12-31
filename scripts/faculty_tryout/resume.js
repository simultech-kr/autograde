const el = id => document.getElementById(id);
const data = JSON.parse(el("runtime").textContent);
const tabs = Array.from(document.querySelectorAll("nav button"));
const steps = [
  ["첫 제출 · 버전 1", "첫 제출에서 어디가 틀렸을까요?", "학생이 캠퍼스 자전거 대여료 문제를 제출하고 60점을 받았습니다. 30분까지는 무료이고 이후에는 10분 단위로 500원씩 받습니다.", "교수자가 짚어 줄 질문", "31분을 탔다면 요금은 0원일까요, 500원일까요? 학생이 예외가 생기는 입력을 찾도록 합니다.", "다른 PC에서 이어 보기"],
  ["다시 로그인 · 버전 1", "자리를 옮겨도 제출한 답안은 남습니다.", "모의 학생이 로그아웃하고 새 브라우저에서 다시 로그인했습니다. 과제에서 ‘서버 제출본으로 이어서 실습’을 선택하면 마지막으로 제출한 파일이 열립니다.", "공용 PC에서 확인한 내용", "다음 학생의 계정으로는 앞 학생의 답안을 열 수 없었습니다. 저장하지 않은 수정 내용은 자리를 옮길 때 따라오지 않습니다.", "직접 코드 실행"],
  ["브라우저 연습 · Python 3.12", "31분의 요금을 고쳐 보세요.", "먼저 예제를 실행하세요. 초과 시간이 10분보다 짧아도 한 구간으로 계산합니다. 요금 상한은 3,000원입니다. 코드를 수정하고 다시 실행해 보세요.", "예제 실행과 제출의 차이", "이 창에서는 공개 예제만 실행합니다. 공식 제출은 학교 포털에서 학생이 코드를 검토한 뒤 직접 선택해야 합니다.", "재제출 기록 보기"],
  ["재제출 · 버전 2", "60점에서 100점으로 올랐습니다.", "모의 학생이 요금 구간 계산을 수정하고 두 번째 답안을 제출했습니다. 직전 점수와 비교한 증감과 이전 최고점을 함께 확인할 수 있습니다.", "이 화면의 점수", "시험 서버에서 채점한 예시 답안의 점수입니다. 앞 단계에서 편집한 코드와 점수는 연결되지 않습니다.", "세 번째 제출 비교"],
  ["세 번의 공식 제출", "최근 점수와 최고점은 다를 수 있습니다.", "세 번째 제출은 60점입니다. 바로 전보다 40점 떨어졌고, 이전 최고점은 버전 2의 100점입니다. 버전별 결과를 선택해 비교하세요.", "다음 실습에 열리는 코드", "다시 로그인하면 최신 제출인 버전 3으로 이어서 실습합니다. 최고점을 받은 버전 2는 이전 기록으로 남습니다.", "처음부터 보기"]
];
const screenLabels = {
  "first-grade":"버전 1　첫 제출 60점", "restore-desktop":"실습 과제　다시 로그인한 학생 화면",
  "restored-editor":"버전 1　복원한 편집기", "restored-grade":"버전 2　재제출 100점",
  "latest-grade":"버전 3　최근 60점 · 이전 최고 100점", "latest-editor":"버전 3　마지막 제출로 복원한 코드"
};
const results = ["first-grade", "restored-grade", "latest-grade"];
let stage=0, version=3, alternate=false, job;
const source = el("source");
const examples = [[30,0],[50,1000],[31,500]];
function display() {
  const image = stage===0 ? results[0] : stage===1 ? (alternate?"restored-editor":"restore-desktop") :
    stage===3 ? results[1] : alternate ? "latest-editor" : results[version-1];
  const title = screenLabels[image];
  el("capture-title").textContent=title;
  el("capture").src=data.screens[image];
  el("capture").alt=title;
  el("toggle").hidden=stage!==1 && !(stage===4 && version===3);
  el("toggle").textContent=alternate ? (stage===1?"과제 화면으로":"결과 화면으로") : "복원된 코드 보기 →";
  for(let i=1;i<=3;i++) el("version"+i).setAttribute("aria-pressed",String(version===i));
}
function cancel(){
  if(job){job.abort();job=null;el("run").textContent="예제 실행";}
}
function select(i, move=true){
  if(i!==stage && job){cancel(); draw(); el("status").textContent="실행 중지";}
  stage=i; version=3; alternate=false;
  tabs.forEach((b,n)=>n===i?b.setAttribute("aria-current","step"):b.removeAttribute("aria-current"));
  ["context","title","copy","focus-label","focus","next"].forEach((id,n)=>el(id).textContent=steps[i][n]);
  el("screen").hidden=i===2; el("editor").hidden=i!==2;
  el("views").hidden=i!==4; el("lesson").hidden=i!==2;
  el("prev").disabled=i===0;
  if(i!==2)display();
  if(move){el("title").focus({preventScroll:true});window.scrollTo(0,0);}
}
function draw(rows){
  const body=el("results");
  body.replaceChildren();
  let good=0, issue="";
  examples.forEach(([input,expected],i)=>{
    const row=rows?.[i];
    const matches=!!row && !row.error && row.stdout===String(expected)+"\n";
    if(matches)good++;
    let verdict="대기";
    if(row) {
      verdict=matches?"통과":row.error?"실행 오류":"다름";
      if(!matches && !issue){
        issue=row.error ? (row.line?"main.py "+row.line+"행 · ":"")+row.error :
          row.stdout.trim()===String(expected) ? "출력 뒤의 줄바꿈과 불필요한 공백을 확인하세요." :
          ["무료 이용 시간의 끝인 30분도 0원이어야 합니다.","초과 시간 20분은 정확히 두 구간입니다.","초과 시간 1분은 한 구간입니다. 몫만 계산하면 이 구간이 빠집니다."][i];
      }
    }
    const tr=body.insertRow();
    for(const text of [input,expected,row?row.stdout.replace(/\n$/,"").slice(0,100)||"출력 없음":"—",verdict]){
      tr.insertCell().textContent=String(text);
    }
    if(row)tr.lastElementChild.dataset.pass=String(matches);
  });
  el("status").textContent=rows?good+" / 3 통과":"실행 전";
  el("reason").textContent=rows?(issue||"공개 예제를 모두 통과했습니다. 공식 점수는 제출 후 확인합니다."):"입력은 분 단위 정수입니다. 한 줄에 요금만 출력하세요.";
}
source.value=data.initial;
source.addEventListener("input",()=>{cancel();draw();});
source.addEventListener("keydown",event=>{
  if(event.key==="Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing){
    event.preventDefault();
    if(!event.repeat && !job)el("run").click();
  }
});
el("reset").onclick=()=>{
  if(source.value!==data.initial && !window.confirm("수정한 코드를 지우고 처음 예시로 돌아갈까요?"))return;
  cancel();source.value=data.initial;draw();source.focus();
};
el("run").onclick=async()=>{
  if(job){cancel();draw();el("status").textContent="실행 중지";return;}
  draw();
  if(!source.value.trim() || new TextEncoder().encode(source.value).length>24000){
    el("reason").textContent="24,000바이트 이내의 Python 코드를 입력하세요.";return;
  }
  const current=job=new AbortController();
  el("run").textContent="실행 중지";
  el("status").textContent="Python 실행 중…";
  try {
    const rows=await runBatch(source.value,examples.map(x=>x[0]+"\n"),current.signal);
    if(job===current)draw(rows);
  }catch(e){
    if(job===current){el("status").textContent="실행 중단";el("reason").textContent=e.message||"Chrome에서 다시 열어 주세요.";}
  }finally{
    if(job===current){job=null;el("run").textContent="예제 실행";}
  }
};
tabs.forEach((b,i)=>b.onclick=()=>select(i));
el("prev").onclick=()=>select(Math.max(0,stage-1));
el("next").onclick=()=>select((stage+1)%steps.length);
el("toggle").onclick=()=>{alternate=!alternate;display();};
for(let i=1;i<=3;i++)el("version"+i).onclick=()=>{version=i;alternate=false;display();};
el("enlarge").onclick=el("zoom").onclick=()=>{
  el("large").src=el("capture").src;el("large").alt=el("capture").alt;
  el("image-view").showModal();
};
el("credits").onclick=()=>{
  if(!el("notices").children.length){
    el("notices").textContent="Python "+data.version+" · Pyodide "+data.pyodide;
    for(const note of data.notices){
      const item=document.createElement("details"),label=document.createElement("summary"),body=document.createElement("pre");
      label.textContent=note.title;body.textContent=note.url+"\n"+note.text;
      item.append(label,body);el("notices").append(item);
    }
  }
  el("about").showModal();
};
for(const dialog of document.querySelectorAll("dialog"))dialog.querySelector("button").onclick=()=>dialog.close();
window.addEventListener("pagehide",cancel);
draw();
select(0,false);
