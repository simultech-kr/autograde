"""Offline ledger snapshot with version selection and cross-release replacement links."""
from base64 import b64encode
from hashlib import sha256

from scripts.build_web_maintenance import replace_once
from scripts.deadlines_school.distribution import VERSION, PREVIOUS, ERROR
from scripts.qa_files import _require
from scripts.school_ledger import report


def _digest(text):
    return b64encode(sha256(text.encode()).digest()).decode()


def _assets(page, kind, transform):
    original = (report.HERE / ("report." + kind)).read_text(encoding="utf-8").strip()
    current = transform(original)
    return replace_once(replace_once(page, original, current), _digest(original), _digest(current))


def _script(text):
    text = replace_once(text, 'let selected = "all", index = 0;', f'''
  const scope = $("release");
  const releaseName = id => id === "{VERSION}" ? "학생별 마감판" : "직전 판";
  let selected = "all", index = 0;
  scope.onchange = () => filter(selected);''')
    text = replace_once(text, '(!search || row.institution.includes(search) || row.order_id.includes(search))',
                        '(!scope.value || scope.value === row.release) && '
                        '(!search || row.institution.includes(search) || row.order_id.includes(search))')
    text = replace_once(text, 'pair(label(edition, row.edition), label(target, row.target)),',
                        'pair(label(edition, row.edition) + " · " + releaseName(row.release), label(target, row.target)),')
    text = replace_once(text, 'fact("서버 버전", row.release);',
                        'fact("서버 버전", releaseName(row.release) + " · " + row.release);')
    text = replace_once(text, 'function detail(row) {', '''const pending = new Map(rows
    .filter(row => row.state === "draft" && row.replaces)
    .map(row => [row.replaces, row.order_id]));
  function nextStep(row) {
    if (row.state === "draft" && row.replaces && byOrder.get(row.replaces)?.state !== "active")
      return "기존 번호가 유효하지 않습니다. 이 초안을 취소하고 새 번호로 신규 발급하세요.";
    if (row.state === "active" && pending.has(row.order_id))
      return "교체 초안이 있습니다. 기존 번호는 교체가 확정될 때까지 유효합니다. 아래에서 교체 초안을 확인하세요.";
    if (row.release === "PREVIOUS_RELEASE") {
      if (row.state === "draft") return row.replaces
        ? "직전 판의 교체 초안입니다. 이 초안을 취소하고 이전 유효 번호를 지정해 새 번호로 교체 발급하세요."
        : "직전 판의 초안입니다. 이 초안을 취소하고 새 번호로 신규 발급하세요.";
      if (row.state === "active")
        return "직전 판입니다. 최신판을 전달하려면 새 번호로 교체 발급하세요. 기존 수업의 갱신은 별도 절차입니다.";
    }
    return label(advice, row.state);
  }
  function detail(row) {'''.replace("PREVIOUS_RELEASE", PREVIOUS))
    text = replace_once(text, '$("advice").textContent = label(advice, row.state);',
                        '$("advice").textContent = nextStep(row);')
    text = replace_once(text, '["새 번호", row.replaced_by]', '''["새 번호", row.replaced_by],
      ["교체 초안", pending.get(row.order_id)]''')
    text = replace_once(text, 'jump.append(el("span", title),',
                        'jump.append(el("span", title + " · " + releaseName(other.release)),')
    text = replace_once(text, '&& !$("query").value && !index;', '&& !scope.value && !$("query").value && !index;')
    return replace_once(text, '$("query").value = ""; filter("all");', 'scope.value = ""; $("query").value = ""; filter("all");')


def render(rows, generated_at):
    _require(all(row["release"] in (PREVIOUS, VERSION) for row in rows), ERROR)
    page = report.render(rows, generated_at).decode()
    page = replace_once(page, '기관과 발급 번호를 대조하세요. 각 항목을 선택하면 처리 이력과 교체 관계를 확인할 수 있습니다.',
                        '위쪽 상태별 건수는 모든 버전의 합계입니다. 목록에서 버전을 선택한 뒤 발급 번호를 열면 교체 이력을 확인할 수 있습니다.')
    page = replace_once(page, '<button id="reset"', f'''<select id="release" aria-label="서버 버전">
        <option value="">모든 버전</option>
        <option value="{VERSION}">학생별 마감판</option>
        <option value="{PREVIOUS}">직전 판</option>
      </select>
      <button id="reset"''')
    page = _assets(page, "css", lambda css: css + """
#release{font:inherit;height:44px;min-width:144px;background:var(--surface);color:var(--ink);
  border:1px solid var(--strong);border-radius:8px;padding-inline:12px}
#release:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
@media(max-width:760px){.tools label{flex:1 0 100%}#release{flex:1}}
""")
    return _assets(page, "js", _script).encode()
