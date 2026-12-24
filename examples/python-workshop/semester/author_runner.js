// One worker in an opaque frame per batch. The embedded Python runtime accepts at most 32 inputs.
function runBatch(source,inputs,signal){
  return new Promise((resolve,reject)=>{
    const problem="Python 실행 환경을 열 수 없습니다. 원본 HTML을 Chrome에서 다시 열어 주세요.";
    if(signal.aborted || !window.Worker || !window.MessageChannel || !window.WebAssembly){
      reject(new Error(problem));return;
    }
    const frame=document.createElement("iframe");
    frame.hidden=true;
    frame.title="일회용 Python 실행 환경";
    frame.setAttribute("sandbox","allow-scripts");
    const channel=new MessageChannel();
    let closed=false;
    const cancel=()=>finish(null,"실행을 중지했습니다.");
    const timer=setTimeout(()=>finish(null,"12초가 지나 중지했습니다. 반복문의 종료 조건을 확인하세요."),12000);
    function finish(results,error){
      if(closed) return;
      closed=true;
      clearTimeout(timer);
      signal.removeEventListener("abort",cancel);
      channel.port1.close();
      frame.remove();
      if(results) resolve(results);
      else reject(new Error(error));
    }
    signal.addEventListener("abort",cancel,{once:true});
    channel.port1.onmessage=({data:reply})=>{
      const rows=reply?.results;
      if(reply?.version!==data.version || !Array.isArray(rows) || rows.length!==inputs.length ||
        !rows.every(r=>r && typeof r.stdout==="string" && r.stdout.length<=8192 &&
          typeof r.error==="string" && r.error.length<=512 &&
          (r.line===null || (Number.isSafeInteger(r.line) && r.line>0 && r.line<=24001)))){
        finish(null,problem);
      }else finish(rows);
    };
    frame.onload=()=>{
      if(closed) return;
      try{
        frame.contentWindow.postMessage({worker:data.worker,payload:{assets:data.assets},code:source,inputs},"*",[channel.port2]);
      }catch{finish(null,problem);}
    };
    frame.srcdoc=data.bridge;
    document.body.append(frame);
  });
}
async function simulate(source,tests,signal){
  const rows=[];
  for(let i=0;i<tests.length;i+=32){
    const batch=tests.slice(i,i+32);
    rows.push(...await runBatch(source,batch.map(t=>t.input),signal));
  }
  return rows;
}
async function run(){
  if(active) return;
  if(!state.source.trim() || state.source.length>24000) return show("코드 길이를 확인하세요. 1~24,000자를 입력할 수 있습니다.");
  const controller=new AbortController();
  const task={finish(results,error){
    if(active!==task)return;
    active=null;
    controller.abort();
    lock(false);
    if(results)grade(results);
    else show(error);
  }};
  active=task;
  lock(true);
  show("이 기기에서 Python을 실행하고 있습니다.");
  try{
    const results=await simulate(state.source,lesson.tests,controller.signal);
    task.finish(results);
  }catch(error){
    task.finish(null,error.message);
  }
}
