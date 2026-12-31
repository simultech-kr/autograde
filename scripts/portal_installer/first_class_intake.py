"""Offline, Korean-language intake and rehearsal guide for a first-class Ubuntu order."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import json


_CSS = """
:root{color-scheme:light dark;--body:#f5f7fa;--sheet:white;--ink:#1a2938;--muted:#536278;--line:#cbd5df;
--blue:#155aaf;--tint:#edf5ff;--warn:#8a400d;--focus:#00706b}
@media(prefers-color-scheme:dark){:root{--body:#111923;--sheet:#1a2431;--ink:#f1f5f9;--muted:#b9c8dc;
--line:#43556a;--blue:#90c6ff;--tint:#173654;--warn:#ffc88b;--focus:#64e6d5}}
*{box-sizing:border-box}
body{margin:0;background:var(--body);color:var(--ink);font:16px/1.6 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}
header{background:var(--sheet);border-bottom:1px solid var(--line)}
main,header>div{max-width:980px;margin:auto;padding:0 clamp(16px,4vw,40px)}
header>div,nav{display:flex;align-items:center;flex-wrap:wrap;gap:8px 22px}
header>div{justify-content:space-between;padding-block:13px}
header strong{font-weight:750;letter-spacing:-.04em;font-size:20px}
nav a{font-size:15px;padding:6px 0}
a{color:var(--blue);font-weight:650;text-underline-offset:4px}
a:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
h1,h2,h3{line-height:1.35;letter-spacing:-.035em;margin:0 0 12px}
h1{font-size:clamp(26px,4vw,36px)}h2{font-size:22px}h3{font-size:17px;margin-top:22px}
p{margin:10px 0}
.eyebrow,small{font-size:14px;color:var(--muted)}
.eyebrow{margin-top:32px;letter-spacing:.035em;font-weight:650}
section{background:var(--sheet);border:1px solid var(--line);border-radius:10px;padding:clamp(16px,3vw,28px);margin-top:20px;scroll-margin-top:12px}
h2 span{color:var(--blue);margin-right:12px;font-size:18px}
.warning{color:var(--warn);font-weight:650}
select{color:var(--ink);background:var(--sheet);border:1px solid var(--line);border-radius:6px;padding:10px;min-height:46px;width:100%;font:inherit}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:16px 0}
label{font-weight:600}label select{margin-top:6px;font-weight:400}
#choice{padding:16px;background:var(--tint);border-left:4px solid var(--blue);border-radius:4px}
#choice p{margin:4px 0}#filename{font-weight:700;color:var(--blue)}
summary{cursor:pointer;font-weight:650;padding:10px 0;color:var(--blue)}
code,pre{font:14px/1.65 ui-monospace,monospace}
pre{background:var(--body);padding:14px;border-radius:6px;white-space:pre-wrap;word-break:break-all;overflow-wrap:anywhere}
ul,ol{padding-left:1.35em;margin:10px 0}li+li{margin-top:8px}
.action{display:inline-block;padding:11px 18px;background:var(--blue);color:var(--sheet);border-radius:6px;text-decoration:none}
footer{padding:24px 0 42px;color:var(--muted)}
@media(max-width:620px){.pair{grid-template-columns:1fr}nav{gap:6px 16px}nav a{min-height:40px}header>div{gap:2px}pre{padding:10px}}
@media print{nav,footer{display:none}section{break-inside:avoid}body{background:white;color:black}details>pre{display:block}}
"""

COMMON_STYLE = """
@media screen{
header>div,main{width:min(100% - 32px,1000px);max-width:none;padding-inline:0}
header>div{min-height:64px;padding-block:6px;gap:0 18px}
header nav{width:auto;justify-content:flex-start;gap:0 18px}
header nav a{font-size:15px;line-height:24px;padding:10px 0}
header nav a[aria-current]{text-decoration-thickness:2px}
header strong,header b{font-size:20px}
pre{user-select:all}
}
.command-bar{display:flex;align-items:center;justify-content:flex-end;flex-wrap:wrap;
gap:4px 12px;margin:12px 0 0}
.command-bar button{font:inherit;min-height:42px;padding:6px 12px;color:var(--blue);
border:1px solid currentColor;background:transparent;font-weight:650;border-radius:6px;cursor:pointer}
.command-bar button:focus-visible{outline:3px solid var(--blue);outline-offset:2px}
.command-bar+pre{margin-top:5px}
@media print{.command-bar{display:none}}
"""

COPY = """
for(const code of document.querySelectorAll('pre')){
  const bar=document.createElement('div'), copy=document.createElement('button'), note=document.createElement('small');
  bar.className='command-bar'; note.setAttribute('role','status');
  copy.type='button'; copy.textContent='명령 복사';
  code.tabIndex=0;
  copy.addEventListener('click',async()=>{
    const current=code.textContent;
    if(!current)return;
    note.textContent='';
    try{
      await navigator.clipboard.writeText(current);
      if(code.textContent===current)note.textContent='복사했습니다.';
    }catch{
      if(code.textContent!==current)return;
      code.focus();
      const selection=getSelection(),range=document.createRange();
      range.selectNodeContents(code);selection.removeAllRanges();selection.addRange(range);
      note.textContent='선택한 명령을 Ctrl+C 또는 ⌘C로 복사하세요.';
    }
  });
  bar.append(note,copy);code.before(bar);
}
"""

_SCRIPT = """
const orders = @@ORDERS@@;
const byId = id => document.getElementById(id);
function selectOrder() {
    document.querySelectorAll('.command-bar small').forEach(el=>{el.textContent='';});
    const key = byId('edition').value + '-' + byId('cpu').value;
    const order = orders[key];
    byId('choice').hidden = !order;
    byId('pick').hidden = !!order;
    byId('installation').hidden = !order;
    byId('lesson').hidden = !order;
    byId('filename').textContent = order ? order.name : '';
    byId('filesize').textContent = order ? order.size.toLocaleString('ko-KR') + ' 바이트' : '';
    byId('digest').textContent = order ? order.sha256 : '';
    byId('identity').textContent = order ? order.identity : '';
    document.querySelectorAll('a[data-handover]').forEach(a => {
        a.href = 'handover.html' + (order ? '#' + key : '');
    });
    for (const [name, template] of Object.entries(@@COMMANDS@@)) {
        byId(name).textContent = order ? template.replaceAll('@@ARCHIVE@@',order.name).replaceAll('@@KEY@@',key) : '';
    }
    byId('google').hidden = !order || byId('edition').value !== 'google';
}
byId('cpu').addEventListener('change', selectOrder);
byId('edition').addEventListener('change', selectOrder);
const initial = new URLSearchParams(location.search).get('kit') || location.hash.slice(1);
if (Object.hasOwn(orders, initial)) {
    const [edition, cpu] = initial.split('-');
    byId('edition').value = edition;
    byId('cpu').value = cpu;
}
window.addEventListener('pageshow', selectOrder);
selectOrder();
"""

_BASE = r"""(
set -eu
umask 077
kit=$(pwd -P)
read -r -p '받은 세 파일의 폴더 절대 경로 > ' order
[[ "$order" == /* && -d "$order" ]]
read -r -p '별도로 확인한 공개키 지문 > ' fingerprint
"""

_COMMANDS = {
    "terminal": _BASE + r"""archive="$order/@@ARCHIVE@@"
python3.12 -ISB "$kit/Classroom.pyz" check --delivery "$order" \
  --expect @@KEY@@ --fingerprint "$fingerprint"
read -r -p '설치할 디스크의 기존 상위 폴더 절대 경로 > ' parent
[[ "$parent" == /* && -d "$parent" ]]
python3.12 -ISB "$kit/ubuntu_course_preflight.py" --archive "$archive" --disk-dir "$parent"
read -r -p '새 비공개 준비 폴더 절대 경로 > ' target
[[ "$target" == /* ]]
python3.12 -ISB "$kit/Classroom.pyz" prepare --delivery "$order" \
  --expect @@KEY@@ --fingerprint "$fingerprint" --output "$target"
)""",
    "standalone": _BASE + r"""archive="$order/@@ARCHIVE@@"
python3.12 -ISB "$kit/Verify.pyz" --audience institution \
  --signature "$order/delivery.json.sig" --public-key "$order/publisher.pub" \
  --fingerprint "$fingerprint" --artifact "$archive"
)""",
    "installed": _BASE + r"""read -r -p '설치 폴더 절대 경로 > ' root
record=$(mktemp -d "$HOME/autograde-check.XXXXXXXX")
python3.12 -ISB "$kit/Classroom.pyz" installed --delivery "$order" \
  --expect @@KEY@@ --fingerprint "$fingerprint" --directory "$root" --json > "$record/installed.json"
printf '%s\n' "$record/installed.json"
)""",
}

_PAGE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-@@CSSPIN@@'; script-src 'sha256-@@JSPIN@@'">
<title>수업 서버 인수 · Autograde @@RELEASE@@</title><style>@@CSS@@</style></head>
<body><header><div><strong>Autograde</strong><nav aria-label="설치 안내">
<a href="#prepare">장비 준비</a><a href="#accept">파일 수령</a><a href="#restore">복구 준비</a><a data-handover href="handover.html">현장 점검</a></nav></div></header>
<main>
<p class="eyebrow">기관 전산 담당자 · Ubuntu 24.04 · @@RELEASE@@</p>
<h1>첫 수업 서버 인수</h1>
<p>비어 있는 시험 서버에서 모의 학생 두 명으로 점검합니다. 기존 서버를 잃었다면 <a href="#restore">복구 안내</a>부터 확인하세요.</p>
<p class="warning">서명이 없는 검토용 ZIP으로 설치를 진행할 수 없습니다. 인수 시험을 마쳐도 실수업에는 기관의 별도 승인이 필요합니다.</p>
<noscript><p>브라우저의 JavaScript를 허용한 후 이 문서를 다시 열어 주세요. 설치 전에는 담당자에게 서명과 지문을 확인하세요.</p></noscript>
<section id="prepare"><h2><span>01</span>서버 환경 확인</h2>
<p>안내 도구 폴더에서 <code>sha256sum SHA256SUMS</code> 결과를 별도 경로로 받은 목록 지문과 대조하세요.
일치할 때만 <code>sha256sum --strict -c SHA256SUMS</code>를 실행합니다. 한 파일이라도 다르면 중단하세요.</p>
<p>설치 전용 일반 계정으로 대상 서버의 Bash에서 아래 명령을 실행하세요. 학생 PC의 CPU는 사용하지 않습니다.</p>
<pre>dpkg --print-architecture
python3.12 -ISB ubuntu_course_preflight.py</pre>
<p>필수 확인 항목과 권장 조치를 읽고 문제를 해결한 후 다시 점검하세요. 기존 서비스, 프록시와 DNS를 변경하지 않습니다.</p>
<details><summary>준비할 도구와 접근 권한</summary>
<p>Python 3.12와 venv, Git, Nginx, OpenSSL, Node.js 24.15 이상 24.x 또는 26.x 정식 버전, npm,
로컬 Docker 및 containerd, 서명 확인용 OpenSSH와 기관의 TLS 인증서를 준비합니다. 내부 포트 18080·18081·18082와 설치·백업 공간을 확인하세요.</p>
<p><strong>복구 준비</strong>는 설치 계정으로 시스템 D-Bus를 통해 <code>systemctl show</code>를 실행할 수 있는지 확인합니다.
실패하면 설치를 멈추고 담당자와 시스템 D-Bus 소켓과 조회 권한을 확인하세요. 모의 서비스를 만들거나 실행하지 않습니다.</p>
<p><strong>서버 식별 정보</strong>는 복원 시 원본과 교체 서버를 구분하는 데 쓰입니다. 점검기는 설치 계정의 읽기 권한과 파일 형식만 확인합니다.
실패하면 전산 담당자에게 점검 항목 이름을 알려 주세요. 식별값을 보내거나 다른 장비에서 복사하지 마세요.</p></details>
</section>
<section id="accept"><h2><span>02</span>받을 파일 선택</h2>
<div class="pair">
<label>서버 CPU<select id="cpu"><option value="">명령 결과 선택</option><option value="amd64">amd64 · Intel / AMD</option><option value="arm64">arm64 · ARM</option></select></label>
<label>로그인 방식<select id="edition"><option value="">사용할 설치판 선택</option><option value="standard">표준판 · 학번과 비밀번호</option><option value="google">Google 연동판 · Google 계정 또는 Classroom</option></select></label>
</div>
<p id="pick" role="status">두 항목을 선택하면 주문할 ZIP 이름과 검증 명령이 표시됩니다.</p>
<div id="choice" hidden aria-live="polite">
<p>별도 수령 폴더에 받을 세 파일</p>
<ol><li><code id="filename"></code><br><small id="filesize"></small></li>
<li><code>delivery.json.sig</code> · 배포 목록의 서명</li><li><code>publisher.pub</code> · 발행자 공개키</li></ol>
<small>설치 ZIP의 SHA-256</small><br><code id="digest"></code>
</div>
<div id="installation" hidden>
<p>발행자 공개키 지문은 파일과 다른 경로로 확인하세요. 비밀번호나 비밀키를 입력하지 마세요.</p>
<h3>서명과 서버 환경 대조 후 설치 파일 준비</h3>
<p>대상 서버의 안내 도구 폴더에서 실행합니다. 기존 설치 경로와 수령 폴더 밖에 아직 없는 새 준비 경로를 지정하세요.
서명, ZIP 또는 점검에 문제가 있으면 자동으로 중단됩니다.</p>
<pre id="terminal"></pre>
<p>준비가 끝나면 새 폴더에서 <code>sha256sum --strict -c SHA256SUMS</code>로 다섯 파일을 확인하세요. 원본 포털과 런타임 ZIP은 압축 상태로 둡니다.</p>
<details><summary>설치 파일을 풀지 않고 서명만 확인하기</summary>
<p><a href="VERIFY.html">오프라인 서명 확인</a>에서 수령한 파일명을 선택하거나 아래 명령을 사용하세요. 실제 준비 시 위의 서명과 환경 대조를 다시 진행합니다.</p>
<pre id="standalone"></pre></details>
</div></section>
<section id="lesson" hidden><h2><span>03</span>설치와 수업 점검</h2>
<p>신규 설치는 바깥 ZIP의 <strong>START.html → 서버 설치</strong>를 따릅니다. 설치 후 <code>setup-status</code>가
<code>create</code> 또는 <code>resume</code>이면 관리자 등록을 진행하고 <code>ready</code>에서만 기동하세요.
<code>restore-pending</code>이면 기동하지 말고 복구 안내를 따릅니다.</p>
<p>안내 도구 폴더로 돌아와 수령한 세 파일과 설치 코드를 대조하세요. 성공하면
<a data-handover href="handover.html">설치 기록 인수 점검표</a>에 별도 확인한 발행자 공개키 지문을 입력한 후 마지막 줄에 표시된 <code>installed.json</code>을 선택하세요.</p>
<pre id="installed"></pre>
<details><summary>지원 요청용 설치 지문 확인</summary>
<p>예상 지문은 <strong><code id="identity"></code></strong>입니다. 이 값은 설치 기록을 식별하며 코드 전체 대조는 위 명령에서 진행합니다.</p>
<pre>read -r -p '설치 폴더 절대 경로 > ' root
python3.12 -ISB Autograde-Installation-Info.py --directory "$root"</pre></details>
<p id="google">모의 수업과 별도로 시험 계정으로 Google 로그인, Classroom 권한 승인과 철회를 확인하세요. 설치만으로 외부 연동이 완료되지 않습니다.</p>
<p>관리자 MFA를 등록하고 교수자 홈에서 <strong>모의 수업 준비 → 모두 받기</strong>로 시험 자료를 받습니다. 실명과 실제 학생 자료는 사용하지 마세요.</p>
</section>
<section id="restore"><h2><span>04</span>원본을 잃기 전 복구 연습</h2>
<p><a href="recovery/README.md">비상 복구 절차</a>를 엽니다. 안내 도구의 <code>recovery</code> 폴더에
<code>Autograde-Recovery-@@RELEASE@@.pyz</code>와 <code>Autograde-Restore-Setup-@@RELEASE@@.pyz</code>가 있습니다.</p>
<details><summary>복구 도구 목록 지문</summary><code>@@RECOVERY@@</code>
<p>기관이 별도로 확인한 복구 도구 목록 지문과도 비교하세요. 수령한 안내서에 적힌 값만으로 발행자를 확인할 수 없습니다.</p></details>
<ol><li>원본 A가 정상일 때 신규 쓰기를 중지하고 서버를 정지합니다. 바깥 ZIP의 운영 도구로 백업과 원본 확인을 마친 후 <strong>비상 복구 절차 1단계</strong>의 <code>reserve</code>를 진행하세요.</li>
<li>같은 세대의 <code>archive.tar.gz</code>, <code>source.json</code>, <code>closure.json</code>, <code>reserve.json</code>을 A와 분리한 암호화 저장소에 보관합니다. 지문과 백업 번호는 접근 권한을 분리한 대장에 기록하세요.</li>
<li>교체 장비 B에서 복원 연습과 권한 검토를 진행합니다. A의 쓰기를 차단하고 검증을 마친 뒤 B만 비공개 시험하세요. 수업이 바뀌거나 개인정보가 파기되면 복구 세트와 대장을 갱신합니다.</li></ol>
<p class="warning">이미 원본을 잃었다면 백업만으로 시작하지 마세요. 최신 파기 이력과 별도 대장이 있으면 비상 복구 절차 2단계부터 진행하세요.</p>
</section>
<section><h2><span>05</span>인수 결과 대조</h2>
<p>설치 대조 기록과 일치하는 판을 선택해 모의 수업과 복구 결과를 확인합니다. 첫 학생은 재제출 후
<strong>최신 60점, 이전 최고 100점</strong>이어야 합니다. 두 번째 학생은 미제출이며 자기 점수와 자료만 보여야 합니다.</p>
<a class="action" data-handover href="handover.html">인수 점검표 열기 →</a></section>
<footer>Autograde · 기관 시험용 · 주문 서명과 운영 승인은 별도입니다.</footer>
</main><script>@@JS@@</script></body></html>
"""


def _pin(text):
    return b64encode(sha256(text.encode()).digest()).decode()


def render(rows, profile, recovery_pin):
    values = {ed + "-" + cpu: {"name": row["name"], "size": row["size"], "sha256": row["sha256"],
                             "identity": profile.manifests[ed][:16]}
              for (ed, cpu), row in rows.items()}
    script = _SCRIPT.replace("@@ORDERS@@", json.dumps(values, sort_keys=True)).replace(
        "@@COMMANDS@@", json.dumps(_COMMANDS))
    script += COPY
    style = _CSS + COMMON_STYLE
    return (_PAGE.replace("@@CSSPIN@@", _pin(style)).replace("@@JSPIN@@", _pin(script))
            .replace("@@RELEASE@@", escape(profile.release)).replace("@@RECOVERY@@", escape(recovery_pin))
            .replace("@@CSS@@", style).replace("@@JS@@", script)).encode()
