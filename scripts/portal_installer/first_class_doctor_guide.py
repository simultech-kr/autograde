"""Self-contained institutional quick start for the first-class Ubuntu build check."""
from base64 import b64encode
from hashlib import sha256
import json
import re


_COMMAND = r"""(
  printf '%s  %s\n' '@@PIN@@' './Autograde-Build-Check.pyz' |
    sha256sum --check --strict - >&2 || exit 1
  IFS= read -r -p '준비 폴더의 절대 경로 > ' kit || exit 1
  [[ "$kit" == /* && -d "$kit" ]] || { echo '폴더의 절대 경로를 확인하세요.' >&2; exit 1; }
  python3.12 -ISB ./Autograde-Build-Check.pyz --kit "$kit" --expect @@TARGET@@ --json
)"""

_STYLE = """
:root{color-scheme:light dark;--bg:#f5f7fa;--sheet:white;--ink:#192b3c;--muted:#506073;--line:#c9d4df;
--input:#78879b;--accent:#1255a5;--tint:#eaf3ff;--warn:#88400e;--focus:#007069}
@media(prefers-color-scheme:dark){:root{--bg:#101923;--sheet:#192530;--ink:#f0f5fa;--muted:#bdccde;
--line:#415468;--input:#8294aa;--accent:#97caff;--tint:#173654;--warn:#ffca91;--focus:#64e6d5}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main,header>div{max-width:940px;margin:auto;padding-inline:clamp(16px,4vw,36px)}
header,section{background:var(--sheet);border-bottom:1px solid var(--line)}
header>div,.row{display:flex;align-items:center;justify-content:space-between;gap:6px 16px;flex-wrap:wrap}
header>div{padding-block:12px}header strong{letter-spacing:-.04em;font-size:20px}
header span,small{font-size:14px;color:var(--muted)}main{padding-block:26px 44px}
h1,h2{margin:0;line-height:1.4;letter-spacing:-.035em}h1{font-size:clamp(26px,4vw,36px)}
h2{font-size:21px}h2 span{margin-right:12px;color:var(--accent);font-size:17px}
p{margin:8px 0}#hold,noscript{color:var(--warn);font-weight:650}
section{padding:clamp(16px,3vw,26px);margin-top:16px;border:1px solid var(--line);border-radius:10px}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:14px 0 0}
label{font-weight:600;cursor:pointer}
select,button{cursor:pointer;font:inherit;min-height:46px;border-radius:6px}
select{display:block;margin-top:5px;width:100%;border:1px solid var(--input);padding:8px;background:var(--sheet);color:var(--ink);font-weight:400}
button{border:1px solid transparent;color:var(--sheet);background:var(--accent);font-weight:650;padding:8px 18px}
button:disabled{cursor:default;color:var(--muted);background:var(--bg);border-color:var(--line)}
:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
.check{display:flex;align-items:flex-start;gap:10px;padding:10px 0 4px}
input{flex:none;width:20px;height:20px;margin:3px 0;accent-color:var(--accent)}
code,pre{font:14px/1.65 ui-monospace,monospace}
#pin{display:block;color:var(--accent);background:var(--tint);border-radius:6px;padding:10px 12px;user-select:all}
#status{font-weight:600;color:var(--accent)}
pre{user-select:all;white-space:pre-wrap;word-break:normal;background:var(--bg);border-radius:6px;padding:14px}
footer{margin-top:18px;color:var(--muted)}
@media(max-width:600px){.pair{grid-template-columns:1fr}button{width:100%}pre{padding:10px}}
"""

_SCRIPT = """
'use strict';
const byId = id => document.getElementById(id);
const commands = @@COMMANDS@@;
const confirmCheck = byId('confirm'), command = byId('command'), copy = byId('copy'), statusLine = byId('status');
function update() {
  const key = byId('edition').value + '-' + byId('cpu').value;
  const selected = Object.hasOwn(commands, key);
  const ready = selected && confirmCheck.checked;
  command.textContent = ready ? commands[key] : '';
  command.hidden = !ready;
  copy.disabled = !ready;
  statusLine.textContent = !selected ? '서버 CPU와 설치판을 선택하세요.' :
    !ready ? '서명과 점검 도구 지문을 확인한 뒤 체크하세요.' : key + ' 점검 명령을 복사하세요.';
}
for (const id of ['cpu','edition','confirm']) byId(id).addEventListener('change', update);
copy.addEventListener('click', async () => {
  const value = command.textContent;
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
    if (value === command.textContent) statusLine.textContent = '복사했습니다. 점검 도구 폴더에서 Bash에 붙여넣으세요.';
  } catch {
    if (value !== command.textContent) return;
    const range = document.createRange(), selection = window.getSelection();
    range.selectNodeContents(command);
    selection.removeAllRanges();
    selection.addRange(range);
    statusLine.textContent = '선택한 명령을 Ctrl+C 또는 ⌘C로 복사하세요.';
  }
});
window.addEventListener('pageshow', () => { confirmCheck.checked = false; update(); });
update();
"""

_PAGE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; style-src 'sha256-@@STYLE_HASH@@'; script-src 'sha256-@@SCRIPT_HASH@@'">
<title>설치 전 빌드 점검 · Autograde 7b9bba1fb0d4</title><style>@@STYLE@@</style></head>
<body><header><div><strong>Autograde</strong><span>기관 전산 담당자 · 오프라인 안내</span></div></header>
<main>
<h1>설치 전 빌드 점검</h1>
<p>Ubuntu 24.04 시험 서버에서 첫 수업판 <code>7b9bba1fb0d4</code>의 웹 포털을 임시로 빌드합니다.</p>
<p id="hold">AMD64 출하 보류 · AMD64와 ARM64 모두 운영용으로 사용할 수 없습니다.</p>
<noscript>명령을 보려면 이 파일에서 JavaScript를 허용하세요.</noscript>
<section><h2><span>01</span>서명과 지문 대조</h2>
<p>기관에서 승인한 발행자의 공개키 지문과 배포 서명을 먼저 검증하세요.
서명 확인을 마치고 <code>Classroom.pyz prepare</code>로 준비한 전용 폴더만 사용합니다.</p>
<p>공급사에서 파일과 별도 경로로 받은 점검 도구 지문 64자와 아래 값을 대조하세요. 다르거나 확인할 수 없으면 중단하세요.</p>
<small>Autograde-Build-Check.pyz · SHA-256</small>
<code id="pin">@@PIN@@</code>
<label class="check"><input id="confirm" type="checkbox" autocomplete="off">배포 서명을 검증했고 별도로 받은 도구 지문이 일치합니다.</label>
</section>
<section><h2><span>02</span>점검 대상 선택</h2>
<p>서버에서 <code>dpkg --print-architecture</code>로 CPU를 확인하고 준비한 설치판을 선택하세요.</p>
<div class="pair">
<label>서버 CPU<select id="cpu"><option value="">CPU 선택</option>
<option value="amd64">amd64 · Intel / AMD</option><option value="arm64">arm64 · ARM</option></select></label>
<label>설치판<select id="edition"><option value="">설치판 선택</option>
<option value="standard">표준판</option><option value="google">Google 연동판</option></select></label>
</div></section>
<section><div class="row"><h2><span>03</span>터미널에서 점검</h2>
<button type="button" id="copy" disabled>명령 복사</button></div>
<p>Python 3.12가 있는 서버에 일반 사용자로 로그인하세요. 준비 폴더와 별개로
<code>Autograde-Build-Check.pyz</code>가 있는 폴더에서 Bash를 열고 명령 전체를 실행하세요.</p>
<p>도구 지문이 일치하면 경로를 묻습니다. 준비 폴더의 절대 경로를 따옴표 없이 입력하세요.</p>
<p id="status" role="status"></p>
<pre id="command" aria-label="Bash 점검 명령" tabindex="0" hidden></pre>
</section>
<footer><strong>결과 확인</strong>
<p>JSON에서 <code>"ok":true</code>이면 임시 빌드가 끝났습니다. 설치·채점 검증과 운영 승인은 별도입니다.
실패하면 작업을 중단하고 점검 결과의 <code>message</code>를 확인하세요.</p></footer>
</main><script>@@SCRIPT@@</script></body></html>
"""


def _hash(text: str) -> str:
    return b64encode(sha256(text.encode()).digest()).decode()


def render(pin: str) -> bytes:
    """Pin the reviewed tool and allow exactly one local style and script."""
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9a-f]{64}", pin):
        raise ValueError("Expected a lowercase SHA-256 digest")
    template = _COMMAND.replace("@@PIN@@", pin)
    commands = {target: template.replace("@@TARGET@@", target)
                for target in ("standard-amd64", "standard-arm64", "google-amd64", "google-arm64")}
    script = _SCRIPT.replace("@@COMMANDS@@", json.dumps(commands, ensure_ascii=False))
    return (_PAGE.replace("@@STYLE_HASH@@", _hash(_STYLE)).replace("@@SCRIPT_HASH@@", _hash(script))
            .replace("@@PIN@@", pin).replace("@@STYLE@@", _STYLE).replace("@@SCRIPT@@", script)).encode()
