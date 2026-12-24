// The field check describes the evidence that was actually collected.
// No combination of these unsigned observations grants operational approval.
const FieldReadiness = (() => {
  const names = {
    missing: "미확인", routes: "연결만 통과", passed: "연결·실행 통과",
    failed: "확인 필요", warning: "인증서 경고", conflict: "시각 충돌"
  };
  const repeat = {
    conflict: "같은 시각에 서로 다른 결과가 들어왔습니다.",
    clock: "PC 시각이 회차와 맞지 않습니다.",
    legacy: "이전 버전에는 시각 충돌 기록이 없습니다."
  };
  function recommend(n, link, observations, distributed) {
    const action = (kind, title, detail, target, button) => ({kind, title, detail, target, button});
    const seat = (title, text, filter, label) => action("urgent", title, text, filter, label);
    const connection = (title, text, kind = "urgent") => action(kind, title, text, "network", "연결 점검 보기");
    const task = (id, title, detail, kind = "urgent") =>
      action(kind, title, detail, id, "해당 항목 보기");
    if (n.expired) return action("hold", "종료된 점검입니다", "과거 기록은 열람하거나 인쇄할 수 있습니다. 새 점검은 처음 화면에서 시작하세요.");
    if (observations.turnover === "blocked")
      return task("turnover", "좌석 교대 중 문제가 있었습니다", "이전 사용자의 자료나 로그인이 남았다면 해당 좌석의 사용을 보류하고 전산 담당자와 확인하세요.");
    if (link === "failed" || link === "conflict")
      return connection(link === "failed" ? "학교망 점검에 실패한 항목이 있습니다" : "학교망 점검 결과가 서로 다릅니다",
        "전산 담당자와 원인을 확인한 뒤 더 최근에 점검한 결과를 가져오세요.");
    if (n.recheck)
      return seat(n.recheck + "석은 다시 점검해야 합니다", "PC 시각을 맞추고 해당 좌석에서 새 결과를 받으세요. 재점검 전에는 통과로 집계하지 않습니다.", "recheck", "재점검 좌석 보기");
    if (n.failed)
      return seat(n.failed + "석에서 Python 실행에 실패했습니다", "좌석 번호를 누르면 확인할 항목과 해결 방법이 보입니다.", "failed", "해당 좌석 보기");
    const first = name => Object.keys(observations).find(key => observations[key] === name);
    if (n.blocked) return task(first("blocked"), "모의 수업 중 실패한 항목이 " + n.blocked + "개 있습니다",
      "해당 과정을 다시 진행하고 결과를 기록하세요.");
    if (link === "warning")
      return connection("인증서 만료가 임박했습니다", "전산 담당자와 인증서 갱신 일정을 확인하고 새 점검 결과를 받으세요.", "hold");
    if (n.missing && !distributed && !n.passed)
      return action("guide", "학생 PC에 점검 파일을 전달하세요", "한 회차에서는 모든 좌석이 같은 파일을 사용합니다.", "download", "학생 PC용 파일 받기");
    if (n.missing) return action("guide", "아직 " + n.missing + "석의 결과가 없습니다",
      "학생 PC에서 실행한 결과 JSON을 모아 한 번에 가져올 수 있습니다.", "missing", "미수집 좌석 보기");
    if (link === "missing")
      return connection("학교망 점검 결과가 없습니다", "오프라인 실행만 확인했습니다. 학생 포털과 채점 서버의 연결을 확인하세요.", "guide");
    if (n.unseen) return task(first("unseen"), "모의 수업에서 " + n.unseen + "개 항목을 확인하세요",
      "모의 계정으로 수행한 내용을 기록하세요. 학교망 점검만으로는 공식 제출을 확인할 수 없습니다.", "guide");
    if (n.helped) return task(first("helped"), "도움이 필요했던 단계가 " + n.helped + "개 있습니다",
      "지원이 필요했던 부분을 담당자가 직접 진행할 수 있는지 다시 확인하세요.", "hold");
    if (link === "routes")
      return connection("학교망에서 Python 실행을 확인하지 않았습니다",
        "연결 경로만 점검했습니다. 실습 ZIP을 지정해 브라우저 실행까지 확인할 수 있습니다.", "hold");
    if (link !== "passed") return connection("학교망 점검 기록을 확인하세요", "연결과 실행을 확인한 결과가 필요합니다.", "hold");
    return action("ok", "기록한 범위의 점검을 마쳤습니다",
      "전체 좌석 실행, 연결과 브라우저 실습, 모의 수업 독립 수행을 확인했습니다. 기관 승인은 별도입니다.", "save", "점검 기록 저장");
  }
  return {names, repeat, recommend};
})();
