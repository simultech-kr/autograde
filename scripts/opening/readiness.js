// Browser-only projection of the administrator's downloaded diagnostic.
// Never forward the report's titles, prose, identifiers or service counters.
function readReadiness(raw, expectedFingerprint, nowMillis) {
  const malformed = () => { throw new Error("서버·실습실 운영에서 내려받은 진단 JSON 원본을 선택하세요."); };
  const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const seconds = value => Number.isInteger(value) && value >= 0 && value <= 300;
  const strings = values => Array.isArray(values) && values.length <= 32 &&
    values.every(value => typeof value === "string" && value.length <= 1500);
  const time = value => {
    if (value === null) return null;
    if (typeof value !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$/.test(value)) malformed();
    const millis = Date.parse(value);
    if (!Number.isFinite(millis) || new Date(millis).toISOString().slice(0, 19) !== value.slice(0, 19)) malformed();
    return millis;
  };
  if (typeof raw !== "string" || raw.length > 1048576 || !Number.isSafeInteger(nowMillis)) malformed();
  let report;
  try {
    report = JSON.parse(raw);
    // A second state or fingerprint must not mask an earlier value. Decode
    // escaped JSON member names as well. JSON.parse already checked syntax.
    const stack = [];
    for (const token of raw.matchAll(/"(?:[^"\\]|\\.)*"(\s*:)?|[{}]/g)) {
      if (token[0] === "{") stack.push(new Set());
      else if (token[0] === "}") stack.pop();
      else if (token[1]) {
        const key = JSON.parse(token[0].slice(0, -token[1].length));
        const keys = stack[stack.length - 1];
        if (keys.has(key)) malformed();
        keys.add(key);
      }
    }
  } catch { malformed(); }
  if (!object(report) || report.schema !== "autograde-operations-v1") malformed();
  if (typeof expectedFingerprint !== "string" || !/^[a-f0-9]{16}$/.test(expectedFingerprint) ||
      report.installation?.state !== "matched" || report.installation.fingerprint !== expectedFingerprint) {
    throw new Error("설치 지문을 확인할 수 없습니다. 점검한 서버에서 진단 파일을 다시 내려받으세요.");
  }
  const data = report.readiness;
  if (!object(data) || data.schema !== "autograde-classroom-readiness-v1" ||
      !["checking", "not_checked", "stale", "ready", "attention"].includes(data.state) ||
      data.checking !== (data.state === "checking") || typeof data.stale !== "boolean" ||
      typeof data.python_available !== "boolean" || !seconds(data.fresh_for_seconds) ||
      !seconds(data.retry_after_seconds) || !Array.isArray(data.checks)) malformed();
  const checked = time(data.checked_at);
  const pending = data.checking || data.state === "not_checked";
  if ((!data.checking && ((data.state === "not_checked") !== (checked === null) ||
        (data.state === "stale") !== data.stale)) ||
      (checked === null && (data.stale || data.fresh_for_seconds !== 0)) ||
      (checked !== null && data.stale !== (data.fresh_for_seconds === 0))) malformed();
  if (checked !== null && checked > nowMillis) {
    throw new Error("점검 시각이 현재보다 늦습니다. 서버와 이 기기의 시계를 맞춘 뒤 다시 점검하세요.");
  }
  const expired = !pending && (data.stale || nowMillis - checked >= 300000);
  const checks = [
    ["next", "화면 서버", "Next.js 서비스의 실행 상태와 내부 연결 설정을 확인하세요."],
    ["external", "외부 접속", "공개 주소의 인증서와 웹·채점 API 연결, IDE 제출 경로를 확인하세요."],
    ["portal", "교수자·학생 포털", "두 포털의 첫 화면과 로그인, 화면 파일이 열리는지 확인하세요."],
    ["workers", "채점 작업자와 제출", "채점 작업자와 격리 엔진의 실행 상태, 제출 대기열과 남은 저장 공간을 확인하세요."],
    ["backup", "백업", "최근 백업의 검증 기록과 보관 위치를 확인하고 변경 사항이 있으면 새 백업을 검증하세요."],
    ["validation", "Python 예제 채점", "검증 작업자와 격리 이미지 설정을 확인한 뒤 Python 예제의 정답과 오답을 다시 채점하세요."],
    ["exports", "제출물 내보내기", "임시 폴더의 권한과 여유 공간을 확인하고 진행 중인 내보내기가 끝나면 다시 점검하세요."],
  ];
  if (data.checks.length !== checks.length || !data.checks.every(object)) malformed();
  const items = checks.map(([key, label, remedy]) => {
    const card = data.checks.find(item => item.id === key);
    if (!card || !["ok", "warning", "error", "unknown", "checking"].includes(card.state) ||
        (card.state === "checking" && !data.checking) || typeof card.title !== "string" ||
        typeof card.summary !== "string" || !strings(card.details) || !strings(card.actions) ||
        (card.reasons !== undefined && !strings(card.reasons))) malformed();
    const stamp = time(card.checked_at);
    if (!pending && !expired && card.state === "ok" && (stamp === null ||
        (!["workers", "backup"].includes(key) && stamp !== checked))) malformed();
    if (pending || expired) {
      const advice = data.checking ? "점검이 끝나면 진단 파일을 다시 내려받으세요." :
        "Python 예제 채점을 포함해 준비 상태를 다시 점검하세요.";
      return {key, label, advice, state: "unknown"};
    }
    const reasons = card.reasons || [];
    let state = card.state;
    let advice = state === "ok" ? "정상입니다." : remedy;
    if (key === "validation" && state === "ok") {
      if (!data.python_available || reasons.length !== 1 || reasons[0] !== "python_passed") {
        state = "unknown";
        advice = !data.python_available || reasons.includes("python_disabled") ?
          "Python 과제 검증을 켜고 예제 채점을 포함해 다시 점검하세요." :
          "기본 점검만으로는 채점을 확인할 수 없습니다. Python 예제 채점을 포함해 다시 점검하세요.";
      } else advice = "예제의 정답과 오답을 실제로 채점했습니다.";
    } else if (state === "ok" && reasons.length) malformed();
    else if (key === "external" && reasons.includes("certificate_expired")) {
      advice = "외부 접속 인증서가 만료됐습니다. 인증서를 갱신하고 다시 점검하세요.";
    } else if (key === "external" && reasons.includes("certificate_expiring")) {
      advice = "외부 접속 인증서 만료가 임박했습니다. 인증서를 갱신하고 다시 점검하세요.";
    } else if (key === "validation" && reasons.includes("python_busy")) {
      advice = "채점 자원을 사용 중입니다. 대기 작업이 끝나면 Python 예제 채점을 다시 실행하세요.";
    }
    return {key, label, advice, state};
  });
  const passed = !expired && data.state === "ready" && items.every(item => item.state === "ok");
  const state = pending ? "pending" : expired ? "expired" : passed ? "ok" :
    items.some(item => item.state === "error") ? "error" : "warning";
  return {passed, checkedAt: checked === null ? null : new Date(checked).toISOString(), state, items};
}
