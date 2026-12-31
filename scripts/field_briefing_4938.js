'use strict';

function advise() {
  const set = (stage, text) => {
    $('advice').dataset.stage = stage;
    $('next').textContent = text;
  };
  if (!current) return set('idle', '');
  const limit = Number($('limit').value);
  const worst = Math.max(...values(current).map(t => t.max));
  if (!limit) {
    return set('goal', '수업에서 허용할 최대 대기시간을 선택하세요. 첫 제출과 재제출에서 가장 오래 기다린 학생을 기준으로 확인합니다.');
  }
  if (worst > limit) {
    const wait = metrics(current).workers === 4
      ? '장비에 여유가 있으면 채점 작업자 8개로 같은 시험을 반복하세요.'
      : '서버 부하를 확인하고 제출 시간을 조별로 나눠 다시 시험하세요.';
    return set('delay', '최장 대기는 ' + sec(worst) + '입니다. 아래에서 접수와 채점 중 어느 단계가 지연됐는지 확인하세요. ' + wait);
  }
  const pending = checks.find(el => !el.checked);
  if (pending) {
    return set('room', '모의 수업이 목표 안에 끝났습니다. 실제 좌석에서 다음 항목을 확인하세요. ' +
      ['두 좌석에서 각각 과제를 받아 보세요.', '각 자리에서 두 번 제출하고 이전 점수와 최신 점수를 비교하세요.',
       '로그아웃 후 자리를 바꿔 이전 사용자의 자료가 남지 않는지 확인하세요.'][checks.indexOf(pending)]);
  }
  set('record', '직접 확인한 세 항목과 대기시간을 인쇄하거나 PDF로 보관하세요. 기관 담당자가 실제 수업망과 운영 조건을 별도로 검토합니다.');
}
