// Keep private inputs in the existing editor. The confirmation owns no draft data.
(()=>{
  const get=id=>el("bulk-"+id);
  const panel=get("dialog"), close=get("close").onclick;
  const prompt=content(document.body,"dialog");
  prompt.id="bulk-discard-dialog";
  const body=content(prompt,"div");
  body.className="stack";
  const heading=content(body,"h2","추가 중인 테스트를 버릴까요?");
  heading.id="bulk-discard-heading";
  const note=content(body,"p","아직 과제에 추가하지 않았습니다. 버리면 이 창에서 입력한 내용과 수정한 안내가 사라집니다. 기존 과제는 유지됩니다.");
  note.id="bulk-discard-note";
  prompt.setAttribute("aria-labelledby",heading.id);
  prompt.setAttribute("aria-describedby",note.id);
  const buttons=content(body,"div");
  buttons.className="row";
  const keep=content(buttons,"button","계속 작성");
  keep.id="bulk-keep";
  keep.className="primary";
  const discard=content(buttons,"button","변경 내용 버리기");
  discard.id="bulk-discard";
  discard.className="remove";
  keep.type=discard.type="button";

  // Notes may still be recoverable by restoring an input after clearing it.
  let editedNotes=false;
  get("rows").addEventListener("input",()=>{editedNotes=true;});
  get("open").addEventListener("click",()=>{if(!panel.open)editedNotes=false;},true);
  function pending(){
    return panel.open && (editedNotes || !!get("input").value || get("weight").value!=="10" ||
      get("format").value!=="lines" || !get("lf").checked || get("task").value!==el("task").value);
  }
  function ask(){
    if(!pending())return false;
    if(!prompt.open)prompt.showModal();
    return true;
  }
  // Capture Escape before the original unconditional cancellation handler.
  panel.addEventListener("cancel",event=>{
    if(!ask())return;
    event.preventDefault();
    event.stopImmediatePropagation();
  },true);
  get("close").onclick=()=>{if(!ask())close();};
  keep.onclick=()=>prompt.close();
  discard.onclick=()=>{
    if(!prompt.open)return;
    prompt.close();
    close(); // Abort workers and erase the original batch, including hidden notes.
  };
  window.addEventListener("beforeunload",event=>{
    if(pending()){event.preventDefault();event.returnValue=true;}
  });
  function cleared(){
    if(panel.open)return;
    if(prompt.open)prompt.close();
    editedNotes=false;
    get("weight").value="10";
    get("format").value="lines";
    get("lf").checked=true;
    get("capacity").textContent="";
    get("outdated").hidden=true;
    get("outdated").querySelector("p").textContent="";
    get("task-fix").textContent="배점 안내 수정";
    get("apply").textContent="비공개 테스트 추가";
  }
  panel.addEventListener("close",cleared);
  window.addEventListener("pagehide",cleared);
})();
