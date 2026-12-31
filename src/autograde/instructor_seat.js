export function watchFacultySeat(scope, csrf, seconds, forget) {
  // One implementation for the server-rendered pages and both Next dashboards.
  // Only the server can confirm this particular login. Never persist the scope
  // or pass an account, cookie, CSRF value or credential between tabs.
  const listeners = new AbortController();
  const root = document.documentElement;
  const curtain = document.createElement('dialog');
  // Chrome can deliver a non-cancellable second Escape to a stacked dialog.
  // This cover must survive it even when another modal was open underneath.
  curtain.setAttribute('closedby', 'none');
  curtain.setAttribute('data-faculty-curtain', '');
  curtain.setAttribute('aria-labelledby', 'faculty-seat-title');
  curtain.setAttribute('aria-describedby', 'faculty-seat-description');
  const title = document.createElement('h2');
  title.id = 'faculty-seat-title';
  title.tabIndex = -1;
  const description = document.createElement('p');
  description.id = 'faculty-seat-description';
  description.setAttribute('role', 'status');
  const retry = document.createElement('button');
  retry.type = 'button';
  retry.setAttribute('data-faculty-retry', '');
  retry.textContent = '다시 확인';
  const entry = document.createElement('a');
  entry.href = '/instructor/login';
  entry.setAttribute('data-faculty-entry', '');
  entry.textContent = '로그인 상태 확인';
  curtain.append(title, description, retry, entry);
  const notice = document.createElement('aside');
  notice.setAttribute('data-faculty-idle', '');
  notice.setAttribute('role', 'status');
  notice.hidden = true;
  const message = document.createElement('span');
  const stay = document.createElement('button');
  stay.type = 'button';
  stay.textContent = '계속 사용';
  notice.append(message, stay);
  document.body.append(notice, curtain);
  let channel, timer, due, pending, stopped = false, away = false;
  let previousTitle;
  let deadline = Date.now() + seconds * 1000;
  let lastActivity = 0;
  const on = (target, type, fn) => target.addEventListener(type, fn, {signal: listeners.signal, capture: true});

  function cover(mode) {
    if (previousTitle === undefined) previousTitle = document.title;
    document.title = '로그인 확인 · Autograde';
    root.dataset.facultyGuard = mode;
    notice.hidden = true;
    retry.hidden = mode !== 'offline';
    entry.hidden = mode !== 'ended';
    if (mode === 'ended') {
      title.textContent = '교수자 화면을 닫았습니다';
      description.textContent = '로그인이 끝났거나 계정이 바뀌었습니다. 현재 계정을 확인한 뒤 수업을 다시 선택하세요.';
    } else if (mode === 'offline') {
      title.textContent = '로그인을 확인할 수 없습니다';
      description.textContent = '수업 정보를 가렸습니다. 연결을 확인하고 다시 시도하세요. 같은 로그인이라면 이 화면에서 계속할 수 있습니다.';
    } else {
      title.textContent = '로그인을 확인하고 있습니다';
      description.textContent = '같은 계정으로 계속 사용 중인지 확인한 뒤 수업을 표시합니다.';
    }
    if (!curtain.open) curtain.showModal();
    if (mode !== 'checking') (mode === 'ended' ? entry : retry).focus({preventScroll: true});
  }

  function cancel() {
    clearTimeout(timer);
    clearTimeout(due);
    pending?.abort();
    pending = undefined;
  }

  function finish() {
    if (stopped) return;
    stopped = true;
    cancel();
    listeners.abort();
    channel?.close();
    cover('ended');
    // React must unmount its own tree so that polling, streams and inputs go
    // away. The HTML renderer removes its document contents synchronously.
    forget(curtain);
  }

  function schedule() {
    clearTimeout(timer);
    clearTimeout(due);
    const left = deadline - Date.now();
    if (left <= 0) { void verify(true); return; }
    const warning = left <= 120000;
    notice.hidden = !warning;
    if (warning) message.textContent = '로그인 시간이 2분 이내에 끝납니다. 작성 중인 내용을 저장하세요.';
    // Watch for revocation without extending the idle lifetime. Re-check at
    // the local deadline even if an earlier response is still in flight.
    due = setTimeout(() => verify(true), left);
    if (left > 60000) timer = setTimeout(() => verify(false), Math.min(60000, warning ? 60000 : left - 120000));
  }

  async function verify(mask, active = false) {
    if (stopped || away || document.hidden) return;
    if (mask) cover('checking');
    else if (root.dataset.facultyGuard || (pending && !active)) return;
    pending?.abort();
    const request = new AbortController();
    pending = request;
    const timeout = setTimeout(() => request.abort(), 8000);
    const sent = Date.now();
    if (active) lastActivity = sent;
    try {
      const response = await fetch('/instructor/session/status', {
        credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: request.signal,
        ...(active ? {method: 'POST', body: new URLSearchParams({csrf})} : {method: 'GET'})
      });
      if (pending !== request || stopped) return;
      if (response.status === 401 || response.status === 403) { finish(); return; }
      if (!response.ok) throw new Error();
      const state = await response.json();
      if (pending !== request || stopped) return;
      if (!state || !/^[a-f0-9]{64}$/.test(state.scope) || !Number.isSafeInteger(state.remaining_seconds)
          || state.remaining_seconds < 1 || state.remaining_seconds > 28800) throw new Error();
      if (state.scope !== scope) { finish(); return; }
      deadline = sent + state.remaining_seconds * 1000;
      if (deadline <= Date.now()) throw new Error();
      if (previousTitle !== undefined) {
        document.title = previousTitle;
        previousTitle = undefined;
      }
      delete root.dataset.facultyGuard;
      curtain.close();
      schedule();
      if (active && !notice.hidden) message.textContent = '최대 로그인 시간이 곧 끝납니다. 내용을 저장하고 다시 로그인하세요.';
    } catch {
      if (pending !== request || stopped) return;
      // A brief network failure must not discard work. Never unmask an
      // unverified return or show data beyond the last confirmed deadline.
      if (mask || Date.now() >= deadline) cover('offline');
      else {
        clearTimeout(timer);
        timer = setTimeout(() => verify(false), 15000);
      }
    } finally {
      clearTimeout(timeout);
      if (pending === request) pending = undefined;
    }
  }

  function hide() {
    cancel();
    cover('checking');
  }
  function resume() {
    if (document.hidden || away) hide();
    else void verify(true);
  }
  function interaction(event) {
    if (!event.isTrusted || event.repeat || document.hidden || away || root.dataset.facultyGuard
        || notice.contains(event.target) || Date.now() - lastActivity < 60000) return;
    void verify(false, true);
  }
  curtain.addEventListener('cancel', event => event.preventDefault());
  curtain.addEventListener('close', () => {
    if (curtain.isConnected && root.dataset.facultyGuard && !curtain.open) curtain.showModal();
  });
  // An undismissible top dialog alone can send Escape to a modal below it.
  // Preserve the selection and any unsubmitted form in that dialog.
  on(window, 'keydown', event => {
    if (root.dataset.facultyGuard && event.key === 'Escape') {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  });
  on(retry, 'click', () => verify(true));
  on(stay, 'click', () => verify(false, true));
  on(document, 'pointerdown', interaction);
  on(document, 'keydown', interaction);
  on(document, 'visibilitychange', resume);
  on(window, 'pagehide', () => { away = true; hide(); });
  on(window, 'pageshow', event => { if (away || event.persisted) { away = false; resume(); } });
  on(window, 'focus', event => {
    if (event.target === window && !document.hidden && !away && !root.dataset.facultyGuard) resume();
  });
  on(window, 'online', () => { if (root.dataset.facultyGuard === 'offline') resume(); });
  try {
    channel = new BroadcastChannel('autograde:faculty:session');
    channel.onmessage = event => { if (event.data === 'check' && !stopped) resume(); };
  } catch { /* Visibility and deadline checks still consult the server. */ }
  if (document.hidden) hide();
  else schedule();
  return {
    finish,
    dispose() {
      stopped = true;
      cancel();
      listeners.abort();
      channel?.close();
      curtain.close();
      curtain.remove();
      notice.remove();
      delete root.dataset.facultyGuard;
    }
  };
}
