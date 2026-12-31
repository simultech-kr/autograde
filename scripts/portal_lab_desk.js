// Only the active, validated primary report can inform the readiness summary.
const roomReadiness = (() => {
  const panel = element('readiness');
  const current = element('room-local');
  const imported = element('room-imported');
  const origin = element('field-origin');
  const next = element('room-next');
  const samples = new Set(@@EXAMPLE_TIMES@@.map(item => Date.parse(item)));
  let longest = null;
  let action;
  function show(verdict, title, help, label, id) {
    action = id;
    panel.dataset.verdict = verdict;
    element('room-state').textContent = title;
    element('room-help').textContent = help;
    next.textContent = label;
  }
  function render() {
    const controls = [...document.querySelectorAll('#field-list select')];
    const done = controls.filter(control => control.value === 'pass').length;
    const problems = controls.filter(control => control.value === 'fail').length;
    element('room-settings').textContent = edition.selectedOptions[0].textContent + ' · 작업자 ' + workers.value + '개';
    element('room-time').textContent = longest === null ? '기록 없음' :
      longest.toFixed(3) + '초 · ' + (longest > 30 ? '목표 초과' : '30초 이내');
    element('room-review').textContent = done + ' / ' + controls.length + ' 확인' +
      (problems ? ' · 문제 ' + problems + '건' : '');
    imported.closest('label').hidden = !origin.textContent;
    imported.disabled = !controls.length || done !== controls.length;
    if (problems) {
      show('blocked','수업 준비 보류','현장 문제를 해결한 뒤 해당 항목을 다시 점검하세요.','문제 항목 보기','field-next');
    } else if (longest === null) {
      show('missing','모의 수업 기록 필요','1~2단계를 실행한 뒤 결과 폴더의 report.json을 여세요.','파일 확인부터 시작','edition');
    } else if (current.disabled) {
      show('sample','개발팀 예시 확인 중','해당 장비에서 실행한 모의 수업 결과로 교체하세요.','결과 대조로 이동','trial-open');
    } else if (longest > 30) {
      show('slow','점수 조회 30초 목표 초과','접수와 점수 조회 시간을 비교하고, 실제 장비에서 다시 시험하세요.','지연 원인 확인','trial-instructions');
    } else if (!current.checked) {
      show('confirm','측정 장비 확인 필요','시험 시각과 설정을 확인하세요. 예시 기록은 현장 점검에 사용할 수 없습니다.','측정 기록 확인','room-local');
    } else if (!controls.length || done !== controls.length) {
      show('pending','두 좌석 점검 필요','시험 분반에서 모의 학생 두 명으로 남은 항목을 확인하세요.','남은 항목 보기','field-next');
    } else if (origin.textContent && !imported.checked) {
      show('recheck','이전 점검표 재확인 필요','저장된 점검표가 현재 환경과 일치하는지 다시 확인하세요.','점검표 확인','room-imported');
    } else {
      show('review','현장 검토 자료 준비됨','모의 수업 기록과 점검표를 함께 보관하세요. 실수업 운영은 기관 승인이 필요합니다.','저장 위치로 이동','field-save');
    }
    panel.hidden = false;
  }
  next.addEventListener('click', () => {
    const target = element(action);
    if (action === 'field-next') return target.click();
    target.focus({preventScroll:true});
    target.scrollIntoView({block:'center'});
  });
  current.addEventListener('change', render);
  imported.addEventListener('change', render);
  element('field-list').addEventListener('change', () => { imported.checked = false; });
  new MutationObserver(render).observe(element('field-summary'), {childList:true});
  new MutationObserver(() => {
    imported.checked = false;
    render();
  }).observe(origin, {childList:true});
  function time(value, stamp) {
    longest = value;
    current.disabled = samples.has(Date.parse(stamp));
    current.closest('label').hidden = current.disabled;
    element('room-example').hidden = !current.disabled;
    current.checked = false;
    render();
  }
  function markSection() {
    for (const link of panel.querySelectorAll('nav a')) {
      if (link.hash === location.hash) link.setAttribute('aria-current','location');
      else link.removeAttribute('aria-current');
    }
  }
  window.addEventListener('hashchange', markSection);
  window.addEventListener('pageshow', () => {
    imported.checked = current.checked = false;
    render();
  });
  markSection();
  return {time};
})();
