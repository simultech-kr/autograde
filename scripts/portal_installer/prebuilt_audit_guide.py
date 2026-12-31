"""Offline operator guide for comparing an installation with the two reviewed web builds."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import re

from scripts.portal_installer.prebuilt_guide import _STYLE as _PORTAL_STYLE


_COMMAND = r"""(
  printf '%s  %s\n' '@@PIN@@' './Autograde-Check-Web.pyz' |
    sha256sum --check --strict - >&2 || exit 1
  IFS= read -r -p '설치 폴더의 절대 경로 > ' root || exit 1
  [[ "$root" == /* && -d "$root" ]] || { echo '설치 폴더의 절대 경로를 확인하세요.' >&2; exit 1; }
  python3.12 -ISB ./Autograde-Check-Web.pyz --edition @@EDITION@@ --root "$root"
)"""

_STYLE = _PORTAL_STYLE + """
nav{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
nav a{display:flex;align-items:center;min-height:44px;color:var(--blue);font-size:15px;font-weight:600;text-decoration:none}
nav a:hover{text-decoration:underline;text-underline-offset:4px}
section{scroll-margin-top:12px}
.options{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
.options label{flex:1 0 auto;justify-content:center;border:1px solid var(--rule);border-radius:6px;padding:0 10px}
.options label:has(:checked){border-color:var(--blue);background:var(--soft);color:var(--blue)}
label:has(:disabled){cursor:default;color:var(--sub)}
#result{margin-top:16px}
#result li{display:grid;grid-template-columns:9em 1fr;gap:12px;align-items:baseline}
#result li strong{font-size:16px}
#result li span{color:var(--sub)}
#result p{font-size:15px}
@media(min-width:1080px){#command{font-size:13px}}
@media(max-width:760px){nav{width:100%;justify-content:space-around;gap:4px}nav a{font-size:14px}
header div{gap:3px;padding-bottom:3px}#result li{grid-template-columns:1fr;gap:2px}}
"""

_SCRIPT = """
'use strict';
const el = id => document.getElementById(id);
const options = document.querySelectorAll('input[name=edition]');
const confirmPin = el('confirm'), copy = el('copy'), cmd = el('command'), statusText = el('status');
function edition() {
  const item = document.querySelector('input[name=edition]:checked');
  return item && ['standard','google'].includes(item.value) ? item.value : '';
}
function update() {
  const selected = edition();
  confirmPin.disabled = !selected;
  const ready = selected && confirmPin.checked;
  copy.disabled = cmd.hidden = !ready;
  cmd.textContent = ready ? el('cmd-' + selected).content.textContent : '';
  statusText.textContent = !selected ? '먼저 설치판을 선택하세요.' :
    !ready ? '별도로 받은 도구 지문을 대조하고 확인란을 선택하세요.' :
    (selected === 'standard' ? '표준판' : 'Google 연동판') + ' 명령입니다. 선택한 판을 확인하고 복사하세요.';
}
function reset() {
  options.forEach(item => { item.checked = false; });
  confirmPin.checked = false;
  update();
}
options.forEach(item => item.addEventListener('change', () => { confirmPin.checked = false; update(); }));
confirmPin.addEventListener('change', update);
copy.addEventListener('click', async () => {
  const selected = edition();
  if (!selected || !confirmPin.checked || copy.disabled) return;
  const text = el('cmd-' + selected).content.textContent;
  if (cmd.textContent !== text) return;
  try {
    await navigator.clipboard.writeText(text);
    if (cmd.textContent === text) statusText.textContent = '복사했습니다. 서버의 Bash에 붙여넣으세요.';
  } catch {
    if (cmd.textContent !== text) return;
    const range = document.createRange(), selection = window.getSelection();
    range.selectNodeContents(cmd);
    selection.removeAllRanges();
    selection.addRange(range);
    statusText.textContent = '선택한 명령을 Ctrl+C 또는 ⌘C로 복사하세요.';
  }
});
window.addEventListener('pageshow', reset);
window.addEventListener('pagehide', reset);
reset();
"""

_PAGE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; style-src 'sha256-@@CSS_HASH@@'; script-src 'sha256-@@JS_HASH@@'">
<title>설치 파일 대조 · 전산 담당자 · Autograde</title><style>@@STYLE@@</style></head>
<body><header><div><b><i aria-hidden="true">A</i>Autograde</b><span>전산 담당자 · 오프라인</span>
<nav aria-label="전산 담당자 안내"><a href="#prepare">설치판 선택</a><a href="#inspect">대조 명령</a><a href="#result">결과 해석</a></nav>
</div></header>
<main>
<div class="bar"><h1>설치 파일 대조</h1><span class="hold">사내 평가용 · 읽기 전용</span></div>
<p>Ubuntu 24.04 AMD64에 설치한 첫 수업판 <code>7b9bba1fb0d4</code>의 파일을 승인된 사전 빌드와 비교합니다.</p>
<div class="grid"><section id="prepare" tabindex="-1"><h2 id="choose"><span>01</span>설치판 선택</h2>
<p>설치할 때 받은 ZIP 파일명에서 standard 또는 google을 확인하고 해당 판을 선택하세요.</p>
<div class="options" role="radiogroup" aria-labelledby="choose">
<label><input type="radio" name="edition" value="standard" autocomplete="off">표준판</label>
<label><input type="radio" name="edition" value="google" autocomplete="off">Google 연동판</label></div>
<p>설치·갱신·복원 작업이 끝난 뒤 서버의 설치 계정으로 진행하세요.</p></section>
<section><h2><span>02</span>도구 지문 확인</h2>
<p>기관이 신뢰하는 별도 경로로 받은 <code>Autograde-Check-Web.pyz</code>의 SHA-256과 아래 값이 다르면 중단하세요.</p>
<code id="pin">@@PIN@@</code>
<label><input type="checkbox" id="confirm" autocomplete="off" aria-controls="command copy" disabled>별도로 받은 지문과 일치합니다.</label></section></div>
<section id="inspect" tabindex="-1"><div class="bar"><h2><span>03</span>Bash 대조 명령</h2>
<button type="button" id="copy" disabled>명령 복사</button></div>
<p>서버의 도구 폴더에서 Bash를 열고 명령을 실행하세요. 경로를 물으면 <strong>설치 폴더의 절대 경로</strong>를 터미널에만 따옴표 없이 입력하세요. Python 3.12가 필요합니다.</p>
<pre id="command" hidden tabindex="0"></pre><p role="status" id="status"></p>
<noscript>설치판별 명령을 보려면 이 안내 파일에서 JavaScript를 허용하세요.</noscript></section>
<section id="result" tabindex="-1"><h2><span>04</span>결과 해석</h2>
<ul><li><strong>일치</strong><span>종료 코드가 0이고 선택한 판과 함께 ‘웹 파일 103개가 일치합니다’가 표시되면 설치 원본 480개, Python 패키지 파일 308개, 웹 파일 103개의 대조를 통과했습니다.</span></li>
<li><strong>불일치 또는 중단</strong><span>서버에서 직접 빌드한 경우에도 결과가 다를 수 있습니다. 현재 설치를 유지하고 선택한 판과 사용한 빌드, 터미널 안내를 확인하세요.</span></li></ul>
<p>설치마다 달라지는 키 값과 캐시, <code>node_modules</code>는 대조에서 제외합니다. 서비스 실행 상태, 채점과 성적, 백업·복원 및 배포 승인은 별도로 확인하세요.</p>
</section></main>
<template id="cmd-standard">@@STANDARD@@</template><template id="cmd-google">@@GOOGLE@@</template>
<script>@@SCRIPT@@</script></body></html>
"""


def render(tool_sha256: str) -> bytes:
    if type(tool_sha256) is not str or not re.fullmatch("[0-9a-f]{64}", tool_sha256):
        raise ValueError("대조 도구의 SHA-256 지문을 확인하세요.")

    def pin(value):
        return b64encode(sha256(value.encode()).digest()).decode()

    page = (_PAGE.replace("@@CSS_HASH@@", pin(_STYLE)).replace("@@JS_HASH@@", pin(_SCRIPT))
            .replace("@@STYLE@@", _STYLE).replace("@@SCRIPT@@", _SCRIPT))
    for edition in ("standard", "google"):
        command = _COMMAND.replace("@@EDITION@@", edition)
        page = page.replace(f"@@{edition.upper()}@@", escape(command, quote=False))
    return page.replace("@@PIN@@", tool_sha256).encode()
