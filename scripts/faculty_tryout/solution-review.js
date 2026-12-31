const get = id => document.getElementById(id);
const attempts = all('.attempts button');
const scores = all('#predictions aside');
const code = get('code'), log = get('message'), dialog = get('approval');
const examples = @@ATTEMPTS@@;
const correct = 1;
const filenames = ['autograde-1.py', 'autograde-2-instructor.py', 'autograde-3.py'];
let manualCopy = false;
let selected = 0;
let generation = 0;
let pending = null;

function request(title, notice, action, onConfirm) {
  if (dialog.open || document.hidden || !document.hasFocus()) return;
  get('subject').textContent = title;
  get('notice').textContent = notice;
  get('approve').textContent = action;
  pending = onConfirm;
  dialog.showModal();
}
function cancel() {
  pending = null;
  if (dialog.open) dialog.close();
}
get('cancel').onclick = cancel;
dialog.oncancel = () => { pending = null; };
get('approve').onclick = () => {
  const action = pending;
  cancel();
  if (action && !document.hidden && document.hasFocus()) action();
};

function select(index, reveal = false) {
  generation++;
  manualCopy = false;
  selected = index;
  const solution = index === correct;
  const covered = solution && !reveal;
  code.textContent = covered ? '' : atob(examples[index]);
  code.setAttribute('aria-label', (index + 1) + '차 시연 답안');
  code.hidden = get('exports').hidden = covered;
  get('private').hidden = !solution || covered;
  get('cover').hidden = !covered;
  get('copy').textContent = solution ? '정답 복사' : '코드 복사';
  get('save').textContent = (solution ? '정답 ' : '') + (index + 1) + '차 .py 받기';
  log.textContent = '';
  attempts.forEach((button, i) => button.setAttribute('aria-pressed', String(index === i)));
  scores.forEach((item, i) => item.hidden = index !== i || covered);
}
function cover() {
  cancel();
  if (selected === correct && !code.hidden) select(correct);
}
function showSolution() {
  request('2차 정답을 표시할까요?',
    '학생들과 화면을 공유하고 있다면 먼저 공유를 중지하세요. 다른 창이나 단계로 이동하면 정답은 다시 가려집니다.',
    '정답 표시', () => { select(correct, true); get('hide').focus(); });
}
attempts.forEach((button, i) => {
  button.onclick = i === correct ? showSolution : () => select(i);
});
get('hide').onclick = () => { cover(); get('again').focus(); };
get('again').onclick = showSolution;
window.addEventListener('blur', cover);
window.addEventListener('pagehide', cover);
document.addEventListener('visibilitychange', () => { if (document.hidden) cover(); });
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !dialog.open && selected === correct && !code.hidden) {
    cover();
    get('again').focus();
  }
});

async function copy() {
  const before = generation;
  try {
    await navigator.clipboard.writeText(code.textContent);
    if (before === generation) log.textContent = '복사했습니다. 시연용 학생의 실습 편집기에 붙여 넣으세요.';
  } catch {
    if (before !== generation || document.hidden || !document.hasFocus()) return;
    manualCopy = true;
    const range = document.createRange();
    range.selectNodeContents(code);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    log.textContent = '자동 복사가 차단되어 코드를 선택했습니다. Ctrl+C 또는 ⌘C를 누르세요.';
  }
}
function download(url, name) {
  const link = document.createElement('a');
  link.download = name;
  link.href = url;
  document.body.append(link);
  link.click();
  link.remove();
}
function save() {
  const url = URL.createObjectURL(new Blob([code.textContent], {type:'application/octet-stream'}));
  download(url, filenames[selected]);
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
get('copy').onclick = () => {
  if (code.hidden) return;
  if (selected !== correct) return copy();
  request('정답 전체를 클립보드에 복사할까요?',
    '화면이 가려져도 정답은 클립보드에 남습니다. 시연이 끝나면 클립보드와 복사 기록을 지우세요.',
    '정답 복사', copy);
};
// The browser's Copy menu and keyboard shortcut use the same confirmation.
// A blocked clipboard write grants exactly one manual retry on this view.
document.addEventListener('copy', event => {
  const selection = window.getSelection();
  if (selected !== correct || code.hidden || !selection || !selection.containsNode(code, true)) return;
  if (manualCopy) {
    manualCopy = false;
    return;
  }
  event.preventDefault();
  get('copy').click();
});
get('save').onclick = () => {
  if (code.hidden) return;
  if (selected !== correct) return save();
  request('정답 파일을 저장할까요?',
    'autograde-2-instructor.py 파일이 기기에 남습니다. 교수자 전용 PC에만 저장하고 수업 후에는 파일을 지우세요.',
    '정답 저장', save);
};
get('instructor').onclick = () => request('교수자용 과제 ZIP을 받을까요?',
  '정답과 비공개 채점 자료가 포함됩니다. 교수자 PC에만 저장하고 학생에게는 포털 수령 링크를 보내세요.',
  '교수자용 ZIP 받기', () => download('@@INSTRUCTOR@@', 'Autograde-Instructor-Python.zip'));
select(0);
