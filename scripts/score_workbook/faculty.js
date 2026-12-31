// Course selection stays in memory. Only reviewed, immutable exports enter a handout.
const packKinds = ["count","streak","best"];
const packNames = ["기준 점수 이상 횟수","최장 연속 통과","상위 점수 평균"];
const included = new Set(packKinds);
const numberOf = row => "0" + (packKinds.indexOf(row.kind) + 1);
const rowName = row => row.kind + "-" + row.value;
const packRows = () => payload.rows.filter(row => included.has(row.kind) && selected[row.kind] === row.value);
const zipText = new TextEncoder();
const crcTable = Uint32Array.from({length:256}, (_,i) => {
  for (let k = 0; k < 8; ++k) i = (i & 1) ? 0xedb88320 ^ (i >>> 1) : i >>> 1;
  return i;
});

// Zip32 store only. Entry names are generated from a fixed set of problem identifiers.
// The reviewed private ZIPs remain separate so the existing portal can verify each one.
function bundleFiles(files) {
  const locals = [], directory = [];
  let offset = 0, size = 0;
  const u16 = n => [n & 255,(n >>> 8) & 255];
  const u32 = n => [...u16(n),...u16(n >>> 16)];
  for (const [path,bytes] of files) {
    const name = zipText.encode(path);
    let crc = -1;
    for (const b of bytes) crc = (crc >>> 8) ^ crcTable[(crc ^ b) & 255];
    const fields = [...u16(20),...u16(0x800),...u16(0),...u16(0),...u16(33),
      ...u32(~crc),...u32(bytes.length),...u32(bytes.length),...u16(name.length),...u16(0)];
    const local = new Uint8Array([80,75,3,4,...fields,...name]);
    const item = new Uint8Array([80,75,1,2,20,3,...fields,...u16(0),...u16(0),...u16(0),
      ...u32(0o100600 << 16),...u32(offset),...name]);
    locals.push(local,bytes);
    directory.push(item);
    offset += local.length + bytes.length;
    size += item.length;
  }
  const end = new Uint8Array([80,75,5,6,0,0,0,0,...u16(files.length),...u16(files.length),
    ...u32(size),...u32(offset),0,0]);
  return new Blob([...locals,...directory,end], {type:"application/zip"});
}

function studentFile(rows) {
  const pages = rows.map(row => row.studentJson.slice(1,-1));
  return new Blob([payload.workbook.before,"[",pages.join(","),"]",payload.tail,payload.workbook.footer],
    {type:"text/html;charset=utf-8"});
}

function starterFiles(rows) {
  const files = [];
  for (const row of rows) {
    const dir = numberOf(row) + "-" + rowName(row) + "/";
    files.push([dir + "main.py",zipText.encode(JSON.parse(row.studentJson)[0].starter)],
      [dir + "README.md",zipText.encode(row.publicReadme)]);
  }
  return bundleFiles(files);
}

function instructorFiles(rows) {
  const help = [
    "Autograde · 교수자용 과제 등록 자료",
    "정답과 비공개 테스트가 포함되어 있습니다. 학생에게 보내지 마세요.",
    "",
    "수업 묶음에 포함된 과제",
    ...rows.map(row => JSON.parse(row.studentJson)[0].title + "    Autograde-Python-" + rowName(row) + "-instructor.zip"),
    "",
    "1. 대상 분반에서 과제 관리 → Python 학기 ZIP 가져오기를 엽니다.",
    "2. ‘수업 묶음’ 안내가 있으면 다운로드한 교수자용 ZIP을 통째로 선택합니다. 압축을 풀지 마세요.",
    "3. 제목과 배점을 검토하고 필요한 과제만 선택합니다. 일정을 정한 뒤 비공개 초안으로 저장합니다.",
    "4. 각 초안에서 정답 100점, 예시 오답 60점과 학생 미리보기를 확인한 뒤 공개합니다.",
    "5. 포털에서 문제나 테스트를 바꿨다면 포털에서 갱신한 학생 자료를 사용하세요.",
    "",
    "‘수업 묶음’ 안내가 없는 이전 서버에서는 바깥 ZIP만 풀고 과제 관리 → 이전 과제 가져오기에서 안쪽 ZIP을 하나씩 등록합니다.",
    ""
  ].join("\r\n");
  return bundleFiles([["READ-ME.txt",zipText.encode("\ufeff" + help)],...rows.map(row =>
    ["Autograde-Python-" + rowName(row) + "-instructor.zip",
      Uint8Array.from(atob(row.instructor), c => c.charCodeAt(0))])]);
}

function packSummary() {
  const rows = packRows();
  const amount = rows.length;
  $("pack-count").textContent = amount ? amount + "문제 선택 · 공개 예제 " + (amount*3) + "개" :
    "문제를 한 개 이상 선택하세요.";
  $("pack-list").textContent = amount ? rows.map(row => JSON.parse(row.studentJson)[0].title).join("   /   ") : "";
  $("pack-list").hidden = !amount;
  for (const kind of packKinds) {
    $("value-" + kind).disabled = !included.has(kind);
    $("include-" + kind).closest(".pack-row").classList.toggle("omitted", !included.has(kind));
  }
  $("pack-preview").disabled = !amount;
  paceDownloads();
}

function packClick(action) {
  const rows = packRows();
  if (!rows.length) return;
  const name = "Autograde-Python-" + rows.map(rowName).join("_") + "-";
  try {
    if (action === "preview") {
      const url = URL.createObjectURL(studentFile(rows));
      const link = node("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 120000);
      $("pack-feedback").textContent = "새 탭이 열리지 않으면 학생 실습 HTML을 받아 Chrome으로 여세요.";
      return;
    }
    if (action === "html") download(name+"student.html","text/html;charset=utf-8",studentFile(rows));
    if (action === "starter") download(name+"starter.zip","application/zip",starterFiles(rows));
    if (action === "instructor") download(name+"instructor.zip","application/zip",instructorFiles(rows));
    $("pack-feedback").textContent = action === "instructor" ?
      "수업 묶음을 지원하는 포털에서는 이 ZIP을 그대로 선택하세요. 이전 서버에서는 바깥 ZIP만 풀고 과제별로 가져오세요." :
      "다운로드 목록에서 학생용 파일을 확인하세요. 공용 PC에서는 사용 후 복사본을 정리하세요.";
  } catch {
    $("pack-feedback").textContent = "파일을 만들지 못했습니다. 원본 시연 파일을 다시 열어 주세요.";
  }
}

$("workbook").onclick = () => {
  if (pending) return;
  openDialog("수업 묶음 만들기",$("pack-template").content.cloneNode(true));
  for (const [i, kind] of packKinds.entries()) {
    const row = node("div",null,"pack-row");
    const label = node("label");
    const toggle = node("input");
    toggle.type = "checkbox";
    toggle.id = "include-" + kind;
    toggle.checked = included.has(kind);
    label.append(toggle,node("span",packNames[i]));
    const value = node("select");
    value.id = "value-" + kind;
    value.setAttribute("aria-label",packNames[i] + (kind === "best" ? " 반영 개수" : " 기준 점수"));
    const choices = payload.rows.filter(entry => entry.kind === kind);
    value.replaceChildren(...choices.map(entry => new Option(
      kind === "best" ? "상위 " + entry.value + "개" : entry.value + "점",entry.value,
      false,selected[kind] === entry.value)));
    toggle.onchange = () => {
      if (toggle.checked) included.add(kind);
      else included.delete(kind);
      $("pack-feedback").textContent = "";
      packSummary();
    };
    value.onchange = () => {
      const number = Number(value.value);
      if (!choices.some(entry => entry.value === number)) return;
      selected[kind] = number;
      $("pack-feedback").textContent = "";
      packSummary();
    };
    row.append(label,value);
    $("pack-options").append(row);
  }
  for (const action of ["html","preview","starter","instructor"]) {
    $("pack-" + action).onclick = () => packClick(action);
  }
  packSummary();
  const origin = current.kind;
  $("modal").addEventListener("close",() => {
    if (current.value !== selected[origin]) choose(origin,selected[origin]);
  },{once:true});
};

// The faculty presentation links to exactly the same example as the prebuilt
// worksheet. No arbitrary settings or student input are read from the URL.
if (location.hash === "#class-example") {
  Object.assign(selected, {count:75, streak:80, best:4});
  choose("count");
  $("workbook").click();
}
