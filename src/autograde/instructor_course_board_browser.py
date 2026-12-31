"""Only the instructor's counts view needs these controls. No browser storage."""
from base64 import b64encode
from hashlib import sha256

from .instructor_browser import _NAVIGATION, _SEAT


STYLE = """
.course-board{font-variant-numeric:tabular-nums;overflow-wrap:anywhere;container-type:inline-size}
.course-board [hidden]{display:none!important}
.course-board p,.course-board h3,.course-board dl,.course-board dd{margin:0}
.course-board .cb-course{font-size:1.1rem}
.course-board .cb-caption,.course-board .cb-due,.course-board .cb-help,.course-board .cb-private,
.course-board .cb-timing{color:var(--muted);font-size:.9rem;line-height:1.6}
.cb-toolbar,.cb-controls,.cb-nav,.cb-heading,.cb-rate,.cb-links,.cb-timing{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.cb-toolbar,.cb-heading,.cb-timing{justify-content:space-between;gap:10px 20px}
.cb-controls button,.cb-links a,.cb-nav a{box-sizing:border-box;display:inline-flex;justify-content:center;align-items:center;
 min-height:44px;padding:8px 12px;margin:0;font:inherit;line-height:1.35;font-size:.9rem;font-weight:600;
 text-decoration:none;border-radius:5px;border:1px solid var(--border);background:var(--surface);color:var(--link)}
.cb-links a{padding:8px 5px;border:0}
.cb-controls button:hover,.cb-links a:hover,.cb-nav a:hover{color:var(--link);background:var(--soft);text-decoration:underline}
.cb-controls button:focus-visible,.cb-links a:focus-visible,.cb-nav a:focus-visible{outline:3px solid var(--link);outline-offset:2px}
.cb-timing{margin:14px 0 0;padding:10px 14px;background:var(--soft)}
.cb-timing [data-board-mode]{font-weight:650;color:var(--link)}
.cb-timing [data-board-mode]::before{content:"";display:inline-block;width:.5rem;height:.5rem;margin-right:7px;border-radius:50%;background:currentColor}
.course-board[data-state=paused] [data-board-mode]{color:var(--muted)}
.course-board[data-state=error] [data-board-mode],.course-board[data-state=error] .cb-feedback{color:var(--error)}
.course-board .cb-feedback{margin:4px 0 0;min-height:1.5em;line-height:1.5;font-size:.9rem}
.cb-lesson{margin:10px 0;border:1px solid var(--border);background:var(--surface);padding:20px 24px 10px;min-width:0}
.course-board .cb-heading h3{font-size:1.18rem;color:var(--text);line-height:1.4;margin-bottom:4px}
.cb-heading>div:first-child{flex:1 1 280px;min-width:0}
.cb-rate{justify-content:end;text-align:right;gap:6px 12px}
.cb-rate strong{font-size:1.1rem}
.cb-rate span{color:var(--link);font-weight:650}
.course-board progress{display:block;appearance:none;width:100%;height:7px;margin:14px 0 16px;
 border:none;accent-color:var(--link);border-radius:6px;overflow:hidden;background:var(--soft)}
.course-board progress::-webkit-progress-bar{background:var(--soft)}
.course-board progress::-webkit-progress-value{background:var(--link)}
.course-board progress::-moz-progress-bar{background:var(--link)}
.cb-lesson dl{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px 0}
.cb-lesson dl>div{padding:0 10px;border-inline-start:1px solid var(--border);text-align:center}
.cb-lesson dl>div:first-child{border:0}
.cb-lesson dt{color:var(--muted);font-size:.9rem;line-height:1.55;word-break:keep-all}
.cb-lesson dd{color:var(--text);font-size:1.3rem;font-weight:680;line-height:1.6}
.cb-lesson[data-issue="1"] .cb-errors :is(dt,dd){color:var(--error);font-weight:700}
.cb-links{margin-top:14px;justify-content:end;gap:2px 14px;border-top:1px solid var(--border)}
.cb-links:empty{display:none}
.cb-nav{margin:18px 0}
.course-board .cb-empty{padding:28px 16px;border:1px solid var(--border);text-align:center}
.course-board .cb-private{margin-top:6px}
body.cb-present>header,body.cb-present .shell> :not(main),body.cb-present main> :not(.course-board),
body.cb-present .course-board :is(.cb-links,.cb-nav,.cb-private){display:none!important}
body.cb-present .shell,body.cb-present .shell main{display:block;width:100%;max-width:1320px;margin:auto;min-width:0}
body.cb-present .shell main{padding:clamp(12px,3vw,38px)}
body.cb-present .cb-lesson{padding-bottom:22px}
body.cb-present .cb-lesson dd{font-size:clamp(1.4rem,3vw,2.3rem)}
body.cb-present .cb-course,body.cb-present .cb-heading h3{font-size:clamp(1.25rem,2vw,1.7rem)}
@container (max-width:660px){
 .cb-lesson{padding:14px 14px 9px}
 .cb-heading{display:grid;grid-template-columns:minmax(0,1fr)}
 .cb-rate{justify-content:space-between;text-align:left}
 .cb-lesson dl{grid-template-columns:repeat(3,minmax(0,1fr))}
 .cb-lesson dl>div{padding:0 4px}
 .cb-lesson dl>div:nth-child(4){border:0}
 .cb-timing{gap:2px 10px}
 .cb-links{justify-content:start}
}
@container (max-width:399px){
 .cb-controls{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:6px;width:100%}
 .cb-controls button{padding-inline:6px;width:auto;white-space:normal}
 .cb-lesson dl{display:block}
 .cb-lesson dl>div{display:flex;justify-content:space-between;align-items:center;border:none;gap:8px;padding:3px 0}
 .cb-lesson dd{font-size:1.08rem}
 .cb-links{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 8px}
 .cb-links a{font-size:.86rem;text-align:center;word-break:keep-all}
}
@container (max-width:315px){
 .cb-controls{grid-template-columns:auto auto}
 .cb-controls [data-board-present]{grid-column:1/-1}
}
"""

SCRIPT = "(() => { 'use strict';" + _SEAT + _NAVIGATION + r"""
  const board = document.querySelector('[data-course-board]');
  if (!board) return;
  const find = selector => board.querySelector(selector);
  const list = find('[data-board-list]'), empty = find('.cb-empty');
  const controls = find('.cb-controls'), manual = find('[data-board-refresh]');
  const pause = find('[data-board-pause]'), present = find('[data-board-present]');
  const mode = find('[data-board-mode]'), feedback = find('.cb-feedback');
  const selected = board.dataset.selected || null;
  const base = '/courses/' + board.dataset.course + '/instructor';
  const path = base + '/overview/live' + (selected ? '?assignment_id=' + encodeURIComponent(selected) : '');
  const id = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
  const roomId = /^[A-Za-z0-9_-]{1,128}$/;
  if (location.pathname !== base || (selected && !id.test(selected))) return;
  const counts = ['accepted','submitted','resubmitted','waiting','published','errors','enrolled'];
  const validNumber = n => Number.isSafeInteger(n) && n >= 0;
  const interval = 10000;
  let handle, pending, away = false, paused = false, stopped = false, failures = 0, stale = false;
  const visible = () => !stopped && board.isConnected && !document.hidden && !away
                           && !document.documentElement.hasAttribute('data-faculty-guard');
  function valid(data) {
    if (!data || data.schema !== 'autograde.course-board.v1' || data.course !== board.dataset.course ||
        data.selected !== selected || !validNumber(data.total) || (selected && data.total > 1) ||
        !Array.isArray(data.rows) || data.rows.length !== Math.min(data.total, 5) ||
        typeof data.as_of !== 'string' || !/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(data.as_of)) return false;
    const ids = new Set();
    for (const r of data.rows) {
      if (!r || typeof r.title !== 'string' || typeof r.due !== 'string' ||
          (selected && r.assignment !== selected) ||
          (r.assignment !== null && (typeof r.assignment !== 'string' || ids.has(r.assignment) ||
            (!id.test(r.assignment) && (!r.enrolled || !roomId.test(r.assignment))))) ||
          !counts.every(k => validNumber(r[k]) && r[k] <= r.enrolled) ||
          r.resubmitted > r.submitted || r.published + r.waiting + r.errors !== r.submitted) return false;
      if (r.assignment) ids.add(r.assignment);
    }
    return true;
  }
  function card(r) {
    const node = find('template').content.firstElementChild.cloneNode(true);
    node.dataset.assignment = r.assignment || '';
    node.dataset.issue = r.errors ? '1' : '0';
    node.querySelector('h3').textContent = r.title;
    node.querySelector('.cb-due').textContent = r.due;
    const missing = r.enrolled - r.submitted;
    node.querySelector('.cb-rate strong').textContent = '전체 제출 ' + r.submitted + '명 / ' + r.enrolled + '명';
    node.querySelector('.cb-rate span').textContent = !r.enrolled ? '수강생 없음' : missing ? '미제출 ' + missing + '명' : '전원 제출';
    const progress = node.querySelector('progress');
    progress.max = Math.max(1,r.enrolled);
    progress.value = r.submitted;
    progress.setAttribute('aria-label',r.title + ' 제출 인원');
    for (const value of node.querySelectorAll('[data-count]')) value.textContent = r[value.dataset.count] + '명';
    for (const link of node.querySelectorAll('a')) {
      if (!r.assignment) { link.remove(); continue; }
      const room = link.matches('.cb-room');
      if (room ? !r.enrolled || !roomId.test(r.assignment) : !id.test(r.assignment)) { link.remove(); continue; }
      const target = room ? '/classroom?' : link.matches('.cb-pin') ? '?view=board&' : '/submissions?';
      const unsubmitted = link.matches('.cb-missing');
      link.href = base + target + 'assignment_id=' + encodeURIComponent(r.assignment)
                + (unsubmitted ? '&status=unsubmitted' : '');
      link.hidden = unsubmitted && !missing;
      link.setAttribute('aria-label', r.title + ' ' + link.textContent);
    }
    return node;
  }
  function render(data, requested) {
    const active = document.activeElement, current = active?.closest('[data-board-list] article');
    const next = data.rows.map(card);
    // Keep the actual link and keyboard focus between polls whenever possible.
    const changed = next.length !== list.children.length ||
      next.some((item, i) => !item.isEqualNode(list.children[i]));
    if (changed) {
      list.replaceChildren(...next);
      if (current) {
        const row = next.find(n => n.dataset.assignment === current.dataset.assignment);
        const target = row && Array.from(row.querySelectorAll('a')).find(a => !a.hidden && a.href === active.href);
        (target || pause).focus({preventScroll:true});
      }
    }
    empty.hidden = data.total !== 0;
    find('.cb-caption').textContent = selected ? '선택한 과제' :
      '진행 중 ' + data.total + '개' + (data.total > 5 ? ' · 마감이 가까운 5개 표시' : '');
    find('time').textContent = data.as_of;
    feedback.textContent = changed ? '최신 수업 현황을 반영했습니다.' :
      requested ? '확인했습니다. 변경 사항이 없습니다.' : '';
  }
  function status(state, label) {
    board.dataset.state = state;
    mode.textContent = label;
  }
  function normal() {
    status(paused ? 'paused' : 'live', paused ? '자동 확인 중지' : '10초마다 자동 확인');
  }
  function cancel() {
    clearTimeout(handle);
    if (pending) { stale = true; pending.abort(); }
    pending = null;
    manual.removeAttribute('aria-disabled');
  }
  function closeView() {
    stopped = true;
    cancel();
    guard.disconnect();
    if (facultySeat) { facultySeat.finish(); return; }
    const notice = document.createElement('p');
    notice.setAttribute('role','alert');
    notice.textContent = '수업이나 로그인 상태가 바뀌어 현황판을 닫았습니다. ';
    const home = document.createElement('a');
    home.href = '/instructor';
    home.textContent = '담당 수업 다시 확인';
    notice.append(home);
    document.title = '수업 확인 필요 · Autograde';
    document.body.classList.remove('cb-present');
    document.body.replaceChildren(notice);
  }
  function schedule(delay) {
    clearTimeout(handle);
    if (visible() && !paused && navigator.onLine) handle = setTimeout(() => refresh(false), delay);
  }
  async function refresh(requested) {
    if (!visible() || pending || (!requested && paused)) return;
    if (!navigator.onLine) return reconnect();
    clearTimeout(handle);
    const request = new AbortController();
    pending = request;
    manual.setAttribute('aria-disabled','true');
    if (requested) feedback.textContent = '서버에서 확인 중입니다.';
    const deadline = setTimeout(() => request.abort(), 8000);
    try {
      const response = await fetch(path, {method:'GET', headers:{Accept:'application/json'},
        mode:'same-origin', credentials:'same-origin', cache:'no-store', redirect:'manual', signal:request.signal});
      if (request !== pending || !visible()) return;
      if (response.type === 'opaqueredirect' || [401,403,404,410].includes(response.status)) return closeView();
      if (!response.ok || !/^application\/json\b/i.test(response.headers.get('content-type') || '')) throw Error();
      const data = await response.json();
      if (request !== pending || !visible()) return;
      if (!data || typeof data.scope !== 'string') throw Error();
      if (data.scope !== board.dataset.boardScope) return closeView();
      if (!valid(data)) throw Error();
      render(data, requested);
      stale = false;
      failures = 0;
      normal();
    } catch {
      if (pending !== request || !visible()) return;
      stale = true;
      failures++;
      status('error','최신 상태 확인 실패');
      feedback.textContent = '이전 집계입니다. ' + (paused ? '지금 확인을 눌러 다시 시도하세요.' : '잠시 후 다시 확인합니다.');
    } finally {
      clearTimeout(deadline);
      if (pending === request) {
        pending = null;
        manual.removeAttribute('aria-disabled');
        schedule(Math.min(60000, interval * 2 ** failures));
      }
    }
  }
  function reconnect() {
    cancel();
    if (!visible()) return;
    if (!navigator.onLine) {
      stale = true;
      status('error','오프라인');
      feedback.textContent = '이전 집계입니다. 연결 상태를 확인하세요.';
    } else if (!paused) {
      status('checking','다시 연결 중');
      feedback.textContent = stale ? '마지막으로 확인한 집계입니다.' : '';
      schedule(0);
    } else if (stale) {
      status('error','갱신 필요 · 자동 확인 중지');
      feedback.textContent = '이전 집계입니다. 지금 확인을 눌러 갱신하세요.';
    } else normal();
  }
  function presentation(enabled) {
    document.body.classList.toggle('cb-present',enabled);
    present.textContent = enabled ? '발표 종료' : '발표 화면';
    present.setAttribute('aria-pressed', String(enabled));
    present.focus({preventScroll:true});
  }
  present.addEventListener('click',() => presentation(!document.body.classList.contains('cb-present')));
  document.addEventListener('keydown',event => {
    if (event.key === 'Escape' && visible() && document.body.classList.contains('cb-present')) presentation(false);
  });
  pause.addEventListener('click',() => {
    paused = !paused;
    cancel();
    failures = 0;
    pause.textContent = paused ? '자동 확인 다시 시작' : '자동 확인 멈춤';
    feedback.textContent = paused ? '필요할 때 지금 확인을 누르세요.' : '';
    reconnect();
  });
  manual.addEventListener('click', () => refresh(true));
  const guard = new MutationObserver(() => {
    if (!board.isConnected) { stopped = true; guard.disconnect(); cancel(); return; }
    reconnect();
  });
  guard.observe(document.documentElement, {attributes:true,attributeFilter:['data-faculty-guard']});
  document.addEventListener('visibilitychange',reconnect);
  window.addEventListener('pagehide',() => { away=true; cancel(); });
  window.addEventListener('pageshow',event => { if (event.persisted || away) { away=false; reconnect(); } });
  window.addEventListener('online',reconnect);
  window.addEventListener('offline',reconnect);
  controls.hidden = false;
  normal();
  if (!navigator.onLine) reconnect();
  else schedule(interval);
})();"""
SCRIPT_HASH = b64encode(sha256(SCRIPT.encode()).digest()).decode()
SCRIPT_TAG = '<script data-instructor-course-board>' + SCRIPT + '</script>'
SCRIPT_CSP = f"; script-src 'sha256-{SCRIPT_HASH}'; connect-src 'self'"
