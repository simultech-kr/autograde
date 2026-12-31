"""Static, local-only HTML for the installation comparison. No installed code is run."""
from base64 import b64encode
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import escape
import json
from string import Template


_GROUP = {"source": "설치 원본", "server": "서버", "python": "Python", "npm": "웹 · npm",
          "semver": "Next.js 내장 코드"}
_EDITION = {"standard": "표준판", "google": "Google 연동판"}
_TARGET = {"macos-arm64": "macOS · Apple Silicon", "ubuntu-arm64": "Ubuntu · ARM64",
           "ubuntu-amd64": "Ubuntu · x86-64"}
_REASON = {"missing": "누락", "size": "크기 다름", "content": "내용 다름", "unsafe": "경로 확인 필요",
           "changed": "점검 중 변경", "unreadable": "읽기 실패", "extra": "목록 외 항목"}
_REVIEW = {"difference": "기준과 차이", "matched": "기준 구성요소 일치", "parent_matched": "브라우저 실습 ZIP 일치",
           "absent_optional": "미설치 선택 항목", "other_profile": "다른 판·운영체제", "test_only": "시험 전용"}


def _hash(text):
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode("ascii")


def _row(item):
    failed = item["failed"]
    state = "fail" if failed else "pass"
    verdict = f"확인 필요 {failed:,}건" if failed else "일치"
    group = item["group"]
    category = _GROUP[group]
    name = escape(item["name"])
    version = escape(item["version"]) or "—"
    issues = "".join(
        f'<div class="issue"><span>{_REASON[issue["reason"]]}</span>'
        f'<code>{escape(issue["path"])}</code></div>'
        for issue in item["issues"]
    )
    if failed > len(item["issues"]):
        issues += f'<small>전체 {failed:,}건 중 {len(item["issues"])}건을 표시합니다.</small>'
    return f"""<li data-group="{group}" data-state="{state}">
<div class="line">
<span class="item"><bdi>{name}</bdi><small>{category} · <bdi>{version}</bdi></small></span>
<span class="qty"><span>기준 파일 </span>{item['files']:,}</span>
<span class="qty"><span>네이티브 </span>{item['native']:,}</span>
<span class="qty"><span>고지 파일 </span>{item['notices']:,}</span>
<strong>{verdict}</strong>
</div>{issues}</li>"""


def _review(items, passed):
    counts = Counter(row["status"] for row in items)
    totals = "".join(f'<li data-result="{key}">{label} <b>{counts[key]:,}건</b></li>'
                     for key, label in _REVIEW.items())
    entries = []
    for item in sorted(items, key=lambda row: row["status"] != "difference"):
        status = item["status"]
        label = _REVIEW[status]
        entries.append(f"""<li data-result="{status}">
<div><bdi>{escape(item['title'])}</bdi>
<small><span>{escape(item['group'])}</span> · <bdi>{escape(item['version']) or '버전 미확인'}</bdi></small></div>
<strong>{label}</strong>
<div><code>{escape(item['id'])}</code><code>SHA-256 {escape(item['sha256'])}</code></div></li>""")
    note = "점검한 파일과 관련된 근거를 확인하세요." if passed else "전체 판정 보류 · 설치 상태를 먼저 확인하세요."
    return f"""<p id="rights"><b>{note}</b> 검토 목록 {len(items):,}건 모두 재배포 권한 확인이 필요합니다.</p>
<details id="review"><summary>검토 목록 대조 · {len(items):,}건 · 기준과 차이 {counts["difference"]:,}건</summary>
<p>검토 목록의 항목 번호와 기준 지문으로 해당 판의 근거 자료를 찾으세요. 브라우저 실습 ZIP은 묶음만
대조하므로 내부 라이브러리별 버전이나 고지 의무는 별도로 확인해야 합니다.</p>
<ul id="review-counts" aria-label="대조 결과별 건수">{totals}</ul>
<ul id="review-items" aria-label="검토 목록의 항목별 근거">{''.join(entries)}</ul>
</details>"""


def serialized(report: dict) -> bytes:
    return (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def render(report: dict) -> bytes:
    rows = sorted(report["components"], key=lambda r: (
        not r["failed"], -r["failed"], r["name"].casefold(), r["version"], r["group"]))
    extra = report["unexpected"]
    unlisted = sum(extra.values())
    failed = sum(r["failed"] for r in rows)
    passed = bool(rows) and report["passed"] is True and not (unlisted or failed) and not any(
        item["status"] == "difference" for item in report["review"])
    inspected = sum(r["files"] for r in rows)
    counts = Counter(r["group"] for r in rows)
    options = "".join(f'<option value="{k}">{label} ({counts[k]:,})</option>' for k, label in _GROUP.items())
    if passed:
        explanation = "교수자와 모의 학생 계정으로 접속해 과제를 수령하고, 제출과 재제출 점수를 확인하세요."
    elif unlisted and not failed:
        explanation = "기준 파일 외에 설치된 항목이 있습니다. 아래의 목록 외 항목 수와 출처를 확인하세요."
    else:
        explanation = "수업을 시작하기 전에 차이가 있는 항목과 조치 방법을 확인하세요."
    stamp = datetime.fromisoformat(report["checked_utc"])
    if stamp.utcoffset() is None:
        raise ValueError("점검 시각의 시간대가 필요합니다.")
    local = stamp.astimezone(timezone(timedelta(hours=9)))
    return _PAGE.substitute(
        style_hash=_hash(_STYLE), script_hash=_hash(_SCRIPT), style=_STYLE, script=_SCRIPT,
        release=escape(report["release"]), edition=_EDITION[report["edition"]], target=_TARGET[report["target"]],
        stamp=escape(stamp.isoformat()), local=local.strftime("%Y. %m. %d. %H:%M:%S"),
        state="pass" if passed else "fail", headline="점검 범위에서 모두 일치합니다" if passed else "설치 상태를 확인하세요",
        explanation=explanation, reference=escape(report["reference_sha256"]),
        total=f"{len(rows):,}", inspected=f"{inspected:,}", failed=f"{failed:,}", unlisted=f"{unlisted:,}",
        extra=" · ".join(f"{_GROUP[k]} {extra[k]:,}건" for k in ("source", "python", "npm")),
        review=_review(report["review"], passed), payload=b64encode(serialized(report)).decode("ascii"),
        optional=", ".join(map(escape, report["absent_optional"])) or "없음",
        options=options, rows="".join(map(_row, rows))
    ).encode("utf-8")


_PAGE = Template("""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; connect-src 'none'; form-action 'none'; style-src '$style_hash'; script-src '$script_hash'">
<title>설치 파일 점검 · Autograde $release</title>
<style>$style</style>
</head>
<body>
<header><div><b aria-hidden="true">A</b><strong>Autograde</strong><span>기관 평가판 · $release</span>
<nav aria-label="설치 파일 점검"><a href="#summary">결과 요약</a><a href="#components">구성요소</a><a href="#actions">조치 방법</a></nav>
</div></header>
<main>
<section id="summary" data-state="$state" aria-labelledby="title" tabindex="-1">
<div class="title"><h1 id="title">설치 파일 점검</h1>
<a id="download" href="data:application/json;base64,$payload" download="report.json">보고서 JSON 저장</a></div>
<p>$edition · $target · <time datetime="$stamp">$local</time> (한국 시간)</p>
<div class="banner"><strong id="headline">$headline</strong><p>$explanation</p></div>
<dl><div><dt>구성요소</dt><dd>$total<small>개</small></dd></div>
<div><dt>기준 파일</dt><dd>$inspected<small>개</small></dd></div>
<div><dt>차이 확인</dt><dd>$failed<small>건</small></dd></div>
<div><dt>목록 외 항목</dt><dd>$unlisted<small>건</small></dd></div></dl>
<p id="unexpected"><b>목록 외 항목</b>　$extra</p>
<small>목록에 없는 항목은 이름을 수집하지 않고 개수만 별도로 표시합니다.</small>
<small id="omitted">점검에서 제외한 미설치 선택 항목 · $optional</small>
<small>빌드로 생성되는 <code>.next</code> 파일은 점검 범위에 포함되지 않습니다.</small>
$review
<details id="reference"><summary>비교 기준 SHA-256</summary><code>$reference</code></details>
</section>
<section id="components" aria-labelledby="inventory" tabindex="-1">
<h2 id="inventory">구성요소</h2>
<p>차이가 있는 구성요소를 먼저 표시합니다. 경로는 구성요소마다 최대 5개까지 표시합니다. 목록 외 항목은 결과 요약에서 확인하세요.</p>
<div id="controls" role="search" aria-label="구성요소 찾기" hidden>
<label>검색<input id="search" type="search" placeholder="이름, 버전, 경로" maxlength="200" autocomplete="off" spellcheck="false"></label>
<label>분류<select id="group"><option value="all">모든 분류</option>$options</select></label>
<label>결과<select id="status"><option value="all">전체</option><option value="fail">확인 필요</option><option value="pass">일치</option></select></label>
<button type="button" id="clear">초기화</button>
</div>
<p id="count" role="status" aria-atomic="true">전체 $total개</p>
<div class="line columns" aria-hidden="true"><span>이름 · 분류 · 기준 버전</span><span>기준 파일</span><span>네이티브</span><span>고지 파일</span><span>결과</span></div>
<ul id="rows">$rows</ul>
<p id="empty" hidden>검색 결과가 없습니다. 검색어나 분류를 바꾸거나 초기화하세요.</p>
<noscript>모든 구성요소를 표시합니다. 브라우저에서 찾기 기능을 사용할 수 있습니다.</noscript>
</section>
<section id="actions" aria-labelledby="steps" tabindex="-1">
<h2 id="steps">조치 방법</h2>
<p>점검은 서버와 채점 작업자를 중지한 상태에서 진행하세요. 같은 판과 운영체제, CPU에 맞는 보관 원본을 사용하세요.</p>
<ol>
<li><b>파일 누락 또는 크기·내용 차이</b><p>설치 판과 버전을 확인하세요. 재설치 전에는 수업 데이터와 설정을 따로 백업하고 빈 시험 서버에서 복원해 보세요. 기존 서버에 바로 덮어쓰지 마세요.</p></li>
<li><b>Next.js 내장 semver</b><p>설치 중 교체한 내장 코드와 별도의 npm 패키지를 구분하세요. 교체 전 코드가 남았다면 해당 판의 설치 절차와 로그를 확인하고 검증된 설치본으로 다시 점검하세요.</p></li>
<li><b>경로 확인 필요 또는 읽기 실패</b><p>링크가 없는 실제 설치 경로에서 설치 계정의 읽기 권한을 확인하세요. 권한을 일괄 변경하거나 링크를 따라가서 복사하지 마세요.</p></li>
<li><b>목록 외 항목 또는 점검 중 변경</b><p>설치와 동기화가 끝났는지 확인하세요. 추가 항목은 담당자와 출처를 확인하고 같은 조건에서 다시 점검하세요.</p></li>
<li><b>수업 시작 전</b><p>서버를 다시 시작하고 교수자와 모의 학생의 로그인, 과제 수령과 제출, 점수 조회를 실제 교내망에서 확인하세요.</p></li>
</ol>
</section>
<footer>이 기록은 점검 시점의 파일을 보관 원본과 비교한 결과입니다. 전체 소프트웨어 구성 명세서(SBOM), 고지 의무 검토, 상용 배포 및 운영 승인, 실제 서비스 동작은 별도 확인이 필요합니다.</footer>
</main>
<script>$script</script>
</body></html>
""")


_STYLE = """
:root{color-scheme:light;--bg:#f4f7fb;--paper:#fff;--ink:#132640;--sub:#405672;--rule:#cbd7e6;--control:#7488a2;--blue:#1c51a8;--on:#fff;--tint:#e9f1ff;--focus:#ae4b00;--pass:#00664e;--fail:#ac2b15;--offset:5.5rem}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{scroll-padding-top:var(--offset)}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
header{background:var(--paper);border-bottom:1px solid var(--rule);position:sticky;top:0;z-index:1}
header>div,main{width:min(100% - 2rem,68rem);margin:auto}
header>div,nav,.title{display:flex;align-items:center;flex-wrap:wrap;gap:.5rem .8rem}
header>div{padding:.8rem 0}
header b{display:grid;place-items:center;width:2rem;height:2rem;background:var(--blue);color:var(--on);border-radius:.3rem}
header strong{font-size:1.2rem;letter-spacing:-.035em}
header span,nav,small,footer,.columns,#count{font-size:.9rem;color:var(--sub)}
nav{margin-left:auto;gap:.25rem}
a,button,summary{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:.5rem .85rem;border-radius:.35rem;text-decoration:none;font-weight:650;color:var(--blue);cursor:pointer}
a:hover,button:hover,summary:hover{text-decoration:underline;text-underline-offset:.2em}
a:hover,a[aria-current]{background:var(--tint)}
a[aria-current]{box-shadow:inset 0 -3px var(--blue)}
:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
main{padding:1.4rem 0 2rem}
h1,h2,p,dl,dd,ul,ol{margin:0}
h1,h2{line-height:1.4;letter-spacing:-.035em}
h1{font-size:clamp(1.55rem,4vw,2rem)}
h2{font-size:1.24rem}
p{margin-top:.4rem;color:var(--sub)}
code{display:block;font:500 .89rem/1.5 ui-monospace,monospace;color:var(--ink);user-select:all}
section{border:1px solid var(--rule);background:var(--paper);border-radius:.5rem;padding:1.35rem;margin-bottom:1rem}
.title{justify-content:space-between}
#download{background:var(--blue);color:var(--on);font-size:.93rem}
.banner{border-left:4px solid var(--pass);background:var(--bg);margin:1rem 0;padding:.75rem 1rem}
.banner p{margin-top:.15rem}
#headline,li[data-state=pass] strong{color:var(--pass)}
[data-state=fail] .banner{border-color:var(--fail)}
[data-state=fail] #headline,li[data-state=fail] strong,.issue span{color:var(--fail)}
dl{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border-block:1px solid var(--rule)}
dl div{padding:.8rem 0}
dt{font-size:.9rem;color:var(--sub)}
dd{font-size:1.55rem;font-weight:680}
dd small{font-weight:500;margin-left:.25rem}
#unexpected{margin-top:.9rem}
summary{display:list-item;padding:.6rem 0;font-size:.9rem}
#summary>small{display:block}
#summary>small code{display:inline}
#rights{border-top:1px solid var(--rule);margin-top:.9rem;padding-top:.9rem}
#rights b{color:var(--ink)}
#summary[data-state=fail] #rights b,#review-items [data-result=difference] strong,#review-counts [data-result=difference] b{color:var(--fail)}
#review{border-bottom:1px solid var(--rule)}
#review p{font-size:.92rem;margin:.1rem 0 1rem}
#review-counts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1px;background:var(--rule);border:1px solid var(--rule)}
#review-counts li{border:none;background:var(--bg);display:flex;align-items:center;justify-content:space-between;gap:.6rem;padding:.55rem .7rem;font-size:.9rem}
#review-counts b{flex:none}
#review-items li{display:grid;grid-template-columns:minmax(0,1fr) 11rem minmax(0,1.5fr);gap:.25rem 1rem;align-items:center}
#review-items li:first-child{border:none}
#review-items strong{font-size:.9rem}
#review-items code{font-size:.79rem;word-break:break-all}
#review-items code+code{color:var(--sub)}
input,select,button{font:inherit;color:inherit;min-height:46px;border-radius:.35rem;border:1px solid var(--control);background:var(--paper)}
button{color:var(--blue);font-weight:650}
input,select{width:100%;min-width:0;padding:.55rem .75rem;display:block;height:46px;margin-top:.3rem;font-weight:400}
#controls{display:grid;grid-template-columns:2fr 1.3fr 1fr auto;align-items:end;gap:.8rem;margin:1rem 0}
label{min-width:0;font-weight:650}
#count{margin:.7rem 0}
ul{list-style:none;padding:0}
.line{display:grid;align-items:center;grid-template-columns:minmax(0,1fr) repeat(3,7rem) 8rem;gap:.5rem;text-align:right}
.line>span:first-child{text-align:left}
.columns{background:var(--bg);padding:.6rem .85rem}
ul li{border-top:1px solid var(--rule);padding:.9rem .85rem}
ul li small{display:block}
.item bdi{font-weight:650}
.qty span{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.issue{display:grid;grid-template-columns:8rem minmax(0,1fr);gap:.5rem;background:var(--bg);padding:.6rem .8rem;margin:.4rem 0;font-size:.89rem;align-items:baseline}
#empty{padding:1.4rem 0;text-align:center}
ol{padding-left:1.5rem}
ol li{margin-top:1rem}
ol p{margin-top:.2rem}
footer{padding:.3rem 0}
@media(max-width:54rem){
section{padding:1rem}
#review-counts{grid-template-columns:repeat(2,minmax(0,1fr))}
#review-items li{grid-template-columns:minmax(0,1fr) 11rem}
#review-items li div:last-child{grid-column:1/-1}
.columns{display:none}
.line{grid-template-columns:repeat(3,minmax(0,1fr));text-align:left}
.item{grid-column:1/-1;padding-right:8.8rem}
.line strong{grid-area:1/1/2/-1;align-self:start;justify-self:end}
.line .item{grid-row:1}
.qty span{display:block;position:static;clip-path:none;width:auto;height:auto;font-size:.85rem;color:var(--sub)}
ul li{padding:.8rem 0}
#controls{grid-template-columns:1fr 1fr}
}
@media(max-width:43rem){
:root{--offset:7.5rem}
header>div{gap:.5rem;padding:.5rem 0}
header span{margin-left:auto;font-size:.8rem}
nav{width:100%;margin:0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}
nav a{border:1px solid var(--rule);padding:.5rem .1rem}
main{padding-top:1rem}
dl{grid-template-columns:1fr 1fr}
dl div:nth-child(n+3){border-top:1px solid var(--rule)}
.issue{grid-template-columns:1fr;gap:.15rem}
}
@media(max-width:32rem){
#review-counts,#review-items li{grid-template-columns:minmax(0,1fr)}
#controls{grid-template-columns:1fr}
#download{width:100%}
.item{padding-right:0}
.line strong{grid-area:auto;grid-column:1/-1;justify-self:start}
}
@media(max-height:340px){header{position:static}:root{--offset:1rem}}
@media screen and (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#0f1b2d;--paper:#172941;--ink:#f2f6ff;--sub:#c4d3e6;--rule:#48607a;--control:#90a5c4;--blue:#a6cbff;--on:#112846;--tint:#253e60;--focus:#ffc575;--pass:#69dfbf;--fail:#ffb8a8}}
@media(forced-colors:active){a[aria-current]{border:2px solid Highlight}#download{border:1px solid ButtonText}}
@media print{header{position:static}nav,#controls,#download{display:none}li,dl{break-inside:avoid}body{font-size:10pt}main,header>div{width:100%}}
"""


_SCRIPT = r"""
(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const search = byId('search'), group = byId('group'), status = byId('status');
  const rows = Array.from(byId('rows').children, row => ({
    row, text:row.innerText.normalize().toLowerCase()
  }));
  function filter() {
    const terms = search.value.trim().normalize().toLowerCase().split(/\s+/);
    let count = 0;
    for (const {row, text} of rows) {
      row.hidden = (group.value !== 'all' && row.dataset.group !== group.value) ||
        (status.value !== 'all' && row.dataset.state !== status.value) ||
        !terms.every(term => text.includes(term));
      if (!row.hidden) count++;
    }
    byId('count').textContent = '전체 ' + rows.length + '개 중 ' + count + '개 표시';
    byId('empty').hidden = count > 0;
    highlight();
  }
  search.addEventListener('input', filter);
  for (const select of [group,status]) select.addEventListener('change', filter);
  byId('clear').addEventListener('click', () => {
    search.value = '';
    group.value = status.value = 'all';
    filter();
    search.focus();
  });
  const header = document.querySelector('header'), links = [...document.querySelectorAll('nav a')];
  function highlight() {
    const top = Math.max(0, header.getBoundingClientRect().bottom) + 24;
    const atEnd = innerHeight + scrollY >= document.documentElement.scrollHeight - 1;
    const active = atEnd ? links[2] : links.filter(link =>
      byId(link.hash.slice(1)).getBoundingClientRect().top <= top).at(-1) || links[0];
    for (const link of links) {
      if (link === active) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    }
  }
  window.addEventListener('scroll', highlight, {passive:true});
  window.addEventListener('resize', highlight);
  window.addEventListener('pageshow', filter);
  byId('controls').hidden = false;
  filter();
})();
"""
