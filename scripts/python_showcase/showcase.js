"use strict";
const $ = id => document.getElementById(id);
const options = ["first","second","faculty"];
const panels = Array.from($("caption").querySelectorAll("div"));
const pictures = Array.from($("zoom").querySelectorAll("img"));
let active = 0;
function select(i) {
  active = i;
  options.forEach((key,j) => {
    $(key).setAttribute("aria-pressed", String(i === j));
    panels[j].hidden = pictures[j].hidden = i !== j;
  });
}
options.forEach((id,i) => $(id).onclick = () => select(i));
$("story").onclick = () => {
  select(0);
  $("title").focus({preventScroll:true});
  $("records").scrollIntoView();
};
$("zoom").onclick = () => {
  const img = $("full").querySelector("img");
  img.src = pictures[active].src;
  img.alt = pictures[active].alt;
  $("full").showModal();
  img.parentNode.scrollLeft = 0;
};
$("close").onclick = () => $("full").close();
$("flip").onclick = () => {
  const joined = $("sequence").classList.toggle("joined");
  $("boundary").textContent = joined ? "70" : "69";
  $("why").textContent = joined ? "기준과 같은 70점도 통과해요. 두 구간이 연결돼서 최장 기록은 6회입니다." :
    "세 번째 점수에서 끊겨요. 앞의 2회와 뒤의 3회 중 더 긴 기록은 3회입니다.";
  $("flip").textContent = joined ? "처음 69점으로 되돌리기" : "69점을 70점으로 바꾸기";
};
let ready = false;
let html = null;
async function student() {
  if (html) return html;
  const compressed = Uint8Array.from(atob($("lesson").textContent), c => c.charCodeAt(0));
  const stream = new Blob([compressed]).stream().pipeThrough(new DecompressionStream("gzip"));
  const bytes = await new Response(stream).arrayBuffer();
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const actual = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2,"0")).join("");
  if (actual !== "@@SHA@@") throw new Error();
  html = new TextDecoder("utf-8",{fatal:true}).decode(bytes);
  return html;
}
function action(id, fn) {
  $(id).onclick = async () => {
    const button = $(id);
    button.disabled = true;
    $("notice").textContent = "";
    try { await fn(); }
    catch {
      $("notice").textContent = "실습 파일을 열 수 없습니다. 원본 파일을 다시 받아 데스크톱 Chrome에서 열어 주세요.";
      $("notice").scrollIntoView();
    } finally { button.disabled = false; }
  };
}
action("download", async () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([await student()], {type:"text/html;charset=utf-8"}));
  a.download = "Autograde-Python-Streak.html";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
});
let position = 0;
action("launch", async () => {
  if (!ready) {
    $("sandbox").srcdoc = await student();
    ready = true;
    $("launch").textContent = "실습 이어서 하기 →";
    $("hint").textContent = "실습 내용은 이 창에 남아 있습니다. 공용 PC에서는 실습을 지운 뒤 창을 닫으세요.";
  }
  position = window.scrollY;
  $("intro").hidden = true;
  $("lab").hidden = false;
  $("leave").focus();
});
function leave() {
  $("lab").hidden = true;
  $("intro").hidden = false;
  $("launch").focus({preventScroll:true});
  window.scrollTo(0,position);
}
$("leave").onclick = leave;
$("reset").onclick = () => $("ask").showModal();
$("cancel").onclick = () => $("ask").close();
$("confirm-reset").onclick = () => {
  $("ask").close();
  const blank = $("sandbox").cloneNode(false);
  blank.removeAttribute("srcdoc");
  $("sandbox").replaceWith(blank);
  ready = false;
  $("hint").textContent = "이 창의 실습을 지웠습니다. 다운로드한 파일은 별도로 정리하세요.";
  $("launch").textContent = "학생 실습 시작하기 →";
  leave();
};
