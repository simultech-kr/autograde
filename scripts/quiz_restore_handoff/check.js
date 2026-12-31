'use strict';
const el = key => document.getElementById(key);
const boxes = Array.from(document.querySelectorAll('#tasks input'));
const metrics = ['assignments', 'submission_receipts', 'material_objects', 'reference_closures'];
const histories = ['assignment', 'submission', 'seat', 'identity'];
const fixes = new Map([
  ['assignment_history_mismatch', '초안·정답·검증·웹 제출 허용 또는 삭제 이력이 다릅니다. 마지막 과제 변경 이후의 새 백업으로 다시 점검하세요.'],
  ['assignment_upload_invalid', '과제 ZIP과 등록 지문이 다릅니다. 수업 원본과 첨부 파일의 보관 상태를 확인하세요.'],
  ['submission_history_mismatch', '공식 제출 또는 채점 결과가 다릅니다. 채점 대기와 실행 작업을 마친 다음 새로 백업하세요.'],
  ['practice_draft_mismatch', '학생이 저장하거나 삭제한 실습 코드가 다릅니다. 마지막 변경 이후의 백업을 사용하세요.'],
  ['student_publication_mismatch', '점수·피드백·과제·자료의 공개 상태가 다릅니다. 마지막 공개 또는 철회 이후의 백업을 확인하세요.'],
  ['restore_would_revive_data', '파기된 학생 정보가 되살아날 수 있습니다. 수업 보관 또는 삭제를 마친 뒤 만든 백업으로 다시 점검하세요.'],
  ['offline_database_required', '서버 중지 상태와 데이터 사본을 확인하세요. SQLite 저널과 WAL을 수동 삭제하지 마세요.'],
  ['backup_digest_mismatch', '관리 대장에 별도로 기록한 백업 지문을 다시 확인하세요.']
]);
function requireValue(value) {
  if (!value) throw new Error('invalid');
}
function onlyKeys(value, keys) {
  requireValue(value && typeof value === 'object' && !Array.isArray(value) &&
               Object.keys(value).every(key => keys.includes(key)));
}
function describe(text) {
  const data = JSON.parse(text);
  if (data?.ok === false) {
    return ['failed', '복원 중단', fixes.get(data.error) || '서버에서 점검에 실패했습니다. 운영 절차의 오류별 조치를 확인하세요.'];
  }
  const r = data?.result;
  const c = r?.checks;
  onlyKeys(data, ['ok','result']);
  onlyKeys(r, ['offline_checks_passed','restored','services_started','snapshot_id',
               'access_review_required','access_review_confirmed','checks']);
  onlyKeys(c, [...metrics,...histories.map(k => k + '_history_compared'), 'closure_history_compared',
               'closure_history_source','external_digest_checked','legacy_roster_omitted']);
  requireValue(data?.ok === true && r?.offline_checks_passed === true && r.restored === false &&
    r.services_started === false && r.access_review_confirmed === false &&
    typeof r.snapshot_id === 'string' && /^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}$/.test(r.snapshot_id) &&
    c?.external_digest_checked === true && c.closure_history_compared === true &&
    typeof c.legacy_roster_omitted === 'boolean');
  // The CLI emits only ASCII identifiers, booleans and counts on success.
  // A duplicate key or a second JSON document cannot supersede earlier fields.
  requireValue(JSON.stringify(data) === text.replace(/[ \n\r\t]/g,''));
  for (const key of metrics) requireValue(Number.isSafeInteger(c[key]) && c[key] >= 0);
  if (c.closure_history_source === 'record') {
    requireValue(r.access_review_required === true && histories.every(k => c[k + '_history_compared'] === false));
    return ['manual', '파기 이력만 대조했습니다', '교수자 과제와 학생의 제출·점수·수강 권한을 자동 대조하지 않았습니다. 운영 절차 3단계 B에서 최신 기록과 직접 대조할 수 없으면 복원을 중단하세요.', r];
  }
  requireValue(c.closure_history_source === 'installation' && r.access_review_required === false);
  if (!Object.hasOwn(c, 'assignment_history_compared')) {
    return ['missing', '과제 변경 이력 확인 필요', '이 기록에는 교수자의 과제 이력 대조 결과가 없습니다. 초안·파일·삭제·웹 실습 권한 변경을 담당 교수자와 직접 확인하세요.'];
  }
  requireValue(histories.every(k => c[k + '_history_compared'] === true));
  return ['compared', '최신 사본과 대조 완료', '복원 연습에서 과제·제출·계정·좌석·파기 이력을 확인했습니다. 실제 복원과 서비스 시작은 실행되지 않았습니다. 백업 번호를 관리 대장과 대조하세요.', r];
}
function progress(){
  el('progress').textContent = boxes.filter(b => b.checked).length + ' / ' + boxes.length + ' 확인';
}
let generation = 0;
function reset() {
  generation++;
  el('report').hidden = true;
  el('metrics').hidden = true;
  el('report').removeAttribute('data-state');
  for (const key of [...metrics,'id','title','action']) el(key).textContent = '';
  el('file').value = '';
  boxes.forEach(b => { b.checked = false; });
  progress();
}
function display(state, title, advice, record) {
  const report = el('report');
  report.dataset.state = state;
  el('title').textContent = title;
  el('action').textContent = advice;
  if (record) {
    for (const key of metrics) el(key).textContent = record.checks[key].toLocaleString('ko-KR');
    el('id').textContent = record.snapshot_id;
    el('metrics').hidden = false;
  }
  report.hidden = false;
  report.focus();
}
el('file').addEventListener('change', async event => {
  const file = event.target.files[0];
  reset();
  const current = generation;
  try {
    requireValue(file && /\.json$/i.test(file.name) && file.size > 0 && file.size <= 65536);
    const value = describe(await file.text());
    if (current === generation) display(...value);
  } catch {
    if (current === generation) display('invalid', '점검 결과를 확인할 수 없습니다',
      '복원 연습 명령이 출력한 64KB 이하의 JSON 파일을 선택하세요. 실제 복원 결과와 백업 파일은 사용할 수 없습니다.');
  }
});
el('file').disabled = false;
el('print').hidden = false;
el('print').onclick = () => window.print();
el('clear').onclick = () => { reset(); el('file').focus(); };
boxes.forEach(b => b.addEventListener('change', progress));
window.addEventListener('pagehide', reset);
window.addEventListener('pageshow', reset);
reset();
