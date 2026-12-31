"use strict";
(() => {
const $ = id => document.getElementById(id);
const put = (id, text) => { $(id).textContent = text; };
const data = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob($("packet").content.textContent), c=>c.charCodeAt(0))));
/* MODEL */
const groups = {
  all: () => true,
  different: differs,
  notice: c => c.direct_notice === false && c.status === "present",
  installed: c => !["optional_absent","missing"].includes(c.status),
  python: c => c.ecosystem === "python", npm: c => c.ecosystem === "npm",
  optional: c => c.status === "optional_absent"
};
const size = 10, nav = $("packages").querySelector("nav");
let report, page = 0, generation = 0;
function row(c) {
  const tr = document.createElement("tr");
  tr.setAttribute("role","row");
  tr.dataset.kind = differs(c) ? "difference" : c.status;
  function field(name,value,extra) {
    const td = document.createElement("td");
    td.setAttribute("role","cell");
    td.dataset.label = name;
    td.textContent = value;
    if (extra) {
      const sub = document.createElement("small");
      sub.textContent = extra;
      td.append(sub);
    }
    tr.append(td);
  }
  const notice = c.direct_notice == null ? "해당 없음" :
    c.status !== "present" ? "설치 확인 전" : c.direct_notice ? "확인" : "미확인";
  field("패키지",c.status === "unexpected" ? "추가 패키지 " + c.name.split("-").pop() : c.name,
        c.ecosystem === "python" ? "Python" : "웹 · npm");
  field("버전",c.version || "기준 없음");
  field("대조 결과",labels[c.status],advice[c.status]);
  field("직접 고지",notice);
  return tr;
}
function show(printing=false) {
  if (!report) return;
  const term = $("query").value.toLowerCase().trim(), filter = $("filter");
  const rows = report.rows.filter(c=>groups[filter.value](c) &&
    (!term || c.name.toLowerCase().includes(term) || c.version.toLowerCase().includes(term)));
  const total = rows.length, offset = printing ? 0 : page*size;
  const end = printing ? total : Math.min(total,offset + size);
  $("rows").replaceChildren(...rows.slice(offset,end).map(row));
  $("rows").closest("table").hidden = !total;
  $("empty").hidden = total > 0;
  put("count",filter.selectedOptions[0].text + (term ? " · “" + term + "”" : "") +
      "  " + total + "개" + (total > size && !printing ? "  ·  " + (1+offset) + "–" + end + "번째" : ""));
  nav.hidden = printing || total <= size;
  put("counter",(1+page) + " / " + Math.ceil(total/size));
  $("prev").disabled = !page;
  $("next").disabled = end >= total;
}
function reset(filter="all") {
  $("filter").value = filter;
  $("query").value = "";
  page = 0;
  show();
}
function present(parsed) {
  report = parsed;
  const count = test => report.rows.filter(test).length;
  const bad = count(differs), notices = count(groups.notice);
  const [edition,os,arch] = report.profile.split("-");
  const state = bad ? "difference" : report.type === "both" ? "matched" : "single";
  $("result").dataset.state = state;
  put("profile",(edition === "google" ? "Google 연동판" : "표준판") + " · " +
    (os === "macos" ? "Mac · Apple Silicon" : "Ubuntu · " + arch.toUpperCase()));
  put("verdict",bad ? "설치 차이 " + bad + "건" :
    {both:"점검 요약과 설치 명세가 일치합니다",review:"점검 요약에 설치 차이가 없습니다",cdx:"설치 명세가 배포 기준에 맞습니다"}[report.type]);
  put("stamp",report.date ? "점검 시각 · " + new Date(report.date).toLocaleString("ko-KR",{timeZoneName:"short"}) +
      "  (" + report.date + ")" : "설치 명세에는 점검 시각이 없습니다.");
  put("notes",bad ? "설치 차이가 있어 이번 점검에서는 설치 명세를 만들지 않았습니다." :
      {both:"두 파일의 판·기종과 패키지 내역을 대조했습니다. 같은 서버에서 만든 파일인지도 확인하세요.",
       review:"요약만 확인했습니다. 설치 명세도 대조하려면 두 파일을 함께 선택하세요.",
       cdx:"명세만 확인했습니다. 점검 시각과 상세 결과를 보려면 요약도 함께 선택하세요."}[report.type]);
  put("action",bad ? "아래 항목을 확인하고 조치한 뒤 새 폴더에 점검 결과를 저장하세요." :
      "채점기·IDE와 실제 접속은 별도 점검이 필요합니다.");
  put("good",count(c=>c.status === "present"));
  put("bad",bad);
  put("tools",count(c=>c.status === "tool"));
  put("absent",count(groups.optional));
  put("notice",notices ? "설치된 패키지 중 " + notices + "개는 직접 고지를 확인하지 못했습니다. 배포 전 원문을 확인하세요." : "");
  $("notice").hidden = !notices;
  $("guide").open = false;
  $("begin").hidden = true;
  $("result").hidden = false;
  reset(bad ? "different" : "all");
  $("verdict").focus();
}
function clear() {
  generation++;
  report = null;
  $("begin").hidden = false;
  $("result").hidden = true;
  $("result").removeAttribute("data-state");
  $("rows").replaceChildren();
  $("files").value = "";
  $("error").hidden = true;
  for (const key of ["state","error","copied","verdict","profile","stamp","notes","action","good","bad",
                     "tools","absent","notice","count","counter"]) put(key,"");
  reset();
}
$("files").onchange = async event => {
  const files = Array.from(event.target.files);
  clear();
  const revision = generation;
  put("state","파일을 확인하고 있습니다.");
  try {
    check(files.length > 0 && files.length <= 2,"read");
    const parsed = combine(await Promise.all(files.map(parse)));
    if (revision !== generation) return;
    put("state","");
    present(parsed);
  } catch (e) {
    if (revision !== generation) return;
    clear();
    $("error").hidden = false;
    put("error",Object.hasOwn(issue,e.message) ? issue[e.message] : issue.format);
    $("open").focus();
  }
};
$("again").onclick = $("open").onclick = () => { clear(); $("open").focus(); $("files").click(); };
$("clear").onclick = () => { clear(); $("open").focus(); put("state","화면에서 지웠습니다. 원본 파일은 그대로 남습니다."); };
$("query").oninput = $("filter").onchange = () => { page = 0; show(); };
$("reset").onclick = () => { reset(); $("query").focus(); };
for (const [id,step] of [["prev",-1],["next",1]]) {
  $(id).onclick = () => { page += step; show(); $("packagesTitle").focus(); };
}
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("command").textContent);
    put("copied","명령을 복사했습니다.");
  } catch {
    const range = document.createRange();
    range.selectNodeContents($("command"));
    const selection = getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    put("copied","선택된 명령을 직접 복사하세요.");
  }
};
$("print").onclick = () => window.print();
window.addEventListener("beforeprint",()=>show(true));
window.addEventListener("afterprint",()=>show());
window.addEventListener("pageshow",event=>{ if (event.persisted) clear(); });
put("version",data.release);
put("digest",data.tool);
clear();
$("open").disabled = false;
})();
