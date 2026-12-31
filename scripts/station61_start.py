"""Generate the offline Ubuntu operator guide for the .61 server or .62 classroom."""

from base64 import b64encode
from hashlib import sha256
import json
import re


_RELEASE = "R10.49.61"


def _catalog(reports, servers, *, classroom=False):
    """Only fixed filenames, file sizes and digest strings may enter the page."""
    entries = {}
    seen = set()
    release = "R10.49.62" if classroom else _RELEASE
    family = "Classroom" if classroom else "Server"

    def digest(value):
        if type(value) is not str or not re.fullmatch("[a-f0-9]{64}", value) or value in seen:
            raise ValueError("점검 도구와 서버 ZIP의 SHA-256을 확인하세요.")
        seen.add(value)
        return value

    try:
        for cpu in ("amd64", "arm64"):
            report = reports[cpu]
            tool = f"Autograde-Station-{release}-ubuntu-{cpu}.pyz"
            if not (report["cpu"] == cpu and report["release"] == release and report["file"] == tool
                    and report["checked"] is True and report["trial"] is True
                    and report["production_approved"] is False and report["signed"] is False
                    and type(report["size"]) is int and 0 < report["size"] <= (24 if classroom else 110) << 20):
                raise ValueError("기관 시험용 점검 도구의 버전과 검증 기록을 확인하세요.")
            files = {"tool": [tool, digest(report["sha256"])], "size": report["size"]}
            for edition in ("standard", "google"):
                server = f"Autograde-{family}-{release}-{edition}-ubuntu-{cpu}.zip"
                files[edition] = [server, digest(servers[server])]
            entries[cpu] = files
    except (KeyError, TypeError):
        raise ValueError("두 CPU의 점검 도구와 네 서버 ZIP의 검증 기록이 필요합니다.") from None
    return json.dumps(entries, separators=(",", ":"), sort_keys=True)


_STYLE = """
:root{color-scheme:light;--bg:#fff;--ink:#18283e;--muted:#445b73;--line:#d4deea;--soft:#f1f6fe;
--accent:#1656bd;--note:#804200;--warm:#fff5e6}
@media (prefers-color-scheme:dark){
:root{color-scheme:dark;--bg:#111b2b;--ink:#eef4fe;--muted:#b7c8dc;--line:#374b65;--soft:#1a2b44;
--accent:#98c1ff;--note:#ffda9d;--warm:#382a1c}}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0 auto;width:min(60rem,100% - 2rem);color:var(--ink);background:var(--bg);
font:1rem/1.6 system-ui,"Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR",sans-serif;
font-variant-numeric:tabular-nums;word-break:keep-all;overflow-wrap:anywhere}
header,.brand,.row,nav,.tools,.group{display:flex;flex-wrap:wrap;gap:.5rem 1rem;align-items:center}
header,nav,.group{justify-content:space-between}
header,footer{padding:1rem 0;color:var(--muted);font-size:.9rem}
header{border-bottom:1px solid var(--line)}
.brand{gap:.625rem;font-size:1.25rem;font-weight:750;letter-spacing:-.03em;color:var(--ink)}
.brand i{font-style:normal;text-align:center;color:var(--bg);background:var(--accent);
border-radius:.45rem;width:1.7em;line-height:1.7}
h1,h2,h3,p,fieldset,pre,ol,ul{margin:0;padding:0}
h1,h2,h3{letter-spacing:-.035em;line-height:1.4}
h1{font-size:1.75rem;margin:1.375rem 0 .25rem}
h2{font-size:1.35rem;margin-bottom:.5rem}
h3{font-size:1.05rem}
p,li,.dim{color:var(--muted)}
strong,li b{color:var(--ink)}
a,:is(strong,span).blue,li::marker{color:var(--accent);font-weight:700;text-underline-offset:.22em}
a,button,summary,label{cursor:pointer}
a,summary,label,button{min-height:2.75rem;display:inline-flex;align-items:center}
button,label{justify-content:center;border:1px solid var(--line);border-radius:.5rem;
padding:.4rem .875rem;background:var(--bg);color:var(--ink);font:inherit;font-size:.96rem;font-weight:650}
button:hover,label:hover{border-color:var(--accent);color:var(--accent)}
input{accent-color:var(--accent);margin:0 .5rem 0 0;width:1.1rem;height:1.1rem;flex:none}
:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
label:has(:checked){border-color:var(--accent);color:var(--accent);background:var(--soft)}
label:has(:focus-visible){outline:3px solid var(--accent);outline-offset:2px}
form,.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
form{margin:1rem 0 1.25rem}
fieldset{border:0;min-width:0}
legend{padding:0 0 .4rem;font-weight:700}
.row{gap:.5rem}
.row label{flex:1 1 0;min-width:fit-content}
.run{border-radius:.625rem;background:var(--soft);padding:.875rem 1rem;margin:.875rem 0}
.run .group{gap:.25rem .5rem}
.run code{font-weight:650}
.run .copy{margin-left:auto}
.run output{display:block;color:var(--accent);font-size:.96rem}
code,pre,small{font:.93rem/1.55 ui-monospace,"SFMono-Regular",Consolas,monospace;
word-break:normal;overflow-wrap:anywhere;white-space:pre-wrap}
pre{margin-top:.5rem}
[role=tablist]{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));border-bottom:1px solid var(--line)}
[role=tab]{gap:.5rem;border:0;border-bottom:.2rem solid transparent;border-radius:0;
padding:.75rem .1rem;color:var(--muted);line-height:1.35;font-size:1rem}
[role=tab] b{font-size:.8rem;background:var(--soft);line-height:1.85;width:1.85em;border-radius:50%}
[role=tab]:hover,[aria-selected=true]{color:var(--accent);border-color:var(--accent)}
[aria-selected=true] b,.primary{color:var(--bg);background:var(--accent);border-color:var(--accent)}
[role=tabpanel]{margin-top:1.25rem}
.card{padding:1rem;border:1px solid var(--line);border-radius:.75rem;min-width:0;display:flex;flex-direction:column}
.card h3{display:flex;align-items:center;gap:.4rem;justify-content:space-between;flex-wrap:wrap}
.card span{font-size:.9rem}
.card code{display:block;margin:.5rem 0;font-size:.85rem;font-weight:650}
.card small{display:block;font-size:.85rem;color:var(--muted);margin-top:auto}
.card small span{display:block;max-width:32ch;word-break:break-all;user-select:all}
.pair,.note,.choice,ol,ul,section fieldset{margin-top:1rem}
.note,.choice{background:var(--warm);color:var(--note);padding:.75rem 1rem;border-left:.25rem solid}
.choice{border:1px solid var(--line);border-radius:.5rem;display:flex;justify-content:start}
.choice+p,.note+p{margin-top:.5rem}
ol,ul{padding-left:1.5rem}
li+li{margin-top:.375rem}
.primary{margin-left:auto}
nav{border-top:1px solid var(--line);padding-top:1rem;margin-top:1rem}
.primary:hover{color:var(--bg);text-decoration:underline}
.tools,footer{font-size:.92rem}
summary{display:list-item;line-height:2.75rem;font-weight:650;color:var(--ink)}
@media(max-width:48rem){
form,.pair{grid-template-columns:minmax(0,1fr)}
[role=tab]{flex-direction:column;font-size:.9rem;gap:.25rem}
}
@media(max-width:31rem){
body{width:calc(100% - 1.5rem)}
header{padding:.75rem 0;font-size:.8rem}
h1{font-size:1.5rem;margin-top:1rem}
h2{font-size:1.2rem}
.run,.card{padding:.75rem}
.card small span{font-size:.82rem}
.run:has(#arch) .group{display:grid;grid-template-columns:1fr auto}
#arch{grid-column:1/-1;grid-row:2}
.tools{row-gap:0}
[role=tab]{font-size:.84rem}
button,label{padding:.4rem .6rem;font-size:.9rem}
code,pre{font-size:.85rem}
}
@media(max-width:22rem){
form label{font-size:.84rem;padding-inline:.25rem}
form input{margin-right:.25rem}
}
@media(forced-colors:active){[aria-selected=true]{border-bottom-color:Highlight;text-decoration:underline}}
"""

_BODY = """
<header><div class="brand"><i aria-hidden="true">A</i>Autograde</div>
<span>Ubuntu 24.04 · @RELEASE@ · 기관 내부 시험용</span></header>
<main>
<h1>모의 수업 준비</h1>
<p>전용 시험 장비에서 일반 계정으로 진행하세요. 운영 서버와 실제 학생 자료는 사용하지 마세요.</p>
<p>이 안내서는 명령만 만듭니다. 복사한 명령은 장비의 터미널에서 직접 실행하세요.</p>
<noscript><p class="note">명령을 만들려면 JavaScript가 필요합니다. 장비에 맞는 안내서를 읽어 보세요.</p>
<div class="tools"><a href="amd64/README.md">amd64 안내서</a><a href="arm64/README.md">arm64 안내서</a></div></noscript>
<div id="guide" hidden>
<div class="run"><div class="group"><h3>장비 종류 확인</h3><code id="arch">dpkg --print-architecture</code>
<button class="copy" data-copy="arch" aria-label="장비 종류 확인 명령 복사">명령 복사</button></div>
<output role="status"></output></div>
<form autocomplete="off">
<fieldset><legend>터미널에 표시된 CPU</legend>
<div class="row"><label><input type="radio" name="cpu" value="amd64">amd64 · x86-64</label>
<label><input type="radio" name="cpu" value="arm64">arm64 · ARM64</label></div></fieldset>
<fieldset><legend>수령한 서버 설치판</legend>
<div class="row"><label><input type="radio" name="edition" value="standard" checked>표준판</label>
<label><input type="radio" name="edition" value="google">Google 연동판</label></div></fieldset>
</form>
<div id="start" class="run"><h3>파일 준비 → 사전 점검 → 복원 → 동시 제출 → 결과 확인</h3>
<p>명령의 출력과 일치하는 CPU를 선택하면 단계별 안내가 열립니다. 다른 값이 표시되면 장비를 확인하세요.</p></div>
<div id="workflow" hidden>
<p id="google" class="note" hidden>Google 연동판은 로컬 설정만 점검합니다. 실제 Google 로그인은 현장에서 별도로 확인하세요.</p>
<div role="tablist" aria-label="모의 수업 단계">
@TABS@
</div>
<section id="files" role="tabpanel" aria-labelledby="tab-files" tabindex="0">
<h2>두 파일을 같은 작업 폴더에 두세요</h2>
<p>원래 이름을 유지하고 서버 ZIP은 압축을 풀지 마세요. 서버 ZIP에는 비공개 채점 자료가 있어 학생에게 배포할 수 없습니다.</p>
<div class="pair">
<div class="card"><h3>점검 도구 <span class="blue" id="size"></span></h3>
<code id="tool"></code><small>SHA-256<span id="toolSum"></span></small></div>
<div class="card"><h3>서버 원본 <span class="dim">별도 제공</span></h3>
<code id="server"></code><small>SHA-256<span id="serverSum"></span></small></div></div>
<div class="tools"><a id="download" download>점검 도구 저장</a><a id="readme">안내서</a>
<a id="components">구성 명세</a><a id="checksums">도구 지문 목록</a></div>
<p>작업 폴더에서 터미널을 열고 두 파일의 SHA-256 지문을 계산하세요.</p>
@SUM@
<p class="note">미서명 파일입니다. 신뢰하는 별도 경로에서 받은 두 지문과 직접 비교하세요. 이 매체만으로는 발행자를 확인할 수 없습니다. 하나라도 다르면 실행하지 마세요.</p>
</section>
<section id="check" role="tabpanel" aria-labelledby="tab-check" tabindex="0" hidden>
<h2>지문이 모두 일치하면 순서대로 점검하세요</h2>
<p>첫 명령은 도구와 서버 ZIP의 버전, CPU, 설치판을 대조합니다. 서버와 Docker를 시작하지 않습니다.</p>
@VERIFY@
<ul>
<li><b>장비</b>　Ubuntu 24.04 일반 계정, /tmp 여유 8 GiB 이상. 관리자 계정, WSL, 컨테이너 안에서는 실행하지 마세요.</li>
<li><b>필수 도구</b>　Python 3.12와 venv, Node.js 24.15 이상 24.x 또는 26.x, npm, Git, Nginx</li>
<li><b>Docker</b>　로컬 Linux 엔진과 사용 권한이 필요합니다. 중지된 컨테이너까지 없는 전용 장비를 사용하세요.</li>
<li><b>빈 포트</b>　루프백 TCP 18080~18082, UDP 18082</li>
</ul>
@PREFLIGHT@
<p>사전 점검을 통과하면 복원 시험을 진행하세요. <strong>needs_grader</strong>가 나오면 다음 단계에서 이미지 설치를 선택할 수 있습니다. 다른 오류는 먼저 해결하세요.</p>
</section>
<section id="restore" role="tabpanel" aria-labelledby="tab-restore" tabindex="0" hidden>
<h2>새 설치에 수업을 복원하고 재제출을 확인하세요</h2>
<ol><li>모의 학생이 두 번 제출해 60점과 100점을 받습니다.</li>
<li>백업을 검증하고 기존 설치를 격리한 뒤 새 설치에 복원합니다. 복원 승인도 시험용입니다.</li>
<li>재제출 후 <strong>최신 60점</strong>과 <strong>이전 최고 100점</strong>이 각각 보이는지 점검합니다.</li></ol>
@RESTORE_INSTALL@
@REHEARSE@
<p>결과는 작업 폴더에 새로 만든 <code>rehearsal-…</code>에 저장합니다. 완료될 때까지 터미널을 열어 두세요.</p>
</section>
<section id="load" role="tabpanel" aria-labelledby="tab-load" tabindex="0" hidden>
<h2>실제 수업 전에 동시 제출을 점검하세요</h2>
<p>복원 시험을 마친 후 20명부터 시작하세요. 결과를 확인한 다음 40명으로 늘립니다. 두 시험을 동시에 실행하지 마세요.</p>
<fieldset><legend>모의 학생 수</legend><div class="row">
<label><input type="radio" name="students" id="twenty" value="20" checked>20명</label>
<label><input type="radio" name="students" value="40">40명</label></div></fieldset>
<p class="run" id="volume" role="status"></p>
@LOAD_INSTALL@
@CAPACITY@
<p>매번 <code id="loadDir"></code> 폴더를 새로 만듭니다. 루프백에서 측정하므로 실제 수업의 응답 시간은 별도로 확인하세요.</p>
</section>
<section id="result" role="tabpanel" aria-labelledby="tab-result" tabindex="0" hidden>
<h2>시험별로 결과 폴더를 다시 검사하세요</h2>
<fieldset><legend>검사할 결과</legend><div class="row">
<label><input type="radio" name="record" id="restoreRecord" value="restore" checked>복원 시험</label>
<label><input type="radio" name="record" value="20">20명</label>
<label><input type="radio" name="record" value="40">40명</label></div></fieldset>
<p class="run" id="target" role="status"></p>
<p>같은 작업 폴더에서 점검 도구와 결과 폴더만 사용합니다. 새 터미널이면 안내에 따라 따옴표 없이 결과 폴더의 전체 경로를 입력하세요.</p>
@RECHECK@
<p>종료값 0과 재검사 성공을 확인한 뒤 <strong>RESULT.html</strong>을 여세요. 보고서와 <code>receipt.json</code>, <code>verified.json</code>, <code>summary.json</code> 네 파일을 그대로 함께 보관하세요.</p>
<p class="note" id="review"></p>
<p>이 검사는 장비나 작성자의 신원을 인증하지 않습니다. 현장 브라우저와 IDE에서 교내망 접속, 기관 인증, 좌석 교체와 예정 과제의 동시 제출까지 확인하세요.</p>
</section>
<nav aria-label="단계 이동"><button id="back"></button><button id="reviewNow">복원 결과 확인</button>
<button class="primary" id="next"></button></nav>
</div>
</div>
</main>
<footer><details><summary>점검이 멈췄을 때</summary>
<p>종료값 1은 점검 실패, 2는 명령 형식 오류입니다. 파일명, 장비, Docker 권한과 포트를 확인하세요.
설치·복원에 실패하면 시험 프로세스와 임시 경로를 확인하고 새 결과 폴더로 다시 시도하세요.</p>
<p>임시 경로에는 시험 계정과 인증 정보가 남을 수 있습니다. 다른 사용자의 접근을 제한하고 기술 지원에는 오류 코드만 전달하세요.</p></details></footer>
"""

_SCRIPT = r"""
'use strict';
const catalog = @CATALOG@;
const byId = id => document.getElementById(id);
const tabs = Array.from(document.querySelectorAll('[role=tab]'));
const get = name => document.querySelector('input[name="' + name + '"]:checked')?.value;
const text = (id, value) => { byId(id).textContent = value; };
let step = 0, revision = 0;
function clearFeedback() {
  revision++;
  document.querySelectorAll('output').forEach(out => { out.textContent = ''; });
}
function draw() {
  clearFeedback();
  const cpu = get('cpu'), edition = get('edition'), students = get('students');
  byId('start').hidden = Boolean(cpu);
  byId('workflow').hidden = !cpu;
  if (!cpu) return;
  const entry = catalog[cpu];
  const [tool, toolSum] = entry.tool, [server, serverSum] = entry[edition];
  byId('google').hidden = edition !== 'google';
  text('size', '동봉 · ' + (entry.size / 1048576).toFixed(1) + ' MiB');
  text('tool', tool);
  text('server', server);
  text('toolSum', toolSum);
  text('serverSum', serverSum);
  byId('download').href = cpu + '/' + tool;
  byId('download').download = tool;
  byId('readme').href = cpu + '/README.md';
  byId('components').href = cpu + '/components.json';
  byId('checksums').href = cpu + '/SHA256SUMS';
  const base = 'python3.12 -ISB "' + tool + '"';
  const run = base + ' \\\n  --server "' + server + '" \\\n  ';
  text('sum', 'sha256sum "' + tool + '" \\\n  "' + server + '"');
  text('verify', run + '--verify-only');
  text('preflight', run + '--preflight');

  const variable = key => 'ag_' + (key === 'restore' ? 'restore' : 'class' + key) + '_' + cpu + '_' + edition;
  const prefix = key => (key === 'restore' ? 'rehearsal' : 'class-' + key) + '-' + cpu + '-' + edition + '-';
  function trial(key, permission) {
    const name = variable(key);
    const path = name + '="$PWD/' + prefix(key) + '$(date +%Y%m%d-%H%M%S)"';
    const mode = key === 'restore' ? '--rehearse "$' + name + '"' : '--capacity "$' + name + '" --students ' + key;
    return path + '\n' + run + mode + (byId(permission).checked ? ' --install-grader' : '');
  }
  text('rehearse', trial('restore', 'allowRestore'));
  text('capacity', trial(students, 'allowLoad'));
  text('volume', students + '명이 웹에서 Python 과제를 두 번씩 제출합니다. 채점 작업자 4명이 총 ' + (students * 2) + '건을 처리합니다.');
  text('loadDir', prefix(students) + '…');

  const key = get('record');
  text('target', '대상 폴더　' + prefix(key) + '…');
  text('recheck', [
    '(',
    '  folder="$' + '{' + variable(key) + ':-}"',
    '  if [ -z "$folder" ]; then',
    "    printf '%s' '결과 폴더 경로를 입력하세요. '",
    '    IFS= read -r folder || exit 1',
    '  fi',
    '  [ -n "$folder" ] || exit 1',
    '  ' + base + ' \\\n    --verify-result "$folder"',
    ')'
  ].join('\n'));
  text('review', key === 'restore'
    ? '재제출 후 최신 점수가 60점, 이전 최고점이 100점인지 확인하세요. 복원 거부 시험 7건도 모두 확인하세요.'
    : '접수부터 공개까지의 채점 대기 시간과 공개 후 첫 점수 응답까지의 조회 시간을 나눠 보세요. 첫 제출과 재제출의 P95(95%가 이 안에 완료)와 최대 시간을 수업 시간표와 비교하세요.');
}
function resetPermission() {
  byId('allowRestore').checked = byId('allowLoad').checked = false;
}
function go(index, focus = true) {
  resetPermission();
  if (index === 4 && (step === 2 || step === 3)) {
    const key = step === 2 ? 'restore' : get('students');
    document.querySelector('input[name="record"][value="' + key + '"]').checked = true;
  }
  step = index;
  tabs.forEach((tab, i) => {
    tab.tabIndex = i === step ? 0 : -1;
    tab.setAttribute('aria-selected', String(i === step));
    byId(tab.getAttribute('aria-controls')).hidden = i !== step;
  });
  byId('back').hidden = !step;
  byId('reviewNow').hidden = step !== 2;
  const label = i => tabs[i].lastElementChild.textContent;
  if (step) text('back', '이전 · ' + label(step - 1));
  text('next', step === 4 ? '처음으로' : '다음 · ' + label(step + 1));
  draw();
  if (focus) tabs[step].focus();
}
function init() {
  document.querySelectorAll('input').forEach(input => { input.checked = input.defaultChecked; });
  go(0, false);
  byId('guide').hidden = false;
}
document.querySelectorAll('input').forEach(input => input.addEventListener('change', () => {
  if (input.name === 'cpu' || input.name === 'edition') {
    byId('twenty').checked = byId('restoreRecord').checked = true;
    go(0, false);
  } else {
    if (input.name === 'students') resetPermission();
    draw();
  }
}));
tabs.forEach((tab, i) => {
  tab.addEventListener('click', () => { if (i !== step) go(i); });
  tab.addEventListener('keydown', event => {
    const next = {Home:0, End:4, ArrowRight:(i + 1) % 5, ArrowLeft:(i + 4) % 5}[event.key];
    if (Number.isInteger(next)) {
      event.preventDefault();
      go(next);
    }
  });
});
byId('back').addEventListener('click', () => go(step - 1));
byId('next').addEventListener('click', () => go((step + 1) % tabs.length));
byId('reviewNow').addEventListener('click', () => go(4));
document.querySelectorAll('[data-copy]').forEach(button => button.addEventListener('click', async () => {
  clearFeedback();
  const source = byId(button.dataset.copy);
  const out = button.closest('.run').querySelector('output');
  const saved = revision;
  try {
    await navigator.clipboard.writeText(source.textContent);
    if (saved === revision) out.textContent = '복사했습니다. 터미널에서 내용을 확인한 뒤 실행하세요.';
  } catch {
    if (saved !== revision) return;
    const selection = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(source);
    selection.removeAllRanges();
    selection.addRange(range);
    out.textContent = '명령을 선택했습니다. Ctrl+C 또는 ⌘C로 복사하세요.';
  }
}));
window.addEventListener('pageshow', init);
init();
"""


def _body():
    steps = (("files", "파일"), ("check", "점검"), ("restore", "복원"), ("load", "동시 제출"), ("result", "결과"))
    tabs = "\n".join(
        f'<button role="tab" id="tab-{key}" aria-controls="{key}"><b>{i}</b> <span>{label}</span></button>'
        for i, (key, label) in enumerate(steps, 1)
    )
    body = _BODY.replace("@TABS@", tabs).replace("@RELEASE@", _RELEASE)
    for key, label in (("sum", "두 파일의 지문 계산"), ("verify", "파일과 설치판 확인"),
                       ("preflight", "장비 사전 점검"), ("rehearse", "복원 시험"),
                       ("capacity", "동시 제출 시험"), ("recheck", "결과 재검사")):
        row = (f'<div class="run"><div class="group"><h3>{label}</h3>'
               f'<button class="copy" data-copy="{key}" aria-label="{label} 명령 복사">명령 복사</button></div>'
               f'<pre id="{key}"></pre><output role="status"></output></div>')
        body = body.replace(f"@{key.upper()}@", row)
    for name, label in (("Restore", "복원"), ("Load", "동시 제출")):
        choice = (f'<label class="choice"><input type="checkbox" autocomplete="off" id="allow{name}">'
                  f'이번 {label} 시험에서 누락된 채점 이미지 설치 허용</label>'
                  '<p>needs_grader가 나왔고 설치 권한이 있을 때만 선택하세요. Docker의 containerd 이미지 저장소가 필요합니다. '
                  '기존 이미지는 덮어쓰지 않으며 설치한 이미지는 시험 후에도 남습니다.</p>')
        body = body.replace(f"@{name.upper()}_INSTALL@", choice)
    return body


def _hash(raw):
    return b64encode(sha256(raw.encode()).digest()).decode("ascii")


def render(reports, servers, *, classroom=False) -> bytes:
    """Build one offline page for both architectures without embedding release reports."""
    script = _SCRIPT.replace("@CATALOG@", _catalog(reports, servers, classroom=classroom))
    body = _body()
    release = _RELEASE
    if classroom:
        release = "R10.49.62"
        body = (body.replace(_RELEASE, release)
                .replace("수령한 서버 설치판", "수업 로그인 방식")
                .replace("서버 원본", "통합 설치 ZIP")
                .replace("서버 ZIP", "통합 설치 ZIP")
                .replace("이 안내서는 명령만 만듭니다. 복사한 명령은 장비의 터미널에서 직접 실행하세요.",
                         "설치 전에 시험하세요. 통합 설치 ZIP에 포함된 채점기를 사용합니다. "
                         "여기서 만든 명령은 시험 장비의 터미널에서 실행하세요.")
                .replace("결과는 작업 폴더에 새로 만든", "복원 시험을 통과하면 임시 설치 자료를 정리합니다. "
                         "결과는 작업 폴더에 새로 만든")
                .replace("이 검사는 장비나 작성자의 신원을 인증하지 않습니다.",
                         "이 검사는 장비나 작성자의 신원을 인증하지 않습니다. "
                         "시험을 중단했다면 전용 임시 폴더를 보존하고 오류 코드만 담당자에게 알려 주세요."))
    csp = ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
           f"script-src 'sha256-{_hash(script)}'; style-src 'sha256-{_hash(_STYLE)}'")
    return (
        '<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{csp}">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f'<title>모의 수업 준비 · Autograde {release}</title>\n<style>{_STYLE}</style></head>\n'
        f'<body>{body}<script>{script}</script></body></html>\n'
    ).encode()
