// On-site observations are independent of the sample data and never leave this page.
(() => {
  const scenarios = [
    ['access', '교내망 접속과 학생 구분',
      '시험 서버의 버전·판·작업자 수가 위와 일치하는지 확인하세요. 두 좌석에서 서로 다른 계정으로 접속해 같은 과제를 받고 본인 자료만 보이는지 확인하세요.',
      '수업을 시작하기 전에 접속 주소와 분반 명단을 확인하세요. 다른 학생의 자료가 보이면 해당 분반을 비공개로 전환하고 담당자에게 알리세요.'],
    ['attempts', 'Python 실습과 재제출',
      'IDE에서 코드를 실행하고 두 번 제출하세요. 한쪽은 두 번째 점수를 낮춰 최신 점수와 이전 최고점, 교수자가 받는 코드가 맞는지 비교하세요.',
      '접수 내역과 채점 작업자 상태를 확인하세요. 교수자 성적표의 최신·최고 기준과 선택한 코드 버전도 대조하세요.'],
    ['release', '분반별 배포와 성적 공개',
      '시험 분반에 복사한 과제의 공개 범위를 확인하세요. 성적 미리보기 뒤 학생이 재제출하면 이전 초안의 공개가 막히는지 확인하세요.',
      '공개를 중지하고 대상 분반을 다시 선택하세요. 새 제출까지 정산한 뒤 시험 계정으로 공개 점수를 확인하세요.'],
    ['handover', '좌석 교대와 이전 자료 정리',
      '로그아웃하고 IDE를 종료한 후 자리를 바꾸세요. 새 학생이 이전 계정, 코드와 자료를 열 수 없는지 확인하세요.',
      '해당 좌석의 사용을 중단하세요. 공용 실습실 정책과 작업 폴더 권한을 점검하고 따로 내보낸 파일도 정리하세요.'],
    ['restore', '학기 기록 백업과 복원',
      '시험 분반을 백업하고 격리된 별도 서버에 복원하세요. 코드와 점수 이력, 0점과 미입력, 교수자 메모 열람 범위를 대조하세요.',
      '원본과 백업을 보존하세요. 같은 버전의 빈 시험 서버에서 다시 복원하고 누락 항목을 대조하세요.'],
    ['google', 'Google 로그인과 Classroom 권한',
      '기관에서 선택한 기능만 열리는지 시험 계정으로 확인하세요. Classroom은 연결한 분반과 연결 해제 후의 접근 범위도 확인하세요.',
      '기관별 플러그인 설정과 시험 계정 권한을 각각 확인하세요. 연결 해제 후에도 자료가 보이면 해당 연동을 끄고 담당자에게 알리세요.'],
  ];
  const labels = {pending: '미확인', pass: '확인함', fail: '문제 발견'};
  const desk = element('field');
  const summary = element('field-summary');
  const list = element('field-list');
  const reset = element('field-reset');
  function updateReview() {
    const choices = [...list.querySelectorAll('select')];
    let passed = 0, failed = 0;
    for (const choice of choices) {
      const row = choice.closest('.field-row');
      row.dataset.state = choice.value;
      row.dataset.label = labels[choice.value];
      row.querySelector('.fix').hidden = choice.value !== 'fail';
      if (choice.value === 'pass') passed++;
      if (choice.value === 'fail') failed++;
    }
    const status = failed ? 'blocked' : passed === choices.length ? 'reviewed' : 'incomplete';
    summary.dataset.status = status;
    summary.textContent = passed + ' / ' + choices.length + ' · ' +
      (failed ? '보류 · 문제 ' + failed + '건' : status === 'reviewed' ? '확인 완료' : '현장 확인 필요');
    reset.disabled = passed + failed === 0;
    for (const link of document.querySelectorAll('a[href="RESULTS.html"], a[href="README.md"]')) {
      link.target = reset.disabled ? '_self' : '_blank';
      link.rel = 'noopener';
    }
  }
  function startReview() {
    element('field-config').textContent = '@@version@@ · ' + edition.selectedOptions[0].textContent +
      ' · 작업자 ' + workers.value + '개';
    list.replaceChildren();
    for (const [id, name, instruction, fix] of scenarios) {
      if (id === 'google' && edition.value !== 'google') continue;
      const row = document.createElement('div');
      row.className = 'field-row';
      const body = document.createElement('div');
      const label = document.createElement('label');
      const choice = document.createElement('select');
      label.textContent = name;
      choice.id = label.htmlFor = 'check-' + id;
      choice.dataset.check = id;
      choice.autocomplete = 'off';
      for (const [key, text] of Object.entries(labels)) choice.add(new Option(text, key));
      const detail = document.createElement('p');
      detail.id = choice.id + '-detail';
      detail.textContent = instruction;
      const help = document.createElement('p');
      help.id = choice.id + '-fix';
      help.className = 'fix';
      help.textContent = fix;
      choice.setAttribute('aria-describedby', detail.id);
      choice.addEventListener('change', () => {
        choice.setAttribute('aria-describedby', detail.id + (choice.value === 'fail' ? ' ' + help.id : ''));
        updateReview();
      });
      body.append(label, detail);
      row.append(body, choice, help);
      list.append(row);
    }
    updateReview();
  }
  element('field-save').addEventListener('click', () => {
    const choices = [...list.querySelectorAll('select')];
    const record = {
      schema: 'autograde.field-review.v1', version: '@@version@@', saved_utc: new Date().toISOString(),
      edition: edition.value, workers: Number(workers.value), production_approved: false,
      status: summary.dataset.status, checks: Object.fromEntries(choices.map(el => [el.dataset.check, el.value])),
    };
    const blob = new Blob([JSON.stringify(record, null, 2) + '\n'], {type: 'application/json'});
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = 'Autograde-Field-@@version@@-' + record.edition + '-' + record.workers + '.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });
  element('field-print').addEventListener('click', () => window.print());
  reset.addEventListener('click', () => {
    if (window.confirm('현재 점검표의 선택을 모두 지울까요? 저장한 파일은 유지됩니다.')) {
      startReview();
      list.querySelector('select').focus();
    }
  });
  for (const control of [edition, workers]) control.addEventListener('change', startReview);
  window.addEventListener('pageshow', event => { if (event.persisted) startReview(); });
  startReview();
  desk.hidden = false;
})();
