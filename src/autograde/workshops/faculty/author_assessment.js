const practice=t=>t.public===true && t.practice===true;
const pointsText=n=>Number(n.toFixed(8)).toString();
const total=item=>item.tests.reduce((s,t)=>s+t.weight,0);
const allPass=last=>last?.passed.length===lesson.tests.length;
const utf8=new TextEncoder();
const maximumDraft=2*1024*1024;
function saveFile(blob,name){
  const link=document.createElement("a");
  const url=URL.createObjectURL(blob);
  link.href=url;
  link.download=name;
  try{link.click();}finally{setTimeout(()=>URL.revokeObjectURL(url),10000);}
}
function checkText(text,limit,field,required=true){
  if(typeof text!=="string" || text.length>limit || (required&&!text.trim()) ||
      /[\u0000-\u0008\u000b-\u001f\u007f\u202a-\u202e\u2066-\u2069\uD800-\uDFFF]/u.test(text)){
    throw new Error(field+"의 내용과 길이를 확인하세요. 최대 "+limit.toLocaleString("ko-KR")+"자까지 입력할 수 있습니다.");
  }
}
function checkProblem(d){
  checkText(d.title,200,"과제명");
  checkText(d.task,20000,"문제 설명");
  for(const [key,name] of [["starter","시작 코드"],["solution","정답"],["negative","예시 오답"]]){
    checkText(d[key],24000,name);
    if(key!=="solution" && d[key].trim()===d.solution.trim())
      throw new Error(name+"가 정답과 같습니다. 다른 코드를 입력하세요.");
  }
}
function checkTests(d){
  if(!d.tests.length || d.tests.length>50)throw new Error("평가 항목은 1~50개가 필요합니다.");
  if(d.tests.filter(practice).length>5)throw new Error("연습 예제는 5개까지 선택하세요.");
  const seen=new Map();
  for(const [i,t] of d.tests.entries()){
    const n="항목 "+(i+1)+" · ";
    checkText(t.title,200,n+"제목");
    checkText(t.input,65536,n+"입력",false);
    checkText(t.output,8192,n+"예상 출력",false);
    checkText(t.hint,2048,n+"힌트",false);
    checkText(t.evaluation,2048,n+"평가 요소",false);
    if(!Number.isFinite(t.weight)||t.weight<=0||t.weight>10000)
      throw new Error(n+"배점은 0보다 크고 10,000점 이하여야 합니다.");
    if(Number(pointsText(t.weight))!==t.weight)throw new Error(n+"배점은 소수점 여덟 자리까지 입력하세요.");
    if(utf8.encode(t.output).length>8192)throw new Error(n+"예상 출력은 UTF-8 기준 8,192바이트까지 지원합니다.");
    if(practice(t) && (utf8.encode(t.input).length>4096||utf8.encode(t.output).length>4096))
      throw new Error(n+"연습 예제의 입력과 출력은 각각 UTF-8 기준 4,096바이트까지 지원합니다.");
    if(seen.has(t.input)){
      const other=seen.get(t.input);
      if(other.output!==t.output)throw new Error(n+"같은 입력의 "+other.index+"번 항목과 예상 출력이 다릅니다.");
      if(other.practice!==practice(t) || other.public!==t.public)throw new Error(n+"서로 다른 공개 범위에 같은 입력이 있습니다. "+other.index+"번 항목과 비교하세요.");
    }
    seen.set(t.input,{index:i+1,output:t.output,public:t.public,practice:practice(t)});
  }
  const config=JSON.stringify(d.tests);
  // Grading writes the cases again using ASCII JSON escapes.
  if(config.replace(/[^\x20-\x7e]/g,"000000").length+128+24*d.tests.length>2*1024*1024)
    throw new Error("서버 채점용 파일이 2 MiB를 초과합니다. 긴 예제나 평가 문구를 줄여 주세요.");
  if(utf8.encode(config).length>1024*1024) throw new Error("평가 항목 전체가 1 MiB를 초과했습니다.");
}
// These fields can appear in the student rubric independently of input visibility.
function feedbackGaps(d){
  const gaps=[];
  for(const [index,t] of d.tests.entries()){
    const criterion=!t.evaluation?.trim(), hint=!t.hint?.trim();
    if(criterion || hint)gaps.push({index,field:criterion?"evaluation":"hint",
      label:(index+1)+"번 "+(criterion && hint?"평가 요소와 힌트":criterion?"평가 요소":"힌트")});
  }
  return gaps;
}
function publicMaterial(d){
  // Never spread an instructor object into the student archive.
  return {id:"assigned",topic:"수업 과제",title:d.title,task:d.task,starter:d.starter,
    cases:d.tests.filter(practice).map(t=>({name:t.title,input:t.input,output:t.output}))};
}
async function newHandout(d){
  const exercise=publicMaterial(d);
  if(!exercise.cases.length) return null;
  const payload={lessons:[exercise],worker:data.worker,bridge:data.bridge,assets:data.assets,
    notices:data.notices,version:data.version,pyodide:data.pyodide};
  const content='<script type="application/json" id="data">'+JSON.stringify(payload).replace(/</g,"\\u003c")+'<\/script>';
  const raw=new Blob([decode(data.studentShell[0]),content,decode(data.studentShell[1])]);
  const bytes=new Uint8Array(await raw.arrayBuffer());
  const packed=window.CompressionStream ?
    new Uint8Array(await new Response(raw.stream().pipeThrough(new CompressionStream("deflate-raw"))).arrayBuffer()) : undefined;
  const zip=singleZip("Autograde-Python-Lab.html",bytes,packed);
  const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",zip)),n=>n.toString(16).padStart(2,"0")).join("");
  return {blob:new Blob([zip],{type:"application/zip"}),digest,name:"Autograde-Student-"+digest.slice(0,10)+".zip"};
}
async function preflight(d,signal,progress){
  const summary=[];
  for(const [role,name] of [["solution","정답"],["negative","예시 오답"],["starter","시작 코드"]]){
    progress(name+" 실행 중 · "+(summary.length+1)+" / 3");
    const rows=await simulate(d[role],d.tests,signal);
    if(signal.aborted)throw new Error("검증을 중지했습니다.");
    let points=0;
    const problems=[];
    for(const [i,result] of rows.entries()){
      const t=d.tests[i];
      if(!result.error && normalized(result.stdout)===normalized(t.output))points+=t.weight;
      else problems.push({i,result});
    }
    const errors=problems.filter(p=>p.result.error);
    const reason=role==="solution" && problems.length?"정답이 모든 평가 항목을 통과해야 합니다.":
      role==="negative" && errors.length?"예시 오답의 실행 오류를 고쳐 주세요.":
      role==="negative" && !problems.length?"예시 오답이 만점입니다. 오답을 구별할 항목을 추가하세요.":
      role==="starter" && !problems.length?"학생 시작 코드가 이미 만점입니다. 풀이가 포함됐는지 확인하세요.":"";
    const issue=role==="negative"?errors[0]:problems[0];
    summary.push({role,name,points,reason,issue});
    if(reason)return {summary,passed:false};
  }
  const score=summary[1].points;
  const archive=assignmentArchive(d,score);
  return {summary,passed:true,score,archive};
}
