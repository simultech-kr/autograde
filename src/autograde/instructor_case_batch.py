"""Optional, local spreadsheet preview for the existing direct test editor."""
import base64
import hashlib

from .instructor_browser import SCRIPT_HASH as SHELL_HASH
from .instructor_case_table import SCRIPT as PARSER


# Unnamed controls never enter a form submission or a draft receipt.
PANEL = """
<details data-case-batch hidden>
  <summary>표에서 여러 테스트 추가</summary>
  <p id="batch-help">Excel 또는 Google Sheets에서 아래 순서로 셀을 복사해 붙여넣으세요.
    제목 행은 생략할 수 있습니다. 한 행이 테스트 하나가 됩니다.</p>
  <p class="batch-columns"><b>제목</b><b>입력</b><b>예상 출력</b><b>배점</b><span>평가 요소 (선택)</span><span>힌트 (선택)</span></p>
  <div class="batch-actions">
    <label for="case-table">복사한 표</label>
    <button type="button" class="secondary" data-batch-example>덧셈 예시 넣기</button>
    <button type="button" class="secondary" data-batch-clear hidden>붙여넣은 표 지우기</button>
  </div>
  <textarea id="case-table" data-batch-source rows="4" autocomplete="off" autocapitalize="off" spellcheck="false"
    aria-describedby="batch-help batch-status" placeholder="셀 사이에 탭이 있는 표를 붙여넣으세요."></textarea>
  <label class="batch-option"><input type="checkbox" data-batch-newline checked>
    예상 출력 끝에 줄바꿈이 없으면 하나 추가 (빈 출력 제외)</label>
  <p class="hint">새 테스트의 입출력은 비공개입니다. 학생에게 평가 요소는 항상, 힌트는 실패할 때 보입니다.</p>
  <p role="status" id="batch-status" data-batch-status></p>
  <div data-batch-preview role="region" aria-label="추가할 테스트 미리보기" tabindex="0" hidden></div>
  <button type="button" data-batch-apply disabled>편집기에 추가</button>
  <p class="hint">기존 테스트 뒤에 추가합니다. 검토 후 ‘테스트·배점 저장’을 눌러야 저장됩니다.</p>
</details>
<div class="batch-actions" data-batch-receipt hidden>
  <p role="status" tabindex="-1"></p>
  <button type="button" class="secondary" data-batch-undo>방금 추가 취소</button>
</div>
"""

STYLE = """
[data-case-batch]{min-width:0;max-width:100%;overflow-wrap:anywhere}
[data-case-batch] summary{color:var(--accent);min-height:var(--control-target);cursor:pointer}
[data-case-batch] p{margin-block:8px}
.batch-columns,.batch-actions,.batch-option{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px}
.batch-columns{background:var(--soft);padding:10px;border-radius:var(--radius-md);font-size:.92rem}
.batch-columns span{color:var(--muted)}
.batch-actions{justify-content:space-between;margin-top:8px}
[data-case-batch] .batch-actions :is(label,button){margin:0}
[data-case-batch] textarea{font-family:ui-monospace,monospace;min-height:6.8rem;line-height:1.55;tab-size:4}
[data-case-batch] .batch-option{display:flex;flex-wrap:nowrap;font-weight:400}
[data-batch-status],[data-batch-receipt]{font-weight:650;scroll-margin-block:8rem;text-wrap:balance;word-break:keep-all}
[data-batch-status].warning{color:var(--warning)}
[data-batch-preview]{border:1px solid var(--border);border-radius:var(--radius-md);max-height:25rem;overflow:auto}
[data-batch-preview] article{padding:12px;background:var(--surface);margin:0;overflow-wrap:anywhere}
[data-batch-preview] article+article{border-top:1px solid var(--border)}
[data-batch-preview] .batch-io{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:6px}
[data-batch-preview] code{display:block;padding:6px 10px;background:var(--soft);color:inherit;white-space:pre-wrap;overflow-wrap:anywhere}
[data-batch-preview] small{color:var(--muted);font-size:.9rem}
@media(max-width:540px){[data-batch-preview] .batch-io{grid-template-columns:1fr}[data-batch-apply]{width:100%}}
"""

SCRIPT = r"""(() => {
  'use strict';
  /* parser */
  const example = [
    '제목\t입력\t예상 출력\t배점\t평가 요소\t힌트',
    '기본 덧셈\t2 3\t5\t60\t두 정수의 합을 한 줄로 출력합니다.\t숫자를 더하기 전에 정수로 바꾸세요.',
    '부호 확인\t-10 1\t-9\t40\t음수 결과를 그대로 출력하는지 확인합니다.\t합이 음수인 경우의 부호를 확인하세요.'
  ].join('\n');
  const node = (tag, value) => {
    const el = document.createElement(tag);
    el.textContent = value;
    return el;
  };
  const card = (item, n) => {
    const article = document.createElement('article');
    article.append(node('strong', n + '. ' + item.title + ' · ' + item.weight + '점'));
    const io = document.createElement('div');
    io.className = 'batch-io';
    for (const [label, value] of [['입력', item.input], ['예상 출력', item.output]]) {
      const group = document.createElement('div');
      const suffix = !value ? ' · 빈 값' : value.endsWith('\n') ? ' · 끝 줄바꿈 있음' : ' · 끝 줄바꿈 없음';
      group.append(node('small', label + suffix), node('code', value || '∅'));
      io.append(group);
    }
    article.append(io);
    if (item.evaluation) article.append(node('p', '학생 공개 · ' + item.evaluation));
    if (item.hint) article.append(node('p', '실패 시 공개 · ' + item.hint));
    return article;
  };
  document.addEventListener('autograde:case-editor', event => {
    const editor = event.target;
    const {form, rows, controls, clear, refresh, showDirty, expandParents, saving} = event.detail;
    const panel = editor.querySelector('[data-case-batch]');
    const source = panel.querySelector('[data-batch-source]');
    const newline = panel.querySelector('[data-batch-newline]');
    const sample = panel.querySelector('[data-batch-example]');
    const discard = panel.querySelector('[data-batch-clear]');
    const status = panel.querySelector('[data-batch-status]');
    const preview = panel.querySelector('[data-batch-preview]');
    const add = panel.querySelector('[data-batch-apply]');
    const receipt = editor.querySelector('[data-batch-receipt]');
    const message = receipt.querySelector('[role=status]');
    let undo;
    const forget = () => { undo = null; receipt.hidden = true; };
    const list = editor.querySelector('[data-case-list]');
    const field = (row, key) => row.querySelector('[name$="_' + key + '"]');
    const blank = row => controls(row).every(el => el.type === 'checkbox' ? !el.checked : !el.value && !el.validity.badInput);
    const plan = () => {
      const items = parseCaseTable(source.value, newline.checked);
      const active = [...list.querySelectorAll('[data-case]:not([hidden])')];
      const slots = rows.filter(row => row.hidden);
      // Reuse only the trailing, fully blank placeholder. Never erase a partial row.
      if (active.length && blank(active[active.length - 1])) slots.unshift(active.pop());
      if (items.length > slots.length) throw Error('현재 ' + active.length + '개입니다. 최대 ' + slots.length + '개까지 추가할 수 있습니다.');
      const payload = new URLSearchParams(new FormData(form));
      payload.set('inline_save', 'yes');
      payload.set('save_request', '0'.repeat(32));
      items.forEach((item, i) => {
        for (const [key, value] of Object.entries(item)) payload.set('test_' + (active.length + i) + '_' + key, value);
      });
      if (payload.toString().length > 65536) {
        throw Error('추가하면 저장 용량 64 KiB를 넘습니다. 문구를 줄이거나 채점 ZIP을 사용하세요.');
      }
      const existing = active.map(row => field(row, 'weight'));
      const total = existing.some(el => !el.value || !el.validity.valid) ? null :
        [...existing.map(el => el.value), ...items.map(item => item.weight)].reduce((n, v) => n + Number(v), 0);
      return {items, slots, count: active.length, total};
    };
    const update = () => {
      const pending = !!source.value;
      form.toggleAttribute('data-batch-pending', pending);
      sample.hidden = pending;
      discard.hidden = !pending;
      forget();
      preview.replaceChildren();
      preview.hidden = true;
      add.disabled = true;
      add.textContent = '편집기에 추가';
      status.textContent = '';
      status.classList.remove('warning');
      source.removeAttribute('aria-invalid');
      if (!pending) return;
      try {
        const batch = plan();
        const {items, count, total} = batch;
        status.textContent = '비공개 ' + items.length + '개 추가 예정 · 추가 후 ' + (count + items.length) + '개 · ' +
          (total === null ? '기존 배점을 확인하세요.' : '합계 ' + Number(total.toPrecision(12)) + '점');
        preview.append(...items.map((item,i) => card(item, count+i+1)));
        preview.hidden = false;
        add.textContent = items.length + '개를 편집기에 추가';
        add.disabled = false;
        return batch;
      } catch (err) {
        status.textContent = err.message;
        status.classList.add('warning');
        source.setAttribute('aria-invalid', 'true');
      }
    };
    const reset = () => { source.value = ''; update(); };
    sample.addEventListener('click', () => {
      if (!source.value) { source.value = example; update(); showDirty(form); source.focus(); }
    });
    discard.addEventListener('click', () => { reset(); showDirty(form); source.focus(); });
    source.addEventListener('input', update);
    newline.addEventListener('change', update);
    editor.addEventListener('autograde:cases-changed', () => {
      forget();
      if (source.value) update();
    });
    form.addEventListener('submit', e => {
      forget();
      if (!source.value) return;
      e.preventDefault();
      expandParents(source);
      source.focus();
      status.textContent = '붙여넣은 표가 남아 있습니다. 편집기에 추가하거나 표를 지운 뒤 저장하세요.';
    });
    add.addEventListener('click', () => {
      const batch = update();
      if (!batch) return;
      if (saving() || form.hasAttribute('data-save-conflict')) {
        status.textContent = '저장 상태를 먼저 확인하세요. 붙여넣은 표를 유지했습니다.';
        return;
      }
      const {items, slots, count} = batch;
      const last = {raw: source.value, added: slots.slice(0, items.length),
                    placeholder: !slots[0].hidden, open: slots[0].open};
      items.forEach((item,i) => {
        const row = slots[i];
        clear(row);
        for (const [key, value] of Object.entries(item)) field(row,key).value = value;
        row.hidden = false;
        row.open = false;
        list.append(row);
      });
      reset();
      refresh();
      showDirty(form);
      panel.open = false;
      message.textContent = '케이스 ' + (count + 1) + '번부터 ' + items.length +
        '개를 추가했습니다. 공개할 예제와 오답 기대 점수를 확인한 뒤 테스트·배점을 저장하세요.';
      undo = last;
      receipt.hidden = false;
      message.focus();
    });
    receipt.querySelector('[data-batch-undo]').addEventListener('click', () => {
      if (!undo || saving()) return;
      const {added, raw, placeholder, open} = undo;
      for (const row of added) { clear(row); row.hidden = true; }
      if (placeholder) { added[0].hidden = false; added[0].open = open; }
      refresh();
      source.value = raw;
      update();
      showDirty(form);
      panel.open = true;
      source.focus();
    });
    panel.hidden = false;
    update();
  });
})();""".replace('/* parser */', PARSER)

SCRIPT_HASH = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode('ascii')
SCRIPT_TAG = '<script data-instructor-case-table>' + SCRIPT + '</script>'
SCRIPT_CSP = f"; script-src 'sha256-{SHELL_HASH}' 'sha256-{SCRIPT_HASH}'; connect-src 'self'"
