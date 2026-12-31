// Professor-only rehearsal. The frame uses the existing checked interpreter.
// Nothing is sent to a separate tab, URL, browser store, clipboard or server.
const room = el("own-room");
const exitRoom = el("own-exit");
let roomSource = null;

function headingMismatch(draft) {
  const match = draft.task.match(/^(?:\s*\n)*[ \t]{0,3}#[ \t]+([^\n]+)/);
  if (!match || !draft.title.trim() || match[1].trim().normalize() === draft.title.trim().normalize()) return "";
  return match[1];
}
function workshopTitle(draft) {
  const old = headingMismatch(draft);
  el("align-title").hidden = !old;
  el("title-issue").hidden = !old;
  if (!old) return;
  el("title-issue").textContent = "문제 설명의 첫 제목이 ‘" + old.trim() + "’입니다. 학생에게 같은 제목을 보여 주려면 아래에서 맞추세요.";
}
el("align-title").onclick = () => {
  const draft = current(), old = headingMismatch(draft), input = el("task");
  if (!old) return;
  const start = draft.task.indexOf(old);
  if (draft.task.length - old.length + draft.title.trim().length > input.maxLength) {
    el("title-issue").textContent = "문제 설명의 최대 길이를 넘습니다. 내용을 줄인 뒤 다시 시도하세요.";
    input.focus();
    return;
  }
  input.setRangeText(draft.title.trim(),start,start + old.length,"select");
  input.dispatchEvent(new Event("input",{bubbles:true}));
  input.focus();
};

function workshopReady() {
  return !correction && !!checked && snapshotMatches(checked) && reviewed === checked && !checking;
}
function syncWorkshop() {
  const valid = !correction && !!checked && snapshotMatches(checked) && !checking;
  const reviewedNow = valid && reviewed === checked;
  const approved = el("approve");
  if (!reviewedNow) approved.checked = false;
  approved.disabled = !reviewedNow;
  el("download").disabled = !reviewedNow || !approved.checked;
  el("try-lesson").hidden = el("studio-try").hidden = !valid;
  el("publish-step").textContent = correction ? "먼저 입력 내용을 수정하세요." :
    !valid ? "1. 모의 채점에서 세 코드를 실행하세요. 미완성 과제는 위의 작업본 저장으로 보관할 수 있습니다." :
    !reviewedNow ? "2. 학생용 문제 미리보기에서 학생이 읽을 문제와 공개 예제를 확인하세요." :
    !approved.checked ? "3. 공개 범위를 확인한 뒤 아래 확인란을 선택하세요." :
    "현재 버전 확인 완료 · 교수자용과 학생용 파일을 구분해 받으세요.";
  if (roomSource && (!valid || roomSource !== checked)) destroyRoom();
}
function destroyRoom() {
  roomSource = null;
  if (exitRoom.open) exitRoom.close();
  el("room-host").replaceChildren();
  if (room.open) room.close();
  document.documentElement.classList.remove("in-room");
}
function askToLeave() {
  if (room.open && !exitRoom.open) exitRoom.showModal();
}
function launchRoom() {
  const source = checked;
  if (!source || roomSource || checking || correction || !snapshotMatches(source)) return;
  if (studio.open) studio.close();
  // Use the exact snapshot and the public-example flags used by the editor.
  // Only a JSON data island changes. Author text is never executable markup.
  const {title,task,starter,negative,solution,tests} = source.draft;
  const {worker,bridge,assets,notices,version,pyodide} = data;
  const bundle = {worker,bridge,assets,notices,version,pyodide,featured:true,
    assigned:{title,description:task,starter,negative,solution,tests}};
  const [head,tail] = @@ROOM@@;
  const raw = JSON.stringify(bundle).replaceAll("<","\\u003c").replaceAll(">","\\u003e").replaceAll("&","\\u0026");
  const frame = document.createElement("iframe");
  frame.id = "lesson-frame";
  frame.title = "내 과제 모의 제출";
  frame.setAttribute("sandbox","allow-scripts");
  frame.srcdoc = head + raw + tail;
  roomSource = source;
  el("room-host").replaceChildren(frame);
  document.documentElement.classList.add("in-room");
  room.showModal();
  frame.focus();
}
el("studio-try").onclick = el("try-lesson").onclick = launchRoom;
el("room-back").onclick = askToLeave;
room.addEventListener("cancel",event=>{ event.preventDefault(); askToLeave(); });
el("room-keep").onclick = () => exitRoom.close();
el("room-leave").onclick = () => {
  destroyRoom();
  el("preview").focus();
};
window.addEventListener("pagehide",destroyRoom);
