"""Offline operator instructions for the reviewed one-way student deadline migration."""
from html import escape
import re


_STYLE = """
*{box-sizing:border-box}
:root{color-scheme:light dark;--bg:#f6f8fb;--paper:white;--ink:#152742;--muted:#415570;
--line:#d5dfeb;--link:#124fae;--soft:#edf4ff;--caution:#824107;--note:#fff3d6;--ok:#076457;--focus:#be580b}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 system-ui,sans-serif;
word-break:keep-all;overflow-wrap:anywhere}
header{background:var(--paper);border-bottom:1px solid var(--line)}
header div,main{width:min(1056px,92%);margin:auto}
header div{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 0}
header strong{font-size:20px;letter-spacing:-.03em}
a{color:var(--link);font-weight:650;text-underline-offset:4px}
nav a,.platform,.back{display:flex;align-items:center;min-height:44px;padding:8px 12px;font-size:.95rem}
nav a,.platform{text-decoration:none;border:1px solid transparent;border-radius:6px}
.platform{border-color:var(--line);text-align:center}
main{padding:30px 0}
p,ul,dl{margin:10px 0;color:var(--muted)}
ul{padding-left:1.3em}
li+li{margin-top:6px}
h1,h2,h3{margin:0;line-height:1.4;letter-spacing:-.035em;text-wrap:balance}
h1{font-size:clamp(1.55rem,4vw,2.1rem);margin:4px 0 14px}
h2{font-size:1.35rem}
h3{font-size:1.06rem;margin:20px 0 6px}
small{color:var(--muted);font-size:.9rem}
.mark,h2 span{color:var(--link);font-weight:700}
h2 span{font-variant-numeric:tabular-nums;margin-right:.55em}
.route{display:flex;align-items:center;gap:10px 18px;flex-wrap:wrap;padding:16px 20px}
.route small{display:block}
.route b{font:650 1rem/1.5 ui-monospace,monospace}
.route div:nth-child(3){color:var(--link)}
.route strong{margin-left:auto;color:var(--ok)}
.warning,.check{border-left:4px solid;padding:12px 16px;margin:14px 0}
.warning{color:var(--caution);background:var(--note)}
.check{color:var(--link);background:var(--soft)}
.route,section,nav{border:1px solid var(--line);background:var(--paper);border-radius:10px}
.layout{display:grid;grid-template-columns:190px minmax(0,1fr);gap:18px;align-items:start;margin-top:22px}
nav{position:sticky;top:14px;padding:8px;display:grid;gap:4px}
nav a:last-child{color:var(--caution);background:var(--note)}
nav a:hover,.platform:hover{background:var(--soft);text-decoration:underline}
section{padding:clamp(16px,3vw,28px);margin-bottom:18px;scroll-margin-top:16px}
section:target,h3:target{outline:2px solid var(--link);outline-offset:3px}
section>:last-child{margin-bottom:0}
fieldset{margin:18px 0 12px;padding:0;border:0;min-width:0}
legend{font-weight:700;padding:0;margin-bottom:6px}
.choices{display:grid;grid-template-columns:1fr 1fr;gap:8px}
label{display:flex;align-items:center;gap:10px;min-height:46px;padding:10px 12px;cursor:pointer;
border:1px solid var(--line);border-radius:7px}
input{width:20px;height:20px;margin:0;flex:none;accent-color:var(--link)}
label:has(:checked){color:var(--link);background:var(--soft);border-color:var(--link)}
a:focus-visible,label:focus-within{outline:3px solid var(--focus);outline-offset:2px}
fieldset:has(#standard:checked)~.google,fieldset:has(#google:checked)~.standard{display:none}
#upgrade-command{display:none}
.review:has(#upgrade-confirmed:checked) #upgrade-command{display:block}
code{font:.93em/1.6 ui-monospace,monospace;word-break:break-word}
pre,.pin{padding:12px 14px;border-radius:6px;user-select:all;display:block;margin:7px 0 14px}
pre{font-size:.95rem;white-space:pre-wrap;background:#10233f;color:#f5f9ff}
.pin{background:var(--bg);font-size:.86rem}
dt{font-weight:700;color:var(--ink);margin-top:14px}
dd{margin:3px 0 6px}
@media(prefers-color-scheme:dark){
:root{--bg:#101a2b;--paper:#182741;--ink:#f3f7fe;--muted:#c9d8ee;--link:#a2c9ff;--line:#425570;
--soft:#1e3d68;--note:#403016;--caution:#ffda99;--ok:#85e7d7;--focus:#ffb864}
pre{background:#081426}}
@media(max-width:820px){
.layout{grid-template-columns:minmax(0,1fr);gap:12px;margin-top:12px}
nav{position:static;grid-template-columns:repeat(3,minmax(0,1fr));padding:4px;gap:2px}
nav a{justify-content:center;text-align:center;padding:6px;font-size:.88rem}}
@media(max-width:620px){
main{padding-top:18px}.route{display:grid;grid-template-columns:1fr auto 1fr;padding:12px;gap:8px}
.route strong{grid-column:1/-1;margin:0;border-top:1px solid var(--line);padding-top:8px}
.route b{font-size:.88rem}.choices{grid-template-columns:1fr}pre{font-size:.9rem}
nav{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media print{
*{background:white!important;color:#111!important;box-shadow:none!important}
header,nav,.back,fieldset,.review label,.review small{display:none}
main{width:100%;padding:0}.layout,#upgrade-command{display:block}
body{font-size:11pt}section{padding:0;border:0}h2,h3,dt{break-after:avoid}
pre,.pin,.check,.warning{break-inside:avoid;padding:6px;font-size:9pt}}
"""

_SETUP = r"""export PIP_CONFIG_FILE=/dev/null PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export PIP_FIND_LINKS="$(python3.12 -ISB -c 'from pathlib import Path
import sys
print(Path(sys.argv[1]).as_uri())' "$cache/wheels")"
export PIP_NO_CACHE_DIR=1
export npm_config_cache="$cache/npm" npm_config_offline=true
export npm_config_userconfig=/dev/null NEXT_TELEMETRY_DISABLED=1
classroom_update() {
  python3.12 -ISB "$tool" --root "$root" --installer "$zip" "$@"
}
classroom_server() {
  python3.12 -B "$root/source/scripts/deploy/deploy.py" "$@" --profile "$root/deployment.json"
}"""
_BACKUP = r"""unset archive digest
vault=$(mktemp -d "$HOME/autograde-backup.XXXXXXXX") &&
  classroom_server backup --destination "$vault" """
_DRILL = r"""read -r -p '백업 파일의 절대 경로  ' archive &&
  read -r -p '기록한 SHA-256  ' digest &&
  "$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore \
    "$archive" --sha256 "$digest" --compare-data-root "$root/data" """
_APPLY = 'classroom_update upgrade --backup "$archive" --backup-sha256 "$digest"'


def _code(text):
    return '<pre><code>' + escape(text.strip(), quote=False) + '</code></pre>'


def _input(mac, edition, pin, label, release):
    digest = release.INSTALLERS[edition, 2]
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("설치 ZIP의 SHA-256을 확인하세요.")
    name = "표준판" if edition == "standard" else "Google 연동판"
    sha = "shasum -a 256" if mac else "sha256sum"
    cpu = "uname -m" if mac else "dpkg --print-architecture"
    command = fr"""umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
cache="$HOME/autograde-cache"
tool="$media/Autograde-Portal-Maintenance-{label}/Autograde-Update-{label}.pyz"
zip="$media/Autograde-Portal-Review-{label}/candidate/portal/Autograde-Portal-{edition}.zip"
{sha} "$tool" "$zip" &&
  test -s "$root/deployment.json" && test -s "$root/installation.json" &&
  test -d "$cache/wheels" && test -d "$cache/npm/_cacache" &&
  printf '%s\n' '설치 기록과 캐시 경로 확인 완료'
{cpu}
python3.12 -ISB -c 'import ensurepip, sqlite3, venv, sys
print(sys.version, sqlite3.sqlite_version, ensurepip.version())'
node --version && npm --version && git --version && nginx -v
docker version && docker image ls --digests
df -h "$root" "$HOME" "${{TMPDIR:-/tmp}}" """
    return f"""<div class="{edition}" data-edition="{edition}">
<h3>{name} 경로와 사전 점검</h3>{_code(command)}
<small>갱신 도구 · SHA-256</small><code class="pin">{pin}</code>
<small>{name} ZIP · SHA-256</small><code class="pin">{digest}</code></div>"""


def page(*, mac: bool, pin: str, release) -> bytes:
    old, new = (release.COMMITS[n][:12] for n in (1, 2))
    if (old, new) != ("3405e7cc80d5", "3d1ca87cd4ba") or not re.fullmatch(r"[a-f0-9]{64}", pin):
        raise ValueError("학생별 마감 갱신 도구의 출발판과 대상판, SHA-256을 확인하세요.")
    platform = "Apple Silicon Mac" if mac else "Ubuntu 24.04"
    other = "START.html" if mac else "Mac.html"
    alternate = "Ubuntu 안내" if mac else "Mac 안내"
    manager = "launchd" if mac else "systemd"
    inputs = "".join(_input(mac, ed, pin, new, release) for ed in ("standard", "google"))
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Autograde · {platform} · 학생별 마감 서버 갱신</title>
<style>{_STYLE}</style></head>
<body id="top"><header><div><strong>Autograde</strong><a class="platform" href="{other}">{alternate} ↗</a></div></header>
<main><div class="mark">{platform} 검토판 · 운영 출하 보류</div>
<h1>학생별 마감 기능으로 수업 서버 갱신</h1>
<div class="route"><div><small>현재 서버</small><b>{old}</b></div><span aria-hidden="true">→</span>
<div><small>새 프로그램</small><b>{new}</b></div><strong>SQLite 28 → 29 · 단방향</strong></div>
<p class="warning"><b>첫 기동 때 수업 DB가 바뀝니다.</b> 이후에는 구판 프로그램만 다시 설치해 되돌릴 수 없습니다.
별도 시험 장비와 모의 수업에서 진행하세요. 한 단계라도 실패하면 다음 명령을 멈추고 <a href="#recover">중단 복구</a>를 확인하세요.</p>
<div class="layout"><nav aria-label="갱신 순서"><a href="#prepare">1. 준비</a><a href="#plan">2. 계획 확인</a>
<a href="#archive">3. 백업과 연습</a><a href="#apply">4. 갱신</a><a href="#verify">5. 첫 기동</a><a href="#recover">중단 복구</a></nav>
<div>
<section id="prepare"><h2><span>01</span>서버와 설치 파일 준비</h2>
<p>수업 서버를 설치한 일반 사용자로 터미널에서 <code>bash</code>를 열고 같은 창을 유지하세요.
기존 설치와 같은 판을 선택합니다. 새 서버 설치나 판 전환에는 이 도구를 사용할 수 없습니다.</p>
<ul><li><code>root</code>는 기존 서버 설치 폴더입니다. 예를 들어 <code>deployment.json</code>이
<code>/srv/autograde</code> 안에 있으면 <code>root="/srv/autograde"</code>로 바꾸세요.</li>
<li><code>media</code>에는 갱신 도구 폴더와 새 검토판 폴더를 함께 둡니다. 설치 ZIP은 압축을 풀지 마세요.</li>
<li><code>cache</code> 아래 <code>wheels/</code>에 CPU와 Python 버전에 맞는 승인된 패키지를,
<code>npm/_cacache/</code>에 잠금 파일에 맞는 캐시를 준비합니다. 경로는 모두 실제 절대 경로로 지정하세요.</li></ul>
<fieldset><legend>현재 설치판</legend><div class="choices">
<label><input type="radio" name="edition" value="standard" id="standard" autocomplete="off" checked>표준판</label>
<label><input type="radio" name="edition" value="google" id="google" autocomplete="off">Google 연동판</label>
</div></fieldset>{inputs}
<p class="check">두 지문을 별도 경로로 받은 값과 각각 대조하세요. 경로 확인 완료 문구가 있어도 지문이 다르면 중단하세요.
설치판을 바꿨다면 경로 설정부터 다시 실행합니다.</p>
<p>Python 3.12와 venv, SQLite 3.37 이상, 정식 Node.js 24.15.0 이상 24.x 또는 26.x,
npm, Git, Nginx, Linux Docker와 기존 설정의 채점 이미지를 확인하세요. 임시 폴더와 갱신 자료는 설치 폴더 밖에 둡니다.
빌드, 기존 실행 환경 보존, 백업과 복원 연습, DB 사본에 쓸 여유 공간을 확인하세요.</p></section>
<section id="plan"><h2><span>02</span>오프라인 환경과 계획 확인</h2>
<p>다음 블록은 이 Bash 창에서만 쓸 환경과 명령을 준비합니다. 중단 후 새 창을 열었다면 1단계와 이 블록을 다시 실행합니다.</p>
{_code(_SETUP)}
<p>계획만 조회합니다. 중단 복구 중이라면 이 조회를 건너뛰고 <a href="#recover">복구 단계</a>로 이동하세요.</p>
{_code('classroom_update upgrade-plan')}
<dl><dt>upgrade-available</dt><dd>설치판이 일치하고 현재 버전이 <code>{old}</code>, 요청 버전이 <code>{new}</code>일 때만 백업 단계로 진행합니다.</dd>
<dt>up-to-date</dt><dd>프로그램 버전만 일치합니다. DB가 아직 28일 수 있습니다. 갱신 명령을 반복하지 말고
갱신 전 백업과 작업 기록을 확인한 뒤 <a href="#verify">첫 기동과 검증</a>을 진행하세요.</dd></dl>
</section>
<section id="archive"><h2><span>03</span>접수를 닫고 백업 복원 연습</h2>
<p>설정, 인증서, 키와 원래 설치 자료를 별도로 보관합니다. 학생에게 저장과 종료를 안내하고
신규 접수와 외부 쓰기를 막습니다. 대기 중인 채점까지 마친 뒤 자동 재시작을 중지하세요.</p>
<p>{manager}로 관리하는 서버는 등록된 인스턴스만 중지하고 <code>classroom_server status</code>로 확인합니다.
직접 실행하는 서버에서는 다음 명령을 사용합니다.</p>
{_code('classroom_server stop && classroom_server status')}
<h3 id="snapshot">중지 상태에서 새 백업 만들기</h3>
<p><code>running=false</code>를 확인하세요. 매번 설치 폴더 밖의 새 비공개 폴더에 보관합니다. 백업에는 학생 정보가 들어 있습니다.</p>
{_code(_BACKUP)}
<p><code>result.archive</code>와 <code>result.sha256</code>을 안전한 대장에 기록합니다.
아래 명령을 실행한 뒤 두 값을 차례로 입력하세요.</p>{_code(_DRILL)}
<p class="check"><code>offline_checks_passed=true</code>와 제출 이력 대조 결과를 확인하세요.
연습은 임시 복사본에서 진행되므로 <code>restored=false</code>가 정상입니다. 자료나 설정이 바뀌면 새로 백업하고 다시 연습하세요.</p></section>
<section id="apply"><h2><span>04</span>프로그램 갱신</h2>
<p>3단계와 같은 Bash 창에서 진행합니다. 서버를 계속 중지한 상태로 유지하세요.</p>
<div class="review"><label><input type="checkbox" id="upgrade-confirmed" autocomplete="off" aria-controls="upgrade-command">
<span>현재 서버 중지와 최신 백업의 복원 연습을 확인했습니다.</span></label>
<small>선택하면 실행할 명령이 표시됩니다. 이 페이지에서는 서버를 변경하지 않습니다.</small>
<div id="upgrade-command">{_code(_APPLY)}</div></div>
<p><code>upgraded</code>와 <code>migration_rehearsal</code>의 28 → 29,
<code>verified=true</code>, <code>data_changed=false</code>를 확인하세요.
<code>preservation</code>의 제출 접수 건수와 보고서 버전 수도 대조합니다.</p>
<p class="warning"><b>이전 연습만 완료된 상태입니다.</b> DB 복제본에서 이전과 재시작을 검사했습니다.
원본 DB는 28이며 서버는 중지되어 있습니다. 갱신 전 백업을 그대로 보관하세요.</p></section>
<section id="verify"><h2><span>05</span>첫 기동과 검증</h2>
<p>학생 접수를 닫아 둔 채 새 서버를 처음 기동하면 원본 DB가 29로 이전됩니다.
{manager} 사용 시 등록된 인스턴스만 한 번 기동하고 <code>classroom_server status &amp;&amp; classroom_server check</code>를 실행하세요.
직접 실행하는 서버만 아래 명령을 사용하세요.</p>
{_code('classroom_server start && classroom_server status && classroom_server check')}
<ul><li>서버와 채점 작업자의 상태를 확인합니다. 기존 Nginx 설정은 유지됩니다. 실제 접속 주소에서 포털과 IDE를 확인하세요.</li>
<li>과제명, 이전 제출물, 최신 점수와 이전 최고점, 보고서 버전, 미공개 성적과 자료를 대조합니다.</li>
<li>모의 분반의 마감 있는 공개 과제에서 <b>학생별 마감 연장·이력</b>을 엽니다.
시험 학생 한 명에게만 추가 시간을 주고 두 학생의 포털과 IDE에서 각각의 마감을 확인합니다.
제출과 채점을 시험하고, 마감 후 공개 과제는 각자 마감 뒤에만 점수가 보이는지 확인하세요.</li></ul>
<p class="check">기존 기록과 시험 결과가 맞으면 서버를 다시 중지하고 <a href="#archive">새 백업과 복원 연습</a>을 반복합니다.
갱신 전 28 백업과 갱신 후 29 백업은 구분해 보관하세요. 두 번째 연습 후에는 갱신을 반복하지 말고
새 서버를 다시 기동해 점검한 뒤 시험 접수를 여세요.</p></section>
<section id="recover"><h2>전환이 중단되면</h2>
<p>다른 갱신 작업이 끝났는지 확인하세요. 서버와 자동 재시작은 계속 중지합니다.
같은 판과 같은 ZIP으로 <a href="#prepare">경로</a>와 <a href="#plan">명령</a>을 준비한 뒤 전환 기록이 남았을 때만 실행합니다.</p>
{_code('classroom_update recover-upgrade && classroom_update upgrade-plan')}
<dl><dt>previous-restored</dt><dd>전환 확정 전에 중단돼 이전 프로그램이 복구됐습니다. 기존 설치와 백업을 대조하고 원인을 해결한 뒤 계획부터 다시 확인하세요.</dd>
<dt>switch-completed</dt><dd>새 프로그램으로 전환이 확정됐습니다. 이전 프로그램을 덮어쓰지 말고 <a href="#verify">첫 기동과 검증</a>으로 진행합니다.</dd>
<dt>no-pending-upgrade</dt><dd>대기 중인 전환 기록이 없습니다. 조회된 프로그램과 실제 기동 상태를 확인하세요.</dd>
<dt>백업 불일치 또는 이전 연습 실패</dt><dd>마지막 백업과 기록, 저장 공간, 진행 중인 쓰기 작업을 확인합니다. 수업 DB, 잠금 파일과 전환 기록을 직접 고치거나 지우지 마세요.</dd></dl>
<p class="warning">첫 기동 뒤 문제가 생기면 접수와 쓰기를 중지하고 현재 자료를 보존하세요.
전환 기록 복구 명령은 DB를 되돌리지 않습니다. 이전 백업을 사용하면 이후 제출물이 누락될 수 있습니다.
별도 장비에서 백업을 복원해 대조하고 전산 담당자와 복구 범위를 결정하세요.</p></section>
<a class="back" href="#top">↑ 처음으로</a></div></div></main></body></html>
""".encode()
