"""Hash-authorized student enhancements. No credentials are persisted."""
import base64
import hashlib
from dataclasses import dataclass
from html import escape

from .maintenance_view import SCRIPT as MAINTENANCE_SCRIPT
from .student_membership_api import course_scope, navigation_scope


@dataclass(frozen=True)
class StudentNavigation:
    """Keep private pages and their login boundary together, including POST receipts."""
    links: str
    scope: str
    course: str = ""
    enrollment: str = ""

    @classmethod
    def for_session(cls, links, members, session, course=""):
        binding = course_scope(members, session, course, session.credential.enrollment_id,
                               session.course_revision) if course else ""
        return cls(links, navigation_scope(members, session), course, binding)

    def attributes(self):
        return (f' data-seat="{escape(self.scope, quote=True)}"'
                f' data-seat-course="{escape(self.course, quote=True)}"'
                f' data-seat-enrollment="{escape(self.enrollment, quote=True)}"')


# Keep the ordinary server form available when scripting is disabled. A page
# restored from the back/forward cache must be opaque even before pageshow.
SEAT_STYLE = """
[data-seat-panel]{display:none;max-width:32rem;margin:12vh auto;padding:24px;word-break:keep-all;overflow-wrap:anywhere}
[data-seat-panel] p{text-wrap:pretty}
[data-seat-panel] h2{line-height:1.35;margin:.5rem 0;font-size:1.35rem}
[data-seat-panel] button{margin:.35rem 0}
@media (scripting:enabled){
  [data-seat]:not([data-seat-ready]){display:none!important}
  [data-seat]:not([data-seat-ready]) + [data-seat-panel]{display:block}
}
[data-seat-panel][data-open]{display:block}
"""

SEAT_PANEL = """
<section data-seat-panel aria-labelledby="seat-title" tabindex="-1">
  <strong>Autograde · 학생 포털</strong>
  <div role="status" aria-live="polite" aria-atomic="true">
    <h2 id="seat-title">로그인 확인 중</h2>
    <p data-seat-note>이 탭의 학생 정보를 보호하고 있습니다.</p>
  </div>
  <button type="button" data-seat-retry hidden>다시 확인</button>
  <button type="button" data-seat-end class="secondary" hidden>로그아웃 다시 시도</button>
</section>
"""

# The channel and Web Locks contract is shared with web/src/features/student/seat.ts.
# Never exchange student identifiers, login credentials or work in the channel.
SEAT_SCRIPT = r"""
  function watchSeat(main) {
    const panel = document.querySelector('[data-seat-panel]');
    const title = document.title, heading = panel.querySelector('h2');
    const note = panel.querySelector('[data-seat-note]');
    const retry = panel.querySelector('[data-seat-retry]');
    const finish = panel.querySelector('[data-seat-end]');
    const {seat, seatCourse, seatEnrollment} = main.dataset;
    const checkPath = '/student/api/session' + (seatCourse ? '?course_key=' + encodeURIComponent(seatCourse) : '');
    const key = 'autograde:student:' + seat;
    let version = 0, ended = false, pending = false, request, expiry, channel, prompt;
    let away = document.hidden, logoutToken = '', review = '', returnTo;
    let nextCheck, expiresAt = Infinity;

    function cancelCheck() {
      clearTimeout(nextCheck);
      request?.abort();
      request = null;
      return ++version;
    }

    function cover(label, text) {
      if (!main.hidden) {
        returnTo = {x: scrollX, y: scrollY, focus: main.contains(document.activeElement) ? document.activeElement : null};
      }
      document.title = '학생 포털 · Autograde';
      for (const dialog of main.querySelectorAll('dialog[open]')) {
        dialog.close();
        prompt = dialog;
      }
      main.hidden = true;
      main.removeAttribute('data-seat-ready');
      panel.setAttribute('data-open', '');
      retry.hidden = finish.hidden = true;
      heading.textContent = label;
      note.textContent = text;
    }
    function disconnect() {
      channel?.close();
      channel = null;
    }
    function stop() {
      if (ended) return;
      ended = true;
      cancelCheck();
      clearTimeout(expiry);
      disconnect();
      cover('이 탭의 이용이 종료됐습니다',
            '로그인 또는 수강 상태가 바뀌어 이 탭에서 학생 정보를 가렸습니다. 본인이 로그인한 창에서 계속하세요.');
      main.replaceChildren();
      prompt = returnTo = null;
      logoutToken = review = '';
      if (!away) panel.focus();
    }
    function listen() {
      if (ended || channel) return;
      try {
        channel = new BroadcastChannel(key);
        channel.onmessage = event => { if (event.data === 'ended') stop(); };
      } catch (_) { /* Every return still checks the server. */ }
    }
    function showPrompt(dialog) {
      if (ended || !dialog.isConnected) return;
      if (main.hidden || away) prompt = dialog;
      else if (!dialog.open) dialog.showModal();
    }
    function clearCredentials() {
      main.querySelectorAll('input[type=password],input[name=token]').forEach(field => { field.value = ''; });
    }
    function hide() {
      if (ended) return;
      away = true;
      cancelCheck();
      review = '';
      clearCredentials();
      cover('학생 정보를 가렸습니다.', '이 탭으로 돌아오면 로그인 상태를 다시 확인합니다.');
    }
    async function read(path, options = {}) {
      const controller = new AbortController();
      if (!options.method) request = controller;
      const limit = setTimeout(() => controller.abort(), 10000);
      try {
        const response = await fetch(path, {credentials: 'same-origin', cache: 'no-store', redirect: 'error',
          ...options, signal: controller.signal});
        // A campus proxy can return its own 401/403 or a sign-in page.
        // Only a typed status from the read-only portal endpoint is conclusive.
        if (response.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') throw Error();
        const data = await response.json();
        if (!options.method && data?.ok === false &&
            ((response.status === 401 && data.error?.code === 'login_required') ||
             (response.status === 403 && seatCourse && path === checkPath &&
              data.error?.code === 'course_access_denied'))) return null;
        if (!response.ok || data?.ok !== true) throw Error();
        if (!options.method && (!/^[a-f0-9]{64}$/.test(data.result?.navigation_scope) ||
            !Number.isSafeInteger(data.result.expires_in) || data.result.expires_in <= 0 ||
            data.result.expires_in > 600)) throw Error();
        return data;
      } finally {
        clearTimeout(limit);
        if (request === controller) request = null;
      }
    }
    function problem() {
      clearCredentials();
      cover('연결을 확인해 주세요.', logoutToken
        ? '로그아웃 완료를 확인하지 못했습니다. 자리를 떠나기 전에 다시 시도하세요.'
        : '로그인 상태를 확인하지 못해 학생 정보를 가렸습니다. 연결 후 다시 확인하세요.');
      finish.textContent = '로그아웃 다시 시도';
      retry.textContent = '다시 확인';
      finish.hidden = !logoutToken;
      retry.hidden = !!logoutToken;
      if (!away) panel.focus();
    }
    function resume() {
      if (ended || document.hidden) return;
      away = false;
      listen();
      // Some window managers deliver focus without a matching blur. Never
      // let a background read started before focus authorize a returning tab.
      if (pending || (request && main.hidden) || review) return;
      if (logoutToken) return problem();
      void verify(false);
    }
    async function verify(quiet) {
      const ticket = cancelCheck();
      const start = performance.now();
      if (!quiet) cover('로그인 확인 중', '이 탭의 학생 정보를 보호하고 있습니다.');
      try {
        const data = await read(checkPath);
        if (ended || ticket !== version || away) return;
        const result = data?.result;
        if (data === null || result.navigation_scope !== seat) return stop();
        if (seatCourse && !/^[a-f0-9]{64}$/.test(result.course_scope)) throw Error();
        if (seatCourse && result.course_scope !== seatEnrollment) return stop();
        // A successful check can shorten the original lifetime, never renew it.
        const deadline = start + result.expires_in * 1000;
        const now = performance.now();
        if (Math.min(deadline, expiresAt) <= now) return stop();
        if (deadline < expiresAt) {
          expiresAt = deadline;
          clearTimeout(expiry);
          expiry = setTimeout(stop, expiresAt - now);
        }
        // A new login elsewhere cannot reach this seat's BroadcastChannel.
        // Stagger the class and schedule one read only after its predecessor.
        const delay = 15000 + Math.floor(Math.random() * 5000);
        if (now + delay < expiresAt) nextCheck = setTimeout(() => {
          if (ticket !== version || ended || away || pending || request || review || logoutToken || main.hidden) return;
          if (document.hidden || !document.hasFocus()) return hide();
          void verify(true);
        }, delay);
        if (quiet) return;
        document.title = title;
        panel.removeAttribute('data-open');
        main.setAttribute('data-seat-ready', '');
        main.hidden = false;
        if (prompt) {
          const dialog = prompt;
          prompt = null;
          showPrompt(dialog);
        } else if (returnTo?.focus?.isConnected) returnTo.focus.focus({preventScroll: true});
        else if (document.activeElement === panel || panel.contains(document.activeElement)) main.focus();
        if (returnTo) {
          window.scrollTo(returnTo.x, returnTo.y);
          returnTo = null;
        }
      } catch (_) {
        if (!ended && ticket === version && !away) problem();
      }
    }
    function confirmEnd(replaced) {
      if (ended) return;
      try { channel?.postMessage('ended'); } catch (_) {}
      stop();
      if (!away && !replaced) location.replace('/student/login');
    }
    async function alreadyEnded() {
      // Loss of enrollment alone is not a logout. Probe the login without
      // the course, without setting an entry cookie or loading private data.
      const current = await read('/student/api/session');
      if (ended) return true;
      if (current?.result.navigation_scope === seat) return false;
      confirmEnd(current !== null);
      return true;
    }
    async function signOut(retryOnly = false) {
      if (pending || ended || away || !logoutToken) return;
      pending = true;
      cancelCheck();
      cover('로그아웃 중', '완료될 때까지 기다려 주세요.');
      try {
        if (retryOnly && await alreadyEnded()) return;
        // Do not automatically replay a lost POST. A deliberate retry must
        // still use the original token if the cookie changes during the read.
        try {
          const data = await read('/student/logout', {method: 'POST',
            body: new URLSearchParams({csrf: logoutToken, reply: 'confirmed'})});
          if (data.signed_out !== true) throw Error();
          confirmEnd(false);
        } catch (_) {
          if (!ended && !await alreadyEnded()) problem();
        }
      } catch (_) {
        if (!ended) problem();
      } finally { pending = false; }
    }
    main.addEventListener('submit', async event => {
      const form = event.target;
      if (!form.matches('form[action$="/logout"]')) return;
      event.preventDefault();
      if (ended || pending || away || main.hidden) return;
      const ticket = cancelCheck();
      let warning = '다른 탭의 저장 상태를 확인하지 못했습니다.';
      try {
        const {held} = await navigator.locks.query();
        warning = held.some(lock => lock.name === key) ? '다른 탭에 저장하지 않은 작업이 있습니다.' : '';
      } catch (_) {}
      if (ended || away || ticket !== version) return;
      if (warning) {
        review = form.elements.csrf.value;
        cover('로그아웃하기 전에 확인하세요', warning + ' 먼저 답안과 보고서를 저장하세요.');
        retry.textContent = '계속 작업하기';
        finish.textContent = '저장하지 않은 작업을 지우고 로그아웃';
        retry.hidden = finish.hidden = false;
        retry.focus();
        return;
      }
      logoutToken = form.elements.csrf.value;
      await signOut();
    });
    finish.addEventListener('click', () => {
      const retryOnly = !!logoutToken;
      if (review) { logoutToken = review; review = ''; }
      void signOut(retryOnly);
    });
    retry.addEventListener('click', () => { review = ''; void resume(); });
    window.addEventListener('blur', hide);
    window.addEventListener('focus', resume);
    window.addEventListener('pagehide', () => { hide(); disconnect(); });
    window.addEventListener('pageshow', event => { if (event.persisted) resume(); });
    document.addEventListener('visibilitychange', () => document.hidden ? hide() : resume());
    main.hidden = true;
    listen();
    void resume();
    return showPrompt;
  }
  const seatRoot = document.querySelector('main[data-seat]');
  const openPrompt = seatRoot ? watchSeat(seatRoot) : dialog => {
    if (document.visibilityState === 'visible') dialog.showModal();
  };
"""

SCRIPT = r"""(() => {
  'use strict';
""" + SEAT_SCRIPT + MAINTENANCE_SCRIPT + r"""
  const memberMenu = document.querySelector('nav[aria-label="학생 메뉴"]');
  if (memberMenu && document.getElementById('course-catalog')) {
    const links = [...memberMenu.querySelectorAll('a')];
    const selectSection = () => {
      // Match only known section fragments. The URL never supplies a selector or destination.
      const current = links.find(link => link.hash && link.hash === location.hash)
        || (location.hash === '#account-activation' ? links[1] : links[0]);
      for (const link of links) {
        if (link === current) link.setAttribute('aria-current', 'location');
        else link.removeAttribute('aria-current');
      }
    };
    selectSection();
    window.addEventListener('hashchange', selectSection);
    window.addEventListener('pageshow', selectSection);
  }
  const privacy = document.querySelector('[data-privacy-prompt]');
  if (privacy && typeof privacy.showModal === 'function') {
    const choices = privacy.querySelector('[data-privacy-choice]');
    const status = privacy.querySelector('[data-privacy-status]');
    const later = privacy.querySelector('[data-privacy-later]');
    const originalFocus = document.activeElement;
    let ready = false, saving = false;
    const close = () => {privacy.close(); if (originalFocus && originalFocus.focus) originalFocus.focus();};
    const belongs = value => value && value.course_key === privacy.dataset.course && value.student_key === privacy.dataset.student;
    const read = async (endpoint, options = {}) => {
      const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 15000);
      try {
        const response = await fetch(endpoint, {credentials: 'same-origin', cache: 'no-store', redirect: 'error', ...options, signal: controller.signal});
        if (!response.ok || !(response.headers.get('content-type') || '').includes('application/json')) throw new Error('not confirmed');
        const body = await response.json();
        if (body.ok !== true || !body.result) throw new Error('not confirmed');
        return body.result;
      } finally {clearTimeout(timer);}
    };
    const dismiss = () => {
      if (saving) return;
      close();
      if (!ready) return;
      const fields = new URLSearchParams({csrf: choices.elements.csrf.value, policy_version: choices.elements.policy_version.value});
      // This only dismisses this login session's reminder, never records a choice.
      void read(privacy.dataset.dismiss, {method: 'POST', headers: {'Content-Type': 'application/x-www-form-urlencoded'}, body: fields.toString()}).catch(() => {});
    };
    later.addEventListener('click', dismiss);
    privacy.addEventListener('cancel', event => {event.preventDefault(); dismiss();});
    choices.addEventListener('submit', async event => {
      event.preventDefault();
      const decision = event.submitter && event.submitter.value;
      if (!ready || saving || !['granted', 'declined'].includes(decision)) return;
      saving = true;
      const buttons = privacy.querySelectorAll('button'); buttons.forEach(button => {button.disabled = true;});
      status.textContent = '선택을 저장하고 있습니다…';
      try {
        const fields = new URLSearchParams({csrf: choices.elements.csrf.value, policy_version: choices.elements.policy_version.value,
          revision: choices.elements.revision.value, decision});
        const result = await read(privacy.dataset.endpoint, {method: 'POST', headers: {'Content-Type': 'application/x-www-form-urlencoded'}, body: fields.toString()});
        if (!belongs(result) || result.decision !== decision || !Number.isSafeInteger(result.revision)) throw new Error('different choice');
        close();
      } catch (_) {
        // A request may have committed even when its response was lost. Never replay.
        ready = false; choices.hidden = true;
        status.textContent = '저장 결과를 확인하지 못했습니다. 정보 활용 설정에서 현재 선택을 확인해 주세요. 수업은 계속 이용할 수 있습니다.';
      } finally {saving = false; buttons.forEach(button => {button.disabled = false;});}
    });
    void read(privacy.dataset.endpoint).then(result => {
      if (!belongs(result) || result.decision !== 'unanswered' || result.prompt_dismissed === true ||
          !result.policy || result.policy.version !== choices.elements.policy_version.value || !Number.isSafeInteger(result.revision) || result.revision < 0) return;
      choices.elements.revision.value = String(result.revision); ready = true;
      openPrompt(privacy);
    }).catch(() => {}); // The independent settings tab remains available.
  }
  const form = document.querySelector('[data-assignment-picker]');
  if (form) {
    const summary = form.querySelector('[data-selected-assignment]');
    const button = form.querySelector('button[type=submit]');
    const refresh = () => {
      const chosen = form.querySelector('input[name=assignment_id]:checked');
      summary.textContent = chosen ? chosen.closest('label').querySelector('strong').textContent : '실습을 하나 선택하세요';
      button.disabled = !chosen;
    };
    form.addEventListener('change', refresh);
    window.addEventListener('pageshow', refresh);
    refresh();
  }
  document.querySelectorAll('[data-copy-target]').forEach(button => {
    const target = document.getElementById(button.dataset.copyTarget);
    if (!target) return;
    button.hidden = false;
    button.addEventListener('click', async () => {
      const status = document.querySelector('[data-copy-status]');
      try {
        if (!navigator.clipboard || !window.isSecureContext) throw new Error('clipboard unavailable');
        await navigator.clipboard.writeText(target.textContent.trim());
        status.textContent = button.dataset.copyLabel + '를 복사했습니다. 실습 PC의 확장에 붙여넣으세요.';
      } catch (_) {
        const range = document.createRange(); range.selectNodeContents(target);
        const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range);
        status.textContent = '자동 복사를 사용할 수 없습니다. 선택된 텍스트를 길게 누르거나 Ctrl+C / ⌘C로 복사하세요.';
      }
    });
  });
  const timer = document.querySelector('[data-claim-expires]');
  if (timer) {
    const end = Date.parse(timer.dataset.claimExpires);
    let interval;
    const tick = () => {
      const seconds = Number.isFinite(end) ? Math.max(0, Math.ceil((end - Date.now()) / 1000)) : 0;
      timer.textContent = seconds ? `남은 시간 ${Math.floor(seconds / 60)}분 ${String(seconds % 60).padStart(2, '0')}초` : '수령 코드가 만료되었습니다. 다시 인증하여 새 코드를 받으세요.';
      if (!seconds) {
        timer.setAttribute('role', 'status');
        document.querySelectorAll('[data-copy-target="claim-code"]').forEach(button => { button.disabled = true; });
        clearInterval(interval);
      }
    };
    interval = setInterval(tick, 1000); tick();
    window.addEventListener('pageshow', tick);
  }
})();"""

SCRIPT_HASH = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
SCRIPT_CSP = f"; script-src 'sha256-{SCRIPT_HASH}'; connect-src 'self'"
SCRIPT_TAG = '<script data-student-enhancement>' + SCRIPT + '</script>'
