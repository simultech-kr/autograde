(() => {
  "use strict";
  const policy = __POLICY__;
  const field = name => document.getElementById(name);
  const report = field('report'), edition = field('edition'), result = field('result');
  const labels = {standard: '표준판', google: 'Google 선택판'};
  let request = 0;
  function show(text, state) {
    result.textContent = text;
    result.dataset.state = state;
  }
  function reset() {
    ++request;
    report.value = "";
    const ed = edition.value;
    if (!Object.hasOwn(labels, ed)) return;
    const prefix = 'python3.12 -ISB Feedback-Check.pyz --edition ' + ed;
    const wrap = ' ' + String.fromCharCode(92) + '\n  ';
    field('command').textContent = prefix + wrap + '--verify-only &&\n' +
      prefix + wrap + '--run --report "feedback-' + ed + '-$(date +%Y%m%d-%H%M%S).json"';
    show(labels[ed] + ' 결과 파일을 선택하세요. 이 화면에서만 읽습니다.', 'ready');
  }
  const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const same = (data, expected) => object(data) && Object.keys(data).length === Object.keys(expected).length &&
    Object.entries(expected).every(([key, value]) => data[key] === value);
  // Accept only the canonical report produced by --report. Duplicate fields,
  // edited numeric types and unknown keys cannot turn a failed check green.
  function canonical(v) {
    if (!object(v)) return JSON.stringify(v);
    return '{' + Object.keys(v).sort().map(k => JSON.stringify(k) + ': ' + canonical(v[k])).join(', ') + '}';
  }
  function evaluate(raw, ed) {
    const data = JSON.parse(raw);
    if (!object(data) || canonical(data) !== raw.trim() || data.schema !== policy.schema ||
        data.release !== policy.release || typeof data.edition !== 'string' || !Object.hasOwn(labels, data.edition) ||
        data.synthetic !== true || data.production_approved !== false ||
        !['run','verify-only'].includes(data.mode) || typeof data.passed !== 'boolean' ||
        typeof data.started_utc !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{6})?\+00:00$/.test(data.started_utc) ||
        !Number.isFinite(Date.parse(data.started_utc))) throw new Error();
    if (data.edition !== ed) return show(labels[data.edition] + ' 결과입니다. 위에서 해당 판을 선택하고 파일을 다시 여세요.', 'warn');
    if (!data.passed) {
      const advice = Object.hasOwn(policy.help, data.failed_stage) ? policy.help[data.failed_stage] : '전산 담당자에게 점검을 요청하세요.';
      return show('점검 중단 · ' + advice, 'warn');
    }
    if (data.kit_sha256 !== policy.kits[ed] || data.tool_sha256 !== policy.tool ||
        data.runner_sha256 !== policy.runner || data.test_sha256 !== policy.test) throw new Error();
    if (data.mode === 'verify-only') return show('파일만 대조했습니다. 수업 서버가 중지된 시험 전용 장비에서 --run을 실행하세요.', 'warn');
    if (Object.keys(data).length !== 16 || data.workers !== 8 || typeof data.image_platform !== 'string' ||
        !Object.hasOwn(policy.images, data.image_platform) || policy.images[data.image_platform] !== data.image_sha256 ||
        !same(data.metrics, policy.metrics)) throw new Error();
    const time = new Date(data.started_utc).toLocaleString('ko-KR');
    const extra = policy.metrics.followup_compared === 20
      ? ' 20명 모두 재제출 뒤 점수가 올랐고, 확인 기록과 코드 비교를 검사했습니다. 학생의 교수자 화면 요청 20건을 차단했습니다.' : '';
    show(labels[ed] + ' · ' + time + ' · 모의 시험 통과. 20명 수신·확인, 미확인 0명. 타인 조회와 대신 확인은 각각 20건 차단됐습니다.' + extra + ' 이 수치는 선택한 파일의 기록입니다.', 'ok');
  }
  report.addEventListener('change', async () => {
    const id = ++request;
    const file = report.files[0];
    if (!file) return reset();
    show('결과를 확인하고 있습니다.', 'ready');
    try {
      if (file.size > 8192 || file.size < 1 || !/\.json$/i.test(file.name)) throw new Error();
      const raw = await file.text();
      if (id === request) evaluate(raw, edition.value);
    } catch {
      if (id === request) show('결과 형식이나 검증값이 다릅니다. 이 버전의 Feedback-Check.pyz로 새로 만든 JSON 원본을 선택하세요.', 'warn');
    }
  });
  edition.addEventListener('change', reset);
  window.addEventListener('pageshow', reset);
  reset();
})();
