// Shared by the guided console and the offline results page. The issuer supplies
// version and revision. Only the closed vocabulary below crosses between PCs.
const fieldColumns = ['seat', 'python', 'portal', 'api'];
export const fieldSchema = 'autograde.ide-seat.v3';
const fieldPhases = {
  before: '시작 전', between: 'A 종료 후', after: 'B 종료 후',
  restart: '중단 후 첫 재시작', postB: '교대 재확인 후', final: '복원·종료 후',
};
const fieldObservations = {
  approved: '모의 계정·시험 승인', submitted: 'A 제출·재제출과 종료',
  faculty: '교수자와 접수 번호·최신·최고점 대조', isolated: 'B의 자료 격리·수령과 종료',
  normalRestore: '정상 교대 후 A 복원', checkpoint: 'A의 미제출 변경 서버 저장',
  interrupted: '승인된 IDE 비정상 종료', freshStart: '재시작 후 로그인·작업 격리',
  secondIsolation: '비정상 종료 후 B 격리', restored: 'A의 중단 직전 저장본 복원',
};
const fieldNames = {seat: '공용 좌석', python: 'Python', portal: '학생 포털', api: '채점 API'};
const endpointCodes = new Set(['missing_url', 'invalid_url', 'settings_mismatch', 'not_run', 'redirect',
  'unauthorized', 'not_found', 'service_unavailable', 'http_error', 'timeout', 'dns_error', 'connection_refused',
  'tls_expired', 'tls_not_yet_valid', 'tls_name_mismatch', 'tls_untrusted', 'tls_error', 'connection_error',
  'invalid_response', 'service_error']);
const fieldCodes = {
  seat: new Set(['session_pending', 'seat_storage', 'seat_profile', 'package', 'wsl_missing',
    'wsl1_unsupported', 'root_user', 'gui_unavailable', 'sandbox_unavailable', 'unsafe_install']),
  python: new Set(['not_run', 'assets', 'electron', 'practice', 'examples', 'reset', 'package', 'report']),
  portal: endpointCodes, api: endpointCodes,
};
export const fieldStages = ['before', 'approved', 'submitted', 'faculty', 'between', 'isolated', 'after',
  'normalRestore', 'checkpoint', 'interrupted', 'freshStart', 'restart', 'secondIsolation', 'postB',
  'restored', 'final'];
const fieldKeys = ['schema', 'revision', 'extension', 'platform', 'round', 'target', 'seat', 'started', 'finished',
  ...fieldStages];
const fieldExact = (row, keys) => row !== null && typeof row === 'object' && !Array.isArray(row) &&
  Object.keys(row).length === keys.length && keys.every(key => Object.hasOwn(row, key));
const fieldProbeOK = row => fieldColumns.every(key => row?.[key] === 'ok');
const fieldProbeValid = row => fieldExact(row, fieldColumns) &&
  fieldColumns.every(key => row[key] === 'ok' || fieldCodes[key].has(row[key]));

export function validReport(row, version, revision, now = Date.now()) {
  if (!fieldExact(row, fieldKeys) || row.schema !== fieldSchema ||
      row.extension !== version || row.revision !== revision ||
      !['windows-native', 'wsl2'].includes(row.platform) ||
      typeof row.round !== 'string' || !/^[A-Z]{6}$/.test(row.round) ||
      typeof row.target !== 'string' || !/^[0-9a-f]{64}$/.test(row.target) ||
      !Number.isInteger(row.seat) || row.seat < 1 || row.seat > 120 ||
      !Number.isSafeInteger(row.started) || !Number.isSafeInteger(row.finished) ||
      row.started <= 0 || row.started > row.finished || row.finished > now + 120000 ||
      now - row.started >= 8 * 3600000 || row.finished - row.started >= 8 * 3600000) return false;
  // Stop at the first failed check. Missing stages must be explicit nulls.
  let active = true;
  for (const stage of fieldStages) {
    if (!active) {
      if (row[stage] !== null) return false;
    } else if (Object.hasOwn(fieldPhases, stage)) {
      if (!fieldProbeValid(row[stage])) return false;
      active = fieldProbeOK(row[stage]);
    } else {
      if (typeof row[stage] !== 'boolean') return false;
      active = row[stage];
    }
  }
  return true;
}

export function fieldPassed(row) {
  return row.schema === fieldSchema && Object.keys(fieldObservations).every(stage => row[stage] === true) &&
    Object.keys(fieldPhases).every(stage => fieldProbeOK(row[stage]));
}

function fieldTip(key, code) {
  if (code === 'session_pending') return '좌석 배정을 멈추고 담당자가 서버 저장 및 정리 정책을 확인하세요. 직접 삭제하지 마세요.';
  if (code === 'seat_profile') return 'Windows PowerShell과 실습 계정의 권한을 확인하세요.';
  if (code === 'seat_storage') return '실습 경로의 소유자와 접근 권한을 확인하세요.';
  if (code === 'not_run') return '먼저 다른 오류를 해결하고 다시 검사하세요.';
  if (code === 'reset') return '좌석을 비워 두고 임시 공간의 초기화를 확인하세요.';
  if (code === 'package' || code === 'assets') return '점검 파일과 IDE 버전을 대조하고 새 폴더에 설치하세요.';
  if (key === 'seat') return 'WSL2 일반 계정, Linux 저장소와 WSLg 실행 조건을 확인하세요.';
  if (key === 'python') return 'IDE 배포본과 내장 Python 실행 권한을 확인하세요.';
  if (code.startsWith('tls_')) return '인증서 체인·이름·기간과 PC 시각을 확인하세요.';
  if (['missing_url', 'invalid_url', 'settings_mismatch'].includes(code)) return '기관 배포본의 HTTPS 기본 주소를 확인하세요.';
  if (['timeout', 'dns_error', 'connection_refused', 'connection_error'].includes(code)) return '기관 도메인, 네트워크와 포트 연결을 확인하세요.';
  return key === 'portal' ? 'Next.js 실행 상태와 /app/healthz 연결을 확인하세요.' :
    '채점 API의 /readyz와 /v1/healthz 연결을 확인하세요.';
}

export function fieldIssues(row) {
  if (row.schema !== fieldSchema) return ['이전 기록은 새 회차로 다시 확인하세요.'];
  if (row.approved === false) return ['승인된 전용 시험 좌석과 두 모의 계정을 준비하세요.'];
  if (row.submitted === false) return ['A의 세 번 제출과 학생 점수 확인 또는 종료가 미완료입니다. 60점 → 100점 → 60점 순서와 채점 상태를 확인하세요.'];
  if (row.faculty === false) return ['교수자 대조가 미완료입니다. 최근 제출 결과 확인에서 마지막 접수번호와 최신 60점·이전 최고 100점을 학생 화면과 대조하세요.'];
  if (row.isolated === false) return ['B의 격리를 확인하지 못했습니다. 좌석을 비워 두고 이전 로그인·작업 파일과 내보낸 사본을 점검하세요.'];
  if (row.normalRestore === false || row.restored === false)
    return ['A의 수업·과제와 서버 저장본 버전을 확인하세요. 새 폴더에 복원한 미제출 표시가 다르거나 다른 학생 자료가 보이면 인계를 중지하세요.'];
  if (row.checkpoint === false) return ['중단하지 마세요. A의 미제출 변경이 새 버전으로 서버에 저장됐는지 먼저 확인하세요.'];
  if (row.interrupted === false) return ['승인된 모의 중단이 미완료입니다. 진행 중인 실습을 안전하게 종료하고 다시 점검하세요.'];
  if (row.freshStart === false || row.secondIsolation === false)
    return ['중단 후 격리 미확인입니다. 좌석을 비워 두고 시작 시 정리 정책을 확인하세요. 이전 자료는 직접 삭제하지 마세요.'];
  const issues = [];
  for (const [step, label] of Object.entries(fieldPhases)) {
    for (const key of fieldColumns) {
      const code = row[step]?.[key];
      if (fieldCodes[key].has(code)) issues.push(label + ' · ' + fieldNames[key] + ' (' + code + ') ' + fieldTip(key, code));
    }
  }
  return issues;
}
