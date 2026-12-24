"""Offline Korean review of evidence for packaged components without a direct notice."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import re


_PLATFORMS = {"macos-native": "macOS · arm64", "linux-native": "Linux · x64"}
_KINDS = {"npm": "npm 패키지", "nested": "패키지 내부", "mock": "모의 구성요소",
          "application": "앱", "profile": "IDE 프로필", "extension": "확장"}
_NOTICES = {"readme": "README", "source": "원본 패키지", "parent": "상위 패키지", "excerpt": "원본 고지 구간",
            "repository": "저장소", "sibling": "관련 패키지", "cglicenses": "저장소 고지 목록"}
_FILTERS = {"all": "추가 검토 전체", "absent": "고지 후보 없음", "conflict": "상위 선언과 다름",
            "repository": "저장소 파일 대조", "product": "자체 구성요소",
            "changed": "내용이 다른 파일", "missing": "원본에 없는 파일", "unchecked": "미대조 파일 또는 범위 밖"}


def _hash(body):
    return b64encode(sha256(body.encode("utf-8")).digest()).decode("ascii")


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("구성요소와 파일 수를 확인하세요.")
    return value


def _notice(item):
    digest = item["sha256"]
    if not re.fullmatch("[a-f0-9]{64}", digest) or item["file"] != f"notices/{digest}.txt":
        raise ValueError("고지 원문의 상대 경로와 SHA-256이 다릅니다.")
    label = _NOTICES.get(item["kind"], "기타 자료")
    return (f'<li><a href="notices/{digest}.txt" target="_blank" rel="noopener noreferrer">'
            f'{label} 열기 <span aria-hidden="true">↗</span><span class="sr"> 새 탭</span></a>'
            f'<code>{escape(item["path"])}</code><small>SHA-256 <code>{digest}</code></small></li>')


def _field(label, value):
    return f'<dt>{label}</dt><dd><code>{escape(value)}</code></dd>' if value else ""


def _row(platform, row):
    flags, tags = [], []
    declared = row["declarations"]
    owner_declaration = row.get("owner_declaration")
    installed, matched, missing, changed, unchecked = (
        _count(row[k]) for k in ("installed", "matched", "missing", "changed", "not_checked"))
    notices = row["notices"]
    if row["kind"] == "nested" and owner_declaration and declared and owner_declaration not in declared:
        flags.append("conflict")
        tags.append("선언 차이")
    if changed:
        flags.append("changed")
        tags.append(f"내용 다름 {changed:,}")
    if missing:
        flags.append("missing")
        tags.append(f"원본에 없음 {missing:,}")
    if unchecked or not installed:
        flags.append("unchecked")
        tags.append(f"미대조 {unchecked:,}" if unchecked else "파일 대조 범위 밖")
    if not notices:
        flags.append("absent")
        tags.append("고지 후보 없음")
    check = row.get("repository_check")
    if check:
        flags.append("repository")
        tags.append("저장소 파일 대조")
    if row["kind"] in ("application", "profile", "extension"):
        flags.append("product")
        tags.append("자체 구성요소")
    labels = "".join(f'<span class="flag">{tag}</span>' for tag in tags)
    if notices:
        labels += f'<span class="evidence">고지 후보 {len(notices)}건</span>'
    measures = (f"설치 {installed:,} · 일치 {matched:,} · 원본에 없음 {missing:,} · 내용 다름 {changed:,} · 미대조 {unchecked:,}"
                if installed else "이 항목의 패키지 파일은 대조하지 않았습니다.")
    files = "".join(_notice(entry) for entry in notices)
    paths = "".join(f"<li><code>{escape(path)}</code></li>" for path in row.get("differences", []))
    differences = f"<h3>일치하지 않는 파일</h3><ul>{paths}</ul>" if paths else ""
    proof = f'<ul>{files}</ul>' if files else '<p>대조 자료에서 고지 원문을 찾지 못했습니다. 출처와 배포 조건을 확인하세요.</p>'
    if check:
        proof = (f'<p>{escape(check["basis"])}</p><p>대조한 커밋 <code>{escape(check["commit"])}</code></p>'
                 + proof)
    if "product" in flags:
        proof = '<p>자체 항목의 출처를 확인했습니다. 제품 이용 조건과 포함된 외부 의존성은 별도 검토 대상입니다.</p>'
        measures = (f'원본 일치 {_count(row["direct"]):,}개 · 변환 재현 {_count(row["transformed"]):,}개'
                    if installed else "제품 식별자입니다. 파일을 중복 집계하지 않습니다.")
    anchor = sha256((platform + "/" + row["ref"]).encode()).hexdigest()
    return f"""<details class="entry" id="ref-{anchor}" data-platform="{platform}" data-review="{' '.join(flags)}">
<summary><span class="platform">{_PLATFORMS[platform]}</span>
<span class="identity"><b>{escape(row['name'])}</b> <code>{escape(row['version'] or '버전 미기재')}</code>
<small>{_KINDS[row['kind']]} · {escape(' / '.join(declared) or '선언 없음')}</small></span>
<span class="badges">{labels}</span></summary>
<div class="detail"><h3>패키지 파일 대조</h3><p>{measures}</p>{differences}
<dl>{_field('설치 위치', row['ref'])}{_field('대조한 원본', row['owner'])}
{_field('상위 라이선스 선언', owner_declaration)}{_field('잠금 파일', row.get('lockfile'))}
{_field('매니페스트 SHA-256', row['manifest_sha256'])}{_field('소스 SHA-256', row.get('source_sha256'))}</dl>
<h3>고지 원문 후보</h3>{proof}</div></details>"""


def render(report) -> bytes:
    cards, entries = [], []
    for platform, title in _PLATFORMS.items():
        info = report["platforms"][platform]
        rows = info["additional"]
        absent = sum(not row["notices"] for row in rows)
        cards.append(f"""<article><h2>{title}</h2>
<p class="total">추가 검토 <strong>{len(rows):,}</strong>건 · 고지 후보 없음 <b>{absent:,}건</b></p>
<p>전체 {_count(info['components']):,}건 중 직접 연결 {_count(info['directly_linked']):,}건</p>
<p>직접 연결 없음 {_count(info['without_direct']):,}건 중 상위 고지 대조 {_count(info['upstream_candidates']):,}건</p></article>""")
        entries.extend(_row(platform, row) for row in rows)
    filters = "".join(f'<option value="{key}">{label}</option>' for key, label in _FILTERS.items())
    platforms = "".join(f'<option value="{key}">{label}</option>' for key, label in _PLATFORMS.items())
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{_hash(_STYLE)}'; script-src 'sha256-{_hash(_SCRIPT)}'">
<title>IDE 구성요소 출처 확인 · Autograde</title><style>{_STYLE}</style></head>
<body><main><header><strong>Autograde IDE {escape(report['ide_version'])}</strong>
<span class="flag">상용 배포 검토 중</span></header>
<h1>IDE 구성요소 출처 확인</h1>
<p>설치본에 직접 연결된 고지가 없는 구성요소 중 앞선 상위 고지 대조에서 제외한 항목입니다.
같은 패키지도 설치 위치별로 셉니다. 추가로 찾은 자료는 기존 직접 연결 수에 포함하지 않습니다.</p>
<div class="cards">{''.join(cards)}</div>
<a class="builtin" href="builtin.html">앞서 대조한 내장 구성요소의 상위 고지 보기 <span aria-hidden="true">→</span></a>
<details class="guide"><summary>검토 범위와 판독 방법</summary>
<p>각 항목을 펼쳐 설치 경로와 고지 후보를 확인하세요. 설치본과 원본에서 대조한 패키지 파일만 바이트 단위로 비교했습니다.
패키지 코드를 실행하지 않았으며 전체 소스의 일치 여부는 검증하지 않았습니다. 미대조 파일은 일치 건수에 포함하지 않습니다.</p>
<p>‘원본에 없음’은 설치본에 들어 있지만 내려받은 원본에서 대조할 파일을 찾지 못한 경우입니다.
빌드 과정에서 생성한 파일이 여기에 포함됩니다. 앱과 내장 확장의 자체 식별자·매니페스트는 별도로 확인했습니다.</p>
<p>상위 선언과 다름은 내부 매니페스트와 상위 패키지의 선언 문자열이 다른 경우입니다.
자료의 적용 범위, 재배포 조건과 상용 배포 승인은 별도 검토해야 합니다.</p>
<p>Code-OSS 커밋 <code>{escape(report['upstream_commit'])}</code></p></details>
<h2 id="list-title">추가 검토 목록</h2>
<div class="tools" id="tools" role="search" aria-label="검토 목록 필터" hidden>
<label>구성요소 검색<input type="search" id="query" placeholder="이름, 버전, 경로, 검사값" autocomplete="off"></label>
<label>설치본<select id="platform"><option value="">모든 설치본</option>{platforms}</select></label>
<label>검토 항목<select id="review">{filters}</select></label>
<button type="button" id="reset">초기화</button></div>
<p id="status" role="status" aria-atomic="true">전체 {len(entries):,}건</p>
<section aria-labelledby="list-title">{''.join(entries)}</section>
<noscript>스크립트가 꺼져 있어 전체 목록을 표시합니다. 브라우저의 페이지 검색을 사용하세요.</noscript>
</main><script>{_SCRIPT}</script></body></html>""".encode("utf-8")


_SCRIPT = r"""
const get = id => document.getElementById(id);
const query = get('query'), platform = get('platform'), review = get('review');
const normalize = value => value.normalize('NFC').toLowerCase();
const rows = Array.from(document.querySelectorAll('.entry'), el =>
    ({el, text:normalize(el.textContent), flags:el.dataset.review.split(' ')}));
function filter() {
    const terms = normalize(query.value).trim().split(/\s+/);
    let visible = 0;
    for (const row of rows) {
        const shown = (!platform.value || row.el.dataset.platform === platform.value) &&
            (review.value === 'all' || row.flags.includes(review.value)) &&
            terms.every(term => row.text.includes(term));
        row.el.hidden = !shown;
        if (shown) visible++;
    }
    get('status').textContent = visible ? '전체 ' + rows.length + '건 중 ' + visible + '건 표시'
        : '일치하는 항목이 없습니다. 다른 검색어나 필터를 선택하세요.';
}
query.addEventListener('input', filter);
for (const select of [platform,review]) select.addEventListener('change', filter);
get('reset').addEventListener('click', () => {
    query.value = platform.value = ''; review.value = 'all'; filter(); query.focus();
});
get('tools').hidden = false;
filter();
function openRef() {
    if (!/^#ref-[a-f0-9]{64}$/.test(location.hash)) return;
    const row = get(location.hash.slice(1));
    if (row) {
        if (row.hidden) get('reset').click();
        row.open = true;
        row.scrollIntoView();
    }
}
openRef();
window.addEventListener('hashchange',openRef);
"""


_STYLE = """
:root{color-scheme:light dark;--bg:#f4f7fb;--card:white;--ink:#152b43;--sub:#49617a;--line:#cbd6e1;
--blue:#1351a0;--tint:#e7f0fe;--warn:#8a3c03;--gold:#fff1d9}
@media(prefers-color-scheme:dark){:root{--bg:#0c1725;--card:#17273b;--ink:#eef5ff;--sub:#b6c9de;
--line:#40556f;--blue:#a5ccff;--tint:#1c3a61;--warn:#ffda9d;--gold:#48311d}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{width:min(1140px,93vw);margin:24px auto 60px}
header,.badges{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
header{justify-content:space-between;color:var(--blue);border-bottom:1px solid var(--line);padding-bottom:14px}
h1{font-size:clamp(1.6rem,4vw,2.15rem);line-height:1.35;margin:22px 0 10px}
h2{font-size:1.2rem;margin:20px 0 10px}h3{font-size:1rem;margin:8px 0}
p{margin:4px 0;color:var(--sub)}small{display:block;font-size:14px;color:var(--sub)}
.cards,.tools{display:grid;gap:12px;margin:18px 0 12px;grid-template-columns:repeat(2,minmax(0,1fr))}
article,section,.guide{background:var(--card);border:1px solid var(--line);border-radius:10px}
article,.detail{padding:16px 20px}article h2{margin:0;color:var(--blue)}article p,.platform{font-size:14px}
.total{font-size:16px;color:var(--ink)}.total strong{font-size:24px;font-variant-numeric:tabular-nums}
.flag,.evidence{font-size:14px;font-weight:650;padding:3px 8px;border-radius:5px}
.flag{background:var(--gold);color:var(--warn)}.evidence{background:var(--tint);color:var(--blue)}
summary{cursor:pointer;padding:13px 18px}
.guide[open]{padding-bottom:12px}.guide p{padding:0 18px}
.tools{grid-template-columns:minmax(0,2fr) minmax(150px,1fr) minmax(230px,1.25fr) auto;align-items:end;gap:10px}
label{font-size:14px;font-weight:650;min-width:0}
button,input,select{font:400 16px/1.4 system-ui,sans-serif;color:var(--ink);background:var(--card);min-height:46px;
border:1px solid var(--line);border-radius:6px;padding:9px 12px;width:100%;margin-top:4px}
button{font-weight:700;color:var(--blue);cursor:pointer}summary:hover,button:hover,.entry[open] summary{background:var(--tint)}
:focus-visible{outline:3px solid var(--blue);outline-offset:2px}
#status{font-size:14px;margin-bottom:10px}
.entry{border-bottom:1px solid var(--line)}.entry:last-of-type{border-bottom:none}
.entry summary{display:grid;grid-template-columns:115px minmax(0,1fr) minmax(0,.95fr) 18px;align-items:center;gap:12px}
.entry summary::-webkit-details-marker{display:none}
.entry summary:after{content:'+';color:var(--blue);font-size:20px}.entry[open] summary:after{content:'−'}
.platform,dt{color:var(--sub)}.badges{justify-content:flex-end}
code{font:14px/1.5 ui-monospace,monospace;overflow-wrap:anywhere}
dl{display:grid;grid-template-columns:160px minmax(0,1fr);gap:4px 12px}dt{font-size:14px}dd{margin:0}
ul{padding:0;list-style:none}li{border-top:1px solid var(--line);padding:8px 0}li>code{display:block}
a{display:inline-flex;align-items:center;min-height:44px;color:var(--blue);font-weight:650;gap:6px}
.builtin{background:var(--tint);border-radius:6px;padding:8px 16px;margin-bottom:12px;text-underline-offset:4px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
[hidden]{display:none!important}
@media(max-width:830px){.tools{grid-template-columns:repeat(2,minmax(0,1fr))}
.entry summary{grid-template-columns:minmax(0,1fr) 18px;gap:5px}.entry summary:after{grid-area:1/2/3/3}
.badges{grid-column:1/-1;justify-content:flex-start}.identity{grid-column:1}}
@media(max-width:580px){.cards,.tools,dl{grid-template-columns:minmax(0,1fr)}
summary,article,.detail{padding:12px}dt{font-weight:650;margin-top:6px}.guide p{padding:0 12px}}
"""
