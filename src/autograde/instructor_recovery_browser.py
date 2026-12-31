"""Small progressive enhancements limited to the instructor recovery views."""
from base64 import b64encode
from hashlib import sha256

from .instructor_browser import SCRIPT_HASH as SHELL_HASH

STYLE = """
.recovery-bar,.recovery-check{display:flex;align-items:center;gap:.65rem;flex-wrap:wrap}
.recovery-bar{justify-content:space-between;margin-block:1rem}
.recovery-bar h3,.recovery-bar p,.recovery-bar button,.recovery-check button{margin:0}
.recovery [hidden],.recovery-history [hidden]{display:none!important}
.recovery :is(input[type=checkbox]){min-width:19px;width:19px;height:19px;flex-shrink:0}
.recovery label:has(input[type=checkbox]){display:flex;align-items:center;gap:9px;min-height:44px;cursor:pointer}
.recovery .recovery-check{border-top:1px solid var(--border);padding-block:1rem}
.recovery .recovery-check label{flex:1 1 26rem}
.recovery .recovery-check button{min-height:44px}
.recovery #recovery-confirm{scroll-margin-block-start:9rem}
.recovery label[data-recovery-filter]{margin:0;font-size:.94rem}
.recovery tr:has(input:checked) :is(td,th){background:var(--soft)}
.recovery .ui-metrics{grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin-block:12px}
.recovery .ui-metrics>div{padding:12px}
.recovery .ui-metrics dd{font-size:1.45rem}
.recovery .ui-metrics dt{font-size:.9rem}
.recovery progress{width:100%;height:12px;accent-color:var(--accent);display:block}
.recovery [data-newer]{display:block;margin-top:.35rem}
.recovery [data-recovery-live]:empty{display:none}
.recovery-history{margin-block:1rem;padding-block:1rem;border-top:1px solid var(--border)}
.recovery-history h3,.recovery-history p{margin:0 0 .65rem}
.recovery-history a.ui-action{display:inline-block}
@media(max-width:800px){
 .recovery .ui-metrics{grid-template-columns:repeat(3,minmax(0,1fr))}
 .recovery .ui-metrics>div{padding:10px}
}
@media(max-width:480px){
 .recovery .ui-metrics{grid-template-columns:repeat(2,minmax(0,1fr))}
 .recovery .recovery-check button{width:100%}
}
"""

SCRIPT = r"""(() => {
  'use strict';
  const form = document.querySelector('form[data-form-kind="grading-recovery"]');
  if (form) {
    const items = Array.from(form.querySelectorAll('input[name^="retry_"]'));
    const count = form.querySelector('[data-recovery-count]');
    const confirm = form.querySelector('[name=confirm]');
    const send = form.querySelector('button[type=submit]');
    const all = form.querySelector('[data-recovery-all]');
    const clear = form.querySelector('[data-recovery-none]');
    function update(reset) {
      if (reset) confirm.checked = false;
      const total = items.filter(item => item.checked).length;
      count.textContent = total + '건 선택 · 선택 가능 ' + items.length + '건';
      form.querySelector('[data-recovery-confirm-count]').textContent = '선택 ' + total + '건 · ';
      all.disabled = total === items.length;
      clear.disabled = total === 0;
      confirm.disabled = total === 0;
      send.disabled = !total || !confirm.checked;
    }
    function select(flag) {
      for (const item of items) item.checked = flag;
      update(true);
    }
    all.addEventListener('click', () => select(true));
    clear.addEventListener('click', () => select(false));
    form.addEventListener('change', event => update(event.target !== confirm));
    form.addEventListener('submit', event => {
      if (send.disabled) event.preventDefault();
      else send.disabled = true;
    });
    window.addEventListener('pageshow', () => update(true));
    update(true);
    form.querySelector('[data-recovery-tools]').hidden = false;
  }
  const root = document.querySelector('[data-recovery-progress]');
  if (!root) return;
  const token = root.dataset.recoveryProgress;
  const live = root.querySelector('[data-recovery-live]');
  const badges = Array.from(root.querySelectorAll('[data-recovery-badge]'));
  const newer = root.querySelectorAll('[data-newer]');
  const metrics = Array.from(root.querySelectorAll('[data-metric]'));
  const filter = root.querySelector('[data-recovery-filter]');
  const onlyIssues = filter.querySelector('input');
  function applyFilter() {
    filter.hidden = !badges.some(el => el.dataset.tone === 'error');
    if (filter.hidden) onlyIssues.checked = false;
    for (const el of badges) el.closest('tr').hidden = onlyIssues.checked && el.dataset.tone !== 'error';
  }
  onlyIssues.addEventListener('change', applyFilter);
  applyFilter();
  if (!Number(root.dataset.pending) || !window.fetch || !window.AbortController) return;
  const endpoint = location.pathname + '/status';
  const deadline = Date.now() + 180000;
  let timer, current, finished = false, failures = 0;
  function stop(text) {
    finished = true;
    live.textContent = text;
  }
  function schedule(delay) {
    clearTimeout(timer);
    if (finished || document.hidden || current) return;
    if (Date.now() >= deadline) return stop('자동 확인이 끝났습니다. 상태 새로고침으로 다시 확인하세요.');
    timer = setTimeout(refresh, delay);
  }
  function set(element, value) {
    if (element.textContent !== String(value)) element.textContent = value;
  }
  function render(data) {
    if (data.token !== token || data.rows.length !== badges.length ||
        !metrics.every(el => Number.isInteger(data.metrics[el.dataset.metric])) ||
        !data.rows.every(r => typeof r.label === 'string' && typeof r.tone === 'string')) throw Error();
    badges.forEach((badge, i) => {
      badge.dataset.tone = data.rows[i].tone;
      set(badge, data.rows[i].label);
      newer[i].hidden = !data.rows[i].newer;
    });
    for (const el of metrics) set(el, data.metrics[el.dataset.metric]);
    root.querySelector('progress').value = data.completed;
    set(root.querySelector('[data-recovery-done]'), data.completed + ' / ' + badges.length + '건 채점 완료');
    set(root.querySelector('[data-recovery-hint]'), data.hint);
    root.dataset.pending = data.pending;
    applyFilter();
  }
  async function refresh() {
    if (document.hidden || current || finished) return;
    const controller = new AbortController();
    current = controller;
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(endpoint, {cache:'no-store', credentials:'same-origin',
        redirect:'error', signal:controller.signal, headers:{Accept:'application/json'}});
      if (current !== controller) return;
      if ([401,403,404].includes(response.status)) {
        return stop('권한 또는 요청 기록을 확인할 수 없습니다. 상태 새로고침으로 다시 확인하세요.');
      }
      if (!response.ok) throw Error();
      const data = await response.json();
      if (current !== controller) return;
      render(data);
      failures = 0;
      const stamp = new Date().toLocaleTimeString('ko-KR');
      if (!data.pending) return stop('마지막 확인 ' + stamp + ' · 자동 확인 종료');
      live.textContent = '마지막 확인 ' + stamp + ' · 5초마다 자동 확인';
    } catch {
      if (current !== controller) return;
      if (++failures >= 3) return stop('연결을 확인하고 상태 새로고침을 눌러 주세요. 마지막 확인 결과를 유지합니다.');
      live.textContent = '연결이 지연되어 마지막 확인 결과를 표시합니다. 잠시 후 다시 확인합니다.';
    } finally {
      clearTimeout(timeout);
      if (current === controller) {
        current = null;
        schedule(5000 * (failures + 1));
      }
    }
  }
  function pause() {
    clearTimeout(timer);
    if (current) current.abort();
    current = null;
  }
  document.addEventListener('visibilitychange', () => document.hidden ? pause() : schedule(500));
  window.addEventListener('pagehide', pause);
  window.addEventListener('pageshow', event => { if (event.persisted) schedule(500); });
  live.textContent = '5초마다 처리 상태를 자동 확인합니다. 최대 3분 동안 확인합니다.';
  schedule(5000);
})();"""

SCRIPT_HASH = b64encode(sha256(SCRIPT.encode()).digest()).decode()
SCRIPT_TAG = '<script data-instructor-recovery>' + SCRIPT + '</script>'
SCRIPT_CSP = f"; script-src 'sha256-{SHELL_HASH}' 'sha256-{SCRIPT_HASH}'; connect-src 'self'"
