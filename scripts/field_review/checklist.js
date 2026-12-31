// Each diagnostic result starts a new review, even if its JSON matches the previous one.
  const windowMs = 5 * 60 * 1000;
  let boxes = [], stamp = null, expired = false, previousEdition = null;
  let reviewRead = 0, timer = null;

  function arrangeChecks() {
    if (previousEdition !== edition) forgetReference();
    previousEdition = edition;
    const tasks = $("tasks"), rows = [...tasks.querySelectorAll("label")];
    boxes = [...tasks.querySelectorAll("input")];
    const pair = make("div"), head = make("div");
    pair.id = "readinessPair";
    head.className = "line";
    const begin = make("button", "5분 점검 시작");
    begin.type = "button";
    begin.id = "beginWindow";
    begin.className = "secondary";
    const text = make("span");
    text.id = "windowText";
    text.setAttribute("role", "timer");
    const detail = make("p", "마지막으로 아래 두 항목을 확인하세요. 시작을 누른 뒤 관리자가 새 점검을 실행하고 담당 교수자가 수업 개요를 새로고침합니다. 5분 안에 결과를 대조하고 인쇄하세요.");
    detail.id = "windowNote";
    begin.setAttribute("aria-describedby", detail.id);
    head.append(begin, text);
    pair.append(head, detail, ...rows.slice(-2));
    tasks.append(pair);
    begin.onclick = () => {
      if (!connected()) return;
      invalidate(false);
      stamp = {wall: Date.now(), tick: performance.now()};
      timer = setInterval(tick, 1000);
      progress();
      boxes.at(-2).focus();
    };
  }

  function connected() {
    return scope === "live" && result?.ok && result.routes === "passed" && result.edition === edition;
  }

  function invalidate(stale) {
    clearInterval(timer);
    timer = stamp = null;
    expired = stale;
    for (const el of boxes.slice(-2)) el.checked = false;
  }

  function remaining() {
    if (!stamp) return 0;
    const elapsed = Date.now() - stamp.wall, delta = performance.now() - stamp.tick;
    return elapsed < 0 || delta < 0 ? 0 : Math.max(0, windowMs - Math.max(elapsed, delta));
  }

  function tick() {
    const left = remaining();
    if (stamp && left <= 0) {
      invalidate(true);
      progress();
      return;
    }
    const seconds = Math.ceil(left / 1000);
    const time = Math.floor(seconds / 60) + "분 " + (seconds % 60) + "초 남음";
    set("windowText", stamp ? "점검 중 · " + time :
      expired ? "5분 만료 · 두 항목을 다시 확인하세요." : "점검 시작 전", expired ? "issue" : "");
  }

  function progress() {
    const ok = connected();
    if (!ok) {
      invalidate(false);
      for (const el of boxes) el.checked = false;
    } else if (stamp && remaining() <= 0) invalidate(true);
    const total = boxes.length;
    for (const el of boxes) el.disabled = !ok;
    const admin = boxes.at(-2), teacher = boxes.at(-1);
    admin.disabled = !stamp;
    if (admin.disabled) admin.checked = false;
    teacher.disabled = !admin.checked;
    if (teacher.disabled) teacher.checked = false;
    $("beginWindow").disabled = !ok;
    set("beginWindow", stamp ? "5분 점검 다시 시작" : "5분 점검 시작");
    tick();

    const done = boxes.filter(x => x.checked).length;
    const complete = ok && done === total && !!stamp;
    $("saveReview").disabled = !ok;
    const hint = ok ? "현재 입력한 결과에 대해서만 기록합니다. 다른 결과를 입력하거나 범위를 바꾸기 전에 필요한 기록을 저장하세요." :
      "수업 검수를 시작하려면 ‘파일과 접속’에서 내부와 HTTPS 경로를 모두 확인하세요.";
    set("taskHint", hint);
    set("count", done + " / " + total + "건", complete ? "good" : "");
    set("remaining", !ok ? "접속 확인 대기" : complete ? "현장 확인 완료" : "남은 항목 " + (total - done) + "건");
    if (!ok) {
      set("verdict", "설치 파일과 접속 경로를 모두 통과해야 현장 점검을 마칠 수 있습니다.");
    } else if (expired) {
      set("verdict", "관리자와 담당 교수자의 확인 시간이 지났습니다. 5분 점검을 다시 시작하세요.", "issue");
    } else if (!complete) {
      set("verdict", "접속 경로 통과 · 남은 " + (total - done) + "건을 확인하세요.");
    } else {
      set("verdict", names[edition] + " · 현장 점검 항목을 모두 확인했습니다. 유효시간 안에 인쇄해 담당자에게 전달하세요.", "good");
    }
  }

  // A saved record has no server address, raw reply or approval. It is displayed
  // separately; it cannot restore a live result or any interactive check mark.
  const schema = "autograde-field-notes-2";
  const title = el => el.parentElement.querySelector("b").textContent;

  function forgetReference() {
    reviewRead++;
    $("fileReview").value = "";
    $("reference").hidden = true;
    $("priorItems").replaceChildren();
    set("priorWhen", "");
    set("fileNotice", "");
  }
  $("saveReview").onclick = () => {
    progress();
    if (!connected()) return;
    const saved = new Date().toISOString();
    const selected = boxes.filter(el => el.checked).map(title);
    const raw = JSON.stringify({schema, version, edition, saved, selected});
    const address = URL.createObjectURL(new Blob([raw], {type: "application/json"}));
    const link = make("a");
    link.href = address;
    link.download = "Autograde-" + version + "-" + edition + "-" + saved.replace(/\D/g, "") + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(address), 15000);
    set("fileNotice", "저장을 요청했습니다. 다운로드 폴더에서 확인하세요.");
  };
  $("loadReview").onclick = () => $("fileReview").click();
  $("forgetReview").onclick = forgetReference;
  $("fileReview").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    forgetReference();
    const task = reviewRead;
    try {
      if (file.size > 4096 || !file.size) throw Error();
      const raw = await file.text();
      if (task !== reviewRead) return;
      const row = JSON.parse(raw);
      if (row.schema !== schema || row.version !== version || row.edition !== edition ||
          typeof row.saved !== "string" || new Date(row.saved).toISOString() !== row.saved ||
          !Array.isArray(row.selected)) throw Error();
      const saved = row.saved;
      const selected = boxes.map(title).filter(name => row.selected.includes(name));
      if (JSON.stringify({schema, version, edition, saved, selected}) !== raw ||
          (selected.includes(title(boxes.at(-1))) && !selected.includes(title(boxes.at(-2))))) throw Error();
      set("priorWhen", names[edition] + " · " + new Date(saved).toLocaleString("ko-KR") +
        " · 저장 당시 " + selected.length + "건 선택");
      for (const el of boxes) {
        const label = title(el);
        $("priorItems").append(make("li", (selected.includes(label) ? "당시 확인 · " : "당시 미확인 · ") + label));
      }
      $("reference").hidden = false;
      set("fileNotice", "이전 기록을 열었습니다. 현재 점검에는 반영되지 않습니다.");
    } catch {
      if (task === reviewRead) set("fileNotice", "이 버전과 선택한 설치판에서 저장한 진행 기록 JSON만 열 수 있습니다.", "issue");
    }
  };
  window.addEventListener("beforeprint", progress);
  document.addEventListener("visibilitychange", progress);
