"""A single authenticated observation updates the grading board and seat inventory."""

SCRIPT = r"""
function operationsSupport() {
  const preview = document.querySelector('details[data-support-preview]');
  if (!preview) return null;
  const summary = preview.querySelector('#support-summary');
  const copy = preview.querySelector('[data-support-copy]');
  const save = preview.querySelector('[data-support-save]');
  const update = preview.querySelector('[data-support-update]');
  const message = preview.querySelector('[data-support-feedback]');
  let latest = summary.value, closed = false, revision = 0;
  const setPreview = () => {
    revision++;
    summary.value = latest;
    update.hidden = true;
    message.textContent = '';
  };
  document.querySelector('[data-support-jump]')?.addEventListener('click', event => {
    if (closed || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    if (!preview.open) {
      setPreview();
      preview.open = true;
    }
    preview.querySelector('summary').focus({preventScroll:true});
  });
  preview.addEventListener('toggle', () => {
    if (!preview.open && !closed) setPreview();
  });
  update.addEventListener('click', () => {
    if (closed) return;
    setPreview();
    summary.focus();
    summary.scrollTop = 0;
    message.textContent = '최신 집계를 반영했습니다. 내용을 다시 확인하세요.';
  });
  copy.hidden = false;
  copy.addEventListener('click', async () => {
    if (closed) return;
    const current = ++revision;
    try {
      await navigator.clipboard.writeText(summary.value);
      if (revision === current) message.textContent = '확인한 요약을 복사했습니다.';
    } catch {
      if (revision !== current) return;
      summary.focus();
      summary.select();
      message.textContent = '자동 복사가 허용되지 않았습니다. 선택된 요약을 직접 복사하세요.';
    }
  });
  save.hidden = typeof URL.createObjectURL !== 'function';
  save.addEventListener('click', () => {
    if (closed) return;
    revision++;
    const link = document.createElement('a');
    try {
      link.href = URL.createObjectURL(new Blob([summary.value], {type:'text/plain;charset=utf-8'}));
      link.download = 'autograde-support.txt';
      link.click();
      message.textContent = '다운로드 목록에서 autograde-support.txt를 확인하세요.';
    } catch {
      message.textContent = '파일 저장을 시작하지 못했습니다. 요약을 복사하세요.';
    } finally {
      if (link.href) setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    }
  });
  return {
    observe(value) {
      if (closed || typeof value !== 'string' || !value.startsWith('Autograde') || value.length > 4096) return;
      latest = value;
      if (!preview.open) setPreview();
      else update.hidden = latest === summary.value;
    },
    stop() {
      closed = true;
      latest = '';
      setPreview();
      summary.defaultValue = '';
      copy.hidden = save.hidden = true;
      message.textContent = '로그인과 운영 권한을 확인한 뒤 화면을 다시 여세요.';
    },
  };
}

function operationsBoard(readiness) {
  const panel = document.querySelector('[data-ops-board]');
  if (!panel) return null;
  const operator = document.querySelector('[data-faculty-scope]')?.dataset.facultyScope || null;
  const state = panel.querySelector('[data-ops-state]');
  const refresh = panel.querySelector('[data-ops-reload]');
  const issues = panel.querySelector('.operations-alerts');
  const more = panel.querySelector('[data-ops-more]');
  const support = operationsSupport();
  const fold = expanded => {
    const remaining = issues.children.length - 2;
    const wasFocused = document.activeElement === more;
    more.hidden = remaining <= 0;
    const opened = expanded && !more.hidden;
    more.setAttribute('aria-expanded', String(opened));
    issues.dataset.compact = String(!opened);
    more.textContent = opened ? '주요 두 건만 보기' : '나머지 ' + Math.max(0, remaining) + '건 보기';
    if (wasFocused && more.hidden) refresh.focus({preventScroll:true});
  };
  more.addEventListener('click', () => fold(more.getAttribute('aria-expanded') !== 'true'));
  fold(false);
  const targets = new Set(['operations-grading','operations-health','operations-seats','grading-latency','operations-closure-history']);
  const item = (tag, text, style) => {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (style) el.className = style;
    return el;
  };
  const text = value => typeof value === 'string' && value.length > 0 && value.length <= 600;
  const rows = (arr, min, max, cols=2) => Array.isArray(arr) && arr.length >= min && arr.length <= max
    && arr.every(row=>Array.isArray(row) && row.length === cols && row.every(text));
  const valid = info => info && rows(info.metrics,6,6) && rows(info.health,10,12) && rows(info.latency,0,4)
    && info.flow && ['info','neutral','warning','error'].includes(info.flow.tone)
    && text(info.flow.label) && text(info.flow.guidance)
    && (info.request_wait === '' || text(info.request_wait))
    && rows(info.listeners,0,2,4) && (info.listeners.length === 2 ? text(info.transport) : !info.listeners.length && info.transport === '')
    && (!Object.hasOwn(info,'submission_requests') || (info.listeners.length === 2 && rows(info.submission_requests,4,4)))
    && (!Object.hasOwn(info,'student_login_requests') || (info.listeners.length === 2 && rows(info.student_login_requests,6,6)))
    && text(info.observed) && Array.isArray(info.notes) && info.notes.length <= 8 && info.notes.every(text)
    && Array.isArray(info.alerts) && info.alerts.length <= 32 && info.alerts.every(issue=>issue &&
      text(issue.key) && /^[a-z_]+$/.test(issue.key) && text(issue.label) && text(issue.action) &&
      text(issue.guidance) && targets.has(issue.target) && document.getElementById(issue.target))
    && new Set(info.alerts.map(a=>a.key)).size === info.alerts.length;

  const replace = (node, data, render) => {
    const value = JSON.stringify(data);
    if (node._lastReport === value) return;
    node._lastReport = value;
    node.replaceChildren(...data.map(render));
    node.hidden = !data.length;
  };
  const announce = (message, current) => {
    panel.dataset.current = String(current);
    if (state.textContent !== message) state.textContent = message;
  };
  const apply = (info, inventory) => {
    // Older listeners omit this breakdown. Never leave stale totals visible
    // or stop the rest of the board if this optional group is incomplete.
    const transfers = info.listeners.length === 2 && rows(info.attachment_transfers,3,3)
      ? info.attachment_transfers : [];
    for (const key of ['metrics','health','latency','listeners','submission_requests','student_login_requests','attachment_transfers']) {
      const list = document.querySelector('[data-ops-group="' + key + '"]');
      replace(list, key === 'attachment_transfers' ? transfers : info[key] ?? [], ([label,...values])=>{
        const group = item('div');
        group.append(item('dt',label), ...values.map(v=>item('dd',v)));
        return group;
      });
    }
    const flow = panel.querySelector('[data-ops-flow]');
    const guidance = panel.querySelector('[data-ops-guidance]');
    flow.dataset.tone = info.flow.tone;
    if (flow.textContent !== info.flow.label) flow.textContent = info.flow.label;
    if (guidance.textContent !== info.flow.guidance) guidance.textContent = info.flow.guidance;
    const requests = panel.querySelector('[data-ops-request-wait]');
    requests.textContent = info.request_wait;
    requests.hidden = !info.request_wait;
    document.querySelector('[data-ops-http]').hidden = !info.listeners.length;
    document.querySelector('[data-ops-submissions]').hidden = !info.submission_requests;
    document.querySelector('[data-ops-logins]').hidden = !info.student_login_requests;
    document.querySelector('[data-ops-attachments]').hidden = !transfers.length;
    document.querySelector('[data-ops-transport]').textContent = info.transport;
    replace(document.querySelector('[data-ops-notes]'), info.notes, note=>item('p',note,'hint'));
    const focus = document.activeElement.closest('[data-ops-issue]');
    replace(issues, info.alerts, issue=>{
      const row = item('li'), box = item('div'), link = item('a',issue.action,'ui-action quiet');
      row.dataset.opsIssue = issue.key;
      box.append(item('strong',issue.label), item('p',issue.guidance,'ui-muted'));
      link.href = '#' + issue.target;
      link.setAttribute('aria-label',issue.label + ' · ' + issue.action);
      row.append(box,link);
      return row;
    });
    panel.querySelector('[data-ops-warnings]').hidden = !info.alerts.length;
    panel.querySelector('[data-ops-count]').textContent = info.alerts.length + '건';
    const same = focus && [...issues.children].find(el=>el.dataset.opsIssue === focus.dataset.opsIssue);
    fold(more.getAttribute('aria-expanded') === 'true' || !!same?.matches(':nth-child(n+3)'));
    if (focus && !focus.isConnected) {
      (same?.querySelector('a') || (info.alerts.length ? panel.querySelector('#operations-attention') : refresh))
        .focus({preventScroll:true});
    }
    const observed = panel.querySelector('[data-ops-observed]');
    observed.textContent = info.observed;
    if (observed.tagName === 'TIME') observed.dateTime = inventory.observed_at;
    announce(inventory.available ? '15초마다 자동 확인' + (info.alerts.length ? ' · 확인 필요 ' + info.alerts.length + '건' : '') :
      '채점 현황 갱신 · 기기 보고 미확인', true);
  };
  const links = {'#readiness-not-started':'#classroom-readiness',
    '#operations-closure-history':'#operations-health', '#operations-workspaces':'#operations-health'};
  const mark = () => document.querySelectorAll('.ops-links a').forEach(a=>{
    if (a.hash === (links[location.hash] || location.hash || '#operations-grading')) a.setAttribute('aria-current','location');
    else a.removeAttribute('aria-current');
  });
  window.addEventListener('hashchange',mark);
  mark();
  refresh.hidden = false;
  state.textContent = '15초마다 자동 확인';
  return {refresh,
    check(data, started) {
      if (data && Object.hasOwn(data,'scope') && data.scope !== operator) return false;
      if (!data || data.schema !== 'autograde-operations-board-v1' || !valid(data.overview)
          || !Object.hasOwn(data,'scope') || (readiness && !readiness.valid(data.readiness))) throw Error('invalid_board');
      apply(data.overview, data.inventory);
      // Never roll a support preview back to an older readiness response.
      if (readiness?.observe(data.readiness, started) !== false) support?.observe(data.overview.support_text);
      return true;
    },
    outdated(message, ended=false, forget=false) {
      announce(message, false);
      refresh.disabled = ended;
      if (ended) support?.stop();
      readiness?.outdated(ended);
      if (forget) facultySeat?.finish();
    },
  };
}
"""
