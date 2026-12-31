(() => {
  "use strict";
  const find = selector => document.querySelector(selector);
  const panels = ["before", "after"];
  const labels = {before:"복원 전", after:"복원 후"};
  const totals = new Map();
  const result = find("#result"), clear = find("#clear"), printButton = find("#print");
  let worker, busy;
  const guide = {
    policies:"같은 시점의 ‘최신 제출’ 한 개와 ‘공개 최고점’ 한 개를 함께 선택하세요.",
    scope:"같은 분반·과제·명단에서 성적 변경을 멈춘 뒤 받은 두 파일인지 확인하세요.",
    inventory:"파일 목록을 확인할 수 없습니다. 현재 버전의 포털에서 받은 원본을 선택하세요.",
    unsupported:"이 브라우저에서 ZIP을 읽을 수 없습니다. 최신 Chrome에서 원본 HTML을 열어 주세요.",
    limits:"파일 크기나 항목 수가 한도를 넘었습니다. 두 시점의 과제 범위를 동일하게 줄여 다시 받으세요.",
    manifest:"정산 기록을 읽을 수 없습니다. 전체 학생 제출물 ZIP 원본을 선택하세요.",
    grades:"점수표와 정산 기록이 다릅니다. 파일을 따로 보관하고 담당자에게 확인을 요청하세요.",
    source:"제출 파일과 기록이 다릅니다. 원본 ZIP을 보관하고 복원 담당자에게 알려 주세요.",
    missing:"기록된 제출 파일이 없습니다. 전체 학생 제출물 ZIP을 다시 받아 확인하세요.",
    pair:"ZIP 안의 점수표를 확인할 수 없습니다. 원본을 다시 받으세요.",
    archive:"정산 ZIP을 읽을 수 없습니다. 압축을 풀거나 다시 묶지 않은 원본을 선택하세요.",
    read:"파일을 열지 못했습니다. PC에서 읽을 수 있는 원본 ZIP 두 개를 다시 선택하세요."
  };
  const outcomes = {
    scope:["비교 범위가 다릅니다", "분반, 과제 버전, 학생 명단과 수강 상태가 같은지 확인하세요."],
    changed:["정산 내용이 달라졌습니다", "두 ZIP의 점수표와 제출 이력을 확인하세요. 점수가 같아도 접수 정보나 코드가 다를 수 있습니다."],
    reused:["두 시점을 구분할 수 없습니다", "같은 ZIP 또는 같은 생성 시각이 감지됐습니다. 복원 후 새로 받은 두 파일을 선택하세요."],
    reversed:["복원 후의 생성 시각이 더 이릅니다", "두 폴더의 순서와 서버 시계를 확인하고 복원 후 파일을 다시 받으세요."]
  };
  function show(reason, status, title, message) {
    result.dataset.status = status;
    result.dataset.reason = reason;
    find("#summary").textContent = title;
    find("#next").textContent = message;
    printButton.disabled = totals.size !== 2;
    const box = find("#totals");
    box.replaceChildren();
    for (const slot of panels) {
      const c = totals.get(slot);
      if (!c) continue;
      const group = document.createElement("div");
      const heading = document.createElement("strong");
      heading.textContent = labels[slot] + " · " + c.students + "명 · 과제 " + c.assignments + "개";
      const info = document.createElement("p");
      info.textContent = "최신 제출 " + c.latest + "건 · 공개 최고점 " + c.best + "건";
      group.append(heading, info);
      box.append(group);
    }
    box.hidden = !totals.size;
  }
  function finish(reason) {
    if (reason === "waiting") {
      const other = totals.has("before") ? "복원 후" : "복원 전";
      show(reason, "waiting", other + " 정산 ZIP을 선택하세요", "두 파일을 함께 선택하면 대조를 시작합니다.");
    } else if (reason !== "matched") {
      show(reason, "warning", ...outcomes[reason]);
    } else {
      const c = totals.get("before");
      if (!c.students || !c.assignments || !c.latest || !c.best) {
        show(reason, "warning", "비교할 제출물이 부족합니다", "제출과 점수 공개가 끝난 과제를 포함해 다시 확인하세요.");
      } else if (c.empty) {
        show(reason, "warning", "내용은 일치하지만 빈 제출물이 있습니다", "접수 이력에서 실제 제출 파일이 없는 학생을 확인하세요.");
      } else if (c.review || c.unsettled) {
        show(reason, "warning", "내용은 일치하지만 점검할 항목이 있습니다", "과제별 상세 화면에서 미확정 점수와 점검 필요 항목을 확인하세요.");
      } else {
        show(reason, "pass", "두 시점의 정산 내용이 일치합니다", "다음으로 복원 서버의 제출 이력, 보고서, 시험 점수와 접근 권한을 확인하세요.");
      }
    }
  }
  function lock(slot) {
    busy = slot;
    for (const button of document.querySelectorAll(".drop")) button.disabled = !!busy;
    clear.disabled = !busy && !totals.size && !find(".pair.invalid");
  }
  function mark(slot, state, text) {
    const panel = find("#" + slot);
    panel.className = "pair " + state;
    panel.querySelector(".note").textContent = text;
    panel.querySelector("input").value = "";
  }
  function reset(failed=false) {
    if (worker) worker.terminate();
    worker = null;
    totals.clear();
    for (const slot of panels) mark(slot, "", "최신 제출 1개 · 공개 최고점 1개");
    lock(null);
    if (failed) show("read", "warning", "검사를 중단하고 입력을 지웠습니다", guide.unsupported);
    else show("waiting", "waiting", "정산 파일 선택 대기", "각 칸에 ZIP 두 개를 함께 끌어 놓을 수도 있습니다.");
  }
  function start() {
    const url = URL.createObjectURL(new Blob(["(", analysisWorker.toString(), ")();"], {type:"text/javascript"}));
    try {
      const current = new Worker(url);
      current.onerror = current.onmessageerror = () => { if (worker === current) reset(true); };
      current.onmessage = ({data}) => {
        const {slot, phase} = data;
        if (worker !== current || slot !== busy) return;
        if (phase === "progress") {
          mark(slot, "", "검사 중 · " + data.done + " / 2");
          return;
        }
        if (phase === "result") {
          totals.set(slot, data.counts);
          mark(slot, "ready", "두 파일 확인 완료 · 다시 선택 가능");
          finish(data.status);
        } else {
          const message = guide[data.reason] || guide.read;
          mark(slot, "invalid", message);
          show(data.reason, "warning", labels[slot] + " 파일을 다시 확인하세요", message);
        }
        lock(null);
      };
      return current;
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  function select(slot, files) {
    if (busy || !files.length) return;
    totals.delete(slot);
    mark(slot, "", "두 파일을 확인하고 있습니다.");
    lock(slot);
    show("reading", "waiting", labels[slot] + " 파일 검사 중", "중단하려면 전체 지우기를 누르세요.");
    try {
      if (!worker) worker = start();
      worker.postMessage({slot, files:files.length === 2 ? files : []});
    } catch {
      reset(true);
    }
  }
  for (const slot of panels) {
    const panel = find("#" + slot);
    const input = panel.querySelector("input");
    panel.querySelector(".drop").onclick = () => input.click();
    input.onchange = () => {
      const files = Array.from(input.files);
      input.value = "";
      select(slot, files);
    };
    panel.ondragover = event => {
      event.preventDefault();
      if (!busy) panel.classList.add("drag");
    };
    panel.ondragleave = () => panel.classList.remove("drag");
    panel.ondrop = event => {
      event.preventDefault();
      panel.classList.remove("drag");
      select(slot, Array.from(event.dataTransfer.files));
    };
  }
  for (const event of ["dragover", "drop"]) window.addEventListener(event, e => e.preventDefault());
  printButton.onclick = () => window.print();
  clear.onclick = () => { reset(); find("#before .drop").focus(); };
  window.addEventListener("pagehide", () => reset());
  reset();
  find("#startup").hidden = true;
  find("#app").hidden = false;
})();
