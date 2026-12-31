"""Standalone field operator page. All shell values come from the pinned release and fixed choices."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
import re

from scripts.classroom_trial import GRADERS
from scripts.portal_update import fit_release

STYLE = """
:root{color-scheme:light;--back:#fff;--ink:#15263f;--muted:#4c5f76;--line:#d2dde9;--accent:#1259c7;--soft:#f1f6fb;--warn:#9d3b10}
@media(prefers-color-scheme:dark){
:root{color-scheme:dark;--back:#121b29;--ink:#eff5ff;--muted:#bccbe0;--line:#384962;--accent:#94c0ff;--soft:#1c2c42;--warn:#ffa990}}
*{box-sizing:border-box}
html{scroll-padding-top:72px}
body{max-width:960px;width:92%;margin:0 auto 4rem;background:var(--back);color:var(--ink);
font:16px/1.63 system-ui,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;word-break:keep-all;overflow-wrap:anywhere}
header,section>div{display:flex;align-items:center;justify-content:space-between;gap:.6rem}
header{height:72px;color:var(--muted);font-size:.94rem}
header strong{color:var(--ink);font-size:1.3rem;display:flex;align-items:center;gap:10px;letter-spacing:-.045em}
header strong:before{content:"A";display:grid;place-items:center;height:34px;width:34px;border-radius:7px;background:var(--accent);color:var(--back)}
nav{display:grid;grid-template-columns:repeat(4,1fr);position:sticky;top:0;z-index:2;background:var(--back);border-block:1px solid var(--line)}
nav a{display:flex;align-items:center;justify-content:center;gap:8px;color:var(--muted);font-weight:650;
text-decoration:none;min-height:52px;border-bottom:3px solid transparent;padding-top:3px}
nav span,h2 span{color:var(--accent);font-variant-numeric:tabular-nums}
nav a:hover{background:var(--soft)}
nav a[aria-current]{color:var(--accent);border-color:var(--accent);background:var(--soft)}
:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
h1,h2,h3,p,pre,ul{margin:0}
h1,h2,h3{letter-spacing:-.04em;line-height:1.35}
h1{font-size:clamp(1.7rem,4vw,2.25rem);margin-top:2rem}
h2{font-size:1.32rem}
h2 span{margin-right:.65em}
h3{font-size:1rem;margin-top:1.25em}
p,li{color:var(--muted);margin-top:.55rem}
b{color:var(--ink)}
.warning{color:var(--warn)}
.warning code{white-space:nowrap}
.choices{display:grid;grid-template-columns:2fr 2fr 1fr;gap:16px;margin:1.25rem 0}
label{font-weight:620;color:var(--muted);font-size:.9rem;min-width:0}
select,button{color:var(--ink);font:inherit;background:var(--back);min-height:44px;border:1px solid var(--line);border-radius:6px;padding:.35rem .7rem}
select{display:block;width:100%;margin-top:.35rem;font-size:1rem}
button{font-weight:680;font-size:.94rem;flex-shrink:0;cursor:pointer;background:var(--accent);color:var(--back);border-color:var(--accent)}
button:hover{filter:brightness(1.1)}
section{border-top:1px solid var(--line);padding:1.6rem 0}
section:first-of-type{border-top:2px solid var(--ink)}
.file{padding:.8rem 0;border-bottom:1px solid var(--line)}
.file strong{flex-basis:10rem;flex-shrink:0}
code,pre{font: .91rem/1.6 ui-monospace,SFMono-Regular,Consolas,monospace}
.file code{flex:1;min-width:0;overflow-wrap:anywhere}
pre{margin-top:.85rem;background:var(--soft);border-left:4px solid var(--accent);padding:1rem;white-space:pre-wrap;word-break:normal;overflow-wrap:anywhere}
#status{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);max-width:92%;width:max-content;z-index:3;background:var(--ink);color:var(--back);border-radius:5px}
#status:not(:empty){padding:.5rem 1rem}
ul{padding-left:1.2rem}summary{cursor:pointer;color:var(--accent);padding:12px 0;font-weight:650}
details{margin-top:.5rem}
@media(max-width:680px){
nav a{font-size:.91rem;gap:0}nav span{display:none}
.choices{grid-template-columns:3fr 2fr;gap:10px}
.choices label:first-child{grid-column:1/-1}
.file{display:grid;gap:.15rem}header strong{font-size:1.1rem}header{font-size:.81rem;height:60px}
h2{font-size:1.14rem}button{font-size:.9rem;padding:.35rem .55rem}
pre{padding:.8rem;font-size:.85rem}section>div{flex-wrap:wrap}}
@media(max-width:389px){.choices{grid-template-columns:1fr}}
@media print{
body{font-size:10pt;width:100%;color:black}nav,button,#status,details{display:none}header{height:auto}
section{break-inside:avoid}h1{font-size:17pt}pre,code{font-size:8pt}select{min-height:0;border:0;padding:0}}
"""

def commands(fingerprint, edition, cpu, run):
    if (not re.fullmatch(r"[a-f0-9]{64}", fingerprint) or edition not in ("standard", "google")
            or cpu not in ("amd64", "arm64") or run not in ("01", "02", "03")):
        raise ValueError("Check the selected station release")
    tool = f"Autograde-Station-{fit_release.VERSION}.pyz"
    kit = f"Autograde-Server-{fit_release.VERSION}-{edition}-ubuntu-{cpu}.zip"
    start = f"""(
set -eu
umask 077
test "$(dpkg --print-architecture)" = "{cpu}" || {{ echo '선택한 CPU를 확인하세요.'; exit 1; }}
TOOL="$HOME/media54/{tool}"
ZIP="$HOME/media54/{kit}"
TOOLS="$HOME/qa54-{edition}-{cpu}-{run}"
QA="$TOOLS/venv/bin/python"
GRADER="$TOOLS/Autograde-Python-Grader-linux-{cpu}.pyz"
printf '%s  %s\\n' '{fingerprint}' "$TOOL" | sha256sum -c -
"""
    grader = f"""printf '%s  %s\\n' '{GRADERS[cpu]}' "$GRADER" | sha256sum -c -
"""
    return {
        "server": kit, "tool": tool, "destination": f"~/qa54-{edition}-{cpu}-{run}/result/RESULT.html",
        "prepare-code": start + f"""FIELD="$HOME/media54/Autograde-Ubuntu-Field-R10.49.46.zip"
python3.12 -ISB "$TOOL" --archive "$ZIP" --edition {edition} --verify-only
python3.12 -ISB "$TOOL" --archive "$ZIP" --edition {edition} --prepare-qa "$FIELD" "$TOOLS"
{grader}python3.12 -m venv "$TOOLS/venv"
"$QA" -IB -m pip --isolated --disable-pip-version-check --no-cache-dir install --no-index --only-binary=:all: "$TOOLS"/wheels/*.whl
"$QA" -IB -m pip --isolated --disable-pip-version-check check
"$QA" -ISB "$GRADER" --verify-only
)""",
        "engine-code": start + grader + """"$QA" -ISB "$GRADER" --install
"$QA" -ISB "$GRADER" --check
)""",
        "classroom-code": start + f'''"$QA" -ISB "$TOOL" --archive "$ZIP" --edition {edition}
"$QA" -ISB "$TOOL" --archive "$ZIP" --edition {edition} --rehearse "$TOOLS/result"
printf '결과 파일  %s\\n' "$TOOLS/result/RESULT.html"
)''',
    }


JS = """
const options = __OPTIONS__;
const ids = ['edition','cpu','run'];
const element = id => document.getElementById(id);
const state = element('status');
let timer;
function inform(note) {
  clearTimeout(timer);
  state.textContent = note;
  timer = setTimeout(() => state.textContent='', 3500);
}
function update() {
  const key = ids.map(id => element(id).value).join('/');
  const pick = options[key];
  if (!pick) return;
  for (const [name,value] of Object.entries(pick)) element(name).textContent = value;
  state.textContent = '';
}
for (const id of ids) element(id).addEventListener('change', update);
for (const button of document.querySelectorAll('button[data-copy]')) {
  button.addEventListener('click', async () => {
    const box = element(button.dataset.copy);
    try {
      await navigator.clipboard.writeText(box.textContent + '\\n');
      inform('명령을 복사했습니다. Ubuntu 시험 서버의 터미널에 붙여 넣으세요.');
    } catch {
      const range = document.createRange();
      range.selectNodeContents(box);
      window.getSelection().removeAllRanges();
      window.getSelection().addRange(range);
      inform('명령을 선택했습니다. Ctrl+C 또는 ⌘C로 복사하세요.');
    }
  });
}
const links = [...document.querySelectorAll('nav a')];
function current() {
  const end = innerHeight + scrollY >= document.documentElement.scrollHeight - 1;
  const match = end ? links.at(-1) : links.filter(a => element(a.hash.slice(1)).getBoundingClientRect().top <= 84).at(-1) || links[0];
  for (const link of links) {
    if (link === match) link.setAttribute('aria-current','location');
    else link.removeAttribute('aria-current');
  }
}
window.addEventListener('scroll',current,{passive:true});
window.addEventListener('resize',current);
window.addEventListener('pageshow',update);
update();
current();
"""


def digest(text):
    return b64encode(sha256(text.encode()).digest()).decode("ascii")


def render(fingerprint: str) -> bytes:
    variants = {f"{ed}/{cpu}/{n}": commands(fingerprint, ed, cpu, n)
                for ed in ("standard", "google") for cpu in ("amd64", "arm64") for n in ("01", "02", "03")}
    js = JS.replace("__OPTIONS__", json.dumps(variants, ensure_ascii=False).replace("<", r"\u003c"))
    csp = (f"default-src 'none'; style-src 'sha256-{digest(STYLE)}'; script-src 'sha256-{digest(js)}'; "
           "base-uri 'none'; form-action 'none'")
    initial = variants["standard/amd64/01"]

    def step(anchor, number, heading, text, finish):
        key = anchor + "-code"
        return f"""<section id="{anchor}" aria-labelledby="{anchor}-title">
<div><h2 id="{anchor}-title"><span>{number}</span>{heading}</h2>
<button type="button" data-copy="{key}" aria-label="{heading} 명령 복사">명령 복사</button></div>
{text}
<pre id="{key}" tabindex="0">{escape(initial[key])}</pre>
<p>{finish}</p></section>"""

    prepare = step("prepare", "02", "도구 준비", """<p>아래 명령을 Ubuntu 시험 서버의 터미널에 붙여 넣으세요.
원본 확인 후 별도 폴더에 채점기와 오프라인 Python 패키지 25개를 준비합니다.</p>""",
                   "채점 패키지 검사 통과가 표시되면 다음으로 이동하세요. 폴더가 이미 있으면 회차를 바꿔 다시 시작하세요.")
    engine = step("engine", "03", "채점기 등록", """<p class="warning">전용 시험 서버의 로컬 Docker에 채점 이미지를 등록합니다.
이미 등록된 채점기는 아래 명령 중 <code>--install</code> 줄을 빼고 확인하세요.</p>""",
                  "Python 3.12 격리 실행 통과를 확인하세요. 원격 Docker와 이미 사용 중인 서버는 시험 대상에서 제외합니다.")
    classroom = step("classroom", "04", "수업과 복원", """<p>임시 서버에서 로그인, 과제 제출, 채점, 재설치와 백업 복원을 시험합니다.
수 분이 걸릴 수 있습니다. 성공하면 결과 두 개만 저장하고 임시 수업과 계정을 정리합니다.</p>""",
                     """<b>결과 확인</b> · <code id="destination">""" + initial["destination"] + """</code><br>
브라우저로 열어 최신 점수 60점, 이전 최고점 100점, 복원된 수업 1개를 확인하세요.
교내망과 실제 학생 좌석은 별도 확인이 필요합니다.""")
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ubuntu 수업 준비 점검 · Autograde</title><style>{STYLE}</style></head>
<body><header><strong>Autograde</strong><span>내부 시험용 · {fit_release.VERSION}</span></header>
<nav aria-label="점검 순서"><a href="#files"><span>01</span>파일 확인</a><a href="#prepare"><span>02</span>도구 준비</a><a href="#engine"><span>03</span>채점기</a><a href="#classroom"><span>04</span>모의 수업</a></nav>
<main>
<h1>Ubuntu 수업 준비 점검</h1>
<p>Ubuntu 24.04 전용 시험 서버에서 합성 학생으로 제출부터 복원까지 확인합니다.</p>
<p class="warning">운영 서버에서는 실행하지 마세요. 새 회차를 선택하면 경로가 바뀝니다. 한 번의 시험은 같은 선택을 유지하세요.</p>
<noscript>선택 기능에는 JavaScript가 필요합니다. 아래 명령은 표준판 amd64 1회차용입니다.</noscript>
<div class="choices">
<label>설치판<select id="edition"><option value="standard">표준판</option><option value="google">Google 연동판</option></select></label>
<label>서버 CPU<select id="cpu"><option value="amd64">x86-64 · amd64</option><option value="arm64">ARM64 · arm64</option></select></label>
<label>시험 회차<select id="run"><option value="01">1회차</option><option value="02">2회차</option><option value="03">3회차</option></select></label>
</div>
<section id="files"><h2><span>01</span>파일 확인</h2>
<p>시험 서버에서 <code>dpkg --print-architecture</code>로 CPU를 확인하세요. 아래 세 파일을 압축을 풀지 않고 <b>홈 폴더의 media54</b>에 넣으세요.</p>
<div class="file"><strong>점검 도구</strong><code id="tool">{initial['tool']}</code></div>
<div class="file"><strong>서버 설치본</strong><code id="server">{initial['server']}</code></div>
<div class="file"><strong>채점기·패키지</strong><code>Autograde-Ubuntu-Field-R10.49.46.zip</code></div>
<p>진단 ZIP에서는 채점기와 Python 패키지만 가져옵니다. .46 서버는 설치하지 않습니다.</p>
<p>별도 경로로 전달받은 도구 지문과 다음 값이 같은지 확인하세요. 이 페이지와 점검 파일만으로는 발행자를 인증할 수 없습니다.</p>
<pre>{fingerprint}</pre>
<details open><summary>시작 전 확인 사항</summary><ul>
<li>일반 시험 계정과 Python 3.12, python3.12-venv, Git, Nginx, Node.js 24.15 이상 24.x 또는 26.x와 npm이 필요합니다.</li>
<li>로컬 Docker 엔진에 기존 컨테이너가 없어야 합니다. 기존 컨테이너를 삭제하지 말고 다른 시험 장비를 사용하세요.</li>
<li>임시 폴더의 여유 공간 6 GiB 이상과 TCP 18080~18082, UDP 18082를 확인하세요.</li>
<li>이 페이지는 명령을 실행하지 않습니다. 한 단계가 실패하면 다음 명령을 실행하기 전에 원인을 확인하세요.</li>
</ul></details>
</section>{prepare}{engine}{classroom}
</main><div id="status" role="status"></div><script>{js}</script></body></html>
""".encode("utf-8")
