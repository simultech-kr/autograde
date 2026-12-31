// The two-seat exercise is a human observation. Never merge data from the server's trial.
const handover = scenarios.splice(scenarios.findIndex(([key]) => key === 'handover'), 1)[0];
handover[2] = '두 학생 모두 로그아웃하고 IDE를 종료하세요. 직접 받은 파일을 정리한 뒤 자리를 바꾸세요. 뒤로 가기로 이전 계정이나 풀이를 볼 수 없어야 합니다.';
scenarios.splice(1, 0,
  ['draft', 'A 학생의 자동 저장 확인',
    '브라우저 실습과 즉시 피드백을 허용한 Python 과제를 여세요. A가 서버 임시본에서 자동 저장을 켜고 코드를 수정합니다. 저장 시각이 갱신되어도 교수자에게는 미제출로 보여야 합니다.',
    '실습과 웹 제출, 점수·피드백 즉시 공개 설정을 확인하세요. 저장 대기 중이면 창을 유지하세요. 충돌하면 현재 코드를 보관한 뒤 임시본 상태를 확인하세요.'],
  handover,
  ['resume', '자리 이동 후 본인 임시본만 복원',
    '각자 본인 계정으로 다시 로그인하세요. B에게 A의 코드가 보이지 않아야 합니다. A는 새 창에서 자동 저장이 꺼져 있는지 확인하고 서버 임시본에서 임시본 불러오기를 눌러 마지막 수정과 대조하세요.',
    '다른 학생의 코드가 보이면 즉시 사용을 멈추세요. 본인 임시본이 없다면 계정·분반·과제와 저장 시각을 확인하세요. 기존 임시본을 덮어쓰지 마세요.']
);
const openReview = element('field-open');
const input = element('field-file');
const message = element('field-message');
const origin = element('field-origin');
let revision = 0;
let unsaved = false;
function protectReview(event) {
  if (!unsaved) return;
  event.preventDefault();
  event.returnValue = '';
}
window.addEventListener('beforeunload', protectReview);
element('field-save').addEventListener('click', () => {
  unsaved = false;
  notice('다운로드 폴더에 점검표 JSON이 저장됐는지 확인하세요.');
});
function notice(text, error = false) {
  message.textContent = text;
  message.classList.toggle('error', error);
}
function currentSettings() {
  revision++;
  unsaved = false;
  notice('');
  origin.textContent = '';
  for (const control of [edition, workers]) control.dataset.review = control.value;
  for (const [index, label] of [...list.querySelectorAll('label')].entries())
    label.dataset.number = index + 1;
}
for (const control of [edition, workers]) {
  // Capture first so cancellation also preserves the generated CLI and install flag.
  control.addEventListener('change', event => {
    const previous = control.dataset.review;
    if (previous === control.value ||
        (!reset.disabled && !window.confirm('설정을 바꾸면 현재 점검표가 초기화됩니다. 저장하려면 취소하세요. 설정을 바꿀까요?'))) {
      event.stopImmediatePropagation();
      control.value = previous;
    }
  }, true);
}
list.addEventListener('change', () => {
  revision++;
  unsaved = !reset.disabled;
  notice('');
});
element('field-next').addEventListener('click', () => {
  const target = list.querySelector('[data-state=fail] select') || list.querySelector('[data-state=pending] select');
  if (!target) return;
  target.focus({preventScroll:true});
  target.closest('.field-row').scrollIntoView({block:'center'});
});

function readReview(raw) {
  // Only the exact schema saved on this page. Reject ambiguous JSON, duplicates,
  // unknown fields, stale software versions and unrecognised result values.
  const doc = JSON.parse(raw);
  if (!doc || doc.schema !== 'autograde.field-review.v1' || doc.version !== '@@version@@' ||
      doc.production_approved !== false || typeof doc.saved_utc !== 'string' ||
      new Date(doc.saved_utc).toISOString() !== doc.saved_utc || Date.parse(doc.saved_utc) > Date.now() ||
      !doc.checks || typeof doc.checks !== 'object' || Array.isArray(doc.checks)) return null;
  if (doc.edition !== edition.value || doc.workers !== Number(workers.value)) return 'settings';
  const keys = [...list.querySelectorAll('select')].map(el => el.dataset.check);
  const checks = Object.fromEntries(keys.map(key => [key, doc.checks[key]]));
  const values = Object.values(checks);
  if (!values.every(value => typeof value === 'string' && Object.hasOwn(labels, value))) return null;
  const status = values.includes('fail') ? 'blocked' : values.includes('pending') ? 'incomplete' : 'reviewed';
  const expected = {schema: doc.schema, version: doc.version, saved_utc: doc.saved_utc,
    edition: doc.edition, workers: doc.workers, production_approved: false, status, checks};
  if (JSON.stringify(expected, null, 2) !== raw.replaceAll('\r\n','\n').trim()) return null;
  return expected;
}

openReview.addEventListener('click', () => input.click());
input.addEventListener('change', async () => {
  const file = input.files[0];
  input.value = '';
  if (!file) return;
  const request = ++revision;
  let doc;
  try {
    if (file.size > 0 && file.size <= 2048) doc = readReview(await file.text());
  } catch { doc = null; }
  if (request !== revision) return;
  if (doc === 'settings') {
    notice('서버 판과 작업자 수가 일치하지 않습니다. 현재 점검표를 저장하고 파일을 만들 때와 같은 조건을 선택하세요.', true);
    return;
  }
  if (!doc) {
    notice('현재 점검표는 그대로 유지됩니다. 이 버전의 점검표 저장으로 받은 원본 JSON을 선택하세요.', true);
    return;
  }
  const local = new Date(doc.saved_utc).toLocaleString('ko-KR');
  if (!window.confirm(local + '에 저장한 점검표로 현재 선택을 바꿀까요? 다른 장비의 기록일 수 있습니다. 현장 상태를 다시 확인하세요.')) {
    notice('불러오기를 취소했습니다. 현재 선택을 유지합니다.');
    return;
  }
  for (const control of list.querySelectorAll('select')) {
    control.value = doc.checks[control.dataset.check];
    control.dispatchEvent(new Event('change', {bubbles:true}));
  }
  unsaved = false;
  origin.textContent = '불러온 기록 · ' + local + ' 저장 · 담당자가 같은 장비의 상태를 다시 확인하세요.';
  element('field-title').focus({preventScroll:true});
  desk.scrollIntoView({block:'start'});
});
