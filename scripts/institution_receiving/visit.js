(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  /* VALIDATOR */
  /* QUESTIONS */
  const examples = /* SAMPLES */;
  const version = 'R10.49.50';
  const report = $('report'), record = $('record'), confirmRoom = $('confirm'), steps = $('steps');
  const labels = {pending:'미확인', pass:'확인함', fail:'문제 발견'};
  const clock = value => new Date(value).toLocaleString('ko-KR', {
    timeZone:'Asia/Seoul', dateStyle:'medium', timeStyle:'medium', hourCycle:'h23'
  }) + ' (한국 시간)';
  const keys = () => [...steps.querySelectorAll('select')];
  const checks = () => Object.fromEntries(keys().map(el => [el.id, el.value]));
  const firstRemaining = () => keys().find(el => el.value === 'fail') || keys().find(el => el.value === 'pending');
  const wire = obj => JSON.stringify(obj, null, 2) + '\n';
  const instructions = $('help').textContent;
  let measurement = null, revision = 0, dirty = false, busy = false, ended = 0;
  const digest = async bytes => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)),
    b => b.toString(16).padStart(2, '0')).join('');
  const read = async (file, max) => {
    need(file.size > 0 && file.size <= max, '파일의 크기를 확인하고 원본 JSON을 선택하세요.');
    const bytes = await file.arrayBuffer();
    need(bytes.byteLength === file.size, '원본을 다시 선택하세요.');
    return {bytes, text:new TextDecoder('utf-8', {fatal:true, ignoreBOM:true}).decode(bytes)};
  };
  function note(text, error = false) {
    $('pairNote').textContent = text;
    $('pairNote').dataset.error = String(error);
  }
  function status(values) {
    return values.includes('fail') ? 'blocked' : values.includes('pending') ? 'incomplete' : 'reviewed';
  }
  function refresh() {
    const list = keys(), values = list.map(el => el.value);
    const confirmed = !!measurement && confirmRoom.checked;
    record.disabled = $('openRecord').disabled = !measurement || busy;
    $('openReport').textContent = measurement ? '원본 교체' : '원본 열기';
    confirmRoom.disabled = !measurement || busy;
    for (const [i, selector] of list.entries()) {
      selector.disabled = !confirmed || busy;
      const row = selector.closest('li');
      row.dataset.state = selector.value;
      row.querySelector('small').hidden = selector.value !== 'fail';
      row.querySelector('.print-value').textContent = labels[selector.value];
      selector.setAttribute('aria-describedby', 'q' + i + (selector.value === 'fail' ? ' fix' + i : ''));
    }
    const failed = values.filter(v => v === 'fail').length;
    const completed = values.filter(v => v === 'pass').length;
    $('count').textContent = !measurement ? '측정 확인 전' : !confirmed ? '장비와 분반을 먼저 확인하세요' :
      completed + ' / ' + values.length + ' · ' + (failed ? '문제 ' + failed + '건 · 해결 후 재점검' :
      completed === values.length ? '현장 검토 자료 준비됨' : '미확인 ' + (values.length-completed) + '건');
    $('progress').dataset.state = !confirmed ? 'idle' : failed ? 'fail' : firstRemaining() ? 'working' : 'pass';
    $('save').disabled = $('print').disabled = !confirmed || busy;
    $('next').disabled = !confirmed || !firstRemaining() || busy;
    $('help').hidden = !!measurement && confirmed;
    $('resume').hidden = $('stats').hidden = !measurement;
  }
  function reset() {
    revision++;
    busy = dirty = false;
    measurement = null;
    report.value = record.value = '';
    confirmRoom.checked = false;
    steps.replaceChildren();
    $('notice').textContent = '측정 기록을 선택하세요';
    $('help').textContent = instructions;
    $('source').dataset.state = 'idle';
    for (const id of ['when','first','final','arch','workers','reportHash']) $(id).textContent = '';
    $('saved').textContent = '문제가 있거나 아직 진행 중이어도 저장할 수 있습니다.';
    note('처음이라면 건너뛰세요. 작은 오류라도 수정 후 다시 저장하세요.');
    refresh();
  }
  function showRows(edition) {
    let i = 0;
    for (const [id, title, help, fix] of scenarios) {
      if (id === 'google' && edition !== 'google') continue;
      const row = document.createElement('li'), content = document.createElement('div');
      const label = document.createElement('label'), text = document.createElement('p');
      const select = document.createElement('select'), correction = document.createElement('small');
      const summary = document.createElement('strong');
      summary.className = 'print-value';
      select.id = label.htmlFor = id;
      select.autocomplete = 'off';
      label.textContent = (i+1) + '. ' + title;
      text.id = 'q' + i;
      text.textContent = help;
      correction.id = 'fix' + i++;
      correction.textContent = fix;
      for (const [k,v] of Object.entries(labels)) select.add(new Option(v,k));
      content.append(label, text);
      row.append(content, select, summary, correction);
      steps.append(row);
    }
  }
  function isExample(data) {
    const observed = waves.flatMap(w => ['visible','receipt','result'].flatMap(k =>
      ['max','p95'].map(q => metrics(data)[w + '_' + k + '_seconds'][q])));
    return examples.some(([stamp, reference]) => Date.parse(stamp) === Date.parse(data.started_utc) ||
      reference.every((n, i) => observed[i] === n));
  }
  $('openReport').addEventListener('click', () => report.click());
  $('openRecord').addEventListener('click', () => record.click());
  report.addEventListener('change', async () => {
    const file = report.files[0];
    if (!file) return;
    if (dirty && !window.confirm('저장하지 않은 점검 내용이 사라집니다. 다른 측정 파일로 바꿀까요?')) {
      report.value = '';
      return;
    }
    reset();
    const ticket = revision;
    $('notice').textContent = '측정 확인 중';
    try {
      const {bytes, text} = await read(file, 65536);
      const data = parse(text, false), m = metrics(data);
      need(!isExample(data), '개발팀 예시입니다. 이번 장비에서 직접 측정한 report.json을 선택하세요.');
      const end = Date.parse(data.started_utc) + data.runs[0].seconds*1000;
      need(end <= Date.now(),
        '시험 종료 시각이 미래입니다. 두 장비의 시계를 확인하세요.');
      const hash = await digest(bytes);
      if (revision !== ticket) return;
      const edition = editionOf(data);
      const slow = values(data).some(t => t.max > 30);
      $('notice').textContent = slow ? '점수 조회 30초 초과 · 다시 측정하세요' : names[edition] + ' · 40건 점수 확인';
      $('source').dataset.state = slow ? 'fail' : 'pass';
      $('when').textContent = clock(data.started_utc) + ' 시작';
      $('reportHash').textContent = hash;
      $('workers').textContent = m.workers + '개';
      $('arch').textContent = hosts[data.arch];
      for (const wave of waves) $(wave).textContent = sec(m[wave + '_visible_seconds'].max);
      if (slow) {
        $('stats').hidden = false;
        $('confirmLabel').hidden = true;
        $('help').textContent = '작업자 수와 장비 부하를 확인하고 새로 측정하세요. 이번 결과는 인계용 점검표에 사용할 수 없습니다.';
        return;
      }
      $('confirmLabel').hidden = false;
      ended = end;
      measurement = {report_sha256:hash, started_utc:data.started_utc, edition, workers:m.workers, arch:data.arch};
      showRows(edition);
      refresh();
    } catch (error) {
      if (revision !== ticket) return;
      $('source').dataset.state = 'fail';
      $('notice').textContent = error?.constructor === Error ? error.message : 'Chrome에서 원본 report.json을 다시 선택하세요.';
    }
  });
  function observation(stamp, selected) {
    return {schema:'autograde.field-review.v1', version, saved_utc:stamp, edition:measurement.edition,
      workers:measurement.workers, production_approved:false, status:status(Object.values(selected)), checks:selected};
  }
  async function link(measured, review) {
    const content = {schema:'autograde.field-visit.v1', version, ...measured, room_confirmed:true,
      review, production_approved:false, signed:false};
    return {...content, link_sha256:await digest(new TextEncoder().encode(wire(content)))};
  }
  async function restore(text) {
    const item = JSON.parse(text);
    need(item?.schema === 'autograde.field-visit.v1' && item.version === version,
      '이 화면에서 저장한 회차별 점검표가 필요합니다. 기존 점검표는 실습실 ZIP의 START.html에서 열고 이번 회차에서 다시 확인하세요.');
    need(item.report_sha256 === measurement.report_sha256,
      '다른 회차의 점검표입니다. 저장 당시의 report.json 원본을 여세요.');
    const stamp = item.review?.saved_utc;
    need(typeof stamp === 'string' && Date.parse(stamp) >= ended
      && Date.parse(stamp) <= Date.now() && new Date(stamp).toISOString() === stamp,
      '저장 시각이 맞지 않습니다. 원본과 장비 시각을 확인하세요.');
    const selected = Object.fromEntries(keys().map(el => [el.id,item.review.checks[el.id]]));
    need(Object.values(selected).every(v => typeof v === 'string' && Object.hasOwn(labels, v)),
      '모든 좌석 점검 항목의 상태를 확인하세요.');
    const expected = await link(measurement, observation(stamp, selected));
    need(wire(expected) === text, '점검표가 수정되었거나 저장된 연결 정보가 다릅니다. 내려받은 원본을 사용하세요.');
    return expected;
  }
  record.addEventListener('change', async () => {
    const file = record.files[0];
    record.value = '';
    if (!measurement || !file || busy) return;
    if (dirty && !window.confirm('저장하지 않은 내용을 바꿀까요? 실패하면 현재 내용을 유지합니다.')) return;
    const ticket = ++revision;
    busy = true;
    confirmRoom.checked = false;
    refresh();
    note('회차와 입력 항목을 확인하고 있습니다.');
    try {
      const {text} = await read(file, 8192);
      if (ticket !== revision) return;
      const item = await restore(text);
      if (ticket !== revision) return;
      for (const el of keys()) el.value = item.review.checks[el.id];
      dirty = false;
      note('측정 일치 · ' + clock(item.review.saved_utc) + ' 저장. 현재 장비와 두 좌석을 다시 확인하세요.');
      $('saved').textContent = '불러온 기록 · 서명 없음';
    } catch (error) {
      if (ticket !== revision) return;
      const detail = error?.constructor === Error ? error.message : '회차별 점검표 JSON 원본을 확인하세요.';
      note(detail + ' 기존 항목은 바뀌지 않았습니다.', true);
    } finally {
      if (ticket === revision) { busy = false; refresh(); }
    }
  });
  confirmRoom.addEventListener('change', refresh);
  steps.addEventListener('change', () => {
    dirty = true;
    $('saved').textContent = '수정 중 · 아직 저장하지 않았습니다.';
    refresh();
  });
  $('next').addEventListener('click', () => {
    const control = firstRemaining();
    control?.focus({preventScroll:true});
    control?.scrollIntoView({block:'center'});
  });
  $('print').addEventListener('click', () => window.print());
  window.addEventListener('beforeprint', () => {
    $('printed').textContent = '인쇄 시각 ' + clock(new Date()) + ' · ' +
      (dirty ? '저장 전 변경 포함' : '화면의 점검 상태') + ' · 기관 검토용';
  });
  $('save').addEventListener('click', async () => {
    if (!measurement || !confirmRoom.checked || busy) return;
    const ticket = ++revision;
    busy = true;
    refresh();
    try {
      if (Date.now() < ended) {
        $('saved').textContent = '이 기기의 시계가 시험 종료 시각보다 이릅니다. 시계를 확인한 뒤 다시 저장하세요.';
        return;
      }
      const data = await link(measurement, observation(new Date().toISOString(), checks()));
      if (ticket !== revision) return;
      const a = document.createElement('a');
      a.download = 'Autograde-Visit-' + version + '-' + data.edition + '-' + data.report_sha256.slice(0,12) + '.json';
      a.href = URL.createObjectURL(new Blob([wire(data)], {type:'application/json'}));
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1500);
      dirty = false;
      $('saved').textContent = '저장 요청 · ' + clock(data.review.saved_utc) + ' · 다운로드 폴더에 파일이 있는지 확인하세요.';
    } catch {
      if (ticket === revision) $('saved').textContent = '저장하지 못했습니다. 이 화면을 유지하고 다시 시도하세요.';
    } finally {
      if (ticket === revision) { busy = false; refresh(); }
    }
  });
  window.addEventListener('beforeunload', event => {
    if (dirty) { event.preventDefault(); event.returnValue = ''; }
  });
  window.addEventListener('pageshow', reset);
  reset();
})();
