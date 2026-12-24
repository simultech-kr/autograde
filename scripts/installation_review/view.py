"""A portable, network-free record of the server installation comparison."""
from __future__ import annotations

from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html import escape
from string import Template


_LABELS = {"missing": "누락", "mismatch": "불일치", "unexpected": "목록 외 설치",
           "present": "일치", "optional_absent": "선택 미설치", "tool": "설치 도구"}
_ISSUES = {"missing", "mismatch", "unexpected"}
_SYSTEMS = {"python": "Python", "npm": "웹 · npm"}


def _hash(text):
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode()


def _metric(system, rows):
    counts = Counter(r["status"] for r in rows if r["ecosystem"] == system)
    extra = " · ".join(f"{_LABELS[k]} {counts[k]}개" for k in _LABELS if k != "present" and counts[k])
    return (f'<div><dt>{_SYSTEMS[system]}</dt><dd>일치 <b>{counts["present"]:,}</b>개</dd>'
            f'<dd>{extra or "추가 확인 항목 없음"}</dd></div>')


def _lab_status(lab):
    if not lab:
        return ""
    if lab["matched"]:
        status = "배포 원본과 일치"
        guidance = "설치한 ZIP이 원본과 일치합니다. 원본에 포함된 실습용 HTML의 검사값도 확인했습니다."
    else:
        status = "파일 확인 필요"
        guidance = "실습용 ZIP이 변경되었거나 누락됐습니다. 학생에게 배포하기 전에 설치 원본으로 복구하고 다시 점검하세요."
    return (f'<section aria-labelledby="lab"><h2 id="lab">Python 실습 자료 · {status}</h2><p>{guidance}</p>'
            '<details><summary>설치 경로와 배포 원본 SHA-256</summary><div>'
            f'설치 경로<code>{escape(lab["path"])}</code>ZIP 원본<code>{escape(lab["expected_sha256"])}</code>'
            f'{escape(lab["page"])} 원본<code>{escape(lab["expected_page_sha256"])}</code></div></details></section>')


def _row(row):
    system, status = row["ecosystem"], row["status"]
    category = _SYSTEMS[system]
    if row["first_party"]:
        category += " · 자체 제품"
    if row["dev"]:
        category += " · 개발"
    if row["optional"]:
        category += " · 선택"
    name = escape(row["name"])
    version = escape(row["version"]) or "기준 없음"
    declared = escape(row["license"] or "") or "표시 없음"
    location = escape(row["path"]) or "기록 없음"
    digest = escape(row["manifest_sha256"] or "") or "기록 없음"
    kind = "issue" if status in _ISSUES else status
    # Dynamic text is escaped HTML. Attribute tokens are allowlisted by dictionary lookup.
    return (f'<tr data-ecosystem="{system}" data-status="{status}" class="{kind}">'
            f'<th scope="row"><bdi>{name}</bdi><small>{category}</small></th>'
            f'<td><span class="badge">{_LABELS[status]}</span></td>'
            f'<td><span class="mobile">버전 </span><bdi>{version}</bdi></td>'
            f'<td><span class="mobile">라이선스 </span><bdi>{declared}</bdi></td>'
            f'<td><details><summary>파일 정보<span class="sr"> · {name}</span></summary>'
            f'<div>상대 경로<code>{location}</code>설치 메타데이터 SHA-256<code>{digest}</code></div>'
            '</details></td></tr>')


def render(report: dict) -> bytes:
    rows = sorted(report["components"], key=lambda r: (
        r["status"] not in _ISSUES, r["name"].casefold(), r["ecosystem"], r["path"]))
    counts = Counter(r["status"] for r in rows)
    issues = sum(counts[k] for k in _ISSUES)
    changes = report["changed_sources"]
    clean = report["passed"] is True and not issues and not changes
    headline = "점검 범위에서 차이가 없습니다" if clean else "설치 상태를 확인하세요"
    next_step = ("설치된 구성 목록은 같은 폴더의 components.cdx.json에 있습니다. "
                 "수업 전에 교수자 포털에서 Python 예제 채점도 확인하세요." if clean else
                 "변경된 파일과 ‘확인 필요’ 항목을 먼저 살펴보세요. "
                 "배포 원본을 기준으로 복구한 뒤 다시 점검하면 구성 목록을 만들 수 있습니다.")
    sources = ""
    if changes:
        items = "".join(f"<li><code>{escape(path)}</code></li>" for path in changes)
        sources = (f'<section id="source-changes"><h2>변경되거나 누락된 원본 파일 {len(changes):,}개</h2>'
                   '<p>해당 파일을 설치 원본과 비교하세요. 필요한 파일을 복구한 후 다시 점검하세요.</p>'
                   f'<ul>{items}</ul></section>')
    options = "".join(f'<option value="{k}">{v} ({counts[k]:,})</option>' for k, v in _LABELS.items())
    return _PAGE.substitute(
        style=_STYLE, script=_SCRIPT, script_hash=_hash(_SCRIPT), style_hash=_hash(_STYLE),
        release=escape(report["release"]), kit=escape(report["kit_sha256"]),
        commit=escape(report["source_commit"]), edition="기관 평가판" if report["trial"] else "기관 설치본",
        verdict="ok" if clean else "review", headline=headline, next_step=next_step, sources=sources, issues=f"{issues:,}",
        lab_status=_lab_status(report.get("practice_lab")),
        inventory_kind="with-issues" if issues else "no-issues",
        source_count=f'{report["source_count"]:,}', changed=f"{len(changes):,}",
        metrics="".join(_metric(system, rows) for system in _SYSTEMS),
        options=options, total=f"{len(rows):,}", rows="".join(map(_row, rows)),
    ).encode()


_SCRIPT = r"""
(() => {
  const byId = id => document.getElementById(id);
  const search = byId('search'), system = byId('ecosystem'), status = byId('status');
  const rows = Array.from(byId('components').tBodies[0].rows, row => ({
    row, text: row.textContent.normalize().toLowerCase()
  }));
  function apply() {
    const tokens = search.value.normalize().trim().toLowerCase().split(/\s+/);
    let visible = 0;
    for (const {row, text} of rows) {
      const matches = status.value === 'all' || status.value === row.dataset.status ||
        (status.value === 'issue' && row.classList.contains('issue'));
      row.hidden = !matches || (system.value !== 'all' && system.value !== row.dataset.ecosystem) ||
        !tokens.every(word => text.includes(word));
      if (!row.hidden) visible++;
    }
    byId('count').textContent = '전체 ' + rows.length + '개 중 ' + visible + '개 표시';
    byId('empty').hidden = visible !== 0;
  }
  search.addEventListener('input', apply);
  for (const control of [system, status]) control.addEventListener('change', apply);
  byId('clear').addEventListener('click', () => {
    search.value = ''; system.value = status.value = 'all'; apply(); search.focus();
  });
  byId('controls').hidden = false;
  apply();
})();
"""

_STYLE = """
*{box-sizing:border-box}
:root{color-scheme:light dark;--bg:#f4f6fa;--paper:white;--ink:#152339;--sub:#50627b;--border:#d8e1ed;
--link:#174eb6;--soft:#eaf1ff;--ok:#00604e;--good:#dcf5eb;--alert:#98380e;--warn:#fff0df}
@media screen and (prefers-color-scheme:dark){
:root{--bg:#0f1622;--paper:#182334;--ink:#eef5ff;--sub:#b6c5dd;--border:#394863;--link:#a8c8ff;
--soft:#263851;--ok:#8ee6c8;--good:#113b36;--alert:#ffbf86;--warn:#462b1d}}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
font-variant-numeric:tabular-nums;word-break:keep-all;overflow-wrap:anywhere}
header,section,dl,footer{background:var(--paper);border:1px solid var(--border);border-radius:12px}
header{border-width:0 0 1px;border-radius:0}header>div,main{width:min(1120px,94%);margin:auto}
header>div,.line{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header>div{min-height:64px;color:var(--sub);font-size:14px}header b{font-size:20px;letter-spacing:-.6px;color:var(--ink)}
mark{display:inline-grid;place-items:center;background:#174eb6;color:white;font:bold 18px monospace;vertical-align:2px;
width:31px;height:31px;border-radius:8px;margin-right:9px}
main{padding:28px 0 42px}h1,h2,p,dl,dd{margin:0}h1{font-size:clamp(24px,3vw,34px);letter-spacing:-1px;line-height:1.34;margin:8px 0}
h2{font-size:20px;letter-spacing:-.5px}p,small,dt,dd:last-child,footer,#count{color:var(--sub);font-size:14px}
small{display:block;font-weight:400}.line b,a,summary,button{color:var(--link);font-weight:650}
a{padding:9px 0;text-underline-offset:4px}a,summary{font-size:14px}
:focus-visible{outline:3px solid var(--link);outline-offset:3px}h1:before{content:"";display:inline-block;
height:.82em;width:6px;margin-right:12px;background:var(--ok);border-radius:3px}.review:before{background:var(--alert)}
dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));margin-top:22px}
dl div{padding:18px 22px}dl div+div{border-left:1px solid var(--border)}dt{font-weight:600}dd b{font-size:26px;letter-spacing:-.6px}
section,footer{padding:22px;margin-top:20px}#source-changes{border-left:4px solid var(--alert)}
ul{margin:12px 0 0;padding-left:18px}li+li{margin-top:4px}
#controls{display:grid;grid-template-columns:minmax(0,1fr) 160px 205px auto;align-items:end;gap:12px;margin:18px 0 12px}
label,button{font-size:14px;font-weight:600}input,button,select{border:1px solid var(--border);min-height:44px;
border-radius:6px;width:100%;min-width:0;padding:9px 12px}input,select{display:block;font-weight:400;line-height:1.4;
font-family:inherit;font-size:16px;margin-top:5px;background:var(--paper);color:var(--ink)}
input::placeholder{color:var(--sub)}button{background:var(--soft);cursor:pointer;font-family:inherit}
summary{cursor:pointer;padding-block:11px}summary:hover,button:hover{text-decoration:underline}
table{table-layout:fixed;width:100%;border-collapse:collapse;font-size:14px;margin-top:16px}
td,th{padding:11px;text-align:left;border-bottom:1px solid var(--border);vertical-align:middle}
thead{background:var(--soft);color:var(--sub)}th:first-child{width:29%}th:nth-child(2){width:16%}th:nth-child(3){width:15%}
th:nth-child(4){width:22%}tbody th{font-size:15px}td:last-child{padding-block:0}tbody tr:hover{background:var(--bg)}
.badge{display:inline-block;font-weight:600;color:var(--sub);background:var(--bg);border-radius:5px;padding:3px 8px}
.present .badge{color:var(--ok);background:var(--good)}.issue .badge{color:var(--alert);background:var(--warn)}
details div{color:var(--sub);font-size:13px;padding-bottom:10px}code{display:block;word-break:break-all;
font:13px/1.5 ui-monospace,monospace;color:var(--ink);user-select:all}details code{margin:4px 0 8px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.mobile,.print,[hidden],#controls[hidden]{display:none}
#empty{text-align:center;padding:24px}.guide{margin-top:13px;line-height:1.7}.guide b,footer h2{color:var(--ink)}
footer p{margin:10px 0}footer code{margin-top:3px}
@media screen and (max-width:840px){
#controls{grid-template-columns:1fr 1fr auto}label:first-child{grid-column:1/-1}
dl div,section,footer{padding:15px}th,td{padding:8px}th:nth-child(4){width:20%}}
@media screen and (max-width:720px){
header>div,main{width:92%}header>div{min-height:56px;font-size:12px;gap:4px}header b{font-size:17px}
main{padding-top:14px}.line{gap:6px}.line b{font-size:14px}h2{font-size:18px}
dl{grid-template-columns:1fr;margin-top:16px}dl div{display:grid;grid-template-columns:minmax(86px,32%) 1fr;align-items:center;
gap:0 8px;padding:10px 14px}dl div+div{border:0;border-top:1px solid var(--border)}dd b{font-size:20px}dd:last-child{grid-column:2}
section,footer{margin-top:14px}#controls{grid-template-columns:1fr 1fr;gap:9px}button{grid-column:1/-1}
table,tbody,th,td{display:block}table{border-top:1px solid var(--border)}thead{position:absolute;clip-path:inset(50%);height:1px;overflow:hidden}
tbody tr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 10px;align-items:start;padding:14px 0 4px;
border-bottom:1px solid var(--border)}th:first-child{width:auto}td,th{border:none;padding:0}
td:nth-child(n+3){grid-column:1/-1}.mobile{display:inline-block;color:var(--sub);width:86px}
details div{padding:9px;background:var(--bg)}.badge{font-size:13px}}
@media screen and (max-width:465px){#controls{grid-template-columns:1fr}input,select{padding:8px}header>div{padding:7px 0}}
@page{size:A4;margin:14mm}
@media print{
:root{color-scheme:light}body{background:white;font-size:12px}header>div,main{width:100%}header>div{min-height:36px}
main{padding:10px 0}h1{font-size:23px}h2{font-size:16px}dl div,section,footer{padding:10px}dd b{font-size:19px}
dl,section,footer{margin-top:12px}p,dt,dd:last-child,small,footer,code,table,tbody th{font-size:11px}
#controls,#empty,#count,a,details,.guide,thead th:last-child,tbody td:last-child,tbody tr,.mobile,.no-issues table{display:none}
.print{display:block}tbody tr.issue{display:table-row}td,th{padding:5px}tr,dl,footer{break-inside:avoid}}
"""

_PAGE = Template("""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src '$script_hash'; style-src '$style_hash'; base-uri 'none'; form-action 'none'">
<title>서버 설치 점검 · Autograde $release</title><style>$style</style></head>
<body><header><div><b><mark aria-hidden="true">&gt;_</mark>Autograde</b><span>$edition · $release</span></div></header>
<main>
<div class="line"><b>Python 수업 · 서버 설치 점검</b><a href="#evidence">점검 기준 보기</a></div>
<h1 class="$verdict">$headline</h1>
<p>$next_step</p>
<dl><div><dt>제품 원본</dt><dd>대조 <b>$source_count</b>개</dd><dd>변경 또는 누락 $changed개</dd></div>$metrics</dl>
$sources$lab_status
<section aria-labelledby="inventory" class="$inventory_kind"><div class="line"><h2 id="inventory">패키지 목록</h2>
<span id="count" role="status" aria-live="polite" aria-atomic="true">전체 $total개</span></div>
<p class="print">전체 $total개 중 확인이 필요한 항목 $issues개만 인쇄합니다. 화면에서 선택한 필터는 적용하지 않습니다.</p>
<div id="controls" hidden>
<label>패키지 검색<input type="search" id="search" placeholder="이름, 버전, 라이선스, 경로" autocomplete="off" spellcheck="false"></label>
<label>구분<select id="ecosystem"><option value="all">모든 패키지</option><option value="python">Python</option><option value="npm">웹 · npm</option></select></label>
<label>점검 결과<select id="status"><option value="all">모든 결과 ($total)</option>
<option value="issue">확인 필요 ($issues)</option>$options</select></label>
<button id="clear" type="button">초기화</button></div>
<noscript><p>검색과 필터를 사용하려면 이 파일에서 JavaScript를 허용하세요. 전체 목록은 아래에서 확인할 수 있습니다.</p></noscript>
<p class="guide"><b>확인 필요</b>에는 누락, 불일치, 목록 외 설치가 포함됩니다. <b>선택 미설치</b>는 환경에 따라 달라질 수 있습니다.
버전은 배포 원본을 기준으로 표시합니다. 설치 도구는 서버에서 확인한 버전입니다.</p>
<table id="components" aria-labelledby="inventory"><thead><tr><th scope="col">패키지</th><th scope="col">점검 결과</th>
<th scope="col">버전</th><th scope="col">라이선스 선언</th><th scope="col">근거</th></tr></thead><tbody>$rows</tbody></table>
<p id="empty" hidden>조건에 맞는 패키지가 없습니다. 검색어를 바꾸거나 초기화하세요.</p>
<p class="guide">차이가 있다면 파일 정보에서 설치 위치를 확인하세요. 설치본과 버전을 대조하고 변경 사유를 검토한 후 다시 점검하세요.</p></section>
<footer id="evidence"><h2>점검 기준과 범위</h2>
<p>배포 목록의 소스 파일과 Python 배포본의 제품 코드를 대조했습니다. 외부 Python 패키지는 설치 기록과 파일을,
웹 패키지는 이름·버전·설치 위치를 확인했습니다. 외부 패키지의 원본 출처와 라이선스 적용 조건은 별도로 확인해야 합니다.</p>
<p>설치 파일 SHA-256<code>$kit</code></p>
<p>빌드 기준 커밋<code>$commit</code></p>
<p>기준 커밋 이후의 수정이 포함될 수 있습니다. 배포 담당자가 별도로 전달한 설치 파일의 SHA-256과 비교하세요. 정식 배포에는 별도 승인이 필요합니다.</p>
</footer></main><script>$script</script></body></html>
""")
