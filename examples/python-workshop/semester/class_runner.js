function run(){
  if(active) return;
  if(!state.source.trim() || state.source.length>24000) return show("코드 길이를 확인하세요. 1~24,000자를 입력할 수 있습니다.");
  const problem="실행 환경을 열 수 없습니다. Chrome에서 원본 파일을 다시 열어 주세요.";
  if(!window.Worker || !window.MessageChannel || !window.WebAssembly) return show(problem);
  const inputs=lesson.tests.map(t=>t.input);
  const frame=document.createElement("iframe");
  frame.hidden=true;
  frame.title="일회용 Python 실행 환경";
  frame.setAttribute("sandbox","allow-scripts");
  const channel=new MessageChannel();
  function finish(results,error){
    if(active?.frame!==frame) return;
    clearTimeout(active.timeout);
    channel.port1.close();
    frame.remove();
    active=null;
    lock(false);
    if(results) grade(results);
    else show(error);
  }
  active={frame,finish,timeout:setTimeout(()=>finish(null,"12초가 지나 중지했습니다. 반복문의 종료 조건을 확인하세요."),12000)};
  lock(true);
  show("이 기기에서 Python을 실행하고 있습니다.");
  channel.port1.onmessage=({data:reply})=>{
    const rows=reply?.results;
    if(reply?.version!==data.version || !Array.isArray(rows) || rows.length!==inputs.length ||
      !rows.every(r=>r && typeof r.stdout==="string" && r.stdout.length<=8192 &&
        typeof r.error==="string" && r.error.length<=512 &&
        (r.line===null || (Number.isSafeInteger(r.line) && r.line>0 && r.line<=24001)))){
      finish(null,problem);
    } else finish(rows);
  };
  frame.onload=()=>{
    if(active?.frame!==frame) return;
    try{
      frame.contentWindow.postMessage({worker:data.worker,payload:{assets:data.assets},code:state.source,inputs},"*",[channel.port2]);
    }catch{finish(null,problem);}
  };
  frame.srcdoc=data.bridge;
  document.body.append(frame);
}
