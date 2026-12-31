  const reference = @PROFILES@;
  let diagnostic = null, importSequence = 0, linkExpiry = null, lastInspection = null;
  const staleLink = () => {
    if (!lastInspection || lastInspection.row !== result) return true;
    const elapsed = Date.now() - lastInspection.wall;
    const observed = performance.now() - lastInspection.tick;
    return elapsed < 0 || observed < 0 ||
      lastInspection.age + Math.max(elapsed,observed) >= 900000;
  };
  function forgetDiagnostic(message = "") {
    importSequence++;
    diagnostic = null;
    $("diagnostic").value = "";
    $("verifications").replaceChildren();
    set("opsMessage",message);
    for (const box of boxes.slice(-2)) box.checked = false;
  }
  function forgetInspection() {
    lastInspection = null;
    set("reviewDeadline","");
    clearInterval(linkExpiry);
    linkExpiry = null;
    forgetDiagnostic();
  }
  function monitorInspection(row) {
    if (!row.ok || row.scope !== "live") return;
    lastInspection = {row, age:Math.max(0, Date.now() - Date.parse(row.checked_at)),
                      wall:Date.now(), tick:performance.now()};
    const showDeadline = () => set("reviewDeadline", "검수 기한 " +
      new Date(lastInspection.wall + 900000 - lastInspection.age).toLocaleTimeString("ko-KR") +
      " · 이 시각 전에 진행 기록을 저장하세요.");
    showDeadline();
    linkExpiry = setInterval(() => {
      if (staleLink()) {
        set("reviewDeadline","접속 점검 유효 시간이 지났습니다. 새 결과로 다시 확인하세요.","issue");
        clearInterval(linkExpiry);
        linkExpiry = null;
        progress();
      }
    },1000);
  }
  const diagnosticActive = () => !!stamp && !!diagnostic && remaining() > 0 &&
    Date.parse(diagnostic.checkedAt) >= stamp.wall && Date.now() - Date.parse(diagnostic.checkedAt) < windowMs;

  $("diagnostic").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    forgetDiagnostic();
    progress();
    const sequence = importSequence;
    if (!connected() || !stamp) return;
    if (!file.size || file.size > 1048576) {
      set("opsMessage","1MB 이내의 진단 JSON을 선택하세요.","issue");
      return;
    }
    try {
      const raw = await file.text();
      if (sequence !== importSequence || !connected() || !stamp || !remaining()) return;
      const data = readReadiness(raw, reference[edition], Date.now());
      if (data.state === "pending" || data.state === "expired" || Date.parse(data.checkedAt) < stamp.wall) {
        set("opsMessage","5분 점검을 시작한 후, 관리자가 Python 예제 채점을 포함해 다시 점검하고 새 파일을 받으세요.","issue");
        return;
      }
      diagnostic = data;
      for (const item of data.items) {
        const li = make("li");
        li.dataset.tone = item.state === "ok" ? "good" : "issue";
        li.append(make("b",item.label), make("span",item.advice));
        $("verifications").append(li);
      }
      set("opsMessage", data.passed ? "7가지 점검을 통과했습니다. 관리자와 담당 교수자가 결과를 대조하세요." :
        "조치가 필요합니다. 아래 항목을 해결하고 새 점검 결과를 확인하세요.", data.passed ? "good" : "issue");
    } catch (error) {
      set("opsMessage",error instanceof Error && /^[가-힣]/.test(error.message) ? error.message :
          "진단 파일을 읽지 못했습니다. 관리자 운영 화면에서 JSON을 다시 받으세요.","issue");
    } finally {
      if (sequence === importSequence) progress();
    }
  };

  function proof() {
    return {
      target:result.target, checkedAt:result.checked_at, receipt:result.ticket,
      readinessAt:diagnosticActive() ? diagnostic.checkedAt : null,
      checksPassed:diagnosticActive() && diagnostic.passed,
      complete:diagnosticActive() && diagnostic.passed && boxes.every(el => el.checked)
    };
  }
  function priorProof(row, selected) {
    const p = row.proof;
    const date = Date.parse(row.saved), when = Date.parse(p?.checkedAt);
    const ops = Date.parse(p?.readinessAt);
    if (!p || !Object.hasOwn(targets,p.target) || typeof p.target !== "string" ||
        typeof p.receipt !== "string" || !/^[a-f0-9]{32}$/.test(p.receipt) ||
        typeof p.checkedAt !== "string" || new Date(when).toISOString() !== p.checkedAt.replace("Z",".000Z") ||
        date < when - 60000 || date - when >= 900000 ||
        (p.readinessAt !== null && (typeof p.readinessAt !== "string" ||
          new Date(ops).toISOString() !== p.readinessAt || date < ops || date - ops >= windowMs)) ||
        typeof p.checksPassed !== "boolean" || (p.checksPassed && !p.readinessAt) ||
        (selected.includes(title(boxes.at(-2))) && !p.checksPassed) ||
        p.complete !== (p.checksPassed && selected.length === boxes.length)) throw Error();
    return {target:p.target,checkedAt:p.checkedAt,receipt:p.receipt,readinessAt:p.readinessAt,
            checksPassed:p.checksPassed,complete:p.complete};
  }
