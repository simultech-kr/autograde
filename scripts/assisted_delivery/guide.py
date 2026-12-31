"""Offline handout for independently checked initial installation and update media."""
from html import escape
import re


_STYLE = """
:root{color-scheme:light dark;--ink:#192b42;--muted:#435771;--brand:#1257ab;--wash:#edf5ff;--edge:#c6d2df;--paper:white}
*{box-sizing:border-box}
body{margin:auto;padding:32px 22px 56px;max-width:932px;background:var(--paper);color:var(--ink);
 font:16px/1.65 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}
h1,h2,h3,legend{line-height:1.4;margin:8px 0}h1{font-size:clamp(26px,4vw,36px);letter-spacing:-.04em}
h2{font-size:21px}h3,legend{font-size:17px;font-weight:700}p,ul{margin:8px 0 16px}
header b,span,summary{color:var(--brand);font-weight:650}span{margin-right:10px;font-variant-numeric:tabular-nums}
header p,small{color:var(--muted)}section,main{border-top:1px solid var(--edge);padding-top:16px;margin-top:24px}
code{font:.92em/1.7 ui-monospace,monospace}
pre{background:var(--wash);padding:14px;white-space:pre-wrap;word-break:normal;user-select:all;border-radius:8px}
ul{padding-left:22px}fieldset{border:0;min-width:0;padding:0;margin:16px 0}legend{padding:0}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.grid>div{position:relative;min-width:0}.grid pre{margin:6px 0;padding:10px}
input{position:absolute;left:14px;top:15px;width:18px;height:18px;margin:0;accent-color:var(--brand)}
label{display:block;border:1px solid var(--edge);border-radius:8px;padding:10px 12px 10px 42px;
 cursor:pointer;height:100%;min-height:48px;font-weight:650}
label small{display:block;font-weight:400;font-size:14px}
summary{display:list-item;cursor:pointer;padding:10px 0;min-height:46px}
input:checked+label{border-color:var(--brand);color:var(--brand);background:var(--wash);box-shadow:inset 0 0 0 1px var(--brand)}
input:focus-visible+label,summary:focus-visible{outline:3px solid var(--brand);outline-offset:3px}
article{display:none}
#choices:has(#new:checked):has(#standard:checked) .new.standard,
#choices:has(#new:checked):has(#google:checked) .new.google,
#choices:has(#upgrade:checked):has(#standard:checked) .upgrade.standard,
#choices:has(#upgrade:checked):has(#google:checked) .upgrade.google{display:block}
#choices:has([name=mode]:checked):has([name=edition]:checked) .prompt{display:none}
aside,.prompt{padding:12px 16px;background:var(--wash);border-left:4px solid var(--brand)}
@media(prefers-color-scheme:dark){:root{--ink:#e6eef9;--muted:#c1d0df;--brand:#94c5ff;--wash:#192a41;--edge:#43556a;--paper:#101923}}
@media(max-width:700px){.grid{grid-template-columns:1fr;gap:6px}}
@media(max-width:540px){body{padding:18px 14px}pre{padding:10px;font-size:14px}}
@media print{:root{--ink:black;--muted:black;--brand:black;--wash:white;--edge:#777;--paper:white}
body{padding:0;font-size:11pt}pre,aside{border:1px solid;break-inside:avoid}
fieldset,details{display:none}h2,h3,legend{break-after:avoid}}
"""

_COMMAND = r"""(
  umask 077
  IFS= read -r -p '전달 폴더의 절대 경로 > ' order || exit 1
  IFS= read -r -p '별도로 받은 SSH 공개키 지문 (SHA256: 포함) > ' pin || exit 1
  python3.12 -ISB Update-Intake.pyz check --expect EDITION \
    --delivery "$order" --fingerprint "$pin" || exit 1
  IFS= read -r -p '새 준비 폴더의 절대 경로 > ' prepared || exit 1
  python3.12 -ISB Update-Intake.pyz ACTION --expect EDITION \
    --delivery "$order" --fingerprint "$pin" --output "$prepared"
)"""


def _article(mode, key):
    label = "표준판" if key == "standard" else "Google 연동판"
    if mode == "new":
        title, action = "처음 설치", "prepare-new"
        count = 499 if key == "standard" else 500
        after = f"""<p>준비 폴더 안의 <code>Autograde-Institution-Python</code>에 파일 {count}개가 있어야 합니다.
설치 담당자는 <code>Autograde-Institution-Python/START-HERE.md</code>를 먼저 읽으세요.</p>
<aside><b>교수자·전산 담당자 전용</b> · 정답이 포함되어 있습니다. 학생이나 공용 실습실에 이 폴더를 배포하지 마세요.</aside>"""
    else:
        title, action = "같은 서버 갱신", "prepare"
        after = """<p>준비 폴더에 설치 ZIP 1개와 진단판 파일 4개가 있어야 합니다. 준비 폴더를 다음 안내서의
<code>media</code>로 사용하세요. 설치 ZIP은 압축을 풀지 마세요.</p>
<ul><li><code>Autograde-Portal-Review-6927bcf50145/candidate/portal/</code>에서 선택한 설치 ZIP을 확인하세요.</li>
<li><code>Autograde-Portal-Maintenance-6927bcf50145/</code>에서 Ubuntu는 <b>START.html</b>,
Mac은 <b>Mac.html</b>을 열어 계획을 먼저 조회하세요.</li></ul>
<aside><b>기존 설치판 확인</b> · 같은 서버에서 <code>7b9bba1fb0d4</code>를 <code>6927bcf50145</code>로 갱신할 때만 사용하세요.
갱신 전에 새 백업과 복원 연습이 필요합니다.</aside>"""
    command = _COMMAND.replace("EDITION", key).replace("ACTION", action)
    return f"""<article class="{mode} {key}"><h3>{title} · {label}</h3>
<p>전달 폴더에 다음 네 파일만 두세요. 받은 ZIP은 직접 풀지 마세요.</p>
<ul><li><code>Autograde-Portal-{key}.zip</code></li>
<li><code>Autograde-Portal-Maintenance-6927bcf50145.zip</code></li>
<li><code>publisher.pub</code></li><li><code>delivery.json.sig</code></li></ul>
<p>도구 폴더의 Bash에서 아래 명령을 실행하세요. 경로는 따옴표 없이 입력합니다.
서명과 두 ZIP의 대조에 성공하면 도구·전달 폴더 밖에 <strong>아직 없는 새 폴더</strong>의 절대 경로를 입력하세요.
기존 설치 경로나 백업 위치는 사용하지 마세요.</p>
<pre><code>{escape(command, quote=False)}</code></pre>
<h2><span>03</span>준비한 파일을 확인하세요</h2>{after}</article>"""


def render(tool_sha256: str, manifest_sha256: str) -> str:
    if not all(isinstance(pin, str) and re.fullmatch("[a-f0-9]{64}", pin)
               for pin in (tool_sha256, manifest_sha256)):
        raise ValueError("인수 도구와 배포 목록의 SHA-256을 확인하세요.")
    articles = "".join(_article(mode, key) for mode in ("new", "upgrade") for key in ("standard", "google"))
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Autograde · 수업 서버 설치·갱신 자료 인수</title><style>{_STYLE}</style></head>
<body><header><b>Autograde · 기관 검토판</b><h1>수업 서버 설치·갱신 자료 인수</h1>
<p>대상 버전 <code>6927bcf50145</code> · Ubuntu 24.04 / Apple Silicon Mac</p>
<aside><b>교수자·전산 담당자 전용</b> · 정답이 포함된 자료를 시험 장비의 새 폴더에 준비합니다.
서버 설치나 갱신은 실행하지 않습니다. 이 검토판은 운영 승인을 받지 않았습니다.</aside></header>
<main><h2><span>01</span>도구의 출처를 확인하세요</h2>
<p>계약 담당자에게 전달 자료와 별도 경로로 <code>SHA256SUMS</code>의 SHA-256과 발행자 SSH 공개키 지문을 받으세요.
전달 폴더의 공개키에서 구한 값은 사용하지 마세요. 개인키는 필요 없습니다.</p>
<p>설치 전용 일반 계정으로 이 안내서가 있는 도구 폴더에서 Bash를 여세요.
운영체제에 맞는 첫 명령의 결과가 별도로 받은 값과 같을 때만 두 번째 명령을 실행하세요.</p>
<div class="grid"><div><h3>Ubuntu</h3><pre><code>sha256sum SHA256SUMS</code></pre>
<pre><code>sha256sum --check --strict SHA256SUMS</code></pre></div>
<div><h3>Mac</h3><pre><code>shasum -a 256 SHA256SUMS</code></pre>
<pre><code>shasum -a 256 -c SHA256SUMS</code></pre></div></div>
<p><code>START.html</code>, <code>Update-Intake.pyz</code>, <code>delivery.json</code> 모두
<strong>OK</strong>여야 합니다. 지문이 없거나 일치하지 않으면 중단하고 공급사에 확인하세요.</p>
<details><summary>도구와 배포 목록의 SHA-256 보기</summary>
<p>Update-Intake.pyz<br><code>{tool_sha256}</code></p>
<p>delivery.json<br><code>{manifest_sha256}</code></p></details>
<section id="choices"><h2><span>02</span>어떤 자료를 준비하시나요?</h2>
<fieldset><legend>작업 선택</legend><div class="grid">
<div><input type="radio" name="mode" id="new" autocomplete="off"><label for="new">처음 설치
<small>신규 시험 장비에 설치할 파일을 준비합니다.</small></label></div>
<div><input type="radio" name="mode" id="upgrade" autocomplete="off"><label for="upgrade">같은 서버 갱신
<small>기존 설치 버전이 <code>7b9bba1fb0d4</code>인 경우에만 선택하세요.</small></label></div></div></fieldset>
<fieldset><legend>설치판 선택</legend>
<p>처음 설치할 때는 신청한 판을 선택하세요. 갱신할 때는 현재 로그인 설정과 관계없이 처음 설치한 판을 선택하세요.</p>
<div class="grid">
<div><input type="radio" name="edition" id="standard" autocomplete="off"><label for="standard">표준판</label></div>
<div><input type="radio" name="edition" id="google" autocomplete="off"><label for="google">Google 연동판</label></div></div></fieldset>
<p class="prompt">작업과 설치판을 모두 선택하면 해당 자료의 검증·준비 명령이 표시됩니다.</p>
{articles}</section>
<section><h2>준비 도중 오류가 발생했나요?</h2>
<p>전달 원본과 기존 준비본을 유지하세요. 지문·설치판·전달 파일을 다시 확인하세요.
기존 백업을 교체하거나 삭제하지 마세요. 지원 요청에는 오류 단계만 적고 경로, 키, 학생 정보는 제외하세요.</p></section>
</main></body></html>
"""
