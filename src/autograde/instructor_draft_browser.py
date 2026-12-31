"""Draft-only in-memory saves; included in the instructor CSP-hashed script."""

SCRIPT = r"""
  document.querySelectorAll('[data-publication-choice]').forEach(panel => {
    const form = panel.closest('form');
    const button = form.querySelector('button[type=submit]');
    const original = button.textContent;
    const consent = panel.querySelector('[data-browser-consent]');
    const approval = form.querySelector('input[name=confirm]');
    const ide = panel.querySelector('input[value=ide]');
    function updateChoice() {
      approval.checked = false;
      const browser = !ide.checked;
      consent.hidden = !browser;
      consent.querySelectorAll('input').forEach(input => {
        input.checked = false;
        input.disabled = !browser;
        input.required = browser;
      });
      button.textContent = browser ? panel.dataset.browserButton : original;
    }
    panel.querySelectorAll('input[type=radio]').forEach(input => input.addEventListener('change', updateChoice));
    window.addEventListener('pageshow', updateChoice);
    updateChoice();
  });
  function termTime(input) {
    const day = new Date(input.valueAsNumber).getUTCDay();
    input.nextElementSibling.textContent = Number.isFinite(day) ?
      input.value.slice(0,10) + ' (' + '일월화수목금토'[day] + ') ' + input.value.slice(11,16) + ' KST' : '';
  }
  document.querySelectorAll('.term-dates input').forEach(input => {
    termTime(input);
    input.addEventListener('input', () => termTime(input));
    input.addEventListener('change', () => termTime(input));
    window.addEventListener('pageshow', () => termTime(input));
  });
  document.querySelectorAll('[data-term-picker]').forEach(panel => {
    function openSelection() {
      if (location.hash === '#semester-lessons') {
        panel.open = true;
        panel.querySelector('summary').focus({preventScroll:true});
        panel.scrollIntoView({block:'start'});
      }
    }
    openSelection();
    window.addEventListener('hashchange', openSelection);
    const all = panel.querySelector('[data-term-all]');
    if (!all) return;
    const fields = Array.from(panel.querySelectorAll('input[type=checkbox]:enabled'));
    const count = panel.querySelector('[data-term-count]');
    const save = panel.querySelector('button[type=submit]');
    const dates = [...panel.querySelectorAll('.term-week input')];
    const initialLabel = save.textContent;
    function showSelection() {
      const n = fields.filter(box => box.checked).length;
      const usingDates = dates.some(input => input.value || input.validity.badInput);
      dates.forEach(input => { input.required = usingDates; });
      save.textContent = usingDates ? '주간 일정 미리보기' : initialLabel;
      all.textContent = n === fields.length ? '선택 해제' : '전체 선택';
      count.textContent = n + '개 선택 · 총 ' + (n * 100).toLocaleString('ko-KR') + '점';
      save.disabled = !n;
    }
    all.hidden = false;
    all.addEventListener('click', () => {
      const check = fields.some(box => !box.checked);
      fields.forEach(box => { box.checked = check; });
      showSelection();
    });
    panel.addEventListener('change', showSelection);
    dates.forEach(input => input.addEventListener('input', showSelection));
    window.addEventListener('pageshow', showSelection);
    showSelection();
  });
  document.querySelectorAll('[data-term-checks] form').forEach(form => {
    const select = form.querySelector('[data-check-all]');
    const fields = Array.from(form.querySelectorAll('input[name^="check_"]'));
    const count = form.querySelector('[data-check-count]');
    const submit = form.querySelector('button[type=submit]');
    const review = form.elements.namedItem('trusted_code');
    function summary() {
      const n = fields.filter(box => box.checked).length;
      select.textContent = n === fields.length ? '전체 해제' : '전체 선택';
      count.textContent = fields.length + '개 중 ' + n + '개 선택';
      submit.disabled = !n;
    }
    function selectionChanged() {
      review.checked = false;
      summary();
    }
    fields.forEach(box => box.addEventListener('change', selectionChanged));
    select.addEventListener('click', () => {
      const checked = fields.some(box => !box.checked);
      fields.forEach(box => {box.checked = checked;});
      selectionChanged();
    });
    window.addEventListener('pageshow', selectionChanged);
    select.hidden = false;
    summary();
  });
  // One request per schedule, even when all ten checks are running. Only copy
  // status text, and only if the same draft revisions are still displayed.
  document.querySelectorAll('[data-term-overview]').forEach(panel => {
    let pending = Number(panel.dataset.checking);
    if (!pending) return;
    const message = panel.querySelector('[data-term-progress]');
    const review = panel.querySelector('[data-term-review-link]');
    const rows = [...panel.querySelectorAll('[data-term-revision]')];
    let guidance = message.textContent;
    let timer, controller, failures = 0, checks = 0;
    function schedule() {
      clearTimeout(timer);
      if (pending && !document.hidden && navigator.onLine !== false && !controller)
        timer = setTimeout(refresh, failures ? 8000 : 4000);
    }
    function stop(text) {
      pending = 0;
      message.textContent = text;
    }
    function progress() {
      message.textContent = '검증 대기·진행 중 ' + pending + '개 · 자동으로 확인하고 있습니다.' +
        (guidance ? ' ' + guidance : '');
    }
    async function refresh() {
      if (!pending || document.hidden || controller) return;
      controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 10000);
      try {
        const response = await fetch(location.href, {credentials:'same-origin', cache:'no-store',
          redirect:'error', signal:controller.signal});
        if ([401,403,404].includes(response.status))
          return stop('자동 확인을 중단했습니다. 로그인과 접근 권한을 확인하세요.');
        if (!response.ok) throw new Error('status');
        const next = new DOMParser().parseFromString(await response.text(), 'text/html')
          .querySelector('[data-term-overview]');
        if (!next) return stop('학기 일정을 다시 열어 주세요.');
        const fresh = [...next.querySelectorAll('[data-term-revision]')];
        if (fresh.length !== rows.length || rows.some((row,i) =>
          row.getAttribute('href') !== fresh[i].getAttribute('href') ||
          row.dataset.termRevision !== fresh[i].dataset.termRevision ||
          row.querySelector('.term-limits').textContent !== fresh[i].querySelector('.term-limits').textContent))
          return stop('과제 또는 일정이 변경됐습니다. 새로고침으로 최신 목록을 확인하세요.');
        rows.forEach((row,i) => {row.querySelector('.term-state').textContent =
          fresh[i].querySelector('.term-state').textContent;});
        // Keep the original, scoped review URL. A failed job can make the
        // review action available even when every row was initially queued.
        const available = !!next.querySelector('[data-check-review]');
        review.hidden = !available;
        review.toggleAttribute('data-check-review', available);
        guidance = next.querySelector('[data-term-progress]').textContent;
        pending = Number(next.dataset.checking);
        panel.dataset.checking = String(pending);
        failures = 0;
        if (!pending) return stop('검증이 끝났습니다. ' +
          (guidance || '회차별 결과를 확인하고 직접 공개하세요.'));
        progress();
      } catch {
        if (++failures >= 3) stop('자동 확인을 중단했습니다. 검증 상태 새로고침을 눌러 결과를 확인하세요.');
      } finally {
        clearTimeout(timeout);
        controller = null;
        if (pending && ++checks >= 90) stop('자동 확인 시간이 지났습니다. 검증 상태를 새로고침하세요.');
        schedule();
      }
    }
    window.addEventListener('pagehide', () => {clearTimeout(timer); controller?.abort();});
    window.addEventListener('pageshow', schedule);
    window.addEventListener('online', schedule);
    window.addEventListener('offline', () => {
      clearTimeout(timer);
      if (pending) message.textContent = '네트워크 연결 후 검증 상태를 다시 확인합니다.';
    });
    document.addEventListener('visibilitychange', schedule);
    progress();
    schedule();
  });
  document.querySelectorAll('[data-term-schedule]').forEach(panel => {
    panel.querySelector('[data-term-tip]').hidden = false;
    const rows = [...panel.querySelectorAll('[data-term-row]')];
    const notice = panel.querySelector('[data-term-notice]');
    // datetime-local represents Korean calendar fields, even on a lecturer's laptop abroad.
    // Shifting valueAsNumber avoids DST and timezone conversion in the browser.
    rows.forEach((row, index) => {
      const controls = row.querySelector('.term-move');
      controls.hidden = false;
      controls.addEventListener('click', event => {
        const button = event.target.closest('button[data-weeks]');
        if (!button) return;
        const weeks = Number(button.dataset.weeks);
        const inputs = rows.slice(index).flatMap(r => [...r.querySelectorAll('input[type=datetime-local]')]);
        const values = inputs.map(el => new Date(el.valueAsNumber + weeks * 7 * 86400000));
        const invalid = values.findIndex(d => !Number.isFinite(d.getTime()) || d.getUTCFullYear() < 1970
                                               || d.getUTCFullYear() > 9999);
        if (invalid !== -1) {
          inputs[invalid].focus();
          notice.textContent = '이동할 실습의 날짜를 모두 입력하고 다시 시도하세요. 일정은 바뀌지 않았습니다.';
          return;
        }
        if (index && values[0].getTime() <= rows[index-1].querySelector('input').valueAsNumber) {
          notice.textContent = '앞 실습과 시작 순서가 겹칩니다. 수령 시작을 직접 조정하세요.';
          return;
        }
        inputs.forEach((el,i) => {
          el.value = values[i].toISOString().slice(0,16);
          termTime(el);
        });
        notice.textContent = row.dataset.termRow + '회부터 ' + (rows.length-index) + '개 실습을 한 주 '
          + (weeks > 0 ? '미뤘습니다.' : '앞당겼습니다.') + ' 아직 저장되지 않았습니다.';
      });
    });
    panel.addEventListener('input', () => { notice.textContent = ''; });
  });
  const problemCount = document.querySelector('[data-problem-count]');
  if (problemCount) {
    const form = problemCount.closest('form');
    const description = form.querySelector('textarea[name=description]');
    description.setAttribute('aria-describedby', problemCount.id);
    let pending = null;
    const measure = () => {
      if (pending !== null) cancelAnimationFrame(pending);
      pending = null;
      // Count Unicode code points like Python, without silently clipping a paste at maxlength.
      let n = 0;
      for (const ch of description.value) n++;
      const message = n > 20000 ? '문제 설명을 ' + (n - 20000).toLocaleString('ko-KR') + '자 줄여 주세요.' : '';
      description.setCustomValidity(message);
      description.setAttribute('aria-invalid', String(!!message));
      problemCount.textContent = (message ? message + ' ' : '') + n.toLocaleString('ko-KR') + ' / 20,000자 · 줄바꿈 포함';
    };
    // Some editors emit thousands of input events for a single multiline
    // paste. Leave native paste/undo intact and count once before repaint.
    description.addEventListener('input', () => {
      if (pending !== null) return;
      description.setCustomValidity('');
      pending = requestAnimationFrame(measure);
    });
    description.addEventListener('change', measure);
    form.addEventListener('submit', event => {
      measure();
      if (!description.reportValidity()) event.preventDefault();
    }, true);
    measure();
  }
  const settings = document.querySelector('[data-language-settings]');
  // Python-only courses post a fixed platform. Keep editor and autosave handlers active.
  if (settings && settings.querySelector('select[name=platform]')) {
    const language = settings.querySelector('[name=language]');
    const platform = settings.querySelector('[name=platform]');
    const linux = platform.querySelector('[value=linux]');
    const windows = platform.querySelector('[value=windows]');
    const nativeLabel = linux.textContent;
    let nativePlatform = platform.value;
    const refresh = () => {
      const python = language.value === 'python';
      const hint = settings.querySelector('[data-python-hint]');
      const warning = settings.querySelector('[data-language-warning]');
      if (hint) hint.hidden = !python;
      if (warning) warning.hidden = language.value === settings.dataset.savedLanguage;
      if (python && !windows.disabled) nativePlatform = platform.value;
      if (python) platform.value = 'linux';
      else if (windows.disabled) platform.value = nativePlatform;
      windows.disabled = windows.hidden = python;
      linux.textContent = python ? '모든 OS · IDE 내장 Python 3.12' : nativeLabel;
    };
    language.addEventListener('change', refresh);
    settings.addEventListener('autograde:language-saved', refresh);
    refresh();
  }
  // Before a draft has a revision, its course-scoped creation key is the
  // receipt. Reconcile a lost response with a read, never a background POST.
  document.querySelectorAll('form[data-form-kind="tariff"]').forEach(form => {
    const preview = form.querySelector('#tariff-preview');
    const fields = ['free_minutes','block_minutes','block_fee','fee_limit'].map(name => form.elements.namedItem(name));
    const limit = fields[3];
    function update() {
      fields.forEach(el => el.setCustomValidity(''));
      preview.hidden = false;
      preview.classList.remove('warning');
      const invalid = fields.find(el => !el.validity.valid || !/^[1-9][0-9]{0,5}$/.test(el.value));
      if (invalid) {
        preview.classList.add('warning');
        preview.textContent = invalid.labels[0].textContent + '에 ' + invalid.min + '~' + invalid.max + ' 사이의 정수를 입력하세요.';
        invalid.setCustomValidity(preview.textContent);
        return;
      }
      const [free, unit, price, cap] = fields.map(el => el.valueAsNumber);
      if (cap < 4 * price || cap > 12 * price) {
        preview.classList.add('warning');
        preview.textContent = '최대 요금은 ' + (4*price).toLocaleString('ko-KR') + '~' + (12*price).toLocaleString('ko-KR') + '원으로 설정하세요.';
        limit.setCustomValidity(preview.textContent);
        return;
      }
      preview.textContent = '공개 예제　' + [[free, 0], [free + 2*unit, price*2], [free+1, price]]
        .map(([minutes, fee]) => minutes + '분 → ' + fee.toLocaleString('ko-KR') + '원').join('　·　');
    }
    form.addEventListener('input', update);
    window.addEventListener('pageshow', update);
    update();
  });
  document.querySelectorAll('#assignment-author form[data-dirty-guard], form[data-form-kind="tariff"]').forEach(creation => {
    const action = creation.getAttribute('action');
    const course = /^\/courses\/([a-z0-9_-]{1,96})\/instructor\/drafts$/.exec(action)?.[1];
    const key = creation.elements.namedItem('creation_key').value;
    const submit = creation.querySelector('button[type=submit]');
    const message = creation.querySelector('[data-creation-message]');
    const recover = creation.querySelector('[data-creation-recover]');
    const open = creation.querySelector('[data-created-draft]');
    let sent;
    async function request(rechecking) {
      if (!course || draftSavePending || !open.hidden) return;
      if (rechecking ? recover.hidden : !recover.hidden) return;
      const options = {credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        headers: {'Accept': 'application/json'}};
      let url = action;
      if (rechecking) {
        url += '/creation-status?' + new URLSearchParams({creation_key: key});
      } else {
        sent = fingerprint(creation);
        options.method = 'POST';
        options.body = new URLSearchParams(new FormData(creation));
        options.body.set('inline_create', 'yes');
      }
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), rechecking ? 15000 : 30000);
      draftSavePending = submit.disabled = recover.disabled = true;
      message.textContent = rechecking ? '첫 저장 기록을 확인하고 있습니다. 입력은 다시 보내지 않습니다.' :
        '비공개 초안을 저장하고 있습니다. 저장한 뒤 코드와 테스트를 작성할 수 있습니다.';
      try {
        const response = await fetch(url, {...options, signal: controller.signal});
        if (!rechecking && response.status === 413) {
          message.textContent = '입력이 너무 커서 전송하지 못했습니다. 입력은 유지됩니다. 문제 설명이 2만 자 이내라면 관리자에게 초안 전송 한도(256 KiB)를 확인해 주세요.';
          return;
        }
        if ([401,403].includes(response.status)) {
          message.textContent = '로그인 또는 수업 권한을 확인하세요. 입력은 유지했습니다. 이 탭을 두고 새 탭에서 로그인과 초안 목록을 확인하세요.';
          return;
        }
        if (response.status === 404) {
          message.textContent = '등록할 수업이나 초안을 찾지 못했습니다. 입력은 유지했습니다. 새 탭에서 수업과 초안 목록을 확인하세요.';
          return;
        }
        if (!response.headers.get('Content-Type')?.toLowerCase().includes('application/json')) throw Error();
        const receipt = await response.json();
        if (!rechecking && response.status === 400 && receipt?.error?.code === 'draft_input') {
          message.textContent = '저장되지 않았습니다. ' + receipt.error.message + ' 입력은 유지했습니다.';
          return;
        }
        if (!response.ok || receipt?.ok !== true || receipt.course_key !== course || receipt.creation_key !== key)
          throw Error();
        if (rechecking && receipt.draft_id === null) {
          recover.hidden = true;
          message.textContent = '저장 기록이 없습니다. 입력을 확인하고 다시 저장하세요. 자동으로 전송하지 않았습니다.';
          return;
        }
        if (typeof receipt.draft_id !== 'string' || !/^draft_[A-Za-z0-9_-]{1,120}$/.test(receipt.draft_id)) throw Error();
        const target = new URL(action + '/' + receipt.draft_id, location.origin);
        for (const field of ['q', 'visibility', 'page']) {
          const input = creation.elements.namedItem(field);
          if (input) target.searchParams.set(field, input.value);
        }
        recover.hidden = true;
        open.href = target.href;
        open.hidden = false;
        if (sent !== fingerprint(creation)) {
          message.textContent = '첫 요청의 초안이 저장됐습니다. 전송 후 수정한 내용은 아직 이 탭에만 있습니다. 저장된 초안을 새 탭에서 열어 수정 사항을 반영하세요.';
          return;
        }
        message.textContent = rechecking
          ? '이 요청의 저장 기록이 있습니다. 현재 탭의 입력을 보존했습니다. 새 탭에서 저장된 초안과 비교하세요.'
          : '비공개 초안 저장을 확인했습니다. 저장된 초안에서 계속 작성하세요.';
        if (!rechecking) {
          baselines.set(creation, sent);
          creation.removeAttribute('data-recovered');
          showStatus(creation, '서버 저장 완료');
          if (guarded.some(other => other !== creation && dirty(other))) {
            message.textContent = '초안을 저장했습니다. 다른 영역에 저장하지 않은 입력이 있어 이 화면을 유지합니다. 저장된 초안은 새 탭에서 확인하세요.';
            return;
          }
          location.assign(target.href);
        }
      } catch (_) {
        recover.hidden = false;
        message.textContent = '첫 저장 결과를 확인하지 못했습니다. 입력은 유지했습니다. 연결과 로그인을 확인한 뒤 저장 상태를 다시 확인하세요.';
      } finally {
        clearTimeout(timeout);
        draftSavePending = recover.disabled = false;
        submit.disabled = !recover.hidden || !open.hidden;
      }
    }
    creation.addEventListener('submit', event => {
      if (event.defaultPrevented) return;
      event.preventDefault();
      request(false);
    });
    recover.addEventListener('click', () => request(true));
  });
  const inlineForms = guarded.filter(form => form.hasAttribute('data-inline-draft-save'));
  if (inlineForms.length) {
    const overview = document.querySelector('[data-draft-save-overview]');
    const failedForm = inlineForms.find(form => form.hasAttribute('data-recovered'));
    for (const form of inlineForms) {
      form.addEventListener('change', event => {
        if (event.target?.type !== 'file') return;
        const approval = form.querySelector('[name=starter_confirm],[name=grading_confirm]');
        if (approval) approval.checked = false;
      });
    }
    const announce = text => { if (overview) overview.textContent = text; };
    const value = (form, name) => [...form.elements].find(el => el.name === name);
    const scope = form => form.getAttribute('action').replace(/\/(?:uploads\/(?:starter|solution|negative)|python-code\/(?:starter|grading)|starter-template|grading-template)$/, '');
    const setValues = (form, values) => {
      [...form.elements].forEach(el => {
        if (!Object.hasOwn(values, el.name) || ['hidden', 'file', 'submit', 'button'].includes(el.type)) return;
        if (el.type === 'checkbox') el.checked = values[el.name] === true;
        else el.value = String(values[el.name] ?? '');
      });
      if (form.querySelector('[data-draft-schedule]')) form.dispatchEvent(new Event('autograde:server-values'));
      const editor = form.querySelector('[data-case-editor]');
      if (editor) editor.dispatchEvent(new Event('autograde:server-values'));
    };
    const clean = form => { form.removeAttribute('data-recovered'); baselines.set(form, fingerprint(form)); };
    let needsReview = false;
    let uncertain = null;
    const recovery = document.querySelector('[data-draft-recovery]');
    const recoverButton = document.querySelector('[data-draft-recover]');
    const conflict = document.querySelector('[data-draft-conflict]');
    const serverValues = document.querySelector('[data-draft-server-values]');
    const editors = new Map();
    const sourceSection = form => {
      const action = form.getAttribute('action');
      if (/\/(?:uploads\/starter|starter-template|python-code\/starter)$/.test(action)) return 'starter';
      if (/\/(?:uploads\/(?:solution|negative)|grading-template|python-code\/grading)$/.test(action)) return 'grading';
      return '';
    };
    const syncEditors = language => {
      document.querySelectorAll('[data-zip-options]').forEach(el => { el.open = language !== 'python'; });
      // Never hide code typed while another request was changing the draft language.
      document.querySelectorAll('[data-python-editor]').forEach(el => {
        el.hidden = language !== 'python' && !el.querySelector('[data-save-conflict]');
      });
    };
    document.querySelectorAll('[data-python-editor]').forEach(panel => {
      const section = panel.dataset.pythonEditor;
      const button = panel.querySelector('[data-open-code]');
      const message = panel.querySelector('[data-editor-message]');
      const editor = panel.querySelector('[id^="edit-"]');
      const form = editor.querySelector('form');
      const action = form.getAttribute('action');
      const fields = [...form.querySelectorAll('textarea[data-python-source]')];
      const label = button.textContent;
      let generation = 0;
      const count = el => {
        const bytes = new TextEncoder().encode(el.value).length;
        panel.querySelector('[data-code-size="' + el.name + '"]').textContent =
          el.value.split('\n').length + '줄 · ' + bytes.toLocaleString('ko-KR') + ' / 32,768 바이트';
        el.setCustomValidity(bytes > 32768 ? '32 KiB를 넘는 파일은 ZIP으로 등록하세요.' : '');
      };
      const close = text => {
        generation++;
        editor.hidden = true; button.textContent = label; button.setAttribute('aria-expanded', 'false');
        for (const el of fields) { el.value = ''; count(el); }
        form.querySelectorAll('input[type=checkbox]').forEach(el => { el.checked = false; });
        clean(form);
        message.textContent = text || '';
      };
      editors.set(form, {close, editor, section});
      for (const el of fields) el.addEventListener('input', () => {
        count(el);
        const confirm = value(form, 'starter_confirm');
        if (confirm) confirm.checked = false;
      });
      button.addEventListener('click', async () => {
        if (draftSavePending || needsReview) {
          message.textContent = '진행 중인 저장 결과를 먼저 확인하세요.'; return;
        }
        if (!editor.hidden) {
          if (dirty(form) && !window.confirm('저장하지 않은 코드 변경을 버리고 편집기를 닫을까요?')) return;
          if (form.hasAttribute('data-save-conflict')) {
            value(form, 'revision').value = document.querySelector('[data-draft-revision]').textContent.trim();
            form.removeAttribute('data-save-conflict');
            panel.hidden = settings?.dataset.savedLanguage !== 'python';
          }
          close(); button.focus(); return;
        }
        if (settings && settings.querySelector('[name=language]').value !== 'python') {
          message.textContent = '언어 변경을 저장하거나 Python으로 되돌리세요.'; return;
        }
        const revision = Number(value(form, 'revision').value);
        const epoch = ++generation;
        button.disabled = true; message.textContent = '저장된 코드를 불러오는 중입니다.';
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 15000);
        try {
          const response = await fetch(action + '?revision=' + revision, {credentials: 'same-origin', cache: 'no-store',
            redirect: 'error', headers: {'Accept': 'application/json'}, signal: controller.signal});
          const data = await response.json();
          if (epoch !== generation) return;
          if (!response.ok && data?.error?.code === 'editor_unavailable') {
            message.textContent = data.error.message; return;
          }
          if (!response.ok || data?.ok !== true || data.section !== section || data.revision !== revision ||
              Number(value(form, 'revision').value) !== revision || fields.some(el => typeof data.sources?.[el.name] !== 'string')) {
            throw Error('invalid source response');
          }
          for (const el of fields) { el.value = data.sources[el.name]; count(el); }
          clean(form); showStatus(form, '이 영역의 코드를 수정한 뒤 저장하세요.');
          editor.hidden = false; button.setAttribute('aria-expanded', 'true');
          button.textContent = '코드 편집기 닫기'; message.textContent = '';
          fields[0].focus();
        } catch (_) {
          if (epoch === generation) message.textContent = '코드를 열 수 없습니다. 연결·로그인과 최신 저장 버전을 확인하고 다시 시도하세요.';
        } finally {
          clearTimeout(timeout); button.disabled = false;
        }
      });
      window.addEventListener('pagehide', () => { if (!dirty(form)) close(); });
    });
    if (settings) syncEditors(settings.dataset.savedLanguage);
    const validReceipt = (receipt, path, previous) => receipt?.ok === true && receipt.path === path &&
      receipt.previous_revision === previous && receipt.revision === previous + 1 &&
      Array.isArray(receipt.summary) && receipt.summary.length === 5 && receipt.values && receipt.uploads && typeof receipt.can_check === 'boolean';
    const reviewNeeded = (attempt, message) => {
      uncertain = attempt; needsReview = true;
      if (recovery) recovery.hidden = false;
      if (conflict) conflict.hidden = true;
      showStatus(attempt.form, message + ' 입력·파일 선택은 유지했습니다. 위의 ‘저장 상태 다시 확인’을 누르세요.');
      announce('저장 여부 확인 필요 · 자동 재전송하지 않습니다.');
    };
    const compareServer = receipt => {
      if (!conflict || !serverValues) return;
      const labels = {title: '과제 제목', description: '문제 설명', language: '언어', platform: '개발 환경',
        result_policy: '점수 공개 시점', opens_at: '수령 시작', due_at: '제출 마감', no_deadline: '마감 없음', negative_score: '오답 예상 점수'};
      const testLabels = {title: '이름', input: '입력', output: '출력', weight: '배점', evaluation: '평가 요소', hint: '힌트', public: '공개 여부', practice: '제출 전 연습 예제'};
      const label = key => {
        const test = /^test_(\d+)_(.+)$/.exec(key);
        return test ? `테스트 ${Number(test[1]) + 1} · ${testLabels[test[2]] || test[2]}` : labels[key] || key;
      };
      serverValues.textContent = `서버 저장 버전 ${receipt.revision} · ${receipt.updated_at} KST\n\n` +
        Object.entries(receipt.values).filter(([, v]) => v !== '').map(([k, v]) => `${label(k)}: ${v}`).join('\n') +
        '\n\n등록 파일: ' + Object.entries(receipt.uploads).map(([role, upload]) => `${role}: ${upload.files.join(', ')}`).join(' / ');
      conflict.hidden = false; conflict.open = true;
    };
    const renderReceipt = receipt => {
      const setText = (selector, text) => {
        const el = document.querySelector(selector); if (el) el.textContent = text;
      };
      setText('[data-draft-title]', receipt.title);
      setText('[data-draft-language]', receipt.language_label || receipt.language);
      if (settings) {
        if (settings.dataset.savedLanguage !== receipt.language) syncEditors(receipt.language);
        settings.dataset.savedLanguage = receipt.language;
        settings.dispatchEvent(new Event('autograde:language-saved'));
      }
      document.querySelectorAll('[data-source-filename]').forEach(el => {
        el.textContent = (el.dataset.sourceFilename || '') + receipt.source_filename;
      });
      document.querySelectorAll('[data-python-validation]').forEach(el => { el.hidden = receipt.language !== 'python'; });
      document.querySelectorAll('[data-zip-validation]').forEach(el => { el.hidden = receipt.language === 'python'; });
      document.querySelectorAll('[data-registered-starter]').forEach(el => { el.hidden = !receipt.uploads.starter; });
      document.querySelectorAll('[data-starter-needed]').forEach(el => { el.hidden = !!receipt.uploads.starter; });
      const replacing = !!receipt.uploads.starter;
      document.querySelectorAll('[data-starter-replacement]').forEach(el => { el.hidden = !replacing; });
      document.querySelectorAll('[data-starter-registration]').forEach(panel => {
        const approval = panel.querySelector('input[type=checkbox]');
        const expected = replacing ? 'replace' : 'yes';
        if (approval.value !== expected) approval.checked = false;
        approval.value = expected;
        panel.querySelector('span').hidden = !replacing;
        const button = panel.querySelector('button');
        button.textContent = replacing ? button.dataset.replace : button.dataset.register;
        button.classList.toggle('danger', replacing);
      });
      document.querySelectorAll('[data-draft-deadline-warning]').forEach(el => {
        el.hidden = !receipt.deadline_warning;
        el.textContent = receipt.deadline_warning || '';
      });
      document.querySelectorAll('[data-registered-grading]').forEach(el => { el.hidden = !receipt.has_grading_zip; });
      setText('[data-draft-revision]', String(receipt.revision));
      setText('[data-draft-updated]', receipt.updated_at);
      document.querySelectorAll('[data-draft-summary-value]').forEach((el, index) => { el.textContent = receipt.summary[index]; });
      document.querySelectorAll('[data-upload-state]').forEach(el => {
        const upload = receipt.uploads[el.dataset.uploadState];
        el.textContent = upload ? `서버 등록됨 · ${upload.size_bytes} bytes · ${upload.files.join(', ')}` : '아직 등록된 파일이 없습니다.';
      });
      setText('[data-grading-receipt]', receipt.grading_status);
      document.querySelectorAll('[data-practice-saved]').forEach(panel => {
        const preview = receipt.practice_preview;
        panel.hidden = !preview;
        panel.querySelector('[data-practice-summary]').textContent = preview?.summary || '';
        panel.querySelector('details').hidden = !preview?.text;
        panel.querySelector('pre').textContent = preview?.text || '';
      });
      const review = receipt.case_review;
      document.querySelectorAll('[data-saved-case-review]').forEach(el => {
        el.hidden = !review;
        el.classList.toggle('warning', !!(review?.blocker || review?.notes?.length));
        el.querySelector('[data-case-saved-summary]').textContent = review?.summary || '';
        const warning = el.querySelector('[data-case-blocker]');
        warning.textContent = review?.blocker || '';
        warning.hidden = !review?.blocker;
        const duplicates = el.querySelector('[data-case-duplicates]');
        duplicates.hidden = !(review?.notes?.length || review?.blocker);
        duplicates.querySelector('[data-review-description]').hidden = !review?.description_mismatch;
        duplicates.querySelector('p').replaceChildren();
        for (const note of review?.notes || []) {
          duplicates.querySelector('p').append(note,document.createElement('br'));
        }
      });
      document.querySelectorAll('[data-grading-receipt]').forEach(el => el.classList.toggle('warning', !receipt.has_grading_zip));
      document.querySelectorAll('[data-recheck]').forEach(el => { el.hidden = false; });
      document.querySelectorAll('#missing-validation-materials').forEach(el => { el.hidden = true; });
      const next = receipt.can_check ? '검증을 시작할 수 있습니다.' :
        review?.description_mismatch ? '문제 설명과 채점 기준이 다릅니다. 설명 또는 채점 기준을 수정하고 저장하세요.' :
        review?.blocker ? '채점 기준을 수정하고 저장하세요.' :
        '검증 전에 등록할 자료 · ' + (receipt.missing_materials || []).join(', ');
      setText('[data-draft-check-status]', '저장 버전 ' + receipt.revision + ' · ' + next);
      document.querySelectorAll('form').forEach(form => {
        const action = form.getAttribute('action');
        if (action === receipt.path + '/checks') {
          form.querySelectorAll('button[type=submit],button:not([type])').forEach(button => {
            button.disabled = !receipt.can_check;
            if (review?.blocker) button.setAttribute('aria-describedby','case-review-blocker');
            else button.removeAttribute('aria-describedby');
          });
        }
      });
      // Any edit invalidates the previous check. Never retain an old publish
      // confirmation, and never automatically enqueue validation or publication.
      document.querySelectorAll('[data-saved-check]').forEach(el => { el.remove(); });
      setText('#draft-publish', '5. 학생 공개 · 자료가 변경되었습니다. 현재 저장 버전을 검증한 뒤 공개할 수 있습니다.');
    };
    const applyReceipt = (attempt, receipt) => {
      const {form, before, previous, path, importing, tests, fileFields, chosen} = attempt;
      const unchanged = fingerprint(form) === before && fileFields.every(el => el.files === chosen.get(el));
      const testsConflict = importing && tests && dirty(tests);
      const languageChanged = settings && settings.dataset.savedLanguage !== receipt.language;
      const linked = new Set();
      for (const [candidate, panel] of editors) {
        if (candidate !== form && (languageChanged || sourceSection(form) === panel.section)) {
          if (dirty(candidate)) {
            linked.add(candidate);
            candidate.setAttribute('data-save-conflict', '');
            showStatus(candidate, '저장 중 코드가 변경되었습니다. 입력을 보존했습니다. 새 탭의 최신 코드와 비교하세요.');
          } else panel.close('저장본이 변경되었습니다. 편집기를 열면 새 코드를 불러옵니다.');
        }
      }
      document.querySelectorAll('form').forEach(candidate => {
        const action = candidate.getAttribute('action') || '';
        if (!(action === path || action.startsWith(path + '/')) || (testsConflict && candidate === tests) || linked.has(candidate)) return;
        if (action === path + '/checks' || candidate === form || (sourceSection(form) &&
            sourceSection(candidate) === sourceSection(form))) {
          for (const name of ['trusted_code', 'starter_confirm', 'grading_confirm', 'template_confirm']) {
            const approval = value(candidate, name);
            if (approval) approval.checked = false;
          }
        }
        ['revision', 'delete_revision'].forEach(name => {
          const field = value(candidate, name);
          if (field && field.value === String(previous)) field.value = String(receipt.revision);
        });
      });
      if (unchanged) {
        if (!importing) setValues(form, receipt.values);
        fileFields.forEach(el => { if (el.files === chosen.get(el)) el.value = ''; });
        clean(form);
      } else form.setAttribute('data-recovered', '');
      if (importing && tests) {
        if (testsConflict) {
          tests.setAttribute('data-save-conflict', '');
          showStatus(tests, '채점 템플릿 저장 중 테스트 입력이 변경되었습니다. 입력을 유지했습니다. 최신 서버 테스트와 새 탭에서 비교한 뒤 반영하세요.');
        } else { setValues(tests, receipt.values); clean(tests); showStatus(tests, '채점 템플릿의 테스트·배점이 서버에 저장되었습니다.'); }
      }
      renderReceipt(receipt);
      // A failed full-page POST may be retried by an in-place save.
      // Problem and test forms share a URL, so compare the actual form.
      if (form === failedForm) document.querySelector('[data-draft-input-error]')?.remove();
      if (unchanged && editors.has(form)) {
        editors.get(form).close('저장 완료 · 버전 ' + receipt.revision + ' · 다시 열어 확인할 수 있습니다.');
        form.closest('[data-python-editor]').querySelector('[data-open-code]').focus();
      }
      const suffix = unchanged ? '이 영역의 내용이 서버에 저장되었습니다.' : '전송한 내용은 저장되었고, 저장 중 새로 입력한 내용은 아직 미저장입니다.';
      showStatus(form, `저장 완료 · 버전 ${receipt.revision} · ${suffix}`);
      announce(`서버 저장 완료 · 버전 ${receipt.revision} · ` + (guarded.some(dirty) ? '다른 미저장 입력이 남아 있습니다.' : '모든 입력이 서버 저장 내용과 일치합니다.'));
    };
    if (recoverButton) recoverButton.addEventListener('click', async () => {
      if (!uncertain || draftSavePending) return;
      const attempt = uncertain;
      const {form, path, previous, requestKey, kind} = attempt;
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 15000);
      draftSavePending = true; recoverButton.disabled = true;
      showStatus(form, '서버 저장 기록 확인 중 · 입력은 다시 전송하지 않습니다.');
      try {
        const query = new URLSearchParams({revision: String(previous), save_request: requestKey, save_kind: kind});
        const response = await fetch(path + '/save-state?' + query, {method: 'GET', credentials: 'same-origin', cache: 'no-store',
          redirect: 'error', headers: {'Accept': 'application/json'}, signal: controller.signal});
        if (!response.ok || !(response.headers.get('Content-Type') || '').toLowerCase().includes('application/json')) throw Error('unconfirmed');
        const state = await response.json();
        const receipt = state?.receipt;
        if (state.ok !== true || state.path !== path || state.save_request !== requestKey || state.save_kind !== kind || state.previous_revision !== previous ||
            !receipt || !Number.isSafeInteger(receipt.revision) || !validReceipt(receipt, path, receipt.revision - 1)) throw Error('unconfirmed');
        if (state.status === 'saved' && state.request_saved === true && receipt.revision === previous + 1) {
          applyReceipt(attempt, receipt);
          needsReview = false; uncertain = null;
          if (recovery) recovery.hidden = true;
          announce(`서버 저장 기록 확인 완료 · 버전 ${receipt.revision} · ` + (guarded.some(dirty) ? '미저장 입력은 그대로 유지했습니다.' : '이어서 작성할 수 있습니다.'));
        } else if (state.status === 'not_saved' && state.request_saved === false && receipt.revision === previous) {
          needsReview = false; uncertain = null;
          if (recovery) recovery.hidden = true;
          showStatus(form, '서버에 저장되지 않은 상태를 확인했습니다. 입력·파일 선택은 유지했습니다. 이 영역의 저장 버튼으로 다시 저장하세요.');
          announce('저장 다시 시도 가능 · 자동으로 전송하지 않았습니다.');
        } else if (['conflict', 'locked'].includes(state.status)) {
          compareServer(receipt);
          showStatus(form, (state.request_saved ? '전송한 내용의 저장은 확인했지만 이후 서버 상태가 변경되었습니다. ' : '다른 창의 변경 또는 편집 잠금이 확인되었습니다. ') +
            `현재 서버 버전 ${receipt.revision} · 아래 서버 내용과 현재 입력을 비교하세요. 현재 입력과 이전 버전을 유지하며 자동으로 덮어쓰지 않습니다.`);
          announce('비교 필요 · 입력은 유지했습니다. 최신 초안을 새 탭에서 열어 작업을 이어갈 수 있습니다.');
        } else throw Error('unconfirmed');
      } catch (_) {
        showStatus(form, '서버 저장 상태를 아직 확인할 수 없습니다. 연결·로그인 상태를 확인한 뒤 ‘저장 상태 다시 확인’을 다시 누르세요. 입력·파일 선택은 유지했습니다.');
        announce('확인 실패 · 현재 입력 보존 · 다시 확인할 수 있습니다.');
      } finally {
        clearTimeout(timeout); draftSavePending = false; recoverButton.disabled = false;
      }
    });
    document.addEventListener('submit', event => {
      if (draftSavePending) {
        event.preventDefault(); announce('저장 결과를 확인하고 있습니다. 완료 후 다음 작업을 진행하세요.'); return;
      }
      const form = event.target;
      if ((needsReview || guarded.some(item => item.hasAttribute('data-save-conflict'))) &&
          /\/(checks|publish)$/.test(form.getAttribute('action'))) {
        event.preventDefault();
        announce('저장 상태와 충돌한 입력을 먼저 확인하세요. 검증·공개는 진행되지 않았습니다.');
        overview?.scrollIntoView?.({block: 'center'}); return;
      }
      if (!inlineForms.includes(form) || event.defaultPrevented) return;
      event.preventDefault();
      if (needsReview || form.hasAttribute('data-save-conflict')) {
        showStatus(form, '저장 상태 다시 확인으로 먼저 서버 기록을 확인하세요. 비교가 필요한 입력은 최신 초안과 비교해 주세요. 현재 입력은 유지되며 자동으로 다시 전송하지 않습니다.'); return;
      }
      const action = form.getAttribute('action');
      const path = scope(form);
      const tests = inlineForms.find(candidate => scope(candidate) === path && candidate.dataset.formKind === 'tests');
      const problem = inlineForms.find(candidate => scope(candidate) === path && candidate.dataset.formKind === 'problem');
      const importing = action.endsWith('/grading-template');
      const section = sourceSection(form);
      const languageChange = settings && form === problem && settings.querySelector('[name=language]').value !== settings.dataset.savedLanguage;
      if (languageChange && tests && dirty(tests)) {
        showStatus(form, '테스트·배점에 미저장 변경이 있습니다. 기존 언어로 돌아가 테스트를 먼저 저장하세요.'); return;
      }
      if ((languageChange || section) && inlineForms.some(other => other !== form && sourceSection(other) &&
          (languageChange || (section === sourceSection(other) && (editors.has(form) || editors.has(other)))) && dirty(other))) {
        showStatus(form, '같은 자료에 미저장 코드 또는 선택한 ZIP이 있습니다. 먼저 저장하거나 선택을 취소하세요.'); return;
      }
      if (settings && form !== problem && settings.querySelector('[name=language]').value !== settings.dataset.savedLanguage) {
        showStatus(form, '언어 변경을 먼저 저장하거나 기존 언어로 되돌린 뒤 등록하세요. 입력·파일 선택은 유지했습니다.'); return;
      }
      if (action.endsWith('/starter-template') && problem && dirty(problem)) {
        showStatus(form, '문제·일정의 미저장 입력을 먼저 저장하세요. 기본 템플릿의 README는 서버에 저장된 문제 설명으로 만듭니다.'); return;
      }
      if (importing && tests && dirty(tests)) {
        showStatus(form, '테스트·배점에 미저장 변경이 있습니다. 그 내용을 먼저 저장한 뒤 채점 템플릿으로 교체할지 확인하세요. 선택한 ZIP은 유지됩니다.'); return;
      }
      const before = fingerprint(form);
      const previous = Number(value(form, 'revision')?.value);
      if (!Number.isSafeInteger(previous) || previous < 1 || new URL(action, window.location.href).origin !== window.location.origin) {
        showStatus(form, '저장 주소 또는 버전을 확인할 수 없습니다. 최신 초안을 새 탭에서 확인하세요.'); return;
      }
      const data = new FormData(form);
      data.set('inline_save', 'yes');
      const requestKey = [...crypto.getRandomValues(new Uint8Array(16))].map(byte => byte.toString(16).padStart(2, '0')).join('');
      data.set('save_request', requestKey);
      const fileFields = [...form.querySelectorAll('input[type=file]')];
      const chosen = new Map(fileFields.map(el => [el, el.files]));
      const kind = action === path ? (form.dataset.formKind === 'tests' ? 'tests' : 'problem') :
        action.endsWith('/starter-template') ? 'uploads/starter' : action.slice(path.length + 1);
      const attempt = {form, before, previous, path, importing, tests, fileFields, chosen, requestKey, kind};
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 60000);
      draftSavePending = true;
      showStatus(form, uploadForm(form) ? '전송·서버 저장 확인 중 · 아직 저장 완료가 아닙니다. 코드 실행 검증은 저장 후 별도로 시작합니다.' : '서버에 저장 중 · 다른 영역의 입력은 유지됩니다.');
      announce('현재 영역을 저장하고 있습니다. 다른 영역은 계속 작성할 수 있습니다.');
      (async () => {
        try {
          const response = await fetch(action, {method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
            headers: {'Accept': 'application/json'}, body: uploadForm(form) ? data : new URLSearchParams(data), signal: controller.signal});
          if (response.status === 413 && editors.has(form)) {
            showStatus(form, '코드 전송 용량을 초과했습니다. 입력은 유지됩니다. ZIP을 사용하거나 관리자에게 편집기 업로드 한도 확인을 요청하세요.'); return;
          }
          if (response.status === 413 && (form === problem || form === tests)) {
            showStatus(form, form === problem
              ? '문제 설명을 저장하지 못했습니다. 입력은 유지됩니다. 2만 자 이내라면 관리자에게 초안 경로의 전송 한도(256 KiB)를 확인해 달라고 요청하세요.'
              : '테스트 전송 용량을 초과했습니다. 입력은 유지됩니다. 테스트 내용을 줄이거나 채점 ZIP으로 등록하세요.'); return;
          }
          const isJSON = (response.headers.get('Content-Type') || '').toLowerCase().includes('application/json');
          if (!isJSON) throw new Error('unconfirmed');
          const receipt = await response.json();
          if (!response.ok) {
            if (response.status === 400 && receipt?.error?.code === 'draft_input') {
              showStatus(form, `저장되지 않았습니다 · ${receipt.error.message} 입력·파일 선택은 유지했습니다.`);
              announce('입력을 수정한 뒤 이 영역만 다시 저장하세요.');
            } else reviewNeeded(attempt, '저장 결과 또는 권한을 확인해야 합니다.');
            return;
          }
          if (!validReceipt(receipt, path, previous)) throw new Error('unconfirmed');
          applyReceipt(attempt, receipt);
        } catch (_) {
          reviewNeeded(attempt, '저장 완료 응답을 확인하지 못했습니다. 서버에 저장되었을 수 있습니다.');
        } finally {
          clearTimeout(timeout); draftSavePending = false;
        }
      })();
    });
  }
"""
