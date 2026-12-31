// Rehearsal with a complete reference and recovery on a blank server are distinct checks.
const restoreIndex = scenarios.findIndex(([key]) => key === 'restore');
scenarios.splice(restoreIndex, 1,
  ['backup', '전산 담당자 · 수업 백업과 복원 연습',
    '시험 분반의 채점이 끝난 뒤 설치 묶음의 BACKUP.html 1~3단계 A를 따르세요. CHECK.html에서 최신 사본과 과제·제출 이력을 대조하고 백업 번호를 확인하세요.',
    '수업 보관은 학생 정보를 파기합니다. 파기 이력만 확인한 결과로는 이 항목을 통과할 수 없습니다. 다른 백업이거나 최신 변경과 다르면 복원을 중단하세요.'],
  ['restore', '교수자 · 대체 서버에서 성적 대조',
    '격리된 빈 시험 서버에 같은 판을 설치해 복원하세요. 다시 로그인한 뒤 과제 초안, 제출 코드와 점수, 0점과 미제출, 메모 공개 범위를 확인하세요.',
    '시험 서버 접속을 중단하고 원본을 보존하세요. 버전·판과 백업 번호를 확인하고 설치 묶음의 BACKUP.html 4~5단계에서 누락된 기록을 점검하세요.']
);
