(() => {
  'use strict';
  const $ = element;
  /* VALIDATE_REPORT */
  let sequence = 0;
  const message = $('trial-message');
  const input = $('trial-file');
  const button = $('trial-clear');
  const results = $('trial-results');
  const second = $('trial-other-file');
  const comparison = $('trial-comparison');
  let reference = null;
  function resetPair() {
    second.value = '';
    $('trial-pair').hidden = true;
    $('trial-rows').replaceChildren();
    $('trial-difference').textContent = '';
    comparison.textContent = '';
    comparison.classList.remove('error');
  }
  function clear(notice = '') {
    sequence++;
    reference = null;
    $('trial-other').hidden = true;
    resetPair();
    message.textContent = notice;
    message.classList.remove('error');
    results.hidden = button.hidden = true;
    input.value = '';
    for (const el of results.querySelectorAll('[id]')) el.textContent = '';
  }
  function present(data) {
    const m = metrics(data);
    const cpu = data.arch === 'x86_64' ? 'x86-64' : 'ARM64';
    const stamp = new Intl.DateTimeFormat('ko-KR', {
      timeZone:'Asia/Seoul', dateStyle:'medium', timeStyle:'short'
    }).format(new Date(data.started_utc));
    $('trial-context').textContent = [names[editionOf(data)], cpu, '작업자 ' + m.workers + '개', stamp + ' (한국 시간)'].join(' · ');
    for (const wave of waves) {
      const max = m[wave + '_visible_seconds'].max;
      const target = $('trial-' + wave);
      target.textContent = '점수 ' + sec(max);
      target.parentElement.dataset.late = String(max > 30);
      $('trial-' + wave + '-receipt').textContent = '접수 최장 ' + sec(m[wave + '_receipt_seconds'].max);
    }
    const delay = Math.max(...values(data).map(value => value.max));
    const fix = m.workers === 4 ? '채점 작업자 8개로 한 번 더 시험해 보세요.' :
      '작업자 부하를 확인하고 제출 시간을 나눠 다시 시험하세요.';
    $('trial-instructions').textContent = delay > 30 ? '30초 목표를 넘겼습니다. ' + fix :
      '두 차례 모두 30초 이내에 점수를 확인했습니다. 아래에서 실제 두 좌석을 점검하세요.';
    message.textContent = '선택한 설정과 일치 · 모의 제출 40건 점수 조회';
    reference = data;
    $('trial-add').textContent = '작업자 ' + (12 - m.workers) + '개 기록과 비교';
    button.hidden = results.hidden = $('trial-other').hidden = false;
  }
  function pair(other) {
    need(other.kit_sha256 === reference.kit_sha256 && other.os === reference.os &&
         other.python === reference.python && other.arch === reference.arch,
         '같은 서버 판, CPU 종류, Ubuntu와 Python 버전에서 측정한 기록을 선택하세요.');
    need(metrics(other).workers !== metrics(reference).workers,
         '작업자 수가 같습니다. ' + (12 - metrics(reference).workers) + '개로 시험한 기록을 선택하세요.');
    const records = [reference, other].sort((a,b) => metrics(a).workers - metrics(b).workers);
    for (const row of records) {
      const tr = document.createElement('tr');
      const th = document.createElement('th');
      th.scope = 'row';
      th.textContent = metrics(row).workers + '개';
      tr.append(th);
      for (const wave of values(row)) {
        const td = document.createElement('td');
        td.textContent = sec(wave.max);
        tr.append(td);
      }
      $('trial-rows').append(tr);
    }
    const [four,eight] = records.map(row => Math.max(...values(row).map(x=>x.max)));
    $('trial-difference').textContent = four === eight ? '두 조건의 최장 시간이 같습니다.' :
      '작업자 8개에서 최장 대기시간이 4개보다 ' + sec(Math.abs(eight - four)) +
        (eight < four ? ' 짧았습니다.' : ' 길었습니다.');
    comparison.textContent = '비교 기록 · ' + metrics(other).workers + '개 · ' +
      new Date(other.started_utc).toLocaleString('ko-KR', {timeZone:'Asia/Seoul'}) + ' (한국 시간)';
    $('trial-pair').hidden = false;
  }

  async function readFile(file) {
    need(file.size > 0 && file.size <= 65536, '결과 폴더의 64KB 이하 report.json을 선택하세요.');
    return new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
  }
  $('trial-add').addEventListener('click', () => second.click());
  second.addEventListener('change', async () => {
    const file = second.files[0];
    if (!file || !reference) return;
    const ticket = ++sequence;
    resetPair();
    try {
      const raw = await readFile(file);
      if (sequence === ticket) pair(parse(raw, false));
    } catch (error) {
      if (sequence !== ticket) return;
      resetPair();
      comparison.textContent = error?.constructor === Error ? error.message : '비교할 report.json 원본을 확인하세요.';
      comparison.classList.add('error');
    }
  });
  $('trial-open').addEventListener('click', () => input.click());
  input.addEventListener('change', async () => {
    const file = input.files[0];
    if (!file) return;
    clear('선택한 모의 수업 기록을 확인하고 있습니다.');
    const ticket = sequence;
    try {
      const raw = await readFile(file);
      if (sequence !== ticket) return;
      const data = parse(raw);
      present(data);
    } catch (error) {
      if (sequence !== ticket) return;
      clear(error?.constructor === Error ? error.message : '모의 수업이 끝난 폴더의 report.json 원본을 확인하세요.');
      message.classList.add('error');
    }
  });
  button.addEventListener('click', () => { clear(); $('trial-open').focus(); });
  for (const control of [edition, workers]) control.addEventListener('change', () => {
    clear(message.textContent ? '선택한 조건이 바뀌었습니다. 해당 조건의 기록을 다시 여세요.' : '');
  });
  window.addEventListener('pageshow', event => { if (event.persisted) clear(); });
})();
