"""Read-only report with combined institution, state and release filters."""
import json

from scripts.build_web_maintenance import replace_once
from scripts.deadlines_school import report as prior
from scripts.qa_files import _require
from scripts.service_school.distribution import VERSION, PREVIOUS, ERROR

NAMES = {VERSION: "최신판", PREVIOUS: "학생별 마감판", prior.PREVIOUS: "운영 이력판"}


def _script(text):
    # Retain keyboard navigation, dialog, print behavior and the allowlisted projection.
    text = prior._script(text)
    names = json.dumps(NAMES, ensure_ascii=False, separators=(",", ":"))
    text = replace_once(text, f'const releaseName = id => id === "{PREVIOUS}" ? "학생별 마감판" : "직전 판";',
                        f'const releases = {names};\n  const releaseName = id => label(releases, id);')
    text = replace_once(text, f'if (row.release === "{prior.PREVIOUS}")',
                        f'if (row.release !== "{VERSION}")')
    text = text.replace("직전 판", "이전 판")
    text = replace_once(text, 'const matches = rows.filter(row => (selected === "all" || selected === row.state) &&',
                        'const visible = rows.filter(row =>')
    text = replace_once(text, 'const total = matches.length;', '''const counts = {all: visible.length};
    for (const row of visible) counts[row.state] = (counts[row.state] || 0) + 1;
    for (const button of $("filters").children) {
      button.querySelector("strong").textContent = (counts[button.dataset.key] || 0).toLocaleString("ko-KR");
    }
    const matches = selected === "all" ? visible : visible.filter(row => selected === row.state);
    const total = matches.length;''')
    text = replace_once(text, 'const value = key === "all" ? rows.length : rows.filter(row => row.state === key).length;',
                        'const value = 0;')
    return replace_once(text, '(!search || row.institution.includes(search) || row.order_id.includes(search))',
                        '(!search || row.institution.includes(search) || row.order_id.includes(search) || '
                        'row.release.toUpperCase().includes(search))')


def render(rows, generated_at):
    _require(PREVIOUS == prior.VERSION and len(NAMES) == 3 and all(r["release"] in NAMES for r in rows), ERROR)
    page = prior.report.render(rows, generated_at).decode()
    page = replace_once(page, '기관과 발급 번호를 대조하세요. 각 항목을 선택하면 처리 이력과 교체 관계를 확인할 수 있습니다.',
                        '버전이나 검색어를 바꾸면 상태별 건수도 함께 바뀝니다. 발급 건을 선택해 교체 관계와 이력을 확인하세요.')
    page = replace_once(page, "발급 상태별 전체 건수", "검색 결과의 발급 상태별 건수")
    page = page.replace("기관 코드 또는 발급 번호", "기관 코드, 발급 번호, 버전")
    options = ''.join(f'<option value="{code}">{name} · {code}</option>' for code, name in NAMES.items())
    page = replace_once(page, '<button id="reset"',
                        '<select id="release" aria-label="서버 버전"><option value="">모든 버전</option>'
                        + options + '</select><button id="reset"')
    page = prior._assets(page, "css", lambda css: css + """
#release{font:inherit;height:44px;background:var(--surface);color:var(--ink);
  border:1px solid var(--strong);border-radius:8px;padding-inline:12px}
#release:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
@media(max-width:840px){.tools label{flex:1 0 100%;max-width:none}#release{flex:1}}
@media(max-width:420px){#release{flex-basis:100%}#count{margin-left:auto;width:auto}}
""")
    return prior._assets(page, "js", _script).encode()
