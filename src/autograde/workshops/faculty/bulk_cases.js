// Private drafts live only in this dialog until the instructor accepts them.
// The runner uses the same bounded, one-interpreter-per-input queue as simulation.
const bulkCases=(()=>{
  const get=id=>el("bulk-"+id);
  const panel=get("dialog"), input=get("input"), weight=get("weight");
  const preview=get("preview"), list=get("rows"), review=get("review"), apply=get("apply");
  const sample={addition:"9 8\n-9 -8",bicycle:"51\n71"};
  // Remember only the most recent batch, by exact stdin (including final LF).
  const notesByInput=new Map();
  let before=null, active=null, generated=null, example="";
  function status(kind,text){
    get("status").dataset.state=kind;
    get("status").textContent=text;
  }
  function problem(message){
    status("error",message);
    get("status").scrollIntoView({block:"nearest"});
  }
  function stop(){
    const op=active;
    active=null;
    if(op)op.abort();
    get("stop").hidden=true;
    get("run").disabled=!!generated || (before?.draft.tests.length>=50);
  }
  function clearPreview(){
    generated=null;
    stop();
    list.replaceChildren();
    review.checked=false;
    apply.disabled=true;
    preview.hidden=true;
    get("problem").open=false;
    get("score").textContent="";
    status("idle","");
  }
  function close(){
    clearPreview();
    notesByInput.clear();
    get("task").value="";
    before=null;
    input.value="";
    example="";
    get("context").textContent="";
    if(panel.open)panel.close();
  }
  function invalidate(){
    get("note").hidden=true;
    get("note").textContent="";
    if(!panel.open)return;
    clearPreview();
    notesByInput.clear();
    get("task").value="";
    get("run").disabled=true;
    problem("원래 과제가 변경됐습니다. 창을 닫고 현재 과제에서 다시 시작하세요.");
  }
  function inputSettings(){
    return JSON.stringify([get("format").value,input.value,get("lf").checked]);
  }
  function checkSnapshot(settings){
    if(!snapshotMatches(before) || settings!==inputSettings())
      throw new Error("과제 또는 입력이 변경됐습니다. 현재 과제에서 다시 실행하세요.");
  }
  function instructions(){
    const blocks=get("format").value==="blocks";
    get("help").textContent=blocks?
      "테스트 사이에 --- 만 있는 줄을 넣으세요. 한 테스트 안의 빈 줄과 공백은 유지합니다.":
      "한 줄에 입력 한 개를 넣으세요. 공백은 그대로 사용합니다. 여러 줄을 읽는 문제는 ‘여러 줄씩 묶기’를 선택하세요.";
    input.placeholder=blocks?"2\n3 5\n---\n3\n8 1 4":example || "첫 번째 입력\n두 번째 입력";
    get("example").hidden=blocks||!example||!!input.value;
  }
  function amounts(){
    const amount=weight.valueAsNumber;
    if(!Number.isFinite(amount)||amount<=0||amount>10000||Number(pointsText(amount))!==amount)
      throw new Error("개당 배점은 0보다 크고 10,000점 이하로 소수점 여덟 자리까지 입력하세요.");
    return amount;
  }
  function inputs(){
    if(utf8.encode(input.value).length>1024*1024)
      throw new Error("입력 전체가 1 MiB를 초과합니다. 나눠서 추가하세요.");
    const existing=before.draft.tests;
    const lines=input.value.replace(/\n$/,"").split("\n");
    const blocks=get("format").value==="blocks";
    const cases=[], unit=[];
    function append(){
      if(existing.length+cases.length>=50)
        throw new Error("기존 테스트를 포함해 총 50개까지 가능합니다. 입력 수를 줄이세요.");
      const pos=cases.length+1, value=unit.join("\n")+(get("lf").checked?"\n":"");
      unit.length=0;
      if(!value.trim())throw new Error("입력 "+pos+"번이 비어 있습니다. 빈 줄이나 구분선을 확인하세요.");
      checkText(value,65536,"입력 "+pos+"번");
      const same=existing.findIndex(row=>row.input===value);
      if(same>=0)throw new Error("입력 "+pos+"번은 기존 테스트 "+(same+1)+"번과 같습니다. 중복된 입력을 빼세요.");
      const other=cases.indexOf(value);
      if(other>=0)throw new Error("입력 "+pos+"번과 "+(other+1)+"번이 같습니다. 한 번만 넣으세요.");
      cases.push(value);
    }
    for(const line of lines){
      if(blocks && line==="---"){append();continue;}
      unit.push(line);
      if(!blocks)append();
    }
    if(blocks)append();
    return cases;
  }
  function addField(parent,tag,name,title,value,lines){
    const label=content(parent,"label",title);
    const box=content(label,tag);
    box.name=name;
    box.autocomplete="off";
    box.value=value;
    if(lines)box.rows=lines;
    return box;
  }
  function show(rows){
    const offset=before.draft.tests.length;
    rows.forEach((test,i)=>{
      const saved=notesByInput.get(test.input);
      const row=content(list,"fieldset");
      row.className="stack tight";
      content(row,"legend","항목 "+(offset+i+1)+" · 비공개");
      addField(row,"input","title","테스트명",saved?.title??test.title);
      const io=content(row,"div");
      io.className="io";
      const left=content(io,"div");
      content(left,"b","입력");
      content(left,"pre",test.input).tabIndex=0;
      content(left,"small",endingLabel(test.input));
      const right=content(io,"div");
      const output=addField(right,"textarea","output","예상 출력",test.output,2);
      output.spellcheck=false;
      const ending=content(right,"small",endingLabel(test.output));
      output.oninput=()=>{
        const changed=output.value!==test.output;
        ending.className=changed?"bulk-edited":"";
        ending.textContent=endingLabel(output.value)+(changed?" · 수정됨":"");
      };
      const notes=content(row,"details");
      content(notes,"summary","학생 공개 평가 요소와 힌트");
      addField(notes,"textarea","evaluation","평가 요소",saved?.evaluation??"",2);
      addField(notes,"textarea","hint","힌트",saved?.hint??"",2);
      notes.open=!!(saved?.evaluation||saved?.hint);
    });
    notesByInput.clear();
    get("problem").open=/배점|총점|[0-9]\s*점/.test(get("task").value);
    preview.hidden=false;
    apply.textContent=rows.length+"개 비공개 테스트 추가";
    totals();
    get("status").scrollIntoView({block:"nearest"});
  }
  function candidate(){
    checkSnapshot(generated.settings);
    const amount=amounts();
    const rows=generated.items.map((test,i)=>{
      const row=list.children[i];
      const item={...test,weight:amount};
      for(const key of ["title","output","hint","evaluation"])item[key]=field(row,key).value;
      return item;
    });
    const combined={...before.draft,task:get("task").value,tests:[...before.draft.tests,...rows]};
    validate(combined);
    return combined;
  }
  function totals(){
    if(!generated)return;
    const box=get("score");
    get("outdated").hidden=true;
    review.disabled=true;
    try{
      const count=generated.items.length, old=total(before.draft);
      box.textContent="총점 "+score(old)+" → "+score(old+count*amounts())+" · "+count+"개 추가";
      const notice=scoreNotice(candidate());
      if(notice){
        get("outdated").hidden=false;
        get("outdated").querySelector("p").textContent="문제 설명의 “"+notice.old+"”와 변경 후 채점 기준이 다릅니다. "+notice.detail+"입니다.";
        get("task-fix").textContent="배점 안내 수정 · “"+notice.next+"”";
        review.checked=false;
      }else review.disabled=false;
      status("ready","정답 실행 완료 · 예상 출력 "+count+"개를 확인하세요.");
      apply.disabled=!review.checked;
    }catch(error){
      apply.disabled=true;
      review.checked=false;
      box.textContent=error.message;
      status("error",error.message);
    }
  }
  async function run(){
    if(active||!panel.open)return;
    clearPreview();
    const settings=inputSettings();
    let batch, amount;
    try{
      checkSnapshot(settings);
      amount=amounts();
      batch=inputs();
      checkText(before.draft.solution,24000,"정답");
      if(utf8.encode(before.draft.solution).length>32768)
        throw new Error("정답은 UTF-8 기준 32 KiB까지 실행할 수 있습니다.");
    }catch(error){problem(error.message);return;}
    const op=active=new AbortController();
    get("run").disabled=true;
    get("stop").hidden=false;
    const progress=n=>{
      if(active===op)status("working","정답 실행 중 · "+n+" / "+batch.length+"개 완료");
    };
    progress(0);
    try{
      const results=await runBatch(before.draft.solution,batch,op.signal,progress);
      if(active!==op)return;
      checkSnapshot(settings);
      const items=results.map((row,i)=>{
        if(row.error)throw new Error("입력 "+(i+1)+"번에서 정답 실행 오류"+(row.line?" · "+row.line+"행":"")+" · "+row.error);
        const output=row.stdout.replace(/\r\n/g,"\n");
        checkText(output,8192,"입력 "+(i+1)+"번의 예상 출력",false);
        if(utf8.encode(output).length>8192)
          throw new Error("입력 "+(i+1)+"번의 예상 출력이 UTF-8 기준 8,192바이트를 초과합니다.");
        return {title:"추가 조건 "+(before.draft.tests.length+i+1),input:batch[i],output,weight:amount,
          public:false,evaluation:"",hint:""};
      });
      generated={settings,items};
      show(items);
    }catch(error){
      if(active===op)problem(error.message||"정답 실행을 완료하지 못했습니다. 입력과 코드를 확인하세요.");
    }finally{
      if(active===op)stop();
    }
  }
  function accept(){
    if(!panel.open||active||!generated||!review.checked||apply.disabled)return;
    let draft;
    try{draft=candidate();}catch(error){
      review.checked=false;
      apply.disabled=true;
      problem(error.message);
      return;
    }
    if(scoreNotice(draft)){totals();return;}
    const index=before.draft.tests.length;
    const additions=draft.tests.slice(index);
    const info=get("score").textContent;
    // All constraints, including disclosures and aggregate file sizes, must
    // pass before changing any part of the original exercise.
    const added=[];
    try{
      for(const test of additions)added.push(addRow(test,false));
    }catch{
      for(const row of added)row.remove();
      problem("테스트를 추가하지 못했습니다. 기존 과제는 유지됩니다.");
      return;
    }
    el("task").value=draft.task;
    close();
    edited();
    const note=get("note");
    note.hidden=false;
    note.textContent=info+" · 문제 설명의 배점을 확인하고 모의 채점에서 세 코드를 다시 실행하세요.";
    note.tabIndex=-1;
    note.focus();
    note.scrollIntoView({block:"nearest"});
  }
  get("open").onclick=()=>{
    if(panel.open)return;
    close();
    const draft=current();
    before={draft,version,json:JSON.stringify(draft)};
    get("task").value=draft.task;
    get("run").disabled=false;
    example=sample[selected]||"";
    get("format").value="lines";
    weight.value="10";
    get("lf").checked=true;
    get("context").textContent=(draft.title||"새 과제")+" · 기존 "+draft.tests.length+"개";
    get("capacity").textContent="추가 가능 "+(50-draft.tests.length)+"개";
    instructions();
    if(draft.tests.length===50){
      get("run").disabled=true;
      status("error","이미 50개입니다. 기존 테스트를 정리한 후 다시 시도하세요.");
    }
    panel.showModal();
    panel.scrollTop=0;
  };
  get("example").onclick=()=>{
    if(!input.value && example){
      input.value=example;
      instructions();
      input.focus();
    }
  };
  get("run").onclick=run;
  get("task-fix").onclick=()=>{
    if(!generated)return;
    let draft;
    try{draft=candidate();}catch{totals();return;}
    get("problem").open=true;
    updateScoreText(get("task"),scoreNotice(draft));
  };
  get("stop").onclick=()=>{
    clearPreview();
    status("idle","실행을 중지했습니다. 기존 과제는 유지됩니다.");
  };
  get("close").onclick=close;
  panel.addEventListener("cancel",event=>{event.preventDefault();close();});
  panel.addEventListener("close",()=>{if(!panel.open)close();});
  window.addEventListener("pagehide",close);
  for(const node of [input,get("format"),get("lf")])node.addEventListener("input",()=>{
    if(generated)generated.items.forEach((test,i)=>{
      const row=list.children[i], title=field(row,"title").value;
      notesByInput.set(test.input,{
        title:title===test.title?undefined:title,
        hint:field(row,"hint").value,evaluation:field(row,"evaluation").value,
      });
    });
    clearPreview();
    instructions();
  });
  for(const node of [list,weight,get("task")])node.addEventListener("input",()=>{
    review.checked=false;
    totals();
  });
  review.onchange=totals;
  apply.onclick=accept;
  return {invalidate};
})();
