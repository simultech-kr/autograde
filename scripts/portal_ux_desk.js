const visitDesk = (() => {
  const trial = element('visit-measurement');
  const manual = element('visit-checklist');
  const clock = new Intl.DateTimeFormat('ko-KR', {
    dateStyle: 'short', timeStyle: 'medium', timeZone: 'Asia/Seoul', hourCycle: 'h23'
  });
  const time = value => clock.format(new Date(value)) + ' (한국 시간)';
  let lastSave = '';
  function addChecks(items) {
    const pos = items.findIndex(([id]) => id === 'feedback');
    if (pos < 0) throw new Error('점수 확인 항목을 찾지 못했습니다.');
    items.splice(pos + 1, 0,
      ['courseMenu', '교수자 · 같은 과제 유지와 분반 전환',
       '제출·채점 현황에서 실습 교실로 이동해 과제와 왼쪽 메뉴 순서를 확인하세요. 상단에서 다른 시험 분반으로 바꾸면 이전 과제와 학생 검색어가 사라져야 합니다. 원래 분반으로 돌아오세요.',
       '두 분반의 담당 교수자 권한과 분반명을 확인하세요. 이전 학생 기록이 남으면 접수를 중단하고 전산 담당자에게 알리세요.'],
      ['studentReturn', '학생 A · 점수 확인 후 목록 복귀',
       '실습 과제에서 결과 공개 필터를 적용하고 방금 제출한 과제의 점수를 여세요. 브라우저의 뒤로 가기를 눌러 같은 필터와 과제 카드로 돌아오는지 확인하세요.',
       '같은 계정과 분반에서 확인하세요. 다른 과제 점수가 보이면 조회를 멈추고 담당 교수자에게 알리세요.']);
  }
  function measured(stamp, sample) {
    trial.textContent = stamp ? (sample ? '예시 · ' : '') + time(stamp) : '측정 기록을 열어 주세요';
  }
  function reset() {
    lastSave = '';
    manual.textContent = '새 점검표';
  }
  function saved(stamp, imported) {
    lastSave = (imported ? '불러옴 · ' : '저장 요청 · ') + time(stamp);
    manual.textContent = lastSave;
  }
  function edited() {
    manual.textContent = lastSave ? '수정 중 · ' + lastSave : '작성 중 · 저장 전';
  }
  return {time, measured, saved, reset, edited, addChecks};
})();
