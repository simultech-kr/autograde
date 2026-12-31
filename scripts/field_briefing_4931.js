'use strict';

function checkRecords(records) {
  try {
    for (const record of records) validate(record, false);
    return true;
  } catch (error) {
    $('mode').textContent = '시험 조건 확인 필요';
    $('summary').textContent = '이 결과를 표시할 수 없습니다. 같은 버전과 CPU용 시험 도구에서 결과 파일을 다시 확인하세요.';
    $('message').className = 'error';
    $('message').textContent = error.constructor === Error ? error.message : '기록 형식을 확인하세요.';
    $('settings').hidden = true;
    return false;
  }
}

// Keep operator-selected launch options independent of imported measurements.
function checkSelection(run) {
  need(String(run.workers) === $('workers').value,
    '작업자 ' + run.workers + '개로 진행한 시험입니다. 위에서 채점 작업자를 ' +
    run.workers + '개로 선택한 뒤 다시 열거나 현재 조건으로 시험한 파일을 선택하세요.');
  for (const wave of waves) {
    const receipt = run[wave + '_receipt_seconds'];
    const visible = run[wave + '_visible_seconds'];
    for (const key of ['p95', 'max']) {
      need(receipt?.[key] <= visible?.[key],
        '점수 조회가 접수보다 빠르게 기록됐습니다. 시험 결과 원본을 확인하세요.');
    }
  }
}

function describeBundle(edition) {
  let info = $('bundle');
  if (!info) {
    info = document.createElement('p');
    info.id = 'bundle';
    $('install').closest('label').before(info);
    $('instructions').open = true;
    document.querySelector('#intake .load p').textContent =
      '위에서 시험에 사용한 서버와 작업자 수를 선택한 뒤 결과 폴더의 report.json을 여세요. 설치 검사 기록은 별도입니다.';
    describeRecord(null);
  }
  const pin = document.createElement('code');
  pin.textContent = config.transfers[edition];
  info.replaceChildren(names[edition] + ' 의존성 파일 · offline/' + edition +
    '/' + config.ubuntu_bundle + ' · SHA-256 ', pin);
}

function describeRecord(data) {
  if (!data) {
    $('mode').textContent = '실습실 준비 · 결과 미선택';
    $('summary').textContent = '시험용 PC 한 대에서 합성 학생 20명으로 연습합니다. 서버와 채점 작업자 수를 선택하세요.';
    return;
  }
  $('mode').textContent = 'Ubuntu 모의 수업 기록 · 현장 확인 별도';
  $('summary').textContent =
    '기록된 시험 시각과 조건을 확인하세요. 전송부터 학생 포털에서 점수를 읽을 때까지 측정했습니다. 교내망과 브라우저 표시 시간은 별도로 확인하세요.';
}
