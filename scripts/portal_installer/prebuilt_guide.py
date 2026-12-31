"""Self-contained offline instructions for checking a prebuilt faculty/student portal."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import re


_COMMAND = r"""(
  printf '%s  %s\n' '@@PIN@@' './Autograde-Web.pyz' |
    sha256sum --check --strict - >&2 || exit 1
  IFS= read -r -p '준비 폴더의 절대 경로 > ' kit || exit 1
  [[ "$kit" == /* && -d "$kit" ]] || { echo '준비 폴더의 절대 경로를 확인하세요.' >&2; exit 1; }
  python3.12 -ISB ./Autograde-Web.pyz check --kit "$kit"
)"""

_STYLE = """
:root{color-scheme:light dark;--paper:#fff;--bg:#f4f6fa;--ink:#19283d;--sub:#4c5e73;--rule:#d5deea;--blue:#2054b1;--soft:#edf3ff;--warn:#854400;--amber:#fff2d9;--fill:#2054b1}
@media(prefers-color-scheme:dark){:root{--paper:#182336;--bg:#0e1725;--ink:#f2f6ff;--sub:#c0cbde;--rule:#41516a;--blue:#a9cbff;--soft:#223653;--warn:#ffda94;--amber:#412f19;--fill:#2a5db5}}
*{box-sizing:border-box}
body{margin:0;font:16px/1.58 system-ui,sans-serif;color:var(--ink);background:var(--bg);word-break:keep-all;overflow-wrap:anywhere}
header{background:var(--paper);border-bottom:1px solid var(--rule)}
header div,main{width:min(1040px,calc(100% - 40px));margin:auto}
header div,.bar{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
header div{min-height:64px;padding:10px 0}
header b{font-size:18px;display:flex;align-items:center;gap:9px}
header i{background:var(--fill);color:white;border-radius:5px;width:32px;text-align:center;line-height:32px;font-style:normal}
header span{color:var(--sub);font-size:14px}
main{padding:30px 0 40px}
h1,h2,p{margin:0}
h1{font-size:clamp(26px,4vw,34px);letter-spacing:-.035em;line-height:1.32}
h2{font-size:19px;letter-spacing:-.02em}
h2 span{color:var(--blue);margin-right:10px;font-variant-numeric:tabular-nums}
p{color:var(--sub);margin-top:8px}
.hold{color:var(--warn);background:var(--amber);font-size:14px;font-weight:700;padding:5px 10px;border-radius:5px}
.grid{display:grid;grid-template-columns:1fr 1.12fr;gap:16px;margin:22px 0 16px}
section{min-width:0;background:var(--paper);border:1px solid var(--rule);padding:20px 22px;border-radius:8px}
ul{list-style:none;padding:0;margin:10px 0 0}
li{padding:7px 0}
li+li{border-top:1px solid var(--rule)}
li strong{display:block;color:var(--blue);font-size:14px}
code,pre{font:14px/1.62 ui-monospace,monospace;word-break:break-all}
code:not(#pin){display:inline-block;max-width:100%;word-break:normal}
#pin,pre{display:block;background:var(--soft);padding:12px;border-radius:5px;margin:10px 0;white-space:pre-wrap;user-select:all}
#pin{color:var(--blue);font-weight:600}
label{display:flex;align-items:center;gap:10px;min-height:44px;font-weight:600;cursor:pointer}
input{width:21px;height:21px;flex:none;accent-color:var(--blue);margin:0}
button{background:var(--fill);color:white;border:1px solid transparent;padding:8px 19px;font:inherit;font-weight:650;border-radius:6px;min-height:44px;cursor:pointer}
button:disabled{color:var(--sub);background:var(--bg);border-color:var(--rule);cursor:default}
:focus-visible{outline:3px solid var(--blue);outline-offset:3px}
#status{color:var(--blue);font-weight:600;font-size:15px}
footer{margin-top:20px;padding:0 2px}
footer p{font-size:15px}
[hidden]{display:none}
@media(max-width:760px){.grid{grid-template-columns:1fr;gap:12px;margin:16px 0 12px}main{padding:21px 0 36px}section{padding:16px}header div,main{width:calc(100% - 30px)}button{width:100%}header span{font-size:13px}}
"""

_SCRIPT = """
'use strict';
const el = id => document.getElementById(id);
const check = el('confirm'), command = el('command'), copy = el('copy'), info = el('status');
function update() {
  command.hidden = copy.disabled = !check.checked;
  info.textContent = check.checked ? '점검 명령을 복사하고 Bash에 붙여넣으세요.' : '서명과 별도로 받은 지문을 확인하면 명령이 표시됩니다.';
}
check.addEventListener('change', update);
window.addEventListener('pageshow', () => { check.checked = false; update(); });
copy.addEventListener('click', async () => {
  if (!check.checked) return;
  try {
    await navigator.clipboard.writeText(command.textContent);
    if (check.checked) info.textContent = '복사했습니다. 시험용 폴더의 Bash에 붙여넣으세요.';
  } catch {
    if (!check.checked) return;
    const range = document.createRange(), selection = window.getSelection();
    range.selectNodeContents(command);
    selection.removeAllRanges();
    selection.addRange(range);
    info.textContent = '선택한 명령을 Ctrl+C 또는 ⌘C로 복사하세요.';
  }
});
update();
"""

_PAGE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; style-src 'sha256-@@CSS_HASH@@'; script-src 'sha256-@@JS_HASH@@'">
<title>포털 설치 전 점검 · @@LABEL@@ · Autograde</title><style>@@STYLE@@</style></head>
<body data-edition="@@EDITION@@">
<header><div><b><i aria-hidden="true">A</i>Autograde</b><span>전산 담당자 · 오프라인 안내</span></div></header>
<main>
<div class="bar"><h1>포털 설치 전 점검</h1><span class="hold">사내 평가용 · 출하 보류</span></div>
<p><strong>@@LABEL@@</strong>의 교수자·학생 포털과 실습 교실을 이 장비의 임시 환경에서 확인합니다. 점검이 끝나면 임시 환경을 정리합니다.</p>
<div class="grid">
<section><h2><span>01</span>장비와 폴더 확인</h2>
<ul><li><strong>시험 서버</strong>Ubuntu 24.04 AMD64 · Python 3.12<br>Node.js 26.15.1 · npm 11.21.3</li>
<li><strong>준비 폴더</strong><code>Classroom.pyz prepare</code>로 준비한 @@LABEL@@의 원본 파일 6개를 확인하세요. 점검에는 <code>classroom-setup</code> 폴더가 없어도 됩니다.</li>
<li><strong>별도 시험용 폴더</strong><code>Autograde-Web.pyz</code>, <code>START.html</code>, <code>result.json</code>, <code>SHA256SUMS</code>를 함께 둡니다.</li></ul></section>
<section><h2><span>02</span>서명과 지문 대조</h2>
<p>기관이 승인한 발행자의 공개키로 설치판 서명을 먼저 확인하세요. 시험 도구의 SHA-256 지문은 신뢰하는 별도 경로로 받아 아래 값과 대조하세요.</p>
<code id="pin">@@PIN@@</code>
<p>이 안내와 동봉된 파일만으로는 발행자를 확인할 수 없습니다. 값이 다르면 실행을 중단하세요.</p>
<label><input type="checkbox" id="confirm" autocomplete="off" aria-controls="command copy">설치판 서명과 도구 지문을 확인했습니다.</label></section></div>
<section><div class="bar"><h2><span>03</span>Bash 점검 명령</h2><button type="button" id="copy" disabled>점검 명령 복사</button></div>
<p>시험용 폴더에서 일반 사용자로 Bash를 여세요. 명령 실행 후 경로를 물으면 <strong>준비 폴더</strong>의 절대 경로를 따옴표 없이 입력하세요.</p>
<pre id="command" tabindex="0" hidden>@@COMMAND@@</pre><p id="status" role="status"></p>
<noscript>점검 명령을 보려면 이 안내 파일에서 JavaScript를 허용하세요.</noscript></section>
<footer><h2>점검 결과 읽기</h2>
<p>터미널에 <code>"status": "verified"</code>와 <code>"temporary_removed": true</code>가 표시되고 종료 코드가 0이면 점검을 통과했습니다. 실패하면 <code>stage</code>와 <code>message</code>를 확인하세요.</p>
<p>운영 서비스는 시작하지 않습니다. 실제 채점, 교체 장비 복원과 운영 검증은 별도로 진행하세요.</p></footer>
</main><script>@@SCRIPT@@</script></body></html>
"""


def render(edition: str, tool_sha256: str) -> bytes:
    if (type(edition) is not str or edition not in {"standard", "google"}
            or type(tool_sha256) is not str or not re.fullmatch("[a-f0-9]{64}", tool_sha256)):
        raise ValueError("설치판과 점검 도구의 SHA-256 지문을 확인하세요.")

    def pin(value):
        return b64encode(sha256(value.encode()).digest()).decode()

    label = {"standard": "표준판", "google": "Google 연동판"}[edition]
    return (_PAGE.replace("@@CSS_HASH@@", pin(_STYLE)).replace("@@JS_HASH@@", pin(_SCRIPT))
            .replace("@@STYLE@@", _STYLE).replace("@@SCRIPT@@", _SCRIPT)
            .replace("@@COMMAND@@", escape(_COMMAND.replace("@@PIN@@", tool_sha256), quote=False))
            .replace("@@PIN@@", tool_sha256).replace("@@EDITION@@", edition)
            .replace("@@LABEL@@", label)).encode()
