// Local instructor work only. No student package, server API or persistent browser store.
function checkDisclosure(d){
  // Match complete, nontrivial examples. Single numbers and fragments such as
  // imports are common in exercise descriptions and do not prove disclosure.
  const lines=(text,code=false)=>text.split(/\r?\n/).map(line=>line.trim())
    .filter(line=>line && (!code || !line.startsWith("#")));
  const block=items=>"\n"+items.join("\n")+"\n";
  const solution=lines(d.solution,true);
  const solutionForms=[block(solution),block(lines(d.solution))];
  const privateInputs=new Set();
  for(const test of d.tests){
    if(test.public)continue;
    const parts=lines(test.input);
    if(parts.length && (parts.length>1 || /\s/.test(parts[0]) || [...parts[0]].length>=8))
      privateInputs.add(block(parts));
  }
  function check(text,field){
    if(!text)return;
    const plain=lines(text);
    const bodies=[block(plain)];
    if(text.includes("#"))bodies.push(block(plain.map(s=>s.replace(/^#\s*/,"")).filter(Boolean)));
    if(solution.length>=2 && bodies.some(body=>solutionForms.some(form=>body.includes(form))))
      throw new Error(field+"에 정답 코드가 들어 있습니다. 공개할 부분을 다시 확인하세요.");
    for(const item of privateInputs){
      if(bodies.some(body=>body.includes(item)))
        throw new Error(field+"에 비공개 입력이 들어 있습니다. 공개할 부분을 다시 확인하세요.");
    }
  }
  check(d.title,"과제명");
  check(d.task,"문제 설명");
  check(d.starter,"시작 코드");
  d.tests.forEach((t,i)=>{
    const label="항목 "+(i+1)+" · ";
    check(t.evaluation,label+"평가 요소");
    check(t.hint,label+"힌트");
    if(t.public){
      check(t.title,label+"제목");
      check(t.input,label+"입력");
      check(t.output,label+"예상 출력");
    }
  });
}

function renderFeedbackReview(d){
  el("feedback-review").open=false;
  const parent=el("feedback-content");
  parent.replaceChildren();
  function add(root,tag,text){
    const node=document.createElement(tag);
    node.textContent=text;
    root.append(node);
    return node;
  }
  add(parent,"p","결과 공개 설정에 따라 표시 범위가 달라집니다. 비공개 테스트의 평가 요소와 실패 시 힌트도 학생에게 보일 수 있습니다.");
  d.tests.forEach((test,i)=>{
    const group=add(parent,"section","");
    add(group,"h3","항목 "+(i+1)+(test.public?" · "+test.title:" · 비공개 테스트"));
    if(test.public){
      add(group,"small","공개 입력 / 예상 출력");
      add(group,"pre",test.input||"(빈 입력)");
      add(group,"pre",test.output||"(빈 출력)");
    }
    add(group,"p","평가 요소 · "+(test.evaluation?.trim() || "미작성"));
    add(group,"p","실패 시 힌트 · "+(test.hint?.trim() || "미작성"));
  });
}

// v1 binary layout: authenticated magic, random 16-byte salt and 12-byte
// nonce, AES-GCM ciphertext including a 128-bit tag. No user-supplied KDF cost.
const localDraft=(()=>{
  const magic=utf8.encode("AGPYDRAFT/1\n");
  const headerSize=magic.length+28, maximum=25*1024*1024;
  const fields=["title","task","starter","solution","negative","expected"];
  const columns=["title","weight","scope","input","inputLF","output","outputLF","evaluation","hint"];
  function requireDraft(value){if(!value)throw new Error("invalid draft");}
  function read(controls){
    return controls.map(c=>c.type==="checkbox"?c.checked:c.value);
  }
  function capture(){
    if(Array.from(el("edit").querySelectorAll("input[type=number]")).some(n=>n.validity.badInput))
      throw new Error("숫자 입력을 마치거나 값을 비운 뒤 저장하세요.");
    return {fields:read(fields.map(el)),tests:rows().map(r=>read(columns.map(k=>field(r,k))))};
  }
  function shape(d){
    const test=el("case").content.firstElementChild;
    function verify(controls,values){
      requireDraft(Array.isArray(values) && values.length===controls.length);
      controls.forEach((c,i)=>{
        const v=values[i];
        if(c.type==="checkbox"){requireDraft(typeof v==="boolean");return;}
        requireDraft(typeof v==="string" && v.length<=(c.maxLength>0?c.maxLength:256));
        if(c.tagName==="SELECT"){requireDraft(["exercise","public","private"].includes(v));return;}
        // Reject silent browser coercion before touching any current form control.
        const probe=c.cloneNode(false);
        probe.value=v;
        requireDraft(probe.value===v);
      });
    }
    requireDraft(d && Object.keys(d).join(",")==="fields,tests" && Array.isArray(d.tests) && d.tests.length<=50);
    verify(fields.map(el),d.fields);
    const controls=columns.map(k=>field(test,k));
    d.tests.forEach(values=>verify(controls,values));
    return d;
  }
  function restore(d){
    shape(d);
    fields.forEach((k,i)=>{el(k).value=d.fields[i];});
    el("cases").replaceChildren();
    d.tests.forEach((values,i)=>{
      const row=addRow({input:"",output:""},i===0);
      columns.forEach((k,j)=>{
        const box=field(row,k);
        if(box.type==="checkbox")box.checked=values[j];
        else box.value=values[j];
      });
    });
    selected=el("preset").value="";
    step("problem");
    dirty=false;
    resetApproval();
  }
  async function key(password,header){
    const base=await crypto.subtle.importKey("raw",utf8.encode(password),"PBKDF2",false,["deriveKey"]);
    return crypto.subtle.deriveKey({
      name:"PBKDF2",hash:"SHA-256",iterations:600000,salt:header.subarray(magic.length,magic.length+16)
    },base,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
  }
  const params=h=>({name:"AES-GCM",iv:h.subarray(headerSize-12),additionalData:h,tagLength:128});
  function validHeader(raw){
    return raw.length>headerSize+16 && raw.length<=maximum && magic.every((value,i)=>raw[i]===value);
  }
  async function seal(d,password){
    const header=new Uint8Array(headerSize);
    header.set(magic);
    crypto.getRandomValues(header.subarray(magic.length));
    const source=utf8.encode(JSON.stringify(shape(d)));
    requireDraft(source.length+headerSize+16<=maximum);
    try{
      const data=await crypto.subtle.encrypt(params(header),await key(password,header),source);
      return new Blob([header,data],{type:"application/octet-stream"});
    }finally{source.fill(0);}
  }
  async function unlock(raw,password){
    requireDraft(validHeader(raw));
    const header=raw.subarray(0,headerSize);
    const bytes=new Uint8Array(await crypto.subtle.decrypt(params(header),await key(password,header),raw.subarray(headerSize)));
    try{
      const text=new TextDecoder("utf-8",{fatal:true}).decode(bytes);
      const d=shape(JSON.parse(text));
      requireDraft(JSON.stringify(d)===text);
      return d;
    }finally{bytes.fill(0);}
  }
  return {capture,restore,seal,unlock,maximum,validHeader};
})();

let draftGeneration=0, pendingSave=null, draftSession=null;
function draftStatus(status,message){
  el("draft-state").dataset.status=status;
  el("draft-state").textContent=message;
  el("draft-verify").hidden=status!=="pending";
}
function closeDraftDialog(){
  draftSession=null;
  el("draft-password").value=el("draft-repeat").value="";
  el("draft-error").textContent="";
  el("draft-submit").disabled=false;
  if(el("draft-dialog").open)el("draft-dialog").close();
}
function resetDraftStatus(){
  draftGeneration++;
  pendingSave=null;
  closeDraftDialog();
  draftStatus(dirty?"dirty":"clean",dirty?"저장하지 않은 변경 사항":"미완성 과제도 암호로 보호해 저장할 수 있습니다.");
}
function requestInstructorSave(blob,name){
  // Starting a browser download is not proof of a completed write.
  saveFile(blob,name);
  el("saved").textContent="";
  ++draftGeneration;
  pendingSave={blob,name};
  draftStatus("pending",name.endsWith(".zip")?"교수자 ZIP 저장 요청 · 받은 파일을 확인하세요.":"작업본 저장 요청 · 받은 파일을 확인하세요.");
}
function installDraftActions(){
  const dialog=el("draft-dialog");
  const password=el("draft-password"), repeat=el("draft-repeat"), submit=el("draft-submit");
  const issue=el("fileIssue");
  function begin(raw){
    if(!globalThis.crypto?.subtle){
      issue.textContent="작업본 암호화가 지원되지 않습니다. Chrome에서 원본 편집기를 다시 여세요.";
      return;
    }
    closeDraftDialog();
    draftSession={raw,token:++draftGeneration};
    issue.textContent="";
    el("draft-heading").textContent=raw?"작업본 열기":"작업본 저장";
    el("draft-guide").textContent=raw?"저장할 때 사용한 작업본 암호를 입력하세요. 복원 후에는 공개 범위를 다시 확인합니다.":
      "완성하지 않은 내용도 .agdraft 파일로 저장합니다. 다음에 작업본 열기로 이어서 작성하세요. 수업 계정과 다른 12~128자의 암호를 정하세요.";
    el("draft-repeat-label").hidden=!!raw;
    submit.textContent=raw?"작업본 열기":"암호화해 저장";
    dialog.showModal();
    password.focus();
  }
  el("draft-save").onclick=()=>begin(null);
  el("draft-cancel").onclick=closeDraftDialog;
  dialog.oncancel=closeDraftDialog;
  dialog.onkeydown=event=>{
    if(event.key==="Enter" && (event.target===password||event.target===repeat) && !event.isComposing){
      event.preventDefault();
      if(event.target===password && !draftSession.raw)repeat.focus();
      else submit.click();
    }
  };
  el("draft-open").onclick=()=>el("draft-file").click();
  el("draft-file").onchange=async event=>{
    const file=event.target.files[0];
    event.target.value="";
    if(!file)return;
    const token=++draftGeneration;
    try{
      if(!file.size||file.size>localDraft.maximum)throw new Error();
      const raw=new Uint8Array(await file.arrayBuffer());
      if(!localDraft.validHeader(raw))throw new Error();
      if(token===draftGeneration)begin(raw);
    }catch{
      if(token===draftGeneration)issue.textContent="이 편집기로 저장한 .agdraft 작업본을 선택하세요. 현재 작업은 유지됩니다.";
    }
  };
  submit.onclick=async()=>{
    const op=draftSession;
    if(!op || submit.disabled)return;
    const secret=password.value;
    const warn=text=>{
      el("draft-error").textContent=text;
      submit.disabled=false;
      password.focus();
    };
    if(secret.length<12||secret.length>128||!secret.trim()||/[\uD800-\uDFFF]/u.test(secret))
      return warn("작업본 암호는 12~128자로 입력하세요.");
    if(!op.raw && secret!==repeat.value)return warn("두 암호가 다릅니다. 다시 확인하세요.");
    const active=()=>draftSession===op && op.token===draftGeneration;
    password.value=repeat.value="";
    submit.disabled=true;
    el("draft-error").textContent="";
    try{
      if(op.raw){
        const d=await localDraft.unlock(op.raw,secret);
        if(!active())return;
        closeDraftDialog();
        if(!discard())return;
        localDraft.restore(d);
        draftStatus("clean","작업본을 열었습니다. 편집 후 공개 범위를 다시 확인하세요.");
      }else{
        const blob=await localDraft.seal(localDraft.capture(),secret);
        if(!active())return;
        requestInstructorSave(blob,"Autograde-Instructor-"+crypto.randomUUID().slice(0,8)+".agdraft");
        closeDraftDialog();
      }
    }catch(error){
      if(active())warn(op.raw?"암호가 다르거나 파일이 손상되었습니다. 현재 작업은 유지됩니다.":
        error.message.startsWith("숫자 입력")?error.message:"저장할 수 없습니다. 입력 분량과 다운로드 설정을 확인하세요.");
    }
  };
  el("draft-verify").onclick=()=>{
    el("draft-proof-file").accept=pendingSave?.name.endsWith(".zip")?".zip":".agdraft";
    el("draft-proof-file").click();
  };
  el("draft-proof-file").onchange=async event=>{
    const file=event.target.files[0], save=pendingSave;
    event.target.value="";
    if(!file||!save)return;
    const token=++draftGeneration;
    try{
      if(file.size!==save.blob.size)throw new Error();
      const [received,requested]=await Promise.all([file.arrayBuffer(),save.blob.arrayBuffer()]);
      const actual=new Uint8Array(received);
      if(!new Uint8Array(requested).every((n,i)=>n===actual[i]))throw new Error();
      if(token!==draftGeneration||save!==pendingSave)return;
      pendingSave=null;
      dirty=false;
      draftStatus("verified","저장 파일 확인 완료 · 현재 내용과 일치합니다.");
      el("saved").textContent="";
    }catch{
      if(token===draftGeneration)draftStatus("pending","파일이 일치하지 않습니다. 방금 받은 "+save.name+"을 선택하세요.");
    }
  };
}
