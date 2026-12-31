"""Self-contained offline start page for a single institutional trial profile."""
from base64 import b64encode
from hashlib import sha256
from html import escape
from string import Template


_TARGET = {"macos-arm64": "macOS · Apple Silicon", "ubuntu-amd64": "Ubuntu 24.04 · x86-64",
           "ubuntu-arm64": "Ubuntu 24.04 · ARM64"}
_EDITION = {"standard": "표준판", "google": "Google 연동판"}


def _hash(text):
    return "sha256-" + b64encode(sha256(text.encode()).digest()).decode("ascii")


def _row(item):
    return f"""<tr><th scope="row"><bdi>{escape(item['title'])}</bdi>
<small>{escape(item['group'])} · {escape(item['version']) or '버전 미확인'}</small>
<code>{escape(item['id'])}</code></th><td>{escape(item['remaining'])}</td></tr>"""


def render(summary: dict) -> bytes:
    rows = summary["rows"]
    if summary["review_count"] != len(rows):
        raise ValueError("설치 안내의 검토 항목 수가 다릅니다.")
    return _PAGE.substitute(
        style_hash=_hash(_STYLE), script_hash=_hash(_SCRIPT), style=_STYLE, script=_SCRIPT, brand=BRAND,
        release=escape(summary["release"]), target=_TARGET[summary["target"]], edition=_EDITION[summary["edition"]],
        included=f"{summary['included']:,}", saved=f"{summary['saved_bytes']:,}",
        count=f"{len(rows):,}", rows="".join(map(_row, rows)),
    ).encode()


BRAND = """<a class="brand" href="#main" aria-label="Autograde 설치 안내 처음으로">
<svg aria-hidden="true" width="30" height="30" viewBox="0 0 30 30"><rect width="30" height="30" rx="7" fill="#2256c3"/>
<path d="M6 21 14 7h2l8 14M11.5 18l3 3 4.5-6" fill="none" stroke="white" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>
Autograde</a>"""

_PAGE = Template("""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src '$style_hash'; script-src '$script_hash'">
<title>수업 서버 설치 · $edition · $target | Autograde</title><style>$style</style></head>
<body><a class="skip" href="#main">본문으로 이동</a>
<header><div class="bounds">
$brand
<nav aria-label="주요 메뉴"><a href="#prepare">사전 확인</a><a href="#install">설치 방법</a>
<a href="#review">배포 검토</a><a href="#files">파일 목록</a></nav>
</div></header>
<div class="bounds layout">
<aside aria-label="설치 안내"><div>
<strong>기관 설치형 · 시험판</strong><span>$release</span>
<nav aria-label="설치 순서"><a href="#verify">01　원본 대조</a><a href="#tools">02　장비 준비</a>
<a href="#build">03　설치 폴더 생성</a><a href="#activate">04　설치 시작</a></nav>
<a class="manual" href="README.md">설치 안내 원문 <span aria-hidden="true">↗</span></a>
</div></aside>
<main id="main" tabindex="-1">
<section id="prepare" aria-labelledby="title">
<p class="label">기관 전산 담당자용 · $release</p>
<h1 id="title">수업 서버 설치</h1>
<dl><div><dt>설치 대상</dt><dd>$target</dd></div><div><dt>제품 구성</dt><dd>$edition</dd></div>
<div><dt>의존성 패키지</dt><dd>$included개</dd></div></dl>
<div class="alert"><strong>별도 시험 서버에서 모의 계정만 사용하세요.</strong>
정답과 비공개 채점 자료가 포함되어 있습니다. 학생과 공유하거나 운영 서버에 설치하지 마세요.
발행자 서명과 재배포 승인이 없는 시험판입니다.</div>
<h2 id="verify"><span>01</span>원본 대조</h2>
<p>원본 ZIP의 SHA-256을 별도 경로로 받은 값과 먼저 비교하세요. 값이 없거나 다르면 중단하고 배포 담당자에게 문의하세요.
ZIP 안의 <a href="SHA256SUMS">파일별 대조 목록</a>만으로는 원본을 확인할 수 없습니다.</p>
<p>일치하면 설치 담당자만 접근할 수 있는 새 폴더에 ZIP 전체를 풉니다. 이 안내만 따로 열었다면 압축을 푼 폴더에서 <code>START.html</code>을 다시 여세요.</p>
<h2 id="tools"><span>02</span>장비 준비</h2>
<ul><li>위의 운영체제와 CPU 종류, 제품 구성이 시험 서버와 일치하는지 확인하세요.</li>
<li>Python 3.12와 가상환경 도구, Node.js 26.x, npm, Git, Nginx, Docker를 설치하고 채점 이미지를 따로 준비하세요.</li>
<li>이 파일로 인터넷 없이 준비할 수 있는 범위는 Python과 npm 의존성입니다. HTTPS 인증서도 따로 준비하세요.</li></ul>
</section>
<section id="install" aria-labelledby="install-title">
<p class="label">터미널에서 진행</p><h2 id="install-title">설치 방법</h2>
<h3 id="build"><span>03</span>설치 폴더 생성</h3>
<p>설치 전용 일반 계정으로 압축을 푼 폴더에서 터미널을 여세요. <code>prepare.py</code>가 보이고 상위 폴더에 <code>class-kit</code>이 없을 때 실행합니다.</p>
<div class="command"><code id="build-cmd">python3.12 -ISB prepare.py --output ../class-kit</code>
<button class="copy" hidden type="button" aria-label="폴더 생성 명령 복사">복사</button></div>
<p>명령이 실패하면 다음 단계로 넘어가지 마세요. 장비 종류와 쓰기 권한을 확인합니다. 같은 이름의 폴더가 있으면 기존 자료를 지우지 말고 새 경로에서 다시 시작하세요.</p>
<h3 id="activate"><span>04</span>설치 시작</h3>
<p>준비가 끝나면 같은 터미널에서 아래 명령으로 오프라인 패키지 경로를 설정하세요. 앞의 마침표와 공백이 필요합니다.</p>
<div class="command"><code id="activate-cmd">. ../class-kit/offline.sh</code>
<button class="copy" hidden type="button" aria-label="패키지 경로 설정 명령 복사">복사</button></div>
<span id="copy-status" class="sr" role="status"></span>
<p>오류가 없으면 <code>../class-kit/Autograde-Institution-Python/START-HERE.md</code>를 열고 같은 터미널에서 안내에 따라 설치하세요. 새 터미널을 열었다면 압축을 푼 폴더에서 경로 설정을 다시 실행하세요.</p>
</section>
<section id="review" aria-labelledby="review-title">
<p class="label">$target · $edition</p><h2 id="review-title">배포 검토</h2>
<p>이 구성에 관련된 항목만 표시합니다. 구성요소 이름이 같으면 분류와 항목 번호로 구분하세요.</p>
<noscript><p>검색하려면 브라우저의 ‘페이지에서 찾기’를 사용하세요.</p></noscript>
<div id="filters" hidden><label for="query">검토 항목 검색</label><div>
<input type="search" id="query" autocomplete="off" placeholder="이름, 버전, 분류, 항목 번호" aria-controls="cases">
<button type="button" id="reset">초기화</button></div></div>
<p id="count" role="status" aria-live="polite" aria-atomic="true">전체 $count건</p>
<table id="cases" aria-labelledby="review-title"><thead><tr><th scope="col">구성요소와 항목 번호</th><th scope="col">확인할 내용</th></tr></thead>
<tbody>$rows</tbody></table>
<p id="empty" hidden>검색 결과가 없습니다. 다른 단어로 검색하거나 초기화하세요.</p>
<a class="jump" href="#review">검토 목록 처음으로 ↑</a>
</section>
<section id="files" aria-labelledby="files-title">
<h2 id="files-title">파일 목록</h2>
<p>원본 의존성 묶음에서 제외한 패키지 파일의 크기는 총 $saved바이트입니다. 압축 후 ZIP 용량 차이와 다를 수 있습니다.</p>
<div class="links"><a href="README.md">설치 안내<small>README.md</small></a>
<a href="manifest.json">구성 명세<small>manifest.json</small></a>
<a href="review.json">검토 기록<small>review.json</small></a>
<a href="SHA256SUMS">파일별 대조 목록<small>SHA256SUMS</small></a></div>
<a class="jump" href="#main">처음으로 ↑</a>
</section>
</main></div>
<script>$script</script></body></html>
""")

_STYLE = """
:root{color-scheme:light dark;--bg:#f5f7fa;--card:#fff;--ink:#18233a;--text:#364862;--muted:#50617b;
--accent:#184fb7;--tint:#e8f0ff;--line:#d9e0ea;--edge:#74839c;--warning:#7a460b;--wash:#fff6e4;--offset:82px}
@media(prefers-color-scheme:dark){:root{--bg:#111722;--card:#192232;--ink:#f4f7fe;--text:#d3dcef;--muted:#b1bfd7;
--accent:#a3c6ff;--tint:#203961;--line:#38475d;--edge:#8d9fbc;--warning:#ffdb98;--wash:#382f27}}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{scroll-padding-top:var(--offset)}
body{margin:0;font:16px/1.65 system-ui,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;color:var(--text);
background:var(--bg);word-break:keep-all;overflow-wrap:anywhere}
a{color:var(--accent);text-underline-offset:3px}
a:hover{text-decoration:underline}
:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
.skip{position:fixed;left:10px;top:-100px;z-index:4;background:var(--card);padding:10px}
.skip:focus{top:10px}
.sr{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
main:focus{outline:none}
.bounds{width:min(1160px,94%);margin:auto}
header{position:sticky;top:0;z-index:2;border-bottom:1px solid var(--line);background:var(--card)}
header .bounds,.layout{display:grid;grid-template-columns:214px minmax(0,1fr);gap:30px}
header .bounds{align-items:center}
.brand{display:flex;align-items:center;gap:10px;font-size:20px;font-weight:750;letter-spacing:-.6px;color:var(--ink);text-decoration:none}
header nav{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));max-width:550px}
nav a,.manual,.links a,.jump{display:block;text-decoration:none;color:var(--text);font-weight:650}
header nav a{display:grid;place-items:center;min-height:62px;text-align:center;padding:10px 2px;border-block:3px solid transparent}
header nav [aria-current]{color:var(--accent);border-bottom-color:currentColor}
header a:focus-visible{outline-offset:-3px}
.layout{padding:30px 0 54px}
aside>div{position:sticky;top:var(--offset);padding-top:10px}
aside strong,aside>div>span{display:block;padding-left:12px}
aside strong{color:var(--ink)}
aside span{font-size:14px;color:var(--muted)}
aside nav{padding:14px 0;margin:18px 0 8px;border-block:1px solid var(--line)}
aside a{padding:11px 12px;border-radius:6px;font-size:15px}
aside nav [aria-current]{color:var(--accent);background:var(--tint)}
.manual{display:flex;justify-content:space-between}
main,section,.command,.command code,.links a{min-width:0}
section{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:clamp(20px,3.2vw,40px)}
section+section{margin-top:20px}
h1,h2,h3,dd{color:var(--ink);line-height:1.35;letter-spacing:-.03em;margin:0}
h1{font-size:clamp(26px,3.1vw,36px)}
h2{font-size:26px}
h2[id=verify],h2[id=tools],h3{font-size:21px;display:flex;align-items:center;gap:10px;margin-top:30px}
h2 span,h3 span{font-size:15px;line-height:1.7;background:var(--tint);border-radius:5px;padding:2px 7px;color:var(--accent)}
p,ul{margin:12px 0 0}
.label{color:var(--accent);font-size:14px;font-weight:700;margin:0 0 5px}
dl,.links{display:grid;grid-template-columns:1.4fr 1fr 1fr;margin:24px 0;border-block:1px solid var(--line);gap:10px;padding:17px 0}
dt,small,th code{display:block;color:var(--muted);font-size:14px;font-weight:450}
dd{font-size:18px;font-weight:700;margin-top:3px}
.alert{background:var(--wash);color:var(--warning);padding:16px 20px;border-left:4px solid currentColor;font-size:15px}
.alert strong{display:block;margin-bottom:4px}
ul{padding-left:21px}
li+li{margin-top:6px}
code{font: .93em/1.5 ui-monospace,Menlo,monospace;color:var(--ink);overflow-wrap:anywhere}
.command,#filters>div{display:flex;gap:12px;align-items:center}
.command{padding:12px 14px 12px 18px;background:var(--bg);margin-top:14px;justify-content:space-between;border-radius:9px}
.command code{user-select:all;white-space:pre-wrap}
input,button{font:inherit;min-height:44px;border:1px solid var(--edge);border-radius:7px;padding:7px 14px;background:var(--card);color:var(--ink)}
button{cursor:pointer;color:var(--accent);font-weight:650;flex-shrink:0}
button:hover,.links a:hover{background:var(--tint)}
#filters{margin-top:20px}
label{display:block;margin-bottom:5px;font-weight:650}
input{min-width:0;flex:1}
input::placeholder{color:var(--muted);opacity:1}
#count{font-size:15px;color:var(--accent);margin:18px 0 8px;font-weight:650}
table{width:100%;border-collapse:collapse;table-layout:fixed}
th,td{text-align:left;padding:14px;border-bottom:1px solid var(--line);font-size:15px;vertical-align:top}
th{color:var(--ink)}
th:first-child{width:38%}
thead{background:var(--bg)}
th small{margin-top:3px}
th code{font-size:13px;word-break:break-all}
#empty{padding:25px 0;text-align:center}
.links{grid-template-columns:repeat(2,minmax(0,1fr));margin-bottom:0}
.links a{border:1px solid var(--line);padding:15px 17px;border-radius:8px;color:var(--accent)}
.jump{display:inline-flex;align-items:center;min-height:44px;margin-top:12px;color:var(--accent)}
@media(max-width:940px){
  header .bounds{grid-template-columns:170px minmax(0,1fr)}
  .layout{display:block;padding-top:18px}
  aside{display:none}
}
@media(max-width:670px){
  :root{--offset:106px}
  .bounds{width:94%}
  header .bounds{display:block}
  .brand{min-height:44px;font-size:18px}
  .brand svg{width:26px}
  header nav{max-width:none}
  header nav a{min-height:46px;font-size:14px;padding:6px 1px}
  .layout{padding-top:12px}
  section{padding:20px 16px}
  .alert{padding:13px}
  dl{display:grid;grid-template-columns:1fr 1fr;gap:14px}
  dl>div:first-child{grid-column:1/-1}
  dd{font-size:16px}
  .command{align-items:flex-start;flex-direction:column}
  .copy{align-self:flex-end}
  #filters>div{gap:6px}
  input,button{padding:6px 9px}
  thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
  table,tbody,tr,th:first-child,td{display:block;width:100%}
  tr{border-top:1px solid var(--line);padding:14px 0}
  th,td{padding:0;border:0}
  td{margin-top:8px}
}
@media(max-width:460px){.links{grid-template-columns:1fr}}
@media(max-height:540px){header,aside>div{position:static}:root{--offset:14px}}
@media print{
  :root{color-scheme:light}
  body{font-size:11pt}
  header,aside,.jump,#filters,.copy,#empty,#count{display:none}
  .layout{display:block;padding:0;width:100%}
  section{border:none;padding:0}
  .command,tr,.alert{break-inside:avoid}
  #cases tr[hidden]{display:table-row!important}
  #cases[hidden]{display:table!important}
}
"""

NAVIGATION = r"""
'use strict';
const byId = id => document.getElementById(id);
const [pages, steps] = ['header', 'aside'].map(name =>
    Array.from(document.querySelectorAll(name + ' nav a')).map(link => {
        const target = byId(link.hash.slice(1));
        return {link, target, section: target.closest('section')};
    }));
function markCurrent() {
    const y = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) + 9;
    const at = list => list.filter(item => item.target.getBoundingClientRect().top <= y).pop() || list[0];
    const bottom = window.scrollY + innerHeight >= document.documentElement.scrollHeight - 2;
    const anchor = [...pages,...steps].find(row => row.link.hash === location.hash);
    const pinned = bottom && anchor && anchor.target.getBoundingClientRect().top >= y - 12;
    const page = !bottom ? at(pages) : pinned
        ? pages.find(item => item.section === anchor.section) : pages.at(-1);
    const step = at(steps.filter(row => row.section === page.section));
    for (const row of [...pages,...steps]) {
        if (row === page || row === step) row.link.setAttribute('aria-current','location');
        else row.link.removeAttribute('aria-current');
    }
}
addEventListener('scroll', markCurrent, {passive: true});
addEventListener('hashchange', markCurrent);
addEventListener('resize', markCurrent);
markCurrent();
"""

_SCRIPT = NAVIGATION + r"""
const query = byId('query');
const entries = Array.from(document.querySelectorAll('#cases tbody tr')).map(row =>
    [row, row.textContent.toLowerCase().normalize()]);
function search() {
    const terms = query.value.toLowerCase().normalize().trim().split(/\s+/);
    let matches = 0;
    for (const [row, text] of entries) {
        row.hidden = !terms.every(term => text.includes(term));
        if (!row.hidden) matches++;
    }
    byId('count').textContent = '전체 ' + entries.length + '건' + (query.value.trim() ? ' 중 ' + matches + '건' : '');
    byId('empty').hidden = matches !== 0;
    byId('cases').hidden = !matches;
    markCurrent();
}
query.addEventListener('input', search);
byId('reset').addEventListener('click', () => {query.value = ''; search(); query.focus()});
byId('filters').hidden = false;
search();
for (const button of document.querySelectorAll('.copy')) {
    const command = button.previousElementSibling;
    let timer;
    button.hidden = false;
    button.addEventListener('click', async () => {
        clearTimeout(timer);
        try {
            await navigator.clipboard.writeText(command.textContent);
            button.textContent = '복사됨';
            byId('copy-status').textContent = '명령을 복사했습니다.';
        } catch {
            const range = document.createRange();
            range.selectNodeContents(command);
            const selection = window.getSelection();
            selection.removeAllRanges();
            selection.addRange(range);
            button.textContent = '직접 복사';
            byId('copy-status').textContent = '자동 복사가 되지 않았습니다. 선택된 명령을 직접 복사하세요.';
        }
        timer = setTimeout(() => {button.textContent = '복사'; byId('copy-status').textContent = ''}, 2300);
    });
}
"""
