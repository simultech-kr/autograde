"""Fixed, hash-authorized progressive enhancement; no browser persistence."""
import base64
import hashlib
from importlib.resources import files
from .maintenance_view import SCRIPT as MAINTENANCE_SCRIPT
from .instructor_draft_browser import SCRIPT as DRAFT_SAVE_SCRIPT
from .instructor_import_browser import SCRIPT as IMPORT_SCRIPT
from .instructor_material_upload_browser import SCRIPT as MATERIAL_UPLOAD_SCRIPT
from .operations_live_browser import SCRIPT as BOARD_SCRIPT
from .operations_readiness_browser import SCRIPT as READINESS_SCRIPT
from .operations_seats_browser import SCRIPT as SEATS_SCRIPT


_SHARED = files('autograde').joinpath('instructor_seat.js').read_text(encoding='utf-8').removeprefix('export ')
_SEAT = _SHARED + r"""
  const seat = document.querySelector('[data-faculty-scope]');
  let facultySeat = null;
  if (seat) {
    facultySeat = watchFacultySeat(seat.dataset.facultyScope, seat.dataset.facultyCsrf || seat.querySelector('input[name=csrf]').value,
      Number(seat.dataset.facultyTtl), curtain => {
        for (const child of Array.from(document.body.children)) {
          if (child !== curtain) child.remove();
        }
      });
  } else if (document.querySelector('[data-faculty-login]')) {
    try {
      const channel = new BroadcastChannel('autograde:faculty:session');
      channel.postMessage('check');
      channel.close();
    } catch { /* No signal required for login. Other tabs still verify on return. */ }
  }
"""
_SEAT += MAINTENANCE_SCRIPT
_ACCESS = "(() => { 'use strict';" + _SEAT + "})();"
ACCESS_HASH = base64.b64encode(hashlib.sha256(_ACCESS.encode('utf-8')).digest()).decode('ascii')
ACCESS_TAG = '<script data-instructor-session>' + _ACCESS + '</script>'
ACCESS_CSP = f"; script-src 'sha256-{ACCESS_HASH}'; connect-src 'self'"

_NAVIGATION = r"""
  const portalMenu = document.querySelector('details.portal-menu');
  const utilities = document.querySelector('details.ag-utility');
  function dismissMenu(panel, event) {
    if (event.key !== 'Escape' || !panel.open) return;
    event.preventDefault();
    panel.open = false;
    panel.querySelector('summary').focus();
  }
  if (utilities) {
    utilities.addEventListener('keydown', event => dismissMenu(utilities, event));
    const closeOutside = event => {
      if (utilities.open && !utilities.contains(event.target)) utilities.open = false;
    };
    document.addEventListener('pointerdown', closeOutside);
    document.addEventListener('focusin', closeOutside);
  }
  if (portalMenu) {
    const compactMenu = window.matchMedia('(max-width: 1100px)');
    const rail = portalMenu.querySelector('nav.portal-navigation');
    const header = document.querySelector('header.ag-faculty');
    // Scroll only the menu. Moving the page here would hide the heading or
    // override a return link to a student's submission.
    const revealTask = () => {
      if (compactMenu.matches || !rail) return;
      if (header) rail.style.setProperty('--menu-header-height', header.offsetHeight + 'px');
      const current = rail.querySelector('a[aria-current="page"]');
      if (!current) return;
      const bounds = rail.getBoundingClientRect();
      const item = current.getBoundingClientRect();
      if (item.bottom > bounds.bottom) rail.scrollTop += Math.ceil(item.bottom - bounds.bottom) + 8;
      else if (item.top < bounds.top) rail.scrollTop -= Math.ceil(bounds.top - item.top) + 8;
    };
    // When a resize crosses the breakpoint twice before paint, a queued
    // change can arrive after the user has reopened the compact menu.
    let compactLayout;
    const fitMenu = () => {
      const compact = compactMenu.matches;
      if (compactLayout !== compact) {
        compactLayout = compact;
        portalMenu.open = !compact;
      }
      revealTask();
    };
    fitMenu(); compactMenu.addEventListener('change', fitMenu);
    if (rail && window.ResizeObserver) {
      const resize = new ResizeObserver(revealTask);
      resize.observe(rail);
      if (header) resize.observe(header);
    }
    portalMenu.addEventListener('keydown', event => {
      if (compactMenu.matches) dismissMenu(portalMenu, event);
    });
  }
"""

SCRIPT = r"""(() => {
  'use strict';
""" + _SEAT + r"""
  const lesson = document.querySelector('[data-lesson-fresh-ms]');
  if (lesson) {
    // Expire the existing observation locally, even after a suspended tab.
    // Never probe services or reload a teacher's form on a timer.
    const budget = Number(lesson.dataset.lessonFreshMs);
    const loaded = Date.now();
    const start = performance.now();
    let timer;
    function expireLesson() {
      window.clearTimeout(timer);
      const wall = Date.now() - loaded;
      const left = budget - Math.max(performance.now(), start + wall);
      if (wall >= 0 && Number.isFinite(left) && left > 0) {
        timer = window.setTimeout(expireLesson, Math.ceil(left));
        return;
      }
      const badge = lesson.querySelector('[role=status]');
      badge.dataset.tone = 'info';
      badge.textContent = '다시 점검 필요';
      lesson.querySelector('p').textContent = '점검 결과가 만료되었습니다. 수업 개요를 새로고침해 최근 점검을 확인하세요.';
      lesson.removeAttribute('data-lesson-fresh-ms');
      window.removeEventListener('pageshow', expireLesson);
      document.removeEventListener('visibilitychange', expireLesson);
    }
    window.addEventListener('pageshow', expireLesson);
    document.addEventListener('visibilitychange', expireLesson);
    expireLesson();
  }
  const receipt = document.querySelector('[data-code-receipt]');
  if (receipt) {
    const details = receipt.querySelector('details');
    const field = details.querySelector('input[readonly]');
    const selectCode = receipt.querySelector('[data-select-code]');
    const note = receipt.querySelector('[data-code-note]');
    const until = Date.now() + 15 * 60 * 1000;
    const clearCode = () => {
      details.open = false;
      field.value = '';
      field.removeAttribute('value');
      details.remove();
      note.textContent = '코드 표시가 종료되었습니다. 학생의 이용 상태를 명단에서 확인하세요.';
    };
    selectCode.hidden = false;
    selectCode.addEventListener('click', () => {
      field.focus();
      field.select();
    });
    const cover = () => {
      details.open = false;
      field.setSelectionRange(0, 0);
      if (Date.now() >= until) clearCode();
    };
    cover();
    window.addEventListener('pageshow', cover);
    document.addEventListener('visibilitychange', cover);
    window.addEventListener('pagehide', clearCode, {once:true});
    window.setTimeout(clearCode, 15 * 60 * 1000);
  }
  const handoff = document.querySelector('[data-student-handoff], [data-course-invitation]');
  if (handoff) {
    const url = handoff.querySelector('[data-handoff-url]');
    const notice = handoff.querySelector('[data-handoff-notice]');
    const status = handoff.querySelector('[data-handoff-status]');
    const actions = handoff.querySelector('.handoff-actions');
    const bindCopy = (selector, field, label) => {
      const button = actions.querySelector(selector);
      button.hidden = false;
      button.addEventListener('click', async () => {
        status.textContent = '';
        try {
          await navigator.clipboard.writeText(field.value);
          status.textContent = label + ' 복사 완료';
        } catch {
          if (field === notice) field.closest('details').open = true;
          field.focus();
          field.select();
          status.textContent = '자동 복사가 차단되었습니다. 선택된 내용을 복사해 주세요.';
        }
      });
    };
    bindCopy('[data-copy-notice]', notice, handoff.hasAttribute('data-course-invitation') ? '수강 안내' : '수령 안내');
    bindCopy('[data-copy-url]', url, '링크');
  }
  // An opening timer prompts a single server read. A local clock or a stale
  // page can never authorize a roster, extend a session, or navigate away.
  document.querySelectorAll('[data-opening-path]').forEach(panel => {
    const path = panel.dataset.openingPath;
    const scope = /^\/courses\/([a-z0-9_-]{1,96})\/instructor\/assignments\/([A-Za-z0-9_-]{1,256})$/.exec(path);
    if (!scope) return;
    const button = panel.querySelector('[data-opening-check]');
    const status = panel.querySelector('[data-opening-status]');
    const link = panel.querySelector('[data-opening-results]');
    const badge = document.querySelector('[data-release-visibility]');
    const heading = document.querySelector('#browser-setup-heading');
    const schedule = panel.closest('#browser-setup').querySelector('form');
    const expireNotice = () => {
      // This is an obsolete, read-only announcement. Never replace a form
      // or navigate away from unsaved changes elsewhere on the page.
      if (heading) heading.textContent = '수령·제출 현황';
      panel.parentElement.querySelectorAll(':scope > p').forEach(node => { node.hidden = true; });
      if (schedule) {
        schedule.hidden = true;
        schedule.querySelectorAll('button[type="submit"]').forEach(node => { node.disabled = true; });
      }
      if (handoff && !handoff.dataset.expired) {
        handoff.dataset.expired = 'true';
        const note = document.createElement('p');
        note.id = 'handoff-heading';
        note.textContent = '이전 사전 공지는 더 이상 복사할 수 없습니다. 최신 설정에서 현재 수령 안내를 확인하세요.';
        const fresh = panel.querySelector('[data-opening-details]').cloneNode(true);
        fresh.textContent = '최신 수령 안내 확인 ↗';
        fresh.removeAttribute('data-opening-details');
        fresh.hash = 'student-handoff';
        handoff.replaceChildren(note, fresh);
      }
    };
    let timer, controller;
    const reset = () => {
      clearTimeout(timer);
      if (controller) controller.abort();
      controller = null;
      button.disabled = false;
      link.hidden = true; link.removeAttribute('href');
    };
    const wait = (start, now) => {
      const delay = Date.parse(start) - Date.parse(now);
      if (!Number.isFinite(delay)) throw new Error('invalid opening time');
      // Cap long timers below the browser's signed 32-bit limit.
      timer = setTimeout(check, Math.min(2000000000, Math.max(500, delay + 100)));
    };
    const check = async () => {
      reset();
      if (document.hidden) return;
      if (!navigator.onLine) {
        status.textContent = '오프라인입니다. 연결되면 시작 여부를 다시 확인합니다.'; return;
      }
      const request = new AbortController();
      controller = request;
      const timeout = setTimeout(() => request.abort(), 10000);
      button.disabled = true;
      status.textContent = '서버에서 수령 시작 여부를 확인하고 있습니다.';
      try {
        const response = await fetch(path + '/opening', {credentials: 'same-origin', cache: 'no-store',
          redirect: 'error', signal: request.signal});
        if (controller !== request) return;
        if ([401,403,404].includes(response.status)) {
          expireNotice();
          status.textContent = '과제 또는 접근 권한을 확인할 수 없습니다. 최신 설정을 열어 다시 확인하세요.'; return;
        }
        if (!response.ok) throw new Error('opening');
        const data = await response.json();
        if (controller !== request) return;
        if (data.course_key !== scope[1] || data.assignment_id !== scope[2]) throw new Error('scope');
        if (data.state === 'scheduled' && data.opens_at === panel.dataset.opensAt) {
          wait(data.opens_at, data.server_time);
          if (data.revision === null) {
            status.textContent = '수령 시작 시각입니다. 서버에서 다시 확인하고 있습니다.';
          } else if (data.revision !== panel.dataset.openingRevision) {
            expireNotice();
            status.textContent = '예약 또는 공지 내용이 바뀌었습니다. 최신 설정을 확인하세요. 시작 시 다시 확인합니다.';
          } else {
            status.textContent = '아직 수령 시작 전입니다. 시작 시 자동으로 다시 확인합니다.';
          }
          return;
        }
        const opened = data.state === 'open', closed = data.state === 'closed';
        if (badge) badge.textContent = opened ? '공개 · 기간 중' : closed ? '공개 · 마감' : '공개 상태 확인 필요';
        expireNotice();
        if (!opened && !closed) {
          status.textContent = '일정 또는 공개 상태가 바뀌었습니다. 최신 설정을 열어 공지를 다시 확인하세요.';
          return;
        }
        status.textContent = opened ? '수령이 시작되었습니다. 현재 제출 방식 · ' + data.method :
          '수령 기간이 끝났습니다. 이 과제의 제출 결과를 확인하세요.';
        button.textContent = '상태 다시 확인';
        link.href = '/courses/' + scope[1] + '/instructor/submissions?assignment_id=' + scope[2];
        link.hidden = false;
      } catch {
        if (controller === request) status.textContent = '시작 여부를 확인하지 못했습니다. 연결을 확인하고 다시 시도하세요.';
      } finally {
        clearTimeout(timeout);
        if (controller === request) { controller = null; button.disabled = false; }
      }
    };
    button.hidden = false;
    button.addEventListener('click', check);
    document.addEventListener('visibilitychange', () => document.hidden ? reset() : check());
    window.addEventListener('offline', check);
    window.addEventListener('online', check);
    window.addEventListener('pagehide', reset);
    window.addEventListener('pageshow', event => { if (event.persisted) check(); });
    status.textContent = '시작 시 서버에서 확인한 후 이 과제의 제출 명단을 새 탭에서 열 수 있습니다.';
    wait(panel.dataset.opensAt, panel.dataset.serverTime);
  });
""" + _NAVIGATION + r"""
  // The fragment itself must be focusable. Otherwise the browser's initial
  // fragment navigation clears an earlier focus() on the disclosure button.
  const reuseToggle = document.querySelector('summary#reuse-assignment');
  const reusePanel = reuseToggle?.closest('details');
  if (reusePanel) {
    const revealCopy = () => {
      if (window.location.hash !== '#reuse-assignment') return;
      reusePanel.open = true;
      reuseToggle.focus();
    };
    revealCopy();
    window.addEventListener('hashchange', revealCopy);
  }
  const individual = document.querySelector('form[data-form-kind="student-deadline"]');
  if (individual) {
    const {student_key: student, due_at: due, confirm} = individual.elements;
    const summary = individual.querySelector('[data-deadline-confirm]');
    const initial = summary.textContent;
    for (const option of student.options) {
      if (option.value) option.textContent = option.dataset.student;
    }
    const refresh = () => {
      confirm.checked = false;
      if (!student.value) { summary.textContent = initial; return; }
      const {student: name, current} = student.selectedOptions[0].dataset;
      summary.textContent = name + ' · 기존 마감 ' + current + (due.value
        ? ' → ' + due.value.replace('T', ' ') + ' KST · 이 학생에게만 적용합니다.'
        : ' KST · 새 개인 마감을 입력하세요.');
    };
    student.addEventListener('change', refresh);
    due.addEventListener('input', refresh);
    window.addEventListener('pageshow', refresh);
    refresh();
  }
  const guarded = [...document.querySelectorAll('form[data-dirty-guard]')];
  const baselines = new Map();
  let leaving = false;
  let draftSavePending = false;
  const fingerprint = form => JSON.stringify([...form.elements]
    .filter(el => el.name && !el.disabled && !['hidden', 'submit', 'button'].includes(el.type))
    .map(el => [el.name, el.type === 'file' ? [...el.files].map(f => [f.name, f.size, f.lastModified]) :
      ['checkbox', 'radio'].includes(el.type) ? el.checked : el.value]));
  const dirty = form => form.hasAttribute('data-recovered') || form.hasAttribute('data-batch-pending') ||
    baselines.get(form) !== fingerprint(form);
  const anyDirty = () => guarded.some(dirty);
  const previewLink = document.querySelector('[data-student-preview-link]');
  if (previewLink) {
    const hint = document.querySelector('[data-student-preview-status]');
    previewLink.addEventListener('click', event => {
      if (draftSavePending || anyDirty()) {
        event.preventDefault();
        hint.textContent = draftSavePending ? '저장 중입니다. 저장이 끝나면 다시 검증하세요.' :
          '저장하지 않은 변경 사항이 있습니다. 먼저 변경 내용을 저장하고 다시 검증하거나 변경을 취소하세요.';
      } else {
        hint.textContent = '';
      }
    });
  }
  const uploadForm = form => guarded.includes(form) && form.enctype === 'multipart/form-data';
  const showStatus = (form, text) => {
    const notice = form.querySelector('[data-save-status]');
    if (notice) notice.textContent = text;
  };
  const showDirty = form => {
    if (form.dataset.formKind === 'rubric-assessment') {
      showStatus(form, dirty(form) ? '저장 전입니다. 평가 기록 저장을 눌러야 이력에 남습니다.' : '');
      return;
    }
    if (form.dataset.formKind?.startsWith('rubric')) {
      showStatus(form, dirty(form) ? '아직 등록되지 않았습니다. 미리보기에서 확인 후 등록하세요.' :
        '미리보기 후 등록하면 저장됩니다.');
      const output = form.querySelector('[data-rubric-total]');
      if (!output) return;
      const inputs = Array.from(form.querySelectorAll('input[name$="_points"]'), el => el.value.trim());
      const valid = text => /^(?:0|[1-9][0-9]{0,5})(?:[.][0-9]{1,6})?$/.test(text) && Number(text) > 0;
      const maximum = form.elements.namedItem('maximum').value.trim();
      if (!valid(maximum) || !inputs.every(valid)) {
        output.textContent = '총 배점과 모든 항목의 배점을 입력하세요.';
        return;
      }
      const units = text => Math.round(Number(text) * 1000000);
      const total = inputs.reduce((sum,text) => sum + units(text), 0);
      const missing = units(maximum) - total;
      output.textContent = '배점 합계 ' + (total / 1000000) + '점 / ' + maximum + '점 · '
        + (missing === 0 ? '배점 일치' : Math.abs(missing) / 1000000 + (missing > 0 ? '점 부족' : '점 초과'));
      return;
    }
    if (form.dataset.formKind === 'tariff') {
      showStatus(form, dirty(form) ? '변경한 요금은 초안을 만들 때 저장됩니다.' : '');
      return;
    }
    if (form.hasAttribute('data-batch-pending')) {
      showStatus(form, '붙여넣은 표가 아직 편집기에 반영되지 않았습니다. 표를 추가하거나 지운 뒤 저장하세요.');
      return;
    }
    if (reusePanel?.contains(form)) {
      showStatus(form, dirty(form) ? '아직 복사하지 않았습니다. 일정을 확인하고 복사 버튼을 누르세요.' :
        '원본 일정은 복사되지 않습니다.');
      return;
    }
    const archive = form.querySelector('[data-assignment-archive]');
    if (archive) {
      const file = archive.files[0];
      const invalid = file && (!file.size || file.size > Number(archive.dataset.assignmentArchive));
      archive.setCustomValidity(invalid ? '비어 있지 않은 25 MiB 이하의 교수자용 ZIP을 선택하세요.' : '');
      const review = form.querySelector('[data-import-check]');
      const waiting = review && !review.hidden && !form.querySelector('[name=review_sha256]');
      showStatus(form, invalid ? archive.validationMessage :
        file && waiting ? '파일을 선택했습니다. ‘저장 전 확인’에서 과제명과 배점을 확인하세요.' :
        file ? '파일 선택 완료 · 비공개 초안으로 가져와야 저장됩니다.' : '');
      return;
    }
    const selected = uploadForm(form) && [...form.querySelectorAll('input[type=file]')].some(el => el.files.length > 0);
    showStatus(form, selected ? '파일 선택됨 · 아직 서버에 저장되지 않았습니다. 필요한 검토 확인 후 이 영역의 저장 버튼을 눌러 주세요.' :
      dirty(form) ? '미저장 변경이 있습니다. 이 영역의 저장 버튼을 눌러 주세요.' : '입력 변경 없음');
  };

  document.querySelectorAll('[data-batch-guidance]').forEach(group => {
    const choices = [...group.querySelectorAll('input[type="checkbox"]')];
    const maximum = Number(group.dataset.batchGuidance);
    const all = group.querySelector('[data-batch-all]');
    const clear = group.querySelector('[data-batch-clear]');
    const count = group.querySelector('[data-batch-count]');
    const message = group.querySelector('textarea');
    const preview = group.querySelector('button[type="submit"]');
    const search = group.querySelector('.batch-search');
    const rows = choices.map(input => {
      const row = input.closest('li');
      return { input, row, key: row.querySelector('strong').textContent.toLowerCase() };
    });
    let shown = choices;
    const refresh = () => {
      const n = choices.filter(c => c.checked).length;
      const filtered = search.value.trim().length > 0;
      const hidden = n - shown.filter(c => c.checked).length;
      count.textContent = (filtered ? '검색 결과 ' + shown.length + '명 · ' : '') + n + '명 선택' +
        (hidden ? ' (목록 밖 ' + hidden + '명 포함)' : '') +
        (n > maximum ? ' · 최대 ' + maximum + '명까지 선택하세요.' : '');
      clear.disabled = !n;
      all.textContent = filtered ? '검색 결과 선택' : '전체 선택';
      all.hidden = shown.length + hidden > maximum;
      all.disabled = !shown.length || shown.length + hidden === n;
      preview.disabled = !n || n > maximum || !message.value.trim();
    };
    const filter = () => {
      const query = search.value.trim().toLowerCase();
      shown = [];
      for (const { input, row, key } of rows) {
        row.hidden = !key.includes(query);
        if (!row.hidden) shown.push(input);
      }
      refresh();
    };
    search.hidden = choices.length < 3;
    search.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.isComposing) event.preventDefault();
    });
    all.addEventListener('click', () => { shown.forEach(c => c.checked = true); refresh(); });
    clear.addEventListener('click', () => { choices.forEach(c => c.checked = false); refresh(); });
    group.addEventListener('input', event => event.target === search ? filter() : refresh());
    window.addEventListener('pageshow', filter);
    group.querySelector('.batch-controls').hidden = false;
    filter();
  });

  document.querySelectorAll('[data-catalog-filters]').forEach(button => {
    button.hidden = false;
    button.addEventListener('click', () => {
      const open = button.getAttribute('aria-expanded') !== 'true';
      button.setAttribute('aria-expanded', String(open));
      if (open) document.getElementById('q')?.focus();
    });
  });
  document.querySelectorAll('form[data-assignment-bulk]').forEach(form => {
    const choices = [...form.querySelectorAll('[data-assignment-select]')];
    const toggle = form.querySelector('[data-assignment-select-all]');
    const clear = form.querySelector('[data-assignment-clear]');
    const status = form.querySelector('[data-assignment-selection-status]');
    const hint = form.querySelector('[data-assignment-selection-hint]');
    const controls = form.querySelector('[data-assignment-bulk-controls]');
    const actions = [...form.querySelectorAll('[data-assignment-bulk-action]')];
    const refresh = () => {
      const available = choices.filter(choice => !choice.disabled);
      const selected = available.filter(choice => choice.checked);
      const needsArchive = selected.some(choice => choice.dataset.archived !== 'true');
      const valid = selected.length > 0 && selected.length <= 20;
      if (toggle) {
        toggle.checked = available.length > 0 && selected.length === available.length;
        toggle.indeterminate = selected.length > 0 && selected.length < available.length;
        toggle.disabled = available.length === 0;
      }
      if (clear) clear.disabled = selected.length === 0;
      if (controls) controls.hidden = selected.length === 0;
      actions.forEach(action => { action.disabled = !valid || (action.value === 'delete' && needsArchive); });
      if (status) status.textContent = `${selected.length}개 선택됨` + (selected.length > 20 ? ' · 최대 20개까지 선택하세요.' : '');
      if (hint) hint.textContent = selected.length > 20 ? '한 번에 최대 20개까지 처리할 수 있습니다.' :
        needsArchive ? '삭제하려면 선택한 과제를 먼저 보관하세요.' : '선택한 과제의 보관 또는 삭제 내용을 검토할 수 있습니다.';
    };
    const reset = () => { choices.forEach(choice => { choice.checked = false; }); refresh(); };
    form.querySelectorAll('[data-assignment-selection-control]').forEach(control => { control.hidden = false; });
    if (status) status.hidden = false;
    if (controls) { controls.dataset.enhanced = 'true'; controls.open = true; }
    if (toggle) toggle.addEventListener('change', () => {
      const available = choices.filter(choice => !choice.disabled);
      available.forEach((choice, index) => { choice.checked = toggle.checked && index < 20; });
      refresh();
    });
    if (clear) {
      clear.hidden = false;
      clear.addEventListener('click', () => { reset(); if (toggle) toggle.focus(); });
    }
    choices.forEach(choice => { choice.addEventListener('change', refresh); });
    // History restoration can retain checked controls; never carry selections
    // onto a newly shown catalog, including a back/forward cache restoration.
    window.addEventListener('pageshow', reset);
    reset();
  });

  document.querySelectorAll('[data-case-editor]').forEach(editor => {
    const form = editor.closest('form');
    const rows = [...editor.querySelectorAll('[data-case]')];
    const guide = editor.querySelector('[data-practice-guide]');
    const repeat = editor.querySelector('[data-case-repeat]');
    const repeatList = repeat?.querySelector('[data-case-repeat-list]');
    const tools = editor.querySelector('[data-case-tools]');
    const batch = editor.querySelector('[data-case-batch]');
    const negative = form.querySelector('[name=negative_score]');
    const panel = document.querySelector('[data-check-breakdown], [data-check-passed]');
    const expandParents = el => {
      for (let parent = el.parentElement; parent; parent = parent.parentElement) {
        if (parent.tagName === 'DETAILS') parent.open = true;
      }
    };
    const summarize = () => {
      if (form.hasAttribute('data-recovered')) {
        expandParents(form);
        rows.forEach(row => { if (!row.hidden) row.open = true; });
      } else if (rows.filter(row => !row.hidden).length > 3) {
        rows.forEach(row => { row.open = false; });
      }
    };
    if (panel) {
      // After a deletion or reorder the old ordinal must never target a different test.
      if (form.hasAttribute('data-recovered')) panel.hidden = true;
      panel.querySelectorAll('[data-check-edit]').forEach(link => {
        link.addEventListener('click', event => {
          const adding = link.hasAttribute('data-check-add');
          const field = adding ? editor.querySelector('[data-case-add]') : document.getElementById(link.hash.slice(1));
          if (adding) event.preventDefault();
          if (!field || !form.contains(field) || field.disabled || dirty(form)) {
            event.preventDefault();
            panel.hidden = true;
            return;
          }
          if (adding && draftSavePending) return;
          expandParents(field);
          if (adding) field.click();
          else field.focus();
        });
      });
    }
    const reviewInputs = (active, enabled) => {
      if (!repeatList) return;
      // A textarea blur can fire change between a link's mousedown and click.
      // Keep the original link alive when the displayed review is identical.
      const next = repeatList.cloneNode(false);
      const groups = new Map();
      if (enabled) active.forEach((row, index) => {
        const input = row.querySelector('[name$="_input"]').value;
        const output = row.querySelector('[name$="_output"]').value;
        const weight = row.querySelector('[name$="_weight"]').value;
        if (!weight && !input && !output) return;
        if (!groups.has(input)) groups.set(input, []);
        groups.get(input).push({row, index, output, weight, visible:row.querySelector('[name$="_public"]').checked,
          practice:!!row.querySelector('[data-case-practice]')?.checked});
      });
      for (const items of groups.values()) {
        if (items.length < 2) continue;
        const conflicts = items.some(item => item.output !== items[0].output);
        const mixed = items.some(item => item.visible !== items[0].visible);
        const mixedPractice = items.some(item => item.practice !== items[0].practice);
        const points = items.reduce((sum,item) => sum + Number(item.weight), 0);
        const complete = items.every(item => Number(item.weight) > 0 && Number(item.weight) <= 10000);
        const note = document.createElement('p');
        const links = document.createElement('div');
        links.className = 'actions';
        note.textContent = (conflicts ? '예상 출력이 다릅니다. 공백과 마지막 줄바꿈까지 확인하세요.' :
          mixed || mixedPractice ? '검증 전에 수정하세요.' :
          '같은 입력과 출력이 반복됩니다. 배점을 나눠 적용할지 확인하세요.') +
          (complete ? ' 합계 ' + Number(points.toPrecision(12)) + '점.' : '') +
          (mixed ? ' 공개와 비공개에 같은 입력을 사용합니다. 입력을 다르게 지정하세요.' :
            mixedPractice ? ' 같은 입력에 연습 예제 제공 여부가 다릅니다. 입력을 바꾸거나 연습 예제 설정을 맞추세요.' : '');
        for (const {row,index} of items) {
          const link = document.createElement('a');
          const field = row.querySelector(conflicts ? '[name$="_output"]' : '[name$="_input"]');
          link.className = 'button secondary';
          link.textContent = '케이스 ' + (index + 1);
          link.href = '#' + field.id;
          links.append(link);
        }
        next.append(note,links);
      }
      if (!repeatList.isEqualNode(next)) repeatList.replaceChildren(...next.childNodes);
      repeat.hidden = !repeatList.childElementCount;
    };
    repeatList?.addEventListener('click', event => {
      const link = event.target.closest('a');
      if (!link) return;
      event.preventDefault();
      const field = document.getElementById(link.hash.slice(1));
      if (!field || !editor.contains(field) || field.disabled) return;
      expandParents(field);
      field.focus();
    });
    const settings = document.querySelector('[data-language-settings]');
    const filled = row => [...row.querySelectorAll('input:not([type=checkbox]),textarea')].some(el => el.value !== '');
    const controls = row => [...row.querySelectorAll('input,textarea')];
    const clear = row => controls(row).forEach(el => { el.value = el.type === 'checkbox' ? 'yes' : ''; el.checked = false; });
    rows.forEach(row => { row.hidden = !filled(row); });
    if (rows.every(row => row.hidden)) rows[0].hidden = false;
    summarize();
    const refresh = () => {
      const ordered = [...editor.querySelectorAll('[data-case]')];
      const active = ordered.filter(row => !row.hidden);
      tools.hidden = active.length <= 3;
      const python = guide && settings?.dataset.savedLanguage === 'python';
      let selected = 0, problem = '';
      if (guide) guide.hidden = !python;
      [...active, ...ordered.filter(row => row.hidden)].forEach((row, index) => {
        controls(row).forEach(el => {
          if (el.hasAttribute('data-case-practice')) return;
          const name = el.name.replace(/^test_\d+_/, `test_${index}_`);
          const label = el.id && [...row.querySelectorAll('label')].find(l => l.htmlFor === el.id);
          if (el.id) el.id = name;
          if (label) label.htmlFor = name;
          el.name = name;
          el.disabled = row.hidden;
        });
        const output = row.querySelector('textarea[name$="_output"]');
        const visible = row.querySelector('[name$="_public"]').checked;
        const practice = row.querySelector('[data-case-practice]');
        if (practice) {
          practice.closest('label').hidden = !python;
          if (python) practice.name = `test_${index}_practice`;
          else practice.removeAttribute('name');
          practice.disabled = !python || !visible || row.hidden;
          if (practice.disabled) practice.checked = false;
          let error = '';
          if (practice.checked) {
            const limit = Number(guide.dataset.practiceLimit);
            const bytes = Number(guide.dataset.practiceBytes);
            selected++;
            if (selected > limit) error = '연습 예제는 최대 ' + limit + '개까지 선택하세요.';
            for (const [label, field] of [['입력', row.querySelector('[name$="_input"]')], ['예상 출력', output]]) {
              if (/[\r\0]/.test(field.value)) error = label + '에서 CR과 NUL 문자를 제거하세요.';
              else if (new Blob([field.value]).size > bytes) error = label + '은 UTF-8 기준 ' + bytes + '바이트 이하로 입력하세요.';
            }
          }
          practice.setCustomValidity(error);
          if (error && !problem) problem = '케이스 ' + (index + 1) + ' · ' + error;
        }
        const ending = row.querySelector('[data-output-ending]');
        if (output && ending) {
          const endings = output.value.match(/\n+$/)?.[0].length || 0;
          ending.hidden = !output.value;
          ending.querySelector('[data-append-newline]').hidden = endings > 0;
          ending.querySelector('span').textContent = endings === 0 ?
            '마지막 줄바꿈이 없습니다. 줄바꿈도 채점에 반영됩니다.' :
            (endings === 1 ? '마지막 줄바꿈 1개 포함' : '마지막에 줄바꿈 ' + endings + '개가 있습니다. 빈 줄을 확인하세요.');
        }
        const name = row.querySelector('input[name$="_title"]').value.trim();
        const score = row.querySelector('[name$="_weight"]');
        const weight = score.value;
        const missing = !weight && (filled(row) || practice?.checked);
        score.setCustomValidity(!row.hidden && (missing || score.validity.badInput ||
          (weight && !(Number(weight) > 0 && Number(weight) <= 10000))) ?
          '케이스 ' + (index + 1) + '의 배점은 0보다 크고 10,000점 이하여야 합니다.' : '');
        row.querySelector('summary').textContent = [`케이스 ${index + 1}`, name, weight && weight + '점',
          visible ? '공개' : '비공개', practice?.checked && '제출 전 연습'].filter(Boolean).join(' · ');
        row.querySelector('[data-case-copy]').disabled = active.length >= 50;
      });
      editor.querySelector('[data-case-add]').disabled = active.length >= 50;
      if (python) {
        const total = guide.querySelector('[data-practice-total]');
        total.textContent = `현재 선택 ${selected} / ${guide.dataset.practiceLimit}개` + (problem ? ' · ' + problem : '');
        guide.classList.toggle('warning', !!problem);
      }
      const weights = active.map(row => row.querySelector('[name$="_weight"]'));
      const invalid = weights.some(el => !el.validity.valid);
      const total = weights.reduce((sum, el) => sum + Number(el.value || 0), 0);
      reviewInputs(active, python);
      const tolerance = python ? Math.min(total, 1) * 1e-9 : 0;
      negative.setCustomValidity(!invalid && total > 0 && (Number(negative.value) >= total ||
        total - Number(negative.value) <= tolerance) ?
        '오답 기대 점수는 배점 합계보다 낮아야 합니다.' : '');
      editor.querySelector('[data-case-total]').textContent = `${active.length} / 50개 · ` +
        (invalid || !Number.isFinite(total) ? '배점을 확인하세요' : `입력 배점 합계 ${Number(total.toPrecision(12))}점`);
      if (batch) editor.dispatchEvent(new Event('autograde:cases-changed'));
    };
    tools.querySelector('[data-case-collapse]').addEventListener('click', () => {
      rows.forEach(row => { row.open = false; });
    });
    tools.querySelector('[data-case-expand]').addEventListener('click', () => {
      rows.forEach(row => { if (!row.hidden) row.open = true; });
    });
    tools.querySelector('[data-case-save]').addEventListener('click', () => {
      const button = form.querySelector('button[type=submit]');
      if (!button.disabled && !draftSavePending) form.requestSubmit(button);
    });
    const add = source => {
      const row = rows.find(r => r.hidden);
      if (!row) return;
      clear(row);
      if (source) controls(row).forEach((el, i) => {
        el.value = controls(source)[i].value;
        // A copied case requires its own pre-submission disclosure decision.
        el.checked = !el.hasAttribute('data-case-practice') && controls(source)[i].checked;
      });
      row.hidden = false;
      row.open = true;
      editor.querySelector('[data-case-list]').append(row);
      refresh(); showDirty(form);
      row.querySelector('input').focus();
    };
    editor.querySelectorAll('[data-case-control]').forEach(el => { el.hidden = false; });
    editor.querySelector('[data-case-add]').addEventListener('click', () => add(null));
    rows.forEach(row => {
      row.querySelector('[data-append-newline]')?.addEventListener('click', () => {
        const output = row.querySelector('textarea[name$="_output"]');
        if (output.value && !output.value.endsWith('\n')) {
          output.value += '\n';
          output.dispatchEvent(new Event('input', {bubbles:true}));
          output.focus();
        }
      });
      row.querySelector('[data-case-copy]').addEventListener('click', () => add(row));
      row.querySelector('[data-case-remove]').addEventListener('click', () => {
        if ((filled(row) || row.querySelector('[type=checkbox]').checked) && !window.confirm('이 케이스를 입력 화면에서 삭제할까요? 저장 전까지 서버 자료는 유지됩니다.')) return;
        clear(row); row.hidden = true; refresh(); showDirty(form);
        editor.querySelector('[data-case-add]').focus();
      });
    });
    const refreshFields = event => { if (!batch?.contains(event.target)) refresh(); };
    form.addEventListener('input', refreshFields);
    form.addEventListener('change', refreshFields);
    form.addEventListener('invalid', event => {
      expandParents(event.target);
      showStatus(form, event.target.validationMessage);
    }, true);
    if (guide && settings) settings.addEventListener('autograde:language-saved', () => {
      if (guide.hidden === (settings.dataset.savedLanguage === 'python')) {
        const wasClean = !dirty(form);
        refresh();
        if (wasClean) baselines.set(form, fingerprint(form));
      }
    });
    editor.addEventListener('autograde:server-values', () => {
      rows.forEach(row => { row.hidden = !filled(row); });
      if (rows.every(row => row.hidden)) rows[0].hidden = false;
      summarize();
      refresh();
    });
    refresh();
    if (batch) editor.dispatchEvent(new CustomEvent('autograde:case-editor', {
      bubbles: true, detail: {form, rows, controls, clear, refresh, showDirty, expandParents, saving: () => draftSavePending}
    }));
  });
  document.querySelectorAll('[data-draft-schedule]').forEach(schedule => {
    const due = schedule.querySelector('[name=due_at]');
    const none = schedule.querySelector('[name=no_deadline]');
    const policy = schedule.querySelector('[name=result_policy]');
    const entered = () => { if (due.value) none.checked = false; };
    due.addEventListener('input', entered);
    due.addEventListener('change', entered);
    none.addEventListener('change', () => {
      if (none.checked) due.value = '';
    });
    const opens = schedule.querySelector('[name=opens_at]');
    policy?.addEventListener('change', () => {
      if (policy.value === 'after_deadline') none.checked = false;
    });
    const validate = () => {
      const deferred = policy?.value === 'after_deadline';
      due.required = deferred || !none.checked;
      let message = '';
      if (!due.value && due.required)
        message = deferred ? '마감 이후 공개하려면 마감 시각을 입력하세요.' : '마감 시각을 입력하거나 마감 없음을 선택하세요.';
      else if (opens && due.valueAsNumber <= opens.valueAsNumber)
        message = '마감은 수령 시작 이후여야 합니다.';
      due.setCustomValidity(message);
    };
    due.addEventListener('invalid', () => {
      const details = schedule.closest('details');
      if (details) details.open = true;
    });
    for (const field of [due, opens, none, policy]) {
      field?.addEventListener('input', validate);
      field?.addEventListener('change', validate);
    }
    schedule.closest('form')?.addEventListener('autograde:server-values', validate);
    window.addEventListener('pageshow', validate);
    validate();
  });
  guarded.forEach(form => {
    if (form.hasAttribute('data-recovered')) {
      for (let parent = form.parentElement; parent; parent = parent.parentElement) {
        if (parent.tagName === 'DETAILS') parent.open = true;
      }
    }
    baselines.set(form, fingerprint(form)); showDirty(form);
    form.addEventListener('input', () => showDirty(form));
    form.addEventListener('change', () => showDirty(form));
    if (uploadForm(form)) form.addEventListener('invalid', event => {
      if (form.querySelector('[data-assignment-archive]')) {
        showStatus(form, event.target.name === 'due_at' ? '마감 시각을 입력하거나 마감 없음을 선택하세요.' :
          event.target.validity.customError ? event.target.validationMessage : '교수자용 ZIP을 선택하세요.');
        return;
      }
      const reasons = [];
      if ([...form.querySelectorAll('input[type=file]')].some(field => field.required && !field.files.length)) {
        reasons.push('업로드할 ZIP 파일을 선택해 주세요.');
      }
      if ([...form.querySelectorAll('input[type=checkbox]')].some(field => field.required && !field.checked)) {
        reasons.push('필수 검토 확인란을 선택해 주세요.');
      }
      showStatus(form, (reasons.join(' ') || '입력 내용을 확인해 주세요.') + ' 아직 서버로 전송되지 않았습니다.');
    }, true);
  });
  window.addEventListener('beforeunload', event => {
    if (!leaving && (anyDirty() || draftSavePending)) { event.preventDefault(); event.returnValue = ''; }
  });
  /* assignment-import */
  /* material-batch-upload */
  /* draft-inline-save */
  document.addEventListener('submit', event => {
    if (event.defaultPrevented) return;
    const limit = Number(event.target.dataset.maxFormKib);
    if (limit) {
      // URL encoding and CRLF expansion count towards the HTTP request limit.
      const encoded = new URLSearchParams();
      for (const [key, value] of new FormData(event.target)) {
        encoded.append(key, value.replace(/\r\n|\r|\n/g, '\r\n'));
      }
      if (event.submitter?.name) encoded.append(event.submitter.name, event.submitter.value);
      if (encoded.toString().length > limit * 1024) {
        event.preventDefault();
        showStatus(event.target, '전송 한도(' + limit + ' KiB)를 넘었습니다. 입력 내용은 이 화면에 남아 있습니다. 긴 설명이나 사유를 줄인 뒤 다시 시도하세요.');
        const status = event.target.querySelector('[data-save-status]');
        status.tabIndex = -1;
        status.focus();
        return;
      }
    }
    if (event.target.dataset.formKind?.startsWith('rubric') && event.submitter?.value.startsWith('remove_')
        && !window.confirm('이 항목을 작성 중인 기준에서 삭제할까요? 등록된 버전은 그대로 유지됩니다.')) {
      event.preventDefault();
      return;
    }
    if (event.target.dataset.formKind === 'rubric-assessment') {
      const empty = [...event.target.querySelectorAll('select[name$="_level"]')].filter(select =>
        !select.value && [...select.closest('fieldset').querySelectorAll('input[type="number"],textarea')]
          .some(control => control.value.trim()));
      if (empty.length && !window.confirm('미평가로 남긴 ' + empty.length + '개 항목의 줄 번호와 판정 사유는 저장되지 않습니다. 이대로 저장할까요?')) {
        event.preventDefault();
        showStatus(event.target, '저장을 취소했습니다. 평가 수준을 선택하면 근거를 함께 저장합니다.');
        empty[0].focus();
        return;
      }
    }
    const otherDirty = guarded.some(form => form !== event.target && dirty(form));
    if (otherDirty && /\/instructor\/drafts\/[a-zA-Z0-9_-]+\/(?:checks|publish)$/.test(event.target.getAttribute('action'))) {
      event.preventDefault();
      const message = '미저장 변경이 있어 진행을 멈췄습니다. 변경한 영역을 저장한 뒤 현재 버전을 검증하고 공개하세요.';
      const pending = guarded.find(dirty);
      showStatus(pending, message);
      const notice = document.querySelector('[data-draft-check-status]') || document.querySelector('[data-draft-save-overview]');
      if (notice) {
        notice.textContent = message;
        notice.scrollIntoView?.({block: 'center'});
      }
      return;
    }
    if (otherDirty && !window.confirm('다른 입력 영역에 저장하지 않은 변경이 있습니다. 계속하면 해당 변경이 사라집니다. 다른 영역의 파일 선택은 다음 화면에서 유지되지 않습니다. 파일은 영역별로 하나씩 저장하세요. 계속할까요?')) {
      event.preventDefault();
      showStatus(event.target, '저장을 취소했습니다. 서버로 전송되지 않았습니다. 다른 영역의 변경을 먼저 저장하거나 보관한 뒤 다시 시도해 주세요.');
      return;
    }
    if (uploadForm(event.target)) showStatus(event.target, '업로드 중 · 서버 저장 완료를 기다려 주세요. 등록 결과는 다음 화면에서 확인하세요.');
    leaving = true;
  });
  window.addEventListener('pageshow', () => { leaving = false; });

  document.querySelectorAll('[data-check-poll]').forEach(panel => {
    const message = panel.querySelector('[data-check-message]');
    const button = panel.querySelector('[data-check-toggle]');
    const checked = panel.querySelector('[data-check-time]');
    const labels = {queued: '검증 대기', running: '검증 중', succeeded: '검증 통과', failed: '검증 실패', interrupted: '검증 중단'};
    let timer, controller, failures = 0, paused = false, terminal = false, epoch = 0;
    const stop = () => { epoch++; clearTimeout(timer); if (controller) controller.abort(); };
    const schedule = (delay = 5000) => {
      clearTimeout(timer);
      if (!paused && !terminal && !document.hidden && navigator.onLine) timer = setTimeout(poll, delay);
    };
    const poll = async () => {
      if (paused || terminal || document.hidden || !navigator.onLine) return;
      const current = ++epoch;
      const abort = new AbortController(); controller = abort;
      const timeout = setTimeout(() => abort.abort(), 10000);
      try {
        const response = await fetch(panel.dataset.checkPoll, {credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: abort.signal});
        if (current !== epoch) return;
        if ([401, 403, 404].includes(response.status)) {
          terminal = true; button.hidden = true;
          message.textContent = '자동 확인을 중단했습니다. 세션 또는 접근 권한을 확인하고 화면을 다시 열어 주세요.'; return;
        }
        if (!response.ok) throw new Error('status');
        const data = await response.json();
        if (current !== epoch) return;
        if (data.job_id !== panel.dataset.jobId || String(data.revision) !== panel.dataset.revision || !Object.hasOwn(labels, data.status)) throw new Error('response');
        failures = 0;
        checked.textContent = `마지막 확인: ${new Date().toLocaleTimeString('ko-KR')}`;
        if (data.draft_revision !== data.revision) {
          terminal = true; button.hidden = true;
          message.textContent = '자료 버전이 변경되었습니다. 현재 자료의 검증 결과는 새로고침으로 확인하세요.'; return;
        }
        message.textContent = labels[data.status] + ' · 서버 상태 확인됨';
        if (!['queued', 'running'].includes(data.status)) {
          terminal = true; button.hidden = true;
          if (!anyDirty() && !draftSavePending) window.location.reload();
          else message.textContent += ' · 입력을 저장한 뒤 새로고침하세요.';
          return;
        }
      } catch (_) {
        if (current !== epoch) return;
        failures++;
        message.textContent = '서버 상태를 확인하지 못했습니다. 표시된 결과는 마지막 확인 상태입니다.';
        if (failures >= 5) {
          paused = true; button.textContent = '자동 확인 다시 시작';
          message.textContent += ' 연결을 확인한 뒤 다시 시작하세요.';
        }
      } finally {
        clearTimeout(timeout);
        if (current === epoch) { controller = null; schedule(Math.min(60000, 5000 * 2 ** failures)); }
      }
    };
    button.hidden = false;
    button.addEventListener('click', () => {
      paused = !paused; stop(); failures = 0;
      button.textContent = paused ? '자동 확인 다시 시작' : '자동 확인 일시 중지';
      message.textContent = paused ? '자동 확인 일시 중지 · 서버 검증은 계속됩니다.' : '서버 상태를 다시 확인합니다.';
      schedule(0);
    });
    const resume = () => {
      stop();
      if (!terminal && !paused) {
        message.textContent = !navigator.onLine ? '오프라인 · 연결이 복구되면 다시 확인합니다.' : '화면이 활성화되면 서버 상태를 확인합니다.';
        schedule();
      }
    };
    document.addEventListener('visibilitychange', resume);
    window.addEventListener('online', resume); window.addEventListener('offline', resume);
    window.addEventListener('pagehide', stop); window.addEventListener('pageshow', resume);
    schedule();
  });
})();""".replace('/* material-batch-upload */', MATERIAL_UPLOAD_SCRIPT).replace('/* draft-inline-save */', DRAFT_SAVE_SCRIPT).replace('/* assignment-import */', IMPORT_SCRIPT)

SCRIPT_HASH = base64.b64encode(hashlib.sha256(SCRIPT.encode('utf-8')).digest()).decode('ascii')
SCRIPT_CSP = f"; script-src 'sha256-{SCRIPT_HASH}'; connect-src 'self'"
SCRIPT_TAG = '<script data-instructor-enhancement>' + SCRIPT + '</script>'

# Do not ship the live operations controllers to every instructor task.
OPERATIONS_SCRIPT = ("(() => { 'use strict';" + _SEAT + _NAVIGATION + BOARD_SCRIPT
                     + "const readiness = " + READINESS_SCRIPT + SEATS_SCRIPT + "})();")
OPERATIONS_HASH = base64.b64encode(hashlib.sha256(OPERATIONS_SCRIPT.encode('utf-8')).digest()).decode('ascii')
OPERATIONS_TAG = '<script data-instructor-operations>' + OPERATIONS_SCRIPT + '</script>'
OPERATIONS_CSP = f"; script-src 'sha256-{OPERATIONS_HASH}'; connect-src 'self'"
