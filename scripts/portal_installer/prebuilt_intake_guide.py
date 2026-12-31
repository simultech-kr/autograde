"""Offline intake instructions for the reviewed Ubuntu AMD64 web editions."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import re

from scripts.portal_installer.prebuilt_audit_guide import _STYLE as _AUDIT_STYLE


_RELEASE = "7b9bba1fb0d4"

_COMMAND = r"""(
  umask 077
  verify_tools() {
    printf '%s  %s\n' \
      '@@TOOL@@' './Web-Intake.pyz' \
      '@@PROBE@@' './ubuntu_course_preflight.py' |
      sha256sum --check --strict - >&2
  }
  IFS= read -r -p '전달 폴더의 절대 경로 > ' delivery || exit 1
  [[ "$delivery" == /* && -d "$delivery" && ! "$delivery" -ef . ]] ||
    { echo '도구와 분리된 전달 폴더를 확인하세요.' >&2; exit 1; }
  IFS= read -r -p '별도로 확인한 발행자 SSH 공개키 지문 (SHA256: 포함) > ' fingerprint || exit 1
  [[ "$fingerprint" =~ ^SHA256:[a-zA-Z0-9+/]{43}$ ]] ||
    { echo '발행자 공개키 지문의 형식을 확인하세요.' >&2; exit 1; }
  verify_tools || exit 1
  python3.12 -ISB ./Web-Intake.pyz check --expect @@KEY@@ --delivery "$delivery" --fingerprint "$fingerprint" || exit 1
  python3.12 -ISB ./ubuntu_course_preflight.py --archive "$delivery/@@ZIP@@" || exit 1
  IFS= read -r -p '새 준비 폴더의 절대 경로 > ' output || exit 1
  [[ "$output" == /* && ! -e "$output" && ! -L "$output" ]] ||
    { echo '아직 없는 폴더의 절대 경로를 입력하세요.' >&2; exit 1; }
  verify_tools || exit 1
  python3.12 -ISB ./Web-Intake.pyz prepare --expect @@KEY@@ --delivery "$delivery" --fingerprint "$fingerprint" --output "$output"
)"""

_STYLE = _AUDIT_STYLE + """
#verify code.step{display:block;background:var(--soft);padding:7px 12px;border-radius:5px;margin:8px 0;user-select:all}
.grid label:last-child{margin-top:10px}
.options label:last-child{margin-top:0}
#files li{padding:5px 0}
#files code{user-select:all}
summary{color:var(--blue);font-weight:600;cursor:pointer;padding:10px 0;min-height:44px}
#command{margin-top:0}
@media(max-width:900px){.grid{grid-template-columns:1fr}}
"""

_SCRIPT = """
'use strict';
const el = id => document.getElementById(id);
const trust = el('trust'), confirmFiles = el('confirm'), copy = el('copy');
const preview = el('preview'), cmd = el('command'), statusText = el('status');
const options = document.querySelectorAll('input[name=edition]');
function edition() {
  const radio = document.querySelector('input[name=edition]:checked');
  return trust.checked && radio && ['standard','google'].includes(radio.value) ? radio.value : '';
}
function update() {
  const selected = edition(), ready = selected && confirmFiles.checked;
  copy.disabled = preview.hidden = !ready;
  preview.open = false;
  cmd.textContent = ready ? el('cmd-' + selected).content.textContent : '';
  statusText.textContent = !trust.checked ? '먼저 도구 폴더를 확인하세요.' :
    !selected ? '받은 설치판을 선택하세요.' :
    !ready ? '전달 폴더의 파일 4개를 확인하면 명령이 표시됩니다.' :
    (selected === 'standard' ? '표준판' : 'Google 연동판') + ' 명령입니다. 판을 바꿨다면 다시 복사하세요.';
}
function showFiles() {
  const selected = edition();
  confirmFiles.checked = false;
  confirmFiles.disabled = !selected;
  el('files').replaceChildren();
  if (selected) el('files').append(el('list-' + selected).content.cloneNode(true));
  el('hint').hidden = !!selected;
  update();
}
function clearEdition() {
  options.forEach(radio => { radio.checked = false; radio.disabled = !trust.checked; });
  showFiles();
}
function reset() {
  trust.checked = false;
  clearEdition();
}
trust.addEventListener('change', clearEdition);
options.forEach(radio => radio.addEventListener('change', showFiles));
confirmFiles.addEventListener('change', update);
copy.addEventListener('click', async () => {
  const selected = edition();
  if (!selected || !confirmFiles.checked || copy.disabled) return;
  const text = el('cmd-' + selected).content.textContent;
  if (cmd.textContent !== text) return;
  try {
    await navigator.clipboard.writeText(text);
    if (cmd.textContent === text) statusText.textContent = '복사했습니다. 도구 폴더에서 Bash에 붙여넣으세요.';
  } catch {
    if (cmd.textContent !== text) return;
    preview.open = true;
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
<title>첫 수업판 인수 · 전산 담당자 · Autograde</title><style>@@STYLE@@</style></head>
<body><header><div><b><i aria-hidden="true">A</i>Autograde</b><span>전산 담당자 · 오프라인</span>
<nav aria-label="전산 담당자 안내"><a href="#verify">도구 확인</a><a href="#delivery">설치판 선택</a><a href="#inspect">인수 명령</a><a href="#result">다음 단계</a></nav>
</div></header>
<main>
<div class="bar"><h1>첫 수업판 인수</h1><span class="hold">사내 평가용 · 출하 보류</span></div>
<p>Ubuntu 24.04 AMD64용 설치판 <code>@@RELEASE@@</code>과 사전 빌드된 포털을 함께 준비합니다. 서버에서 직접 빌드하는 절차는 별도입니다.</p>
<noscript><p>도구 폴더를 확인한 뒤 이 안내 파일에서 JavaScript를 허용하세요.</p></noscript>
<div class="grid">
<section id="verify" tabindex="-1"><h2><span>01</span>도구 폴더 확인</h2>
<p>기관이 신뢰하는 별도 경로로 받은 목록 지문과 도구 폴더에서 실행한 아래 명령의 결과를 대조하세요.</p>
<code class="step">sha256sum SHA256SUMS</code>
<p>지문이 같을 때만 다음 명령을 실행하세요.</p>
<code class="step">sha256sum --check --strict SHA256SUMS</code>
<p><code>START.html</code>, <code>Web-Intake.pyz</code>, <code>ubuntu_course_preflight.py</code>, <code>delivery.json</code> 중 하나라도 다르면 중단하세요.</p>
<label><input type="checkbox" id="trust" autocomplete="off" aria-controls="editions">목록 지문이 일치하고 파일 4개가 모두 통과했습니다.</label></section>
<section id="delivery" tabindex="-1"><h2 id="choose"><span>02</span>설치판 선택</h2>
<p>주문한 판을 고르고 별도 전달 폴더에 아래 파일 4개만 두세요. ZIP은 풀거나 이름을 바꾸지 마세요.</p>
<div class="options" id="editions" role="radiogroup" aria-labelledby="choose">
<label><input type="radio" name="edition" value="standard" autocomplete="off" disabled>표준판</label>
<label><input type="radio" name="edition" value="google" autocomplete="off" disabled>Google 연동판</label></div>
<p id="hint">두 ZIP 파일명에서 표준판은 <code>standard-amd64</code>, Google 연동판은 <code>google-amd64</code>를 확인하세요.</p>
<ul id="files" aria-label="전달 폴더 파일" aria-live="polite"></ul>
<label><input type="checkbox" id="confirm" autocomplete="off" aria-controls="preview copy" disabled>전달 폴더의 파일 4개가 목록과 일치합니다.</label></section>
</div>
<section id="inspect" tabindex="-1"><div class="bar"><h2><span>03</span>Bash 인수 명령</h2>
<button type="button" id="copy" disabled>명령 복사</button></div>
<p>시험 서버의 일반 계정으로 <strong>도구 폴더</strong>에서 Bash를 여세요. Python 3.12, OpenSSH, Linux x64용 Node.js 26.15.1과 npm 11.21.3이 필요합니다.</p>
<p>전달 폴더의 절대 경로와 별도 경로로 받은 발행자 SSH 공개키 지문(<code>SHA256:</code> 포함)을 터미널에만 입력하세요. 서명과 환경 점검을 통과하면 두 폴더 밖에 아직 없는 새 준비 폴더의 절대 경로를 입력하세요. 경로에 따옴표를 붙이지 마세요.</p>
<p role="status" id="status"></p>
<details id="preview" hidden><summary>실행할 명령 보기</summary><pre id="command" tabindex="0"></pre></details>
</section>
<section id="result" tabindex="-1"><h2><span>04</span>다음 단계</h2>
<ul><li><strong>준비 성공</strong><span>종료 코드가 0이면 준비 폴더의 <code>web/START.html</code>을 여세요. 임시 점검에서 준비 폴더를 물으면 원본 파일 6개가 있는 <code>kit/</code>의 절대 경로를 입력하세요.</span></li>
<li><strong>점검 통과 후</strong><span>설치 전 기관 담당자와 협의하세요. 설치 후에는 <code>audit/START.html</code>에서 설치 파일을 대조하세요.</span></li>
<li><strong>실패 또는 중단</strong><span>원본을 유지하고 터미널 안내에 따라 원인을 해결한 뒤 도구 확인부터 다시 진행하세요.</span></li></ul>
<p>인수 명령은 서버를 설치하지 않습니다. 운영 승인은 별도입니다.</p>
</section></main>
@@TEMPLATES@@
<script>@@SCRIPT@@</script></body></html>
"""


def _templates(edition):
    key = edition + "-amd64"
    archive = f"Autograde-Classroom-{_RELEASE}-{key}.zip"
    web = f"Autograde-Web-Tools-{_RELEASE}-{key}.zip"
    files = "".join(f"<li><code>{name}</code></li>"
                    for name in (archive, web, "publisher.pub", "delivery.json.sig"))
    command = _COMMAND.replace("@@KEY@@", key).replace("@@ZIP@@", archive)
    return (f'<template id="list-{edition}">{files}</template>\n'
            f'<template id="cmd-{edition}">{escape(command, quote=False)}</template>')


def render(tool_sha256: str, probe_sha256: str) -> bytes:
    for digest in (tool_sha256, probe_sha256):
        if type(digest) is not str or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("인수 도구와 환경 점검기의 SHA-256 지문을 확인하세요.")

    def pin(value):
        return b64encode(sha256(value.encode()).digest()).decode()

    templates = "\n".join(_templates(edition) for edition in ("standard", "google"))
    return (_PAGE.replace("@@CSS_HASH@@", pin(_STYLE)).replace("@@JS_HASH@@", pin(_SCRIPT))
            .replace("@@STYLE@@", _STYLE).replace("@@SCRIPT@@", _SCRIPT)
            .replace("@@RELEASE@@", _RELEASE).replace("@@TEMPLATES@@", templates)
            .replace("@@TOOL@@", tool_sha256).replace("@@PROBE@@", probe_sha256).encode())
