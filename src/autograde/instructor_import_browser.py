"""Read-only assignment ZIP review and recoverable private draft import."""

SCRIPT = r"""
  document.querySelectorAll('[data-import-check]').forEach(panel => {
    if (typeof fetch !== 'function' || typeof AbortController !== 'function' || typeof FormData !== 'function') return;
    const form = panel.closest('form');
    const course = /^\/courses\/([a-z0-9_-]{1,96})\/instructor\/assignments\/import$/.exec(form.getAttribute('action'))?.[1];
    if (!course) return;
    const drafts = '/courses/' + course + '/instructor/drafts';
    const key = form.elements.namedItem('creation_key').value;
    const archive = form.querySelector('[data-assignment-archive]');
    const check = panel.querySelector('[data-import-preview]');
    const submit = form.querySelector('button[type=submit]');
    const recover = panel.querySelector('[data-import-recover]');
    const open = panel.querySelector('[data-import-open]');
    const status = panel.querySelector('[data-import-status]');
    const summary = panel.querySelector('[data-import-summary]');
    const none = form.querySelector('[name=no_deadline]');
    const due = form.querySelector('[name=due_at]');
    // A bounded header hint can reject a common wrong package before uploading.
    // Only the server can approve the complete archive and return its digest.
    const hints = new Map(Object.entries(JSON.parse(panel.dataset.archiveHints || '{}')));
    const termLink = form.closest('.assignment-import')?.querySelector('[data-term-import-link]');
    const workbookHint = '수업 묶음입니다. 압축을 풀지 않고 같은 ZIP을 다시 선택해 주세요.';
    async function wrongPackage(file) {
      if (typeof file.slice(0, 0).arrayBuffer !== 'function') return;
      const header = new Uint8Array(await file.slice(0, 126).arrayBuffer());
      if (header.length < 30 || new DataView(header.buffer).getUint32(0, true) !== 0x04034b50) return;
      const size = header[26] + header[27] * 256;
      if (!size || 30 + size > header.length) return;
      const name = String.fromCharCode(...header.subarray(30, 30 + size));
      if (name === 'READ-ME.txt' && typeof TextDecoder === 'function' &&
          new TextDecoder().decode(header.subarray(30 + size)).startsWith('Autograde · 교수자용 과제 등록 자료')) {
        return termLink ? workbookHint : '이 수업에서는 Python 수업 묶음을 가져올 수 없습니다.';
      }
      if (/^0[123]-(?:count|streak|best)-\d+\/main\.py$/.test(name))
        return '학생용 시작 ZIP입니다. ‘수업 묶음 만들기’에서 교수자용 ZIP을 받으세요.';
      return hints.get(name);
    }
    let pending, saving, digest, reviewed, sentFile, sent, requiresDeadline = false;
    const reviewedSelection = () => digest && digest.form === form && reviewed === archive.files[0];
    const schedule = () => {
      none.setCustomValidity(requiresDeadline && none.checked ?
        '마감 후 결과를 공개하려면 새 제출 마감을 입력하세요.' : '');
    };
    const refresh = () => {
      const busy = !!(pending || saving);
      const locked = busy || !recover.hidden || !open.hidden;
      archive.disabled = none.disabled = due.disabled = !!saving;
      check.disabled = locked || !archive.files.length || !archive.validity.valid;
      submit.disabled = locked || !reviewedSelection();
      check.classList.toggle('secondary', !!reviewedSelection());
      recover.disabled = busy;
      summary.setAttribute('aria-busy', String(busy));
      schedule();
    };
    const reset = () => {
      pending?.abort();
      pending = null;
      digest?.remove();
      digest = null;
      reviewed = null;
      requiresDeadline = false;
      summary.replaceChildren();
      summary.hidden = true;
      if (recover.hidden && open.hidden && !saving) {
        status.textContent = '';
        status.classList.remove('warning');
      }
      refresh();
    };
    const fail = message => {
      status.textContent = message;
      status.classList.add('warning');
    };
    const valid = data => data && /^[0-9a-f]{64}$/.test(data.sha256) &&
      [data.title, data.language_label, data.policy_label].every(s => typeof s === 'string' && s.trim()) &&
      (data.review_blocker === undefined || (typeof data.review_blocker === 'string' &&
        data.review_blocker.trim() && data.review_blocker.length <= 512)) &&
      [data.test_count, data.public_count, data.practice_count].every(Number.isInteger) &&
      data.test_count > 0 && data.test_count >= data.public_count && data.public_count >= data.practice_count &&
      data.practice_count >= 0 && Number.isFinite(data.max_score) && Number.isFinite(data.negative_score) &&
      data.max_score > data.negative_score && data.negative_score >= 0 && typeof data.requires_deadline === 'boolean';
    const render = (data, file) => {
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
      if (data.review_blocker) row('검증 전 수정 필요', data.review_blocker);
      summary.replaceChildren(heading, fields);
      requiresDeadline = data.requires_deadline;
      summary.hidden = false;
      digest = document.createElement('input');
      digest.type = 'hidden';
      digest.name = 'review_sha256';
      digest.value = data.sha256;
      form.append(digest);
      reviewed = file;
      showStatus(form, '');
      const correction = data.review_blocker ? '비공개 초안에서 테스트·배점을 수정한 뒤 검증하세요. ' : '';
      status.classList.toggle('warning', !!data.review_blocker);
      status.textContent = 'ZIP 확인 완료 · 아직 저장되지 않았습니다. ' + correction + (requiresDeadline ?
        '마감 후 결과를 공개하는 과제이므로 새 제출 마감을 입력하세요.' : '새 일정을 확인하고 비공개 초안으로 가져오세요.');
    };
    check.addEventListener('click', async () => {
      const file = archive.files[0];
      if (check.disabled || !file || !archive.reportValidity()) return;
      reset();
      const request = new AbortController();
      pending = request;
      refresh();
      status.textContent = '선택한 파일의 종류를 확인하고 있습니다.';
      const timeout = setTimeout(() => request.abort(), 60000);
      try {
        const hint = await wrongPackage(file);
        if (request !== pending || archive.files[0] !== file) return;
        showStatus(form, '');
        if (hint) {
          fail(hint + ' 서버로 전송하지 않았습니다.');
          if (hint === workbookHint && termLink) {
            const link = document.createElement('a');
            link.href = termLink.href;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.className = 'ui-action';
            link.textContent = '수업 묶음 가져오기 (새 탭)';
            status.append(' ', link);
          }
          return;
        }
        status.textContent = '서버에서 ZIP을 확인하고 있습니다. 초안을 만들거나 코드를 실행하지 않습니다.';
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
          const message = typeof result?.message === 'string' ? result.message : '교수자용 ZIP을 확인하세요.';
          return fail(message + ' 파일을 다시 선택하세요.');
        }
        if (!response.ok || !valid(result?.preview)) {
          return fail('서버에서 확인 결과를 받지 못했습니다. 로그인 상태를 확인하고 다시 시도하세요.');
        }
        render(result.preview, file);
      } catch (_) {
        if (request === pending) fail(request.signal.aborted ?
          '확인 시간이 초과되었습니다. 선택한 파일로 다시 시도하세요.' :
          '연결할 수 없습니다. 네트워크를 확인하고 저장 전 확인을 다시 누르세요.');
      } finally {
        clearTimeout(timeout);
        if (request === pending) { pending = null; refresh(); }
      }
    });
    // A lost POST may already have committed. Keep its key even if the user
    // changes the selection. Never upload again just to check the outcome.
    const message = (text, warning = true) => {
      status.textContent = text;
      status.classList.toggle('warning', warning);
      if (warning) status.focus();
    };
    const uncertain = reason => {
      recover.hidden = false;
      message(reason + ' 이 탭의 입력은 유지됩니다. ‘저장 여부 확인’을 누르면 ZIP을 다시 보내지 않고 기록만 조회합니다.');
    };
    const changedSinceSave = () => archive.files[0] !== sentFile || fingerprint(form) !== sent;
    const describeReceipt = () => {
      if (open.hidden) return;
      const changed = changedSinceSave();
      message('이전 요청으로 저장된 초안이 있습니다. ' + (changed ? '현재 선택한 ZIP과 일정은 추가로 저장되지 않았습니다. ' : '') +
        '새 탭에서 ZIP 내용과 일정을 확인하세요. 다른 파일은 새 가져오기 화면에서 등록하세요.', false);
      status.classList.toggle('warning', changed);
    };
    async function save(lookup) {
      if (pending || saving || !open.hidden || (lookup ? recover.hidden : !recover.hidden)) return;
      if (!lookup && (!reviewedSelection() || !form.reportValidity())) return;
      const request = new AbortController();
      const options = {mode: 'same-origin', credentials: 'same-origin', cache: 'no-store',
        redirect: 'manual', signal: request.signal, headers: {'Accept': 'application/json'}};
      let url = drafts + '/creation-status?' + new URLSearchParams({creation_key: key});
      if (!lookup) {
        sentFile = archive.files[0];
        sent = fingerprint(form);
        const body = new FormData(form);
        body.set('creation_key', key);
        body.set('inline_import', 'yes');
        url = form.action;
        options.method = 'POST';
        options.body = body;
      }
      saving = request;
      refresh();
      message(lookup ? '이전 요청의 저장 여부를 확인하고 있습니다.' : '선택한 ZIP을 비공개 초안으로 저장하고 있습니다.', false);
      showStatus(form, '');
      const timeout = setTimeout(() => request.abort(), lookup ? 15000 : 60000);
      try {
        const response = await fetch(url, options);
        if (request !== saving) return;
        const code = response.status;
        if (code === 401 || code === 403) {
          return message('로그인 또는 수업 권한 확인이 필요합니다 (' + code + '). 이 탭의 파일과 일정은 유지했습니다. 새 탭에서 다시 로그인한 뒤 수업과 초안 목록을 확인하세요.');
        }
        if (!lookup && code === 413)
          return message('업로드 한도를 넘었습니다 (413). 파일과 일정은 유지했습니다. 교수자용 ZIP이 25 MiB 이하라면 운영자에게 서버 한도 확인을 요청하세요.');
        if (code === 429)
          return message('요청이 많습니다 (429). 파일과 일정은 유지했습니다. 잠시 후 다시 시도하세요.');
        if (code >= 500)
          return uncertain('서버에서 저장 결과를 확인하지 못했습니다 (' + code + ').');
        const json = response.headers.get('Content-Type')?.split(';')[0].trim().toLowerCase() === 'application/json';
        const receipt = json ? await response.json().catch(() => null) : null;
        if (request !== saving) return;
        // Only import POSTs return teacher-facing domain errors. A proxy or
        // failed status lookup must never supply the text shown to the user.
        const error = !lookup && receipt?.ok === false ? receipt.error : null;
        const reason = typeof error?.message === 'string' && error.message.length <= 512
          ? error.message.trim() : '';
        if (code === 409) {
          const detail = error?.code === 'draft_conflict' && reason || '저장 여부를 확인한 뒤 다시 시도하세요.';
          return uncertain('초안 저장 충돌 (409). ' + detail);
        }
        if (!lookup && code === 400) {
          const detail = error?.code === 'draft_input' && reason || '교수자용 ZIP과 새 마감을 확인하세요.';
          return message('저장되지 않았습니다 (400). ' + detail + ' 파일과 일정은 유지했습니다.');
        }
        if (!response.ok || receipt?.ok !== true || receipt.course_key !== course || receipt.creation_key !== key)
          throw Error();
        if (lookup && receipt.draft_id === null) {
          recover.hidden = true;
          return message('아직 저장 기록이 없습니다. 파일과 일정을 확인하고 같은 화면에서 다시 가져오세요. 자동으로 전송하지 않았습니다.', false);
        }
        if (typeof receipt.draft_id !== 'string' || !/^draft_[A-Za-z0-9_-]{1,120}$/.test(receipt.draft_id)) throw Error();
        const target = new URL(drafts + '/' + receipt.draft_id, location.origin);
        for (const field of ['q', 'visibility', 'page']) {
          const input = form.elements.namedItem(field);
          if (input) target.searchParams.set(field, input.value);
        }
        recover.hidden = true;
        open.href = target.href;
        open.hidden = false;
        // Re-enable controls before comparing the current form to the sent one.
        saving = null;
        refresh();
        if (lookup || changedSinceSave()) {
          describeReceipt();
          open.focus();
          return;
        }
        message('비공개 초안을 저장했습니다. 초안에서 코드를 검증한 뒤 직접 공개하세요.', false);
        baselines.set(form, sent);
        form.removeAttribute('data-recovered');
        location.assign(target.href);
      } catch (_) {
        if (request === saving)
          uncertain(request.signal.aborted ? '응답 시간이 초과되었습니다.' : '저장 결과를 확인할 수 없습니다. 연결과 로그인을 확인하세요.');
      } finally {
        clearTimeout(timeout);
        if (request === saving) { saving = null; refresh(); }
      }
    }
    // A new selection invalidates both a pending preview and a previously reviewed digest.
    archive.addEventListener('change', async () => {
      // A large demonstration bundle never reaches the preview button. Read
      // only its first header locally and leave the size limit in effect.
      showDirty(form);
      reset();
      const file = archive.files[0];
      if (!file || file.size <= Number(archive.dataset.assignmentArchive)) return;
      const hint = await wrongPackage(file).catch(() => null);
      if (hint && archive.files[0] === file && !saving && recover.hidden && open.hidden)
        fail(hint + ' 서버로 전송하지 않았습니다.');
    });
    form.addEventListener('reset', () => queueMicrotask(reset));
    none.addEventListener('change', schedule);
    due.addEventListener('input', schedule);
    due.addEventListener('change', schedule);
    form.addEventListener('input', describeReceipt);
    form.addEventListener('change', describeReceipt);
    form.addEventListener('submit', event => {
      if (event.defaultPrevented) return;
      event.preventDefault();
      save(false);
    });
    recover.addEventListener('click', () => save(true));
    window.addEventListener('pagehide', () => {
      if (saving) {
        saving.abort();
        saving = null;
        uncertain('저장 확인이 중단되었습니다.');
        refresh();
      }
      if (pending) reset();
    });
    panel.hidden = false;
    refresh();
  });
"""
