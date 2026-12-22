"""Explicit, read-only review of a teacher's assignment ZIP on the import form."""

SCRIPT = r"""
  document.querySelectorAll('[data-import-check]').forEach(panel => {
    if (typeof fetch !== 'function' || typeof AbortController !== 'function' || typeof FormData !== 'function') return;
    const form = panel.closest('form');
    const archive = form.querySelector('[data-assignment-archive]');
    const check = panel.querySelector('[data-import-preview]');
    const submit = form.querySelector('button[type=submit]');
    const status = panel.querySelector('[data-import-status]');
    const summary = panel.querySelector('[data-import-summary]');
    const none = form.querySelector('[name=no_deadline]');
    const due = form.querySelector('[name=due_at]');
    let pending, digest, requiresDeadline = false, blocked = false;
    const schedule = () => {
      none.setCustomValidity(requiresDeadline && none.checked ?
        '마감 후 결과를 공개하려면 새 제출 마감을 입력하세요.' : '');
    };
    const refresh = () => {
      check.disabled = !!pending || !archive.files.length || !archive.validity.valid;
      submit.disabled = !!pending || blocked;
      summary.setAttribute('aria-busy', String(!!pending));
      schedule();
    };
    const reset = () => {
      pending?.abort();
      pending = null;
      digest?.remove();
      digest = null;
      requiresDeadline = blocked = false;
      summary.replaceChildren();
      summary.hidden = true;
      status.textContent = '';
      status.classList.remove('warning');
      refresh();
    };
    const fail = message => {
      blocked = true;
      status.textContent = message;
      status.classList.add('warning');
    };
    const valid = data => data && /^[0-9a-f]{64}$/.test(data.sha256) &&
      [data.title, data.language_label, data.policy_label].every(s => typeof s === 'string' && s.trim()) &&
      [data.test_count, data.public_count, data.practice_count].every(Number.isInteger) &&
      data.test_count > 0 && data.test_count >= data.public_count && data.public_count >= data.practice_count &&
      data.practice_count >= 0 && Number.isFinite(data.max_score) && Number.isFinite(data.negative_score) &&
      data.max_score > data.negative_score && data.negative_score >= 0 && typeof data.requires_deadline === 'boolean';
    const render = data => {
      const heading = document.createElement('strong');
      heading.textContent = data.title + ' · ' + data.language_label;
      const fields = document.createElement('dl');
      const row = (label, value) => {
        const item = document.createElement('div');
        const term = document.createElement('dt');
        const detail = document.createElement('dd');
        term.textContent = label;
        detail.textContent = value;
        item.append(term, detail);
        fields.append(item);
      };
      row('채점 테스트 ' + data.test_count + '개', '공개 ' + data.public_count + '개 · 비공개 ' +
        (data.test_count - data.public_count) + '개');
      row('학생 제출 전 연습', '공개 예제 ' + data.practice_count + '개');
      row('배점', data.max_score + '점 만점 · 오답 기대 ' + data.negative_score + '점');
      row('결과 공개', data.policy_label);
      summary.replaceChildren(heading, fields);
      requiresDeadline = data.requires_deadline;
      summary.hidden = false;
      digest = document.createElement('input');
      digest.type = 'hidden';
      digest.name = 'review_sha256';
      digest.value = data.sha256;
      form.append(digest);
      status.textContent = 'ZIP 확인 완료 · 아직 저장되지 않았습니다. ' + (requiresDeadline ?
        '마감 후 결과를 공개하는 과제이므로 새 제출 마감을 입력하세요.' : '새 일정을 확인하고 비공개 초안으로 가져오세요.');
    };
    check.addEventListener('click', async () => {
      const file = archive.files[0];
      if (pending || !file || !archive.reportValidity()) return;
      reset();
      const request = new AbortController();
      pending = request;
      refresh();
      status.textContent = '서버에서 ZIP을 확인하고 있습니다. 초안을 만들거나 코드를 실행하지 않습니다.';
      const timeout = setTimeout(() => request.abort(), 60000);
      try {
        const body = new FormData();
        body.append('csrf', form.querySelector('[name=csrf]').value);
        body.append('file', file);
        body.append('preview', 'yes');
        const response = await fetch(form.action, {method: 'POST', body, mode: 'same-origin',
          credentials: 'same-origin', redirect: 'manual', cache: 'no-store', signal: request.signal});
        if (request !== pending) return;
        if (response.type === 'opaqueredirect' || [401, 403].includes(response.status)) {
          return fail('로그인 상태와 수업 권한을 확인하세요. 다시 로그인한 뒤 교수자용 ZIP을 선택하세요.');
        }
        if (response.status === 413) return fail('서버의 업로드 한도를 넘었습니다 (413). 25 MiB 이하의 ZIP을 선택하거나 운영자에게 문의하세요.');
        if (response.status === 429 || response.status === 503) return fail('서버가 바쁩니다. 잠시 후 저장 전 확인을 다시 누르세요.');
        const result = await response.json().catch(() => null);
        if (request !== pending || archive.files[0] !== file) return;
        if (response.status === 400) {
          const message = typeof result?.message === 'string' ? result.message : '등록 자료 전체 ZIP을 확인하세요.';
          return fail(message + ' 파일을 다시 선택하세요.');
        }
        if (!response.ok || !valid(result?.preview)) {
          return fail('서버에서 확인 결과를 받지 못했습니다. 로그인 상태를 확인하고 다시 시도하세요.');
        }
        render(result.preview);
      } catch (_) {
        if (request === pending) fail(request.signal.aborted ?
          '확인 시간이 초과되었습니다. 선택한 파일로 다시 시도하세요.' :
          '연결할 수 없습니다. 네트워크를 확인하고 저장 전 확인을 다시 누르세요.');
      } finally {
        clearTimeout(timeout);
        if (request === pending) { pending = null; refresh(); }
      }
    });
    // A new selection invalidates both a pending response and a previously reviewed digest.
    archive.addEventListener('change', reset);
    none.addEventListener('change', schedule);
    due.addEventListener('input', schedule);
    due.addEventListener('change', schedule);
    form.addEventListener('submit', event => {
      if (pending || blocked) event.preventDefault();
    });
    window.addEventListener('pagehide', reset);
    panel.hidden = false;
    refresh();
  });
"""
