"""Review a Python lesson selection or a ZIP before creating private drafts."""

SCRIPT = r"""
  document.querySelectorAll('form[data-term-import]').forEach(form => {
    const find = selector => form.querySelector(selector);
    const file = find('[name=file]');
    const catalog = find('[name=catalog]');
    const panel = find('[data-catalog-panel]');
    const choices = [...form.querySelectorAll('[data-include]')].map(box => ({
      kind:box.dataset.include, box, value:find('[data-value=' + box.dataset.include + ']'),
      info:box.closest('.score-row').querySelector('[data-score-info]')
    }));
    const spec = () => choices.filter(r => r.box.checked).map(r => r.kind + '-' + r.value.value).join(',');
    const usingCatalog = () => catalog && !catalog.disabled;
    const preview = find('[data-term-preview]');
    const hint = find('[data-term-hint]');
    const status = find('[data-term-status]');
    const summary = find('[data-term-summary]');
    const controls = find('[data-term-controls]');
    const deadline = find('[data-term-deadline]');
    const due = find('[name=due_at]');
    const confirmed = find('[name=confirmed]');
    const digest = find('[name=review_sha256]');
    const selection = find('[name=selection]');
    const submit = find('[type=submit]');
    const zipSubmitText = submit.textContent;
    const reminder = document.createElement('p');
    reminder.className = 'hint';
    submit.before(reminder);
    const announce = (message, warning = false) => {
      status.textContent = message;
      status.classList.toggle('warning', warning);
    };
    let request, reviewed;
    const current = () => usingCatalog() ? spec() : file.files.length === 1 ? file.files[0] : null;
    const refresh = () => {
      preview.disabled = !!request || !current() || (!usingCatalog() && !file.validity.valid);
      summary.setAttribute('aria-busy', String(!!request));
    };
    const reset = () => {
      request?.abort();
      request = reviewed = null;
      weekly.reset();
      digest.value = selection.value = due.value = '';
      reminder.textContent = '';
      due.setCustomValidity('');
      due.required = confirmed.checked = false;
      controls.hidden = controls.disabled = deadline.hidden = due.disabled = submit.disabled = true;
      summary.hidden = true;
      if (usingCatalog()) panel.hidden = false;
      preview.hidden = false;
      if (hint) hint.hidden = false;
      summary.replaceChildren();
      const archive = current();
      let problem = '';
      if (!usingCatalog() && archive && (!/\.zip$/i.test(archive.name) || !archive.size || archive.size > 64 * 1024 * 1024)) {
        problem = '내용이 있는 64 MiB 이하의 교수자용 ZIP 한 개를 선택하세요.';
      }
      file.setCustomValidity(problem);
      announce(problem, !!problem);
      refresh();
    };
    const element = (name, text) => {
      const node = document.createElement(name);
      if (text) node.textContent = text;
      return node;
    };
    function syncCatalog() {
      const stale = !!reviewed || !!request;
      for (const {box, value, info} of choices) {
        value.disabled = info.hidden = !box.checked;
        if (!box.checked || info.dataset.showing === value.value) continue;
        const sample = JSON.parse(value.selectedOptions[0].dataset.sample);
        info.querySelector('[data-task]').textContent = sample.task;
        info.querySelector('[data-title]').textContent = sample.title;
        const examples = info.querySelector('.score-example');
        examples.querySelectorAll('[data-example]').forEach(node => node.remove());
        for (const [input, output] of sample.rows) {
          const pair = element('div');
          pair.dataset.example = '';
          pair.append(element('code', input), element('code', output));
          examples.append(pair);
        }
        info.dataset.showing = value.value;
      }
      catalog.value = spec();
      const count = choices.filter(r => r.box.checked).length;
      find('[data-catalog-count]').textContent = count ? count + '문제 선택 · 문제당 100점' : '한 문제 이상 선택하세요.';
      reset();
      if (stale) announce('문제나 조건이 바뀌었습니다. 과제 목록을 다시 확인하세요.');
    }

    function sources() {
      const fromExamples = find('[data-source-catalog]');
      const fromZip = find('[data-source-zip]');
      const zip = find('[data-zip-panel]');
      const note = document.querySelector('[data-zip-note]');
      const show = active => {
        zip.hidden = file.disabled = active;
        file.required = panel.hidden = catalog.disabled = !active;
        submit.textContent = active ? '비공개 초안 만들기' : zipSubmitText;
        if (note) note.hidden = active;
        fromExamples.setAttribute('aria-pressed', String(active));
        fromZip.setAttribute('aria-pressed', String(!active));
        if (active) syncCatalog(); else reset();
      };
      const switchTo = active => {
        if (active === usingCatalog()) return;
        const url = new URL(location.href);
        url.hash = active ? 'examples' : '';
        history.pushState(history.state, '', url);
        show(active);
      };
      fromExamples.addEventListener('click', () => switchTo(true));
      fromZip.addEventListener('click', () => switchTo(false));
      panel.addEventListener('change', syncCatalog);
      window.addEventListener('hashchange', () => show(location.hash === '#examples'));
      window.addEventListener('pageshow', event => { if (event.persisted) show(location.hash === '#examples'); });
      if (panel.hasAttribute('data-restore-catalog') && location.hash !== '#examples') {
        history.replaceState(history.state, '', '#examples');
      }
      show(location.hash === '#examples');
      fromExamples.parentElement.hidden = false;
    }
    const validWorkbook = item => [item.practice_count, item.public_count].every(Number.isSafeInteger) &&
      0 <= item.practice_count && item.practice_count <= item.public_count && item.public_count <= item.test_count &&
      Number.isFinite(item.negative_score) && item.negative_score >= 0 && item.negative_score < item.max_score;
    const valid = data => data && typeof data.sha256 === 'string' && /^[0-9a-f]{64}$/.test(data.sha256) &&
      Number.isSafeInteger(data.available) && data.available >= 0 &&
      Array.isArray(data.items) && data.items.length > 0 && data.items.length <= 100 &&
      (data.workbook === undefined || (data.workbook === true && data.items.length <= 3)) &&
      data.items.every((item, index) => item && item.index === index && typeof item.title === 'string' &&
        (item.lesson === null || typeof item.lesson === 'string') && typeof item.blocked === 'string' &&
        Number.isSafeInteger(item.test_count) && item.test_count >= 0 &&
        Number.isFinite(item.max_score) && item.max_score >= 0 &&
        [item.complete, item.template, item.scheduled, item.requires_deadline].every(v => typeof v === 'boolean') &&
        (!data.workbook || validWorkbook(item)));


    // The first week is an input to the preview, never an implicit override
    // of the individual dates already reviewed by the instructor.
    function weekPlanner() {
      const enable = find('[data-week-toggle]');
      const panel = find('#term-planner');
      const start = find('#week-open'), end = find('#week-due');
      const button = find('[data-week-build]');
      const slots = find('[data-week-rows]');
      const tip = find('[data-week-tip]');
      const output = find('[name=schedule]');
      const week = 7 * 86400000, korea = 9 * 3600000;
      const key = () => [selection.value, start.value, end.value].join('|');
      const dates = n => [start.valueAsNumber + n * week, end.valueAsNumber + n * week];
      const valid = n => Number.isFinite(n) && n >= 0 && n < Date.UTC(10000, 0, 1);
      const allowed = n => valid(n) && n > Date.now() + korea;
      let plan = null;
      const changed = () => { confirmed.checked = false; update(); };
      function reset() {
        plan = null;
        output.value = start.value = end.value = tip.textContent = '';
        start.nextElementSibling.textContent = end.nextElementSibling.textContent = '';
        enable.checked = false;
        enable.setAttribute('aria-expanded', 'false');
        panel.hidden = start.disabled = end.disabled = output.disabled = true;
        slots.replaceChildren();
      }
      function notice(text, warning = false) {
        tip.textContent = text;
        tip.classList.toggle('warning', warning);
      }
      function field(row, label, name, time, i) {
        const wrap = element('div');
        const input = element('input');
        input.type = 'datetime-local';
        input.id = 'term-' + name + '-' + i;
        input.setAttribute('aria-describedby', input.id + '-note week-error-' + i);
        input.valueAsNumber = time;
        const text = element('label', label);
        text.htmlFor = input.id;
        const note = element('span');
        note.id = input.id + '-note';
        note.dataset.termTime = '';
        wrap.append(text, input, note);
        row.append(wrap);
        return input;
      }
      function move(i, weeks) {
        const fields = plan.rows.slice(i).flatMap(r => [r.open, r.close]);
        const values = fields.map(f => f.valueAsNumber + weeks * week);
        if (!values.every(valid) || !allowed(values[0]) ||
            (i && values[0] <= plan.rows[i - 1].open.valueAsNumber)) {
          notice('이동할 날짜와 시작 순서를 확인하세요. 이전 과제보다 늦고 현재 시각 이후여야 합니다. 일정은 바뀌지 않았습니다.', true);
          return;
        }
        fields.forEach((f, j) => { f.valueAsNumber = values[j]; });
        changed();
      }
      function buildRow({item}, i) {
        const row = element('section');
        row.dataset.weekRow = String(item.index);
        const title = element('h4', (reviewed.workbook ? '' : (i + 1) + '. ') + (item.title || '제목 없는 과제'));
        title.id = 'term-title-' + i;
        row.setAttribute('aria-labelledby', title.id);
        const pair = element('div');
        pair.className = 'term-dates';
        const times = dates(i);
        const open = field(pair, '수령 시작', 'open', times[0], i);
        const close = field(pair, '제출 마감', 'close', times[1], i);
        const error = element('p');
        error.dataset.weekError = '';
        error.className = 'warning';
        error.id = 'week-error-' + i;
        row.append(title, pair, error);
        const actions = element('div');
        actions.className = 'term-move';
        for (const delta of [1, -1]) {
          const btn = element('button', delta > 0 ? '여기부터 1주 미루기' : '여기부터 1주 앞당기기');
          btn.className = 'secondary';
          btn.type = 'button';
          btn.addEventListener('click', () => move(i, delta));
          actions.append(btn);
        }
        row.append(actions);
        return {row, open, close, error, index:item.index};
      }
      function validate() {
        const result = [];
        let first = '';
        plan.rows.forEach(({open, close, index, error}, i) => {
          for (const field of [open, close]) {
            const time = new Date(field.valueAsNumber);
            field.nextElementSibling.textContent = valid(time.getTime()) ?
              field.value.slice(0,10) + ' (' + '일월화수목금토'[time.getUTCDay()] + ') ' + field.value.slice(11) + ' KST' : '';
          }
          const a = open.valueAsNumber, b = close.valueAsNumber;
          const invalidOpen = !allowed(a) ? '미래의 수령 시작을 입력하세요.' :
            i && a <= plan.rows[i - 1].open.valueAsNumber ? '앞 과제보다 늦게 시작하도록 조정하세요.' : '';
          const invalidClose = !valid(b) || b <= a ? '제출 마감은 수령 시작보다 늦어야 합니다.' : '';
          const message = invalidOpen || invalidClose;
          open.setAttribute('aria-invalid', String(!!invalidOpen));
          close.setAttribute('aria-invalid', String(!!invalidClose));
          error.textContent = message;
          if (!first && message) first = (i + 1) + '번째 일정 · ' + message;
          result.push(index + '@' + open.value + '/' + close.value);
        });
        if (first) {
          notice(first, true);
          return false;
        }
        output.value = result.join(',');
        output.disabled = false;
        const last = plan.rows.reduce((a,b) => a.close.valueAsNumber > b.close.valueAsNumber ? a : b);
        notice(plan.rows.length + '개 일정 · ' + plan.rows[0].open.value.replace('T',' ') + '부터 ' +
               last.close.value.replace('T',' ') + ' 마감까지 · 한국 시간');
        return true;
      }
      function sync(chosen, unavailable) {
        const old = output.value;
        output.disabled = true;
        output.value = '';
        const active = enable.checked;
        panel.hidden = start.disabled = end.disabled = !active;
        enable.setAttribute('aria-expanded', String(active));
        const current = plan && plan.key === key();
        slots.disabled = slots.hidden = !active || !current;
        if (!active) return true;
        button.textContent = plan ? '개별 조정 지우고 다시 배치' : '일정 미리보기';
        const [a, b] = dates(0);
        const problem = unavailable ? '위에서 선택한 과제를 확인하세요.' :
          !start.value || !end.value ? '첫 주 일정을 입력하고 미리보기를 누르세요.' :
          !allowed(a) ? '수령 시작은 현재 시각 이후로 지정하세요.' :
          b <= a ? '제출 마감은 수령 시작보다 늦어야 합니다.' :
          !dates(chosen.length - 1).every(valid) ? '마지막 주의 연도가 9999년을 넘습니다.' : '';
        button.disabled = !!problem;
        if (problem || !current) {
          notice(problem || (plan ? '선택한 과제나 첫 주 일정이 바뀌었습니다. 다시 배치하면 개별 조정이 사라집니다.' :
            '미리보기에서 과제별 일정을 확인하세요.'), !!plan || !!(start.value && end.value && problem));
          return false;
        }
        const ok = validate();
        if (old !== output.value) confirmed.checked = false;
        return ok;
      }
      button.addEventListener('click', () => {
        if (!reviewed || button.disabled) return;
        const selected = reviewed.rows.filter(({box}) => !box.disabled && box.checked);
        plan = {key:key(), rows:selected.map(buildRow)};
        slots.replaceChildren(...plan.rows.map(r => r.row));
        slots.scrollTop = 0;
        changed();
        plan.rows[0].open.focus({preventScroll:true});
        tip.scrollIntoView({block:'nearest'});
      });
      for (const event of ['input', 'change']) panel.addEventListener(event, changed);
      enable.addEventListener('change', changed);
      return {reset, sync, enabled:() => enable.checked};
    }
    const weekly = weekPlanner();

    function update() {
      if (!reviewed) return;
      const {rows, available, count, message, search, matches, all, none} = reviewed;
      const query = search.value.trim().normalize().toLowerCase();
      for (const {row, item} of rows) {
        row.hidden = !item.title.normalize().toLowerCase().includes(query);
      }
      const visible = rows.filter(({row}) => !row.hidden);
      const eligible = visible.some(({box}) => !box.disabled);
      all.disabled = none.disabled = !eligible;
      all.textContent = query ? '검색 결과 선택' : reviewed.workbook ? '전체 선택' : '선택 가능한 과제 전체 선택';
      none.textContent = query ? '검색 결과 선택 해제' : '선택 해제';
      const chosen = rows.filter(({box, item}) => !item.blocked && box.checked);
      const total = chosen.length;
      const outside = chosen.filter(({row}) => row.hidden).length;
      matches.textContent = query ? (visible.length ? '검색 결과 ' + visible.length + '개' : '검색 결과가 없습니다.') : '';
      selection.value = chosen.map(({item}) => item.index).join(',');
      const score = reviewed.workbook ? ' · 합계 ' + chosen.reduce((n, {item}) => n + item.max_score, 0) + '점' : '';
      const capacity = reviewed.workbook && available >= rows.length ? '' : ' · 남은 초안 자리 ' + available + '개';
      count.textContent = total + '개 선택' + score + capacity;
      due.required = !weekly.enabled() && chosen.some(({item}) => item.requires_deadline);
      deadline.hidden = due.disabled = !due.required;
      if (!due.required) due.value = '';
      const invalid = due.required && due.value &&
        (!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(due.value) || !(Date.parse(due.value + '+09:00') > Date.now()));
      due.setCustomValidity(invalid ? '한국 시간 기준으로 현재보다 늦은 마감을 입력하세요.' : '');
      let issue = '';
      if (!available) issue = '새 초안을 만들 자리가 없습니다. 기존 초안을 정리한 뒤 목록을 다시 확인하세요.';
      else if (!rows.some(({item}) => !item.blocked)) issue = usingCatalog() ?
        '새로 만들 수 있는 문제가 없습니다. 아래 사유를 확인하거나 조건을 수정하세요.' :
        '가져올 수 있는 과제가 없습니다. 아래 사유를 확인하세요.';
      else if (!total) issue = usingCatalog() ? '초안으로 만들 문제를 한 개 이상 선택하세요.' : '가져올 과제를 한 개 이상 선택하세요.';
      else if (total > available) issue = '초안 자리가 부족합니다. 과제 ' + (total - available) + '개를 선택 해제하세요.';
      message.textContent = issue || (invalid ? due.validationMessage :
        due.required ? '마감 후 결과를 공개하는 과제에 새 제출 마감을 지정하세요. 한국 시간 기준입니다.' : '');
      message.classList.toggle('warning', !!(issue || invalid));
      const incomplete = chosen.filter(({item}) => !item.complete).length;
      const hiddenSelection = outside ? '검색 결과 밖에도 ' + outside + '개가 선택되어 있습니다. 검색을 지우고 전체 선택 내용을 확인하세요.' : '';
      const planned = weekly.sync(chosen, !!outside || !!issue);
      reminder.textContent = hiddenSelection || issue || (!planned ? '새 학기 주간 일정을 확인하세요.' : invalid ? due.validationMessage :
        total + '개를 비공개 초안으로 저장합니다.' + (incomplete ? ' 미완성 과제 ' + incomplete + '개가 포함됩니다.' : ''));
      reminder.classList.toggle('warning', !!(issue || invalid || incomplete || outside));
      confirmed.disabled = !!outside || !!issue || !planned;
      if (confirmed.disabled) confirmed.checked = false;
      submit.disabled = confirmed.disabled || !due.validity.valid || !confirmed.checked;
    }

    function render(archive, data) {
      const count = element('strong');
      count.dataset.termCount = '';
      count.setAttribute('aria-live', 'polite');
      const message = element('p');
      message.dataset.termMessage = '';
      message.setAttribute('role', 'status');
      const list = element('div');
      list.className = 'term-rows';
      const filter = element('div');
      filter.className = 'term-filter';
      const search = element('input');
      search.type = 'search';
      search.id = 'term-search';
      search.autocomplete = 'off';
      const label = element('label', '과제명 검색');
      label.htmlFor = search.id;
      const clear = element('button', '검색 지우기');
      clear.type = 'button';
      clear.className = 'secondary';
      const matches = element('p');
      matches.setAttribute('role', 'status');
      filter.append(search, clear);
      filter.hidden = label.hidden = data.items.length < 8;
      const rows = data.items.map(item => {
        const row = element('div');
        row.className = 'term-check';
        row.dataset.termEntry = '';
        const box = element('input');
        box.type = 'checkbox';
        box.dataset.termItem = String(item.index);
        box.disabled = !!item.blocked || !data.available;
        box.checked = !box.disabled && item.complete;
        const title = element('span', (data.workbook ? '' : (item.index + 1) + '. ') + (item.title || '제목 없는 과제'));
        const info = [item.template ? 'Hello World · 고정 채점' : '테스트 ' + item.test_count + '개', item.max_score + '점'];
        if (data.workbook) {
          info.push('예시 오답 예상 ' + item.negative_score + '점', '공개 ' + item.public_count + '개',
            '비공개 ' + (item.test_count - item.public_count) + '개', '제출 전 연습 ' + item.practice_count + '개');
        }
        if (item.lesson && /^\d\d-/.test(item.lesson)) info.unshift(item.lesson.slice(0,2) + '회 실습');
        if (item.scheduled) info.push('기존 일정 제외');
        if (item.requires_deadline) info.push('새 마감 필요');
        title.append(element('small', info.join(' · ')));
        if (item.blocked) title.append(element('small', '가져올 수 없음 · ' + item.blocked));
        else if (!item.complete) title.append(element('small', '미완성 · 과제 파일이나 테스트가 부족합니다. 초안에서 보완하세요.'));
        const label = element('label');
        label.append(box, title);
        row.append(label);
        list.append(row);
        return {item, box, row};
      });
      const actions = element('div');
      actions.className = 'case-tools';
      const changed = () => { confirmed.checked = false; update(); };
      const choice = (key, label, checked) => {
        const button = element('button', label);
        button.type = 'button';
        button.className = 'secondary';
        button.dataset[key] = '';
        button.disabled = !rows.some(({box}) => !box.disabled);
        button.addEventListener('click', () => {
          rows.forEach(({row, box}) => { if (!row.hidden && !box.disabled) box.checked = checked; });
          changed();
        });
        actions.append(button);
        return button;
      };
      const all = choice('termAll', '선택 가능한 과제 전체 선택', true);
      const none = choice('termNone', '선택 해제', false);
      search.addEventListener('keydown', event => { if (event.key === 'Enter') event.preventDefault(); });
      search.addEventListener('input', changed);
      clear.addEventListener('click', () => { search.value = ''; changed(); search.focus(); });
      list.addEventListener('change', changed);
      const heading = element('h4', usingCatalog() ? '2. 문제와 배점 확인' : '2. 가져올 과제와 배점 확인');
      const note = element('p', data.workbook ?
        '선택한 문제마다 비공개 초안이 하나씩 생깁니다. 초안에서 검증 후 직접 공개하세요.' :
        '기존 일정은 가져오지 않습니다. 선택한 과제는 비공개 초안으로만 저장하며 채점하거나 자동으로 공개하지 않습니다.');
      const toolbar = element('div');
      toolbar.className = 'term-choices';
      toolbar.append(count);
      if (rows.length > 1) toolbar.append(actions);
      summary.replaceChildren(heading, note, label, filter, matches, toolbar, message, list);
      reviewed = {archive, rows, workbook: data.workbook, available: data.available, count, message, search, matches, all, none};
      digest.value = data.sha256;
      summary.hidden = controls.hidden = controls.disabled = false;
      update();
      announce((data.workbook ? '수업 묶음 ' : '') + '확인 완료 · 과제 ' + rows.length + '개 · 아직 저장되지 않았습니다.');
      if (usingCatalog()) {
        panel.hidden = preview.hidden = hint.hidden = true;
        const edit = element('button', '조건 수정');
        edit.type = 'button';
        edit.className = 'secondary';
        edit.dataset.editCatalog = '';
        edit.addEventListener('click', () => {
          panel.hidden = preview.hidden = hint.hidden = false;
          edit.hidden = true;
          confirmed.checked = false;
          update();
          announce('문제나 조건을 바꾸면 과제 목록과 일정이 초기화됩니다.');
          choices[0].box.focus({preventScroll:true});
          panel.scrollIntoView({block:'start'});
        });
        const wrap = element('div');
        wrap.className = 'score-heading';
        heading.replaceWith(wrap);
        wrap.append(heading, edit);
        heading.tabIndex = -1;
        heading.focus({preventScroll:true});
        status.scrollIntoView({block:'start'});
      }
    }

    preview.addEventListener('click', async event => {
      event.preventDefault();
      const archive = current();
      const fromCatalog = usingCatalog();
      if (request || !archive || (!fromCatalog && !file.reportValidity())) return;
      reset();
      if (fromCatalog) catalog.value = archive;
      const active = request = new AbortController();
      refresh();
      announce((fromCatalog ? '선택한 문제를' : 'ZIP을') + ' 확인하고 있습니다. 초안을 만들거나 코드를 실행하지 않습니다.');
      // Budget the transfer separately from the server's 120s response timeout.
      const timeout = setTimeout(() => active.abort(), 120000 + Math.ceil((archive.size || 0) / 512));
      const fail = message => announce(message, true);
      try {
        const body = new FormData();
        body.append('csrf', find('[name=csrf]').value);
        body.append(fromCatalog ? 'catalog' : 'file', archive);
        body.append('preview', 'yes');
        const response = await fetch(form.action, {method: 'POST', body, mode: 'same-origin',
          credentials: 'same-origin', cache: 'no-store', redirect: 'manual', signal: active.signal});
        if (active !== request || archive !== current()) return;
        if (response.type === 'opaqueredirect' || [401, 403].includes(response.status)) {
          return fail('로그인 상태와 수업 권한을 확인한 뒤 목록을 다시 확인하세요.');
        }
        if (response.status === 413) return fail('서버 업로드 한도 초과(413) · ZIP이 64 MiB 이하라면 운영자에게 문의하세요.');
        if ([429, 503].includes(response.status)) return fail('서버가 바쁩니다. 잠시 후 다시 확인하세요.');
        const result = await response.json().catch(() => null);
        if (active !== request || archive !== current()) return;
        if (active.signal.aborted) return fail('확인 시간이 초과되었습니다. 다시 확인하세요.');
        if (!response.ok && typeof result?.message === 'string' && result.message.trim()) return fail(result.message);
        if (!response.ok || !valid(result?.preview)) return fail('확인 결과를 읽지 못했습니다. 로그인 상태를 확인하고 다시 시도하세요.');
        if (fromCatalog && (!result.preview.workbook || result.preview.items.length !== archive.split(',').length)) {
          return fail('선택한 문제와 확인 결과가 다릅니다. 과제 목록을 다시 확인하세요.');
        }
        render(archive, result.preview);
      } catch {
        if (active === request) fail(active.signal.aborted ? '확인 시간이 초과되었습니다. 다시 확인하세요.' :
          '서버에 연결하지 못했습니다. 네트워크를 확인하고 다시 시도하세요.');
      } finally {
        clearTimeout(timeout);
        if (active === request) { request = null; refresh(); }
      }
    });
    file.addEventListener('change', reset);
    due.addEventListener('input', () => { confirmed.checked = false; update(); });
    due.addEventListener('change', update);
    confirmed.addEventListener('change', update);
    form.addEventListener('submit', event => {
      if (!reviewed || request || current() !== reviewed.archive ||
          (usingCatalog() && catalog.value !== reviewed.archive)) {
        event.preventDefault();
        reset();
        announce(usingCatalog() ? '선택한 문제의 목록을 먼저 확인하세요.' : '선택한 ZIP을 먼저 확인하세요.', true);
        return;
      }
      update();
      if (submit.disabled) {
        event.preventDefault();
        if (!due.validity.valid) due.reportValidity();
      }
    });
    window.addEventListener('pagehide', reset);
    form.addEventListener('reset', () => queueMicrotask(() => usingCatalog() ? syncCatalog() : reset()));
    if (catalog) sources(); else reset();
    preview.hidden = false;
  });
"""
