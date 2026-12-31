// Render the reviewed examples in the same order as the runner, as plain text.
function publicExamples() {
  const table = element("table");
  table.setAttribute("aria-label","공개 예제");
  const head = table.createTHead().insertRow();
  for (const title of ["확인할 내용","입력","출력"]) {
    const th = element("th",title);
    th.scope = "col";
    head.append(th);
  }
  const body = table.createTBody();
  for (const item of lesson.cases) {
    const row = body.insertRow();
    const label = element("th",item.name);
    label.scope = "row";
    row.append(label);
    for (const text of [item.input,item.output]) row.insertCell().textContent = display(text);
  }
  return table;
}

// All exercises use public assigned lessons. Only the editor contents can be restored.
function lessonTab(item, i) {
  const tab = button("", () => {
    if (!active && state !== drafts[i]) switchTo(i);
  });
  tab.append(element("b", item.title), element("span", "", "progress"));
  return tab;
}
function progress() {
  let done = 0;
  Array.from($("lessons").children).forEach((tab, i) => {
    const draft = drafts[i], item = data.lessons[i];
    const record = draft.history[0]?.code === draft.code ? draft.history[0] : null;
    const all = record?.count === item.cases.length;
    if (all) done++;
    const current = state === draft;
    tab.setAttribute("aria-current", String(current));
    tab.classList.toggle("done", all);
    const label = record ? (all ? "✓ " : "") + record.count + "/" + item.cases.length + " 통과" :
      draft.total ? "수정 후 실행 전" : draft.code !== item.starter ? "작성 중" : "시작 전";
    const badge = tab.querySelector(".progress");
    if (badge.textContent !== label) badge.textContent = label;
  });
  const text = "완료 " + done + " / " + drafts.length;
  if ($("completed").textContent !== text) $("completed").textContent = text;
}
function workbookBusy(value) {
  $("backup").disabled = value;
  for (const tab of $("lessons").children) tab.disabled = value;
}

const format = "autograde.python-workbook.v1";
const filename = "Autograde-Python-Workbook.json";
async function lessonIdentity(item) {
  const bytes = new TextEncoder().encode(JSON.stringify(item));
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), value => value.toString(16).padStart(2,"0")).join("");
}
// Hashes bind to the exact public tasks and their order. They do not authenticate
// the code. Prompt students to review it and never run it on import.
function exactFields(obj, keys) {
  return obj && typeof obj === "object" && !Array.isArray(obj) &&
    Object.keys(obj).length === keys.length && keys.every(key => Object.hasOwn(obj,key));
}
function validCode(code) {
  return typeof code === "string" && code.length <= source.maxLength &&
    !unsupportedText.test(code) && !code.includes("\r") && !/[\ud800-\udfff]/u.test(code);
}
async function readWorkbook(file, ids) {
  const invalid = "올바른 풀이 파일이 아닙니다. 이 연습장에서 받은 JSON 파일을 선택하세요.";
  if (file.size > 300000 || !/\.json$/i.test(file.name) || unsupportedText.test(file.name)) throw new Error(invalid);
  let doc;
  try {
    doc = JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer()));
  } catch { throw new Error(invalid); }
  if (!exactFields(doc,["format","lessons"]) || doc.format !== format || !Array.isArray(doc.lessons)) {
    throw new Error(invalid);
  }
  const mismatch = "문제나 조건, 순서가 다릅니다. 풀이를 저장할 때 사용한 연습장을 열어 주세요.";
  if (doc.lessons.length !== ids.length) throw new Error(mismatch);
  return doc.lessons.map((item,i) => {
    if (!exactFields(item,["title","identity","code"]) || !validCode(item.code)) throw new Error(invalid);
    if (item.title !== data.lessons[i].title || item.identity !== ids[i]) throw new Error(mismatch);
    return item.code;
  });
}
$("backup").onclick = async () => {
  if (active) return;
  const snapshot = drafts.map(draft => draft.code);
  const current = drafts.indexOf(state);
  const message = paragraph("연습장 정보를 확인하고 있습니다…");
  message.id = "backupMessage";
  message.setAttribute("role","status");
  const preview = element("div");
  preview.id = "backupPreview";
  const warning = paragraph("공용 PC에서는 다른 사람이 파일을 열 수 있습니다. 개인 저장 장치에 저장하고 다운로드 폴더의 복사본을 정리하세요.");
  warning.className = "privacy";
  const picker = element("input");
  picker.id = "backupFile";
  picker.type = "file";
  picker.accept = ".json";
  picker.hidden = true;
  picker.autocomplete = "off";
  const stillOpen = () => modal.open && message.isConnected && !active;
  let ids, token = 0, restored;
  const ack = button("파일 확인했어요", () => {
    if (!stillOpen() || ack.hidden) return;
    drafts.forEach((draft,i) => { draft.backupCode = snapshot[i]; });
    refreshSave();
    ack.hidden = true;
    tone(message,"ok","파일 확인 완료 · 풀이 파일은 과제 제출용으로 사용할 수 없습니다.");
  });
  ack.id = "backupConfirm";
  ack.hidden = true;
  const save = button("전체 코드 저장", () => {
    if (!stillOpen() || !ids) return;
    token++;
    preview.replaceChildren();
    apply.hidden = true;
    restored = null;
    ack.hidden = true;
    if (!snapshot.every(validCode)) {
      tone(message, "warn", "저장할 수 없는 문자나 긴 코드가 있습니다. 제어 문자를 지우고 문제당 24,000자 이내로 작성하세요.");
      return;
    }
    const lessons = snapshot.map((code,i) => ({title:data.lessons[i].title, identity:ids[i], code}));
    const blob = new Blob([JSON.stringify({format,lessons})], {type:"application/json"});
    const link = document.createElement("a");
    let url;
    try {
      url = URL.createObjectURL(blob);
      pendingURLs.add(url);
      link.href = url;
      link.download = filename;
      link.click();
      ack.hidden = false;
      tone(message, "", "다운로드 폴더에서 " + filename + " 파일을 확인하세요. 취소했다면 다시 저장하세요.");
    } catch {
      tone(message, "warn", "파일을 받지 못했습니다. 브라우저 다운로드 설정을 확인하세요.");
    } finally {
      if (url) setTimeout(() => revokeDownload(url), 1000);
    }
  }, "solid");
  save.id = "backupSave";
  const open = button("풀이 파일 열기", () => picker.click());
  open.id = "backupOpen";
  const apply = button("모든 코드 바꾸기", () => {
    if (!stillOpen() || !restored || apply.hidden) return;
    const codes = restored;
    reset();
    drafts.forEach((draft,i) => { draft.code = draft.backupCode = codes[i]; });
    switchTo(current);
    $("status").textContent = "풀이를 불러왔습니다. 코드를 검토한 뒤 예제를 실행하세요.";
    source.focus();
  }, "solid");
  apply.id = "backupApply";
  apply.hidden = true;
  save.disabled = open.disabled = true;
  picker.onchange = async () => {
    const file = picker.files[0];
    picker.value = "";
    if (!stillOpen() || !file || !ids) return;
    const turn = ++token;
    restored = null;
    ack.hidden = apply.hidden = true;
    preview.replaceChildren();
    tone(message, "", "풀이 파일을 확인하고 있습니다…");
    try {
      const codes = await readWorkbook(file, ids);
      if (!stillOpen() || turn !== token) return;
      restored = codes;
      tone(message, "warn", "아래 코드로 모든 문제의 풀이를 바꾸면 이전 코드, 직접 입력과 실행 기록이 사라집니다. 코드를 확인하세요. 자동으로 실행되지 않습니다.");
      codes.forEach((code,i) => {
        const detail = element("details"), block = element("pre",code || "(빈 코드)");
        const change = code === snapshot[i] ? "같음" : "바뀜";
        block.tabIndex = 0;
        detail.append(element("summary",data.lessons[i].title+" · "+change),block);
        preview.append(detail);
      });
      apply.hidden = false;
    } catch (error) {
      if (stillOpen() && turn === token) tone(message, "warn", error.message + " 현재 풀이는 그대로입니다.");
    }
  };
  show("풀이 보관", [
    paragraph("전체 " + drafts.length + "문제의 코드를 JSON 파일 하나에 담습니다. 같은 연습장에서 이어서 풀 수 있습니다. 직접 입력과 실행 기록은 저장되지 않습니다."),
    warning, save, picker, open, message, ack, preview,
  ], [cancel(),apply]);
  try {
    ids = await Promise.all(data.lessons.map(lessonIdentity));
    if (!stillOpen()) return;
    save.disabled = open.disabled = false;
    message.textContent = "한 문제를 제출하려면 이 창을 닫고 해당 문제의 ‘저장’에서 main.py를 받으세요.";
  } catch {
    if (stillOpen()) tone(message, "warn", "보관 기능을 사용할 수 없습니다. Chrome에서 원본 HTML을 다시 열거나 문제별로 main.py를 저장하세요.");
  }
};

// Explain the visible values only. Do not inspect private tests or assume a
// particular algorithm just from one incorrect output.
function publicHint(item, actual) {
  if (actual.trim() === "-1" && state.code === lesson.starter) {
    return "시작 코드의 return -1은 임시 값입니다. TODO가 있는 함수에서 계산한 결과를 반환하도록 이 줄을 바꾸세요.";
  }
  if (!/^-?\d+(?:\.\d+)?\n?$/.test(actual)) {
    return "정수 하나만 출력하세요. 설명이나 단위를 붙이지 말고 출력한 뒤 줄을 바꾸세요.";
  }
  const scores = item.input.trim().split(/\s+/).map(Number);
  const param = Number(/^(?:THRESHOLD|K) = (\d+)$/m.exec(lesson.starter)?.[1]);
  if (!Number.isSafeInteger(param) || !scores.every(Number.isSafeInteger)) return "";
  const [first, second] = scores, last = scores.at(-1);
  switch (item.name) {
    case "통과와 미통과":
      return "기준은 " + param + "점입니다. " + first + "점은 세고 " + second +
        "점은 건너뜁니다. 통과할 때마다 횟수를 1씩 늘렸는지 확인하세요.";
    case "통과가 없는 경우":
      return "입력은 " + first + "점 한 개뿐이고 " + param + "점에 미치지 못합니다. " +
        (lesson.starter.includes("longest_streak") ?
          "한 번도 통과하지 않았을 때 최장 기록이 0으로 남는지 확인하세요." :
          "통과 횟수를 0으로 시작하고 조건을 만족할 때만 늘리세요.");
    case "기준 점수 포함":
      return "첫 점수는 기준 점수 " + param + "점과 같아 통과합니다. " + second +
        "점은 제외하고 마지막 " + last + "점은 셉니다. 비교 연산자가 같은 값까지 포함하는지 확인하세요.";
    case "하나의 통과 구간":
      return second + "점에서 연속 기록이 시작되어 " + scores[2] + "점까지 이어집니다. 마지막 " +
        last + "점에서 연속 횟수를 0으로 바꿔도 최장 기록은 유지하세요.";
    case "끝에서 더 긴 기록": {
      const stop = scores.findIndex(value => value < param);
      const end = scores.length - stop - 1;
      return scores[stop] + "점에서 연속 기록이 끊깁니다. 앞의 " + stop + "회와 뒤의 " + end +
        "회 중 더 긴 구간을 고르세요. 마지막 점수까지 최장 기록을 갱신했는지 확인하세요.";
    }
    case "높은 점수부터 입력":
      return "점수가 높은 순서입니다. 마지막 " + last + "점을 제외한 상위 " + param +
        "개의 합을 선택한 개수로 나누세요.";
    case "소수점 아래 버리기": {
      const sum = scores.reduce((a,b) => a+b,0);
      return "점수 합계는 " + sum + "입니다. 선택한 " + param + "개 점수의 평균에서 소수점 아래를 버리세요. 정수 나눗셈의 몫을 확인하세요.";
    }
    case "마지막 점수 반영":
      return "마지막 " + last + "점이 첫 점수 " + first + "점보다 높습니다. 전체를 먼저 정렬하고 큰 점수 " +
        param + "개를 고르세요. 같은 점수도 각각 포함합니다.";
    default:
      return "";
  }
}
