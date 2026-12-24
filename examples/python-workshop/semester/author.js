// The editor owns one private draft. Applying it makes a fresh classroom record.
const authoring=(()=>{
  const dialog=$("author"), list=$("case-list"), file=$("draft-file");
  const nav=[...dialog.querySelectorAll("[data-step]")];
  const sections=["author-basics","author-cases","author-review"];
  const keys=["title","task","starter","solution","negative"];
  const schema="autograde/python-author/1";
  let initialized=false,dirty=false,step=0,job=null,checked=null,returnToClass=false;
  const beforeExit=e=>{e.preventDefault();e.returnValue=true;};
  function markSaved(){
    dirty=false;
    window.removeEventListener("beforeunload",beforeExit);
  }
  const blank=()=>({title:"",input:"",output:"",hint:"",evaluation:"",weight:"20",public:false,practice:false});
  const mayReplace=()=>!dirty || confirm("현재 초안의 변경사항을 지우고 교체할까요? 취소하면 먼저 초안을 저장할 수 있습니다.");
  function message(text,error=false){
    const el=$("author-feedback");
    el.textContent=text;
    el.classList.toggle("error",error);
    if(text){$("author-scroll").scrollTop=0;el.focus({preventScroll:true});}
  }
  function invalidate(){
    checked=null;
    $("public-approval").checked=false;
    $("teach").disabled=true;
    $("distribution").hidden=true;
    $("check-result").replaceChildren();
    $("check-progress").textContent="";
  }
  function changed(){
    invalidate();
    dirty=true;
    window.addEventListener("beforeunload",beforeExit);
    $("draft-state").textContent="수정 중 · 파일로 저장하세요";
    message("");
    count();
  }
  function cards(){
    return [...list.children].map(card=>{
      const value=k=>card.querySelector('[name="'+k+'"]').value;
      return {title:value("title"),weight:value("weight"),input:value("input"),output:value("output"),
        hint:value("hint"),evaluation:value("evaluation"),public:value("access")!=="private",practice:value("access")==="practice"};
    });
  }
  function collect(raw=false){
    const tests=cards();
    if(!raw)for(const t of tests)t.weight=/^(?:\d+\.?\d*|\.\d+)$/.test(t.weight.trim())?Number(t.weight):0;
    return {...Object.fromEntries(keys.map(k=>[k,$("draft-"+k).value])),tests};
  }
  function count(){
    const d=collect();
    $("case-count").textContent=d.tests.length+"개 항목 · "+pointsText(total(d))+"점 만점 · 연습 "+d.tests.filter(practice).length+"개";
    $("add-case").disabled=d.tests.length>=50;
    [...list.children].forEach((card,i)=>{
      card.querySelector("strong").textContent="평가 항목 "+(i+1);
      const remove=card.querySelector("button");
      remove.disabled=list.children.length===1;
      remove.setAttribute("aria-label","평가 항목 "+(i+1)+" 삭제");
    });
  }
  function addCase(t){
    const card=element("div","","case-card");
    const head=element("div","","case-head"), remove=element("button","삭제");
    remove.onclick=()=>{
      if(list.children.length===1 || !confirm("이 평가 항목을 삭제할까요?"))return;
      card.remove();changed();$("add-case").focus();
    };
    head.append(element("strong"),remove);
    const meta=element("div","","case-head-fields"), fields=element("div","","case-fields");
    function add(parent,name,text,tag,lines){
      const label=element("label",text);
      const input=element(tag);
      input.name=name;
      if(tag==="textarea"){input.rows=lines;input.spellcheck=false;}
      if(name==="weight"){input.inputMode="decimal";input.autocomplete="off";}
      if(tag==="select"){
        for(const [value,title] of [["private","비공개"],["public","채점 후 공개"],["practice","연습 예제"]])
          input.add(new Option(title,value));
        input.value=practice(t)?"practice":t.public?"public":"private";
      }else input.value=t[name]??"";
      label.append(input);parent.append(label);
    }
    add(meta,"title","항목명","input");add(meta,"weight","배점","input");add(meta,"access","공개 범위","select");
    add(fields,"input","입력","textarea",3);add(fields,"output","예상 출력","textarea",3);
    for(const textarea of fields.querySelectorAll("textarea")){
      const label=element("label","","line-break"), toggle=element("input");
      toggle.type="checkbox";
      const title=textarea.name==="input"?"입력":"예상 출력";
      toggle.setAttribute("aria-label",title+" 마지막 줄바꿈");
      const sync=()=>{toggle.checked=textarea.value.endsWith("\n");};
      sync();
      textarea.addEventListener("input",sync);
      toggle.onchange=()=>{
        textarea.value=toggle.checked?textarea.value+"\n":textarea.value.replace(/\n+$/,"");
        sync();changed();
      };
      label.append(toggle,"마지막 줄바꿈");
      const wrap=element("div"), field=textarea.parentElement;
      field.replaceWith(wrap);
      wrap.append(field,label);
    }
    add(fields,"evaluation","평가 요소 · 학생 공개","textarea",2);add(fields,"hint","힌트 · 실패 시 학생 공개","textarea",2);
    card.append(head,meta,fields);list.append(card);
    return card;
  }
  function preview(){
    const d=collect(), material=publicMaterial(d);
    $("review-title").textContent=d.title;
    $("review-metrics").textContent=$("case-count").textContent+" · 비공개 "+d.tests.filter(t=>!t.public).length+"개";
    const missing=feedbackGaps(d);
    $("feedback-audit").hidden=missing.length===0;
    $("feedback-missing").textContent=missing.length?missing.slice(0,4).map(f=>f.label).join(" · ")+
      (missing.length>4?" 외 "+(missing.length-4)+"개":"")+
      ". 작성하지 않아도 검증할 수 있습니다. 학생은 평가 요소로 채점 기준을, 실패 시 힌트로 고칠 부분을 확인합니다.":"";
    $("complete-feedback").onclick=()=>{
      if(!missing.length)return;
      const first=missing[0];
      go(1);
      const target=list.children[first.index].querySelector('[name="'+first.field+'"]');
      target.scrollIntoView({block:"center"});target.focus({preventScroll:true});
    };
    const target=$("public-preview").querySelector("div");
    target.replaceChildren(element("pre",material.task),element("h3","학생 시작 코드"),element("pre",material.starter));
    for(const t of material.cases)target.append(element("h3",t.name),element("pre","입력\n"+t.input+"\n예상 출력\n"+t.output));
    if(!material.cases.length)target.append(element("p","연습 예제가 없어 오프라인 학생용 ZIP은 제공되지 않습니다."));
    target.append(element("h3","서버 채점 후 학생에게 보일 수 있는 내용"),
      element("p","비공개 항목도 평가 요소와 힌트가 전달됩니다. 정답이나 비공개 입력을 적지 마세요."));
    d.tests.forEach((t,i)=>{
      const lines=[(i+1)+"번"+(t.public?" · "+t.title:"")];
      if(t.public && !practice(t))lines.push("입력\n"+t.input,"예상 출력\n"+t.output);
      if(t.evaluation)lines.push("평가 요소 · "+t.evaluation);
      if(t.hint)lines.push("실패 시 힌트 · "+t.hint);
      if(lines.length>1)target.append(element("pre",lines.join("\n")));
    });
  }
  function go(to){
    if(job)return;
    if(to>step){
      const d=collect();
      try{checkProblem(d);}catch(e){go(0);message(e.message,true);return;}
      if(to===2)try{checkTests(d);}catch(e){go(1);message(e.message,true);return;}
    }
    step=to;
    message("");
    sections.forEach((id,i)=>{$(id).hidden=step!==i;nav[i].setAttribute("aria-current",step===i?"step":"false");});
    $("author-back").disabled=step===0;
    $("author-next").hidden=step===2;
    $("author-next").textContent=step===0?"채점 기준으로":"검증과 배포로";
    $("check-result").hidden=step!==2;
    $("distribution").hidden=step!==2 || !checked;
    $("check-progress").hidden=step!==2;
    if(step===2)preview();
    $("author-scroll").scrollTop=0;
    if(dialog.open)nav[to].focus({preventScroll:true});
  }
  function fill(item,origin){
    initialized=true;markSaved();
    invalidate();
    $("draft-origin").textContent=origin;
    $("draft-state").textContent="이 창에서만 보관";
    for(const key of keys)$("draft-"+key).value=item[key]??"";
    list.replaceChildren();
    item.tests.forEach(addCase);
    count();go(0);
  }
  function start(progress,stoppable=false){
    job=new AbortController();
    $("check-progress").textContent=progress;
    $("stop-check").hidden=!stoppable;
    $("author-fields").disabled=true;
    for(const item of [...nav,$("draft-save"),$("author-back"),$("author-next"),$("server-download"),$("public-approval"),$("teach")])
      item.disabled=true;
    return job;
  }
  function finish(currentJob){
    if(!job || currentJob!==job)return;
    job.abort();job=null;
    $("author-fields").disabled=false;
    for(const item of [...nav,$("draft-save"),$("author-next"),$("server-download"),$("public-approval")])item.disabled=false;
    $("author-back").disabled=step===0;
    $("teach").disabled=!checked || !$("public-approval").checked;
    $("stop-check").hidden=true;
    $("check-progress").textContent="";
  }
  function readDraft(bytes){
    const bad=new Error("이 도구에서 저장한 교수자 초안 JSON을 선택하세요.");
    let item;
    try{
      const doc=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));
      if(doc?.schema!==schema)throw bad;
      item=doc.assignment;
    }catch{throw bad;}
    if(!item || !keys.every(k=>typeof item[k]==="string") || !Array.isArray(item.tests) ||
       !item.tests.length || item.tests.length>50 || !item.tests.every(t=>t &&
        ["title","weight","input","output","hint","evaluation"].every(k=>typeof t[k]==="string") &&
        typeof t.public==="boolean" && typeof t.practice==="boolean" && (!t.practice || t.public))) throw bad;
    return item;
  }
  $("author-fields").oninput=e=>{if(e.target!==file)changed();};
  $("add-case").onclick=()=>{
    if(list.children.length===50)return;
    const card=addCase(blank());changed();card.querySelector("input").focus();
  };
  $("copy-current").onclick=()=>{if(mayReplace())fill(lesson,"현재 실습 복사본");};
  $("draft-new").onclick=()=>{if(mayReplace())fill({tests:[blank()]},"새 과제");};
  $("draft-save").onclick=()=>{
    const blob=new Blob([JSON.stringify({schema,assignment:collect(true)})],{type:"application/json"});
    if(blob.size>maximumDraft)return message("초안이 2 MiB를 넘습니다. 긴 입력과 설명을 줄여 주세요.",true);
    saveFile(blob,"Autograde-Instructor-draft.json");
    markSaved();
    $("draft-state").textContent="초안 저장 요청 · 다운로드 확인";
    message("정답과 비공개 입력이 담긴 교수자용 파일입니다. 학생에게 전달하지 마세요.");
  };
  $("draft-open").onclick=()=>file.click();
  file.onchange=async()=>{
    const f=file.files[0];file.value="";
    if(!f || job || !dialog.open)return;
    const zip=/\.zip$/i.test(f.name);
    if(!f.size || f.size>(zip?25*1024*1024:maximumDraft) || (!zip && !/\.json$/i.test(f.name)))
      return message("초안 JSON(2 MiB 이하) 또는 등록 ZIP(25 MiB 이하)을 선택하세요.",true);
    if(!mayReplace())return;
    const op=start("");
    try{
      const bytes=new Uint8Array(await f.arrayBuffer());
      if(job!==op)return;
      const item=zip?await readAssignmentArchive(bytes):readDraft(bytes);
      if(job!==op)return;
      finish(op);
      fill(item,zip?"등록 ZIP 복사본":"저장한 초안");
      message(zip?"문제·코드·평가 항목을 열었습니다. 부속 문서는 제외되고 일정은 비워집니다. 결과는 즉시 공개로 초기화됩니다. 서버에서 공개 전에 확인하세요.":
        "초안을 불러왔습니다. 검증 전까지 코드가 실행되지 않습니다.");
    }catch(e){if(job===op)message(e.message,true);}
    finally{finish(op);}
  };
  nav.forEach((button,i)=>button.onclick=()=>go(i));
  $("author-next").onclick=()=>go(step+1);
  $("author-back").onclick=()=>go(step-1);
  function results(d,check){
    const out=$("check-result");
    out.replaceChildren(element("strong",check.passed?"검증 통과 · 배포할 파일을 선택하세요.":"수정 후 다시 검증하세요.",check.passed?"":"error"));
    for(const row of check.summary){
      const group=element("article");
      group.append(element("b",row.name+" · "+pointsText(row.points)+" / "+pointsText(total(d))+"점"));
      if(row.role==="starter" && row.issue?.result.error)
        group.append(element("p","시작 코드 실행 중 오류가 있습니다. 학생이 완성해야 하는 부분인지 확인하세요. "+row.issue.result.error,"error"));
      if(row.reason){
        group.append(element("p",row.reason));
        if(row.issue){
          const {i,result}=row.issue,t=d.tests[i];
          group.append(element("p",(i+1)+"번 · "+t.title),element("pre",result.error ||
            "예상 "+JSON.stringify(t.output)+"\n실제 "+JSON.stringify(result.stdout)));
        }
        const edit=element("button","코드 수정"), tests=element("button","채점 기준 수정");
        edit.onclick=()=>{go(0);$("draft-"+row.role).focus();};tests.onclick=()=>go(1);
        group.append(edit,tests);
      }
      out.append(group);
    }
    if(check.passed){
      checked={d,archive:check.archive};
      $("distribution").hidden=false;
      $("practice-note").textContent=(d.tests.some(practice)?"학생에게 보일 설명·시작 코드·연습 예제를 확인하세요.":
        "연습 예제가 없어 오프라인 학생용 ZIP은 만들지 않습니다.")+" 적용하면 이전에 만든 강의용 복사본과 모의 점수를 교체합니다.";
    }
    out.scrollIntoView({block:"start"});
  }
  $("run-check").onclick=async()=>{
    if(job || step!==2)return;
    invalidate();
    const d=collect(),op=start("",true);
    try{
      checkProblem(d);checkTests(d);
      const check=await preflight(d,op.signal,text=>{if(job===op)$("check-progress").textContent=text;});
      if(job===op)results(d,check);
    }catch(e){if(job===op)message(e.message,true);}
    finally{finish(op);}
  };
  $("stop-check").onclick=()=>{
    finish(job);message("검증을 중지했습니다. 작성 내용은 그대로 남아 있습니다.");
  };
  $("server-download").onclick=()=>{
    if(!checked || job)return;
    saveFile(new Blob([checked.archive],{type:"application/zip"}),"Autograde-Instructor-assignment.zip");
    markSaved();
    $("draft-state").textContent="교수자 ZIP 저장 요청 · 다운로드 확인";
  };
  $("public-approval").onchange=()=>$("teach").disabled=!checked || !$("public-approval").checked;
  function dropCustom(){
    records.delete("custom");
    const i=data.lessons.findIndex(item=>item.key==="custom");
    if(i>=0)data.lessons.splice(i,1);
    lessonList.querySelector('[value="custom"]')?.remove();
    if(lesson.key==="custom")lesson=data.lessons[0];
  }
  $("teach").onclick=async()=>{
    if(!checked || job || !$("public-approval").checked)return;
    const {d}=checked,op=start("학생용 자료를 준비하는 중입니다.");
    try{
      const handout=await newHandout(d);
      if(job!==op)return;
      dropCustom();
      lesson={...d,key:"custom",topic:"직접 만든 과제",prompt:"예제와 다른 입력에서도 같은 규칙이 적용되는지 설명해 보세요.",handout};
      data.lessons.push(lesson);
      lessonList.add(new Option("직접 만든 과제 — "+d.title,"custom"));
      close();changeMode(false);
    }catch{if(job===op)message("학생용 파일을 만들 수 없습니다. 최신 Chrome에서 다시 시도해 주세요.",true);}
    finally{finish(op);}
  };
  function open(fromClass=false){
    if(!reviewing || active || dialog.open)return;
    if(!initialized)fill(lesson,"현재 실습 복사본");
    returnToClass=fromClass;
    $("author-close").textContent=fromClass?"강의로 돌아가기":"검토로 돌아가기";
    dialog.showModal();
    nav[step].focus();
  }
  function close(){
    finish(job);
    if(dialog.open)dialog.close();
    $("public-approval").checked=false;
    $("teach").disabled=true;
    file.value="";
    returnToClass=false;
  }
  function reset(){
    close();dropCustom();
    fill({tests:[blank()]},"새 과제");
    $("public-preview").querySelector("div").replaceChildren();
    $("review-title").textContent="";
    initialized=false;
  }
  function leave(){
    const resume=returnToClass;
    close();
    if(resume)changeMode(false);
  }
  dialog.oncancel=e=>{e.preventDefault();leave();};
  $("author-close").onclick=leave;
  return {open,close,reset};
})();
