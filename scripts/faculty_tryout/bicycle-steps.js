  function guide(snapshot) {
    const first = ['교수자 창에서 시작하세요', '새 과제 등록 → 캠퍼스 자전거 대여료 계산하기 → 예제 초안 만들기'];
    const [title, text] = !snapshot
      ? ['수업 상태를 확인하고 있습니다', '잠시 후에도 그대로라면 교수자 창에서 과제 상태를 확인하세요.']
      : snapshot.a === '공개 대기' ? first
      : snapshot.a === '미제출'
      ? ['학생 A로 첫 코드를 실행하세요', '브라우저 실습 설정이 2/2인지 확인하세요. 기본 예제는 아래 연습 코드, 다른 요금은 새 초안의 오답으로 시작하세요.']
      : snapshot.a.includes('결과 확인 필요')
      ? ['학생 A의 제출을 접수했습니다', '채점이 끝나면 결과가 표시됩니다. 오래 걸리면 교수자 창에서 채점 상태를 확인하세요.']
      : /^\d+차 60점/.test(snapshot.a)
      ? ['무료 시간보다 1분 더 타면 얼마일까요?', '기본 예제는 31분, 다른 요금은 공개 예제 3을 확인하세요. 학생 A의 힌트를 보고 한 줄을 고쳐 재제출하세요.']
      : /^\d+차 100점/.test(snapshot.a)
      ? ['학생 A가 만점을 받았습니다', snapshot.a.includes('이전 최고')
        ? '교수자 명단 → 이력·코드 확인 → 직전 제출과 코드 비교에서 점수와 코드 변화를 확인하세요.'
        : '교수자 명단에서 학생별 과제 결과와 미제출 학생을 확인하세요.']
      : ['교수자 창에서 과제별로 확인하세요', '과제의 제출·미제출 명단에서 학생별 채점 결과와 코드 이력을 볼 수 있습니다.'];
    if (byId('next-action').textContent !== title) byId('next-action').textContent = title;
    if (byId('guide').textContent !== text) byId('guide').textContent = text;
  }
