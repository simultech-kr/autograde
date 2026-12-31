"""Self-contained Korean guide for one Ubuntu classroom trial ZIP."""
from base64 import b64encode
from hashlib import sha256
import re


_EDITION = {"standard": "표준판", "google": "Google 연동판"}
_ARCH = {"amd64": "Intel·AMD 64비트", "arm64": "ARM 64비트"}
_CSS = """
:root {
 color-scheme:light dark;
 --bg:#f3f6fa;--paper:#fff;--ink:#152138;--dim:#465973;--rule:#d5dfeb;
 --accent:#174eae;--wash:#edf4ff;--code:#152539;--mono:#f6f9ff;
 --warn:#81460a;--alert:#fff5e4;--good:#076150;--ok:#e6f6f0
}
@media (prefers-color-scheme:dark) {
 :root {
  --bg:#0f1724;--paper:#182437;--ink:#edf3ff;--dim:#bbcbe0;--rule:#405168;
  --accent:#a7cdff;--wash:#203d60;--code:#0c1420;--mono:#e2f1ff;
  --warn:#ffdb96;--alert:#43341e;--good:#8ce4c9;--ok:#123e39
 }
}
* {box-sizing:border-box;min-inline-size:0}
body {margin:0;color:var(--ink);background:var(--bg);word-break:keep-all;overflow-wrap:anywhere;
 font:1rem/1.65 system-ui,"Apple SD Gothic Neo","Malgun Gothic",sans-serif}
main {max-width:58rem;margin:auto;padding:0 clamp(1rem,4vw,2rem)}
header,footer {display:flex;align-items:center;justify-content:space-between;gap:.25rem 1rem;flex-wrap:wrap;padding-block:1rem}
header {border-bottom:1px solid var(--rule)}
.brand {font-size:1.1rem;font-weight:750;letter-spacing:-.025em}
.brand b {background:#1958c2;color:white;padding:.12em .44em;border-radius:.32em;margin-right:.4em}
.version,small,footer,p.hint {color:var(--dim);font-size:.9rem}
h1,h2,h3 {line-height:1.4;letter-spacing:-.035em;margin:0;text-wrap:balance}
h1 {font-size:clamp(1.7rem,4vw,2.2rem);margin:.4rem 0}
h2 {font-size:1.35rem}
h2 span {font-size:.89em;margin-right:.55rem;font-variant-numeric:tabular-nums;color:var(--accent)}
h3 {font-size:1.04rem;margin-top:1.3rem}
p,ul,ol,dl {margin:.6rem 0}
ul,ol {padding-left:1.35em}
li+li {margin-top:.35rem}
a {color:var(--accent);text-underline-offset:.2em}
:focus-visible,input:focus-visible+label {outline:3px solid var(--accent);outline-offset:3px}
.profile {font-size:.94rem;font-weight:700;color:var(--accent);margin-top:1.6rem}
nav {display:flex;flex-wrap:wrap;gap:.35rem .5rem;padding:.55rem 0 .25rem}
nav a,footer a {padding:.62rem .78rem;border:1px solid var(--rule);border-radius:.5rem;font-size:.92rem;
 font-weight:650;text-decoration:none;background:var(--paper)}
a:hover,label:hover {background:var(--wash);text-decoration:underline}
section {scroll-margin:1rem;margin-top:1rem;padding:clamp(1rem,3vw,1.55rem);
 background:var(--paper);border:1px solid var(--rule);border-radius:.8rem}
aside,.go {background:var(--alert);color:var(--warn);padding:.85rem 1rem;margin-top:1rem;
 border-left:4px solid currentColor;border-radius:.25rem}
.go {background:var(--ok);color:var(--good)}
dt {color:var(--dim);font-weight:650}
dd,code,.file {font: .92rem/1.6 ui-monospace,Consolas,monospace;word-break:break-all}
dd {margin:0 0 .55rem}
code {display:block;background:var(--code);color:var(--mono);border-radius:.5rem;
 padding:.8rem 1rem;margin:.55rem 0;word-break:normal;overflow-wrap:anywhere;user-select:all}
.file {color:var(--accent)}
fieldset {border:0;padding:0;margin:1rem 0;min-width:0}
legend {font-weight:700;padding:0;margin-bottom:.4rem}
.choices {display:grid;grid-template-columns:auto minmax(0,1fr);align-items:center;gap:.65rem}
input {margin:0;width:1.25rem;height:1.25rem;accent-color:var(--accent)}
label {display:block;cursor:pointer;padding:.65rem .9rem;border:1px solid var(--rule);border-radius:.45rem}
label small {display:block}
input:checked+label {color:var(--accent);background:var(--wash);border-color:currentColor}
.answer,.prompt {grid-column:1/-1}
.answer,.print {display:none}
#reuse:checked~.reuse,#register:checked~.register {display:block}
input:checked~.prompt {display:none}
.prompt {margin:0;color:var(--dim)}
summary {cursor:pointer;color:var(--accent);padding:.6rem 0;font-weight:650}
.metrics {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,12rem),1fr));gap:.6rem;margin-block:1rem}
.metrics div {background:var(--wash);padding:.9rem;border-radius:.5rem;font-size:.94rem}
.metrics b {display:block;color:var(--accent);font-size:1.25rem}
section>:last-child {margin-bottom:0}
@media (max-width:30rem) {
 nav {display:grid;grid-template-columns:1fr 1fr}
 nav a {padding:.6rem .42rem;text-align:center}
 .brand {flex-basis:100%}
 code,dd {font-size:.86rem}
}
@media (forced-colors:active) {
 code,input:checked+label {border:2px solid currentColor}
}
@media print {
 :root {color-scheme:light;--paper:white;--bg:white;--ink:black;--dim:#222;--accent:#123960;
  --code:white;--mono:black;--wash:white;--alert:white;--warn:black;--ok:white;--good:black;--rule:#888}
 body {font-size:10pt}
 main {max-width:none;padding:0}
 nav,footer a,details,.choices input,.choices label,.prompt,legend {display:none}
 section {padding:.7rem 0;margin-top:.5rem;border:0;border-top:1px solid #888;border-radius:0}
 code {border:1px solid #888;font-size:9pt;padding:.45rem}
 .choices,.answer,.print {display:block}
 .answer {margin-bottom:.8rem}
 code,aside,.answer,.metrics div,li {break-inside:avoid}
 h1,h2,h3,dt {break-after:avoid}
}
"""


def render(edition: str, arch: str, archive_sha256: str, checker_sha256: str) -> str:
    if (type(edition) is not str or edition not in _EDITION or type(arch) is not str or arch not in _ARCH
            or not all(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin)
                       for pin in (archive_sha256, checker_sha256))):
        raise ValueError("설치판, CPU와 원본 파일의 SHA-256 값을 확인하세요.")
    sha = b64encode(sha256(_CSS.encode()).digest()).decode("ascii")
    checker = f"Autograde-Check-ubuntu-{arch}.pyz"
    archive = f"Autograde-Portal-{edition}.zip"
    folder = f"result-{edition}-{arch}"
    cmd = f"python3.12 -ISB {checker} --archive {archive}"
    run = f"{cmd} --run --output {folder}"
    google = ('<p>Google 로그인과 수강 권한, Classroom 연결은 기관에서 승인한 시험 계정으로 따로 확인하세요.</p>'
              if edition == "google" else "")
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{sha}'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Autograde · {_EDITION[edition]} · {arch} 수업 서버 점검</title>
<style>{_CSS}</style>
</head>
<body>
<main id="main">
<header><div class="brand"><b aria-hidden="true">A</b>Autograde</div>
<span class="version">기관 평가판 · 08ca712571a0</span></header>
<p class="profile">Ubuntu 24.04 LTS · {_ARCH[arch]} ({arch}) · {_EDITION[edition]}</p>
<h1>첫 수업 전 서버 점검</h1>
<p>가상 학생 40명이 웹과 IDE 통신 경로로 20명씩 두 차례 제출합니다. 채점 도중 시험 서버를 멈췄다가 재시작하고 같은 장비의 새 설치에 백업을 복원합니다.</p>
<nav aria-label="점검 순서">
<a href="#prepare">01 장비 준비</a><a href="#verify">02 파일 대조</a><a href="#run">03 모의 수업</a>
<a href="#report">04 결과 확인</a><a href="#install">05 설치 준비</a><a href="#grading">교수자 안내</a>
</nav>
<aside><strong>전용 시험 장비에서만 실행하세요.</strong> 운영 서버와 학생 PC에서 실행하지 마세요.
비공개 채점 자료가 포함돼 있습니다. 실제 학생 명단과 계정, 수업 자료나 운영 백업을 가져올 필요가 없습니다.</aside>

<section id="prepare">
<h2><span>01</span>장비와 전달 파일 준비</h2>
<p>받은 묶음 ZIP을 시험 장비로 옮기세요. 압축을 풀기 전에 <strong>기관에서 신뢰하는 별도 경로</strong>로 받은 원본의 SHA-256과 대조하세요. 이미 풀었다면 원본 확인을 마칠 때까지 명령 실행을 보류하세요.</p>
<p>일치하면 비공개 새 폴더에 바깥 ZIP만 풀고 이 안내 파일이 있는 폴더에서 일반 사용자로 터미널을 여세요. 안쪽 설치 ZIP과 검사기는 그대로 둡니다.</p>
<code data-step="arch">dpkg --print-architecture</code>
<p>결과가 <b>{arch}</b>인지 확인하세요. 다르면 실행을 멈추고 해당 장비용 묶음을 요청하세요.</p>
<ul>
<li>Python 3.12와 venv·ensurepip, Node.js 24.15.0 이상인 24.x 또는 26.x 정식 버전, npm, Git, Nginx, OpenSSL을 준비하세요.</li>
<li>기본 로컬 Docker의 CPU와 접근 권한을 확인하세요. 첫 등록에는 containerd 이미지 저장소가 필요합니다.</li>
<li>127.0.0.1에서 TCP 18080~18082와 UDP 18082가 비어 있어야 합니다. 기존 서비스와 학교 네트워크 설정은 유지하세요.</li>
</ul>
</section>

<section id="verify">
<h2><span>02</span>파일 대조와 장비 점검</h2>
<p>명령을 한 줄씩 실행하세요. 안내 파일과 검사기, 설치 ZIP이 모두 정상이어야 합니다.</p>
<code data-step="hash">sha256sum -c SHA256SUMS</code>
<dl>
<dt>{checker}</dt><dd class="digest">{checker_sha256}</dd>
<dt>{archive}</dt><dd class="digest">{archive_sha256}</dd>
</dl>
<p class="hint">한 파일이라도 빠졌거나 지문이 다르면 여기서 멈추고 원본을 다시 받으세요.</p>
<h3>설치판과 검사기 대조</h3>
<code data-step="verify">{cmd} --verify-only</code>
<h3>장비와 등록된 채점 이미지 점검</h3>
<code data-step="check">{cmd} --check</code>
<p>이 단계는 이미지를 새로 등록하지 않습니다. 표시된 결과에 따라 다음 단계에서 실행 명령을 확인하세요.</p>
</section>

<section id="run">
<h2><span>03</span>모의 수업 실행</h2>
<p>두 조건에 해당하지 않거나 다른 오류가 함께 표시되면 아래 해결 방법을 먼저 확인하세요.</p>
<fieldset>
<legend>장비 점검 결과를 선택하세요</legend>
<div class="choices">
<input type="radio" name="image" id="reuse" value="reuse">
<label for="reuse"><b>이미지 점검 통과</b><small>등록된 채점 이미지를 그대로 사용합니다.</small></label>
<input type="radio" name="image" id="register" value="register">
<label for="register"><b>이미지 없음 · 첫 등록 승인</b><small>등록 권한을 확인했고 이 시험 장비에 추가해도 됩니다.</small></label>
<p class="prompt">조건을 선택하면 실행 명령이 표시됩니다.</p>
<div class="answer reuse">
<strong class="print">이미지 점검을 통과했을 때만 실행</strong>
<code data-step="run" data-image="reuse">{run}</code>
</div>
<div class="answer register">
<strong class="print">이미지가 없고 첫 등록을 승인받았을 때만 실행</strong>
<aside data-image="register">이 명령은 로컬 Docker에 이미지를 등록합니다. 등록한 이미지는 시험이 끝난 뒤에도 남습니다.</aside>
<code data-step="run" data-image="register">{run} --install-grader</code>
</div>
</div>
</fieldset>
<p>해당하는 명령 한 개만 실행하세요. 완료 안내가 나올 때까지 터미널을 열어 두세요.</p>
<details><summary>점검이 멈추거나 오류가 날 때</summary>
<ul><li>포트나 Docker 오류가 있으면 실행 중인 다른 시험과 로컬 소켓 접근 권한을 확인하세요. 기존 서비스와 이미지를 임의로 중지하거나 덮어쓰지 마세요.</li>
<li>결과 폴더가 이미 있으면 보관하고 원본 묶음을 새 개인 폴더에 풀어 다시 시도하세요.</li>
<li>중단된 시험 자료는 보존하세요. 담당자에게 시각, 단계와 오류 종류만 전달하세요. 임시 폴더와 전체 로그에는 인증 정보가 포함될 수 있습니다.</li></ul></details>
</section>

<section id="report">
<h2><span>04</span>결과 확인과 보관</h2>
<p>같은 폴더에서 원본과 시험 결과를 대조하세요. 이 명령은 서버를 다시 시작하지 않습니다.</p>
<code data-step="report">{cmd} --verify-report {folder}</code>
<p>대조를 통과하면 <span class="file">{folder}/RESULT.html</span>을 열고 아래 기준과 비교하세요.</p>
<div class="metrics">
<div>제출 결과 공개<b>80건</b></div><div>복원한 원본 일치<b>80건</b></div><div>추가 제출 후 백업<b>81건</b></div>
</div>
<p>복원 후 재제출한 학생의 <strong>최신 60점</strong>과 <strong>이전 최고 100점</strong>이 구분돼야 합니다. 교수자와 함께 접수, 채점 시작, 결과 공개까지의 시간을 확인하세요.</p>
<p class="go">RESULT.html, summary.json, verified.json을 같은 폴더에 보관하세요. 성공한 시험의 임시 사본은 자동 정리됩니다. 결과 파일이 누락되면 통과로 처리하지 마세요.</p>
</section>

<section id="install">
<h2><span>05</span>새 설치 자료 준비</h2>
<p>모의 수업을 마친 뒤 새 서버 설치를 준비할 때 사용하세요. 이 명령은 설치 자료를 새 폴더에 풀며 서버를 기동하지 않습니다.</p>
<code data-step="prepare">python3.12 -ISB {archive} --prepare portal-{edition}</code>
<p><span class="file">portal-{edition}/Autograde-Institution-Python/START-HERE.md</span>를 열어 다음 단계를 진행하세요. 이미 존재하는 폴더는 유지하고 새 이름을 지정하세요.</p>
<p>실제 수업 전에는 교내망과 실습실 PC에서 접속, 좌석 교대, 다른 장비에서의 복구를 따로 검증하세요.</p>{google}
</section>

<section id="grading">
<h2>교수자 안내 · 중단된 채점 복구</h2>
<p>학생에게 접수번호가 있으면 같은 답안을 다시 받을 필요가 없습니다. <strong>수업 개요 → 중단된 채점 확인</strong>을 여세요.</p>
<ol><li>담당 교수자 또는 관리자가 이전 작업 종료와 채점 환경 복구를 확인합니다. <b>답안·복구 확인 → 이 접수로 채점 복구</b>로 한 건을 먼저 확인하세요.</li>
<li>목록에서 나머지 최신 접수를 최대 50건씩 선택해 <b>선택한 접수로 채점 복구</b>를 요청하세요. 원래 접수 시각과 제출 횟수는 유지됩니다.</li>
<li><b>채점 복구 진행 상황</b>에서 공개 완료와 공개 대기를 구분하세요. 다시 열려면 수업 개요의 <b>최근 채점 복구 내역</b> 또는 중단된 채점 목록에서 최근 요청을 확인하세요.</li></ol>
</section>
<footer><span>Autograde · 기관 내부 평가용</span><a href="#main">처음으로 ↑</a></footer>
</main>
</body>
</html>
"""
