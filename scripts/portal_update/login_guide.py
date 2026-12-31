"""Offline operator guide for one reviewed Python classroom update."""
from html import escape
import re

from scripts.portal_update import login_release


def _block(command):
    return '<pre><code>' + escape(command, quote=False) + '</code></pre>'


def render(updater_sha256: str) -> str:
    return render_update(
        updater_sha256, login_release,
        title="수업 서버 로그인 개선판 갱신",
        heading="수업 시작 시 로그인 혼잡 줄이기",
        summary="학생에게는 다시 로그인할 수 있을 때까지 남은 시간을 보여 줍니다. 운영 화면에서는 인증 대기와 시도 제한을 구분합니다.",
        apply_title="로그인 개선판 적용",
        verification="갱신판에서는 <b>서버·실습실 운영 → 웹·IDE 요청 처리 → 학생 포털 로그인</b>에서 학번 로그인 성공 건수가 늘었는지 확인합니다.",
        note="로그인 건수는 서버 시작 이후 누적한 요청 수입니다. 같은 학생의 재시도도 포함합니다. Google 로그인은 집계에서 제외합니다.",
    )


def render_update(updater_sha256, release, *, title, heading, summary, apply_title,
                  verification, note, handoff="", rollback_note=""):
    """Render a reviewed update guide. Rich text fragments belong to the release builder."""
    if not re.fullmatch(r"[0-9a-f]{64}", updater_sha256):
        raise ValueError("갱신 도구의 SHA-256을 확인하세요.")
    old, new = (release.COMMITS[n][:12] for n in (1, 2))
    kit = f"Autograde-Portal-Python-{new}"
    tool = f"Autograde-Update-{new}.pyz"
    handoff_link = '<a href="#grading">교수자 안내</a>' if handoff else ""
    interruption = "갱신 중단 복구" if handoff else "중단 복구"

    def selection(edition, label):
        pin = release.INSTALLERS[edition, 2]
        return f"""<div class="{edition}" data-edition="{edition}">
<p><b>{label}</b> · Autograde-Portal-{edition}.zip</p>
{_block(f'''umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
kit="$media/{kit}"
tool="$kit-Update/{tool}"
zip="$kit/Autograde-Portal-{edition}.zip"
shasum -a 256 "$tool" "$zip"''')}
<small>① 갱신 도구 · SHA-256</small><code class="pin">{updater_sha256}</code>
<small>② {label} ZIP · SHA-256</small><code class="pin">{pin}</code></div>"""

    head = _HEAD.replace("@TITLE@", escape(title))
    if handoff:
        head += """<style>
nav{display:grid;grid-template-columns:repeat(4,minmax(0,1fr))}
nav a,nav a:nth-child(n+4){justify-content:center;grid-column:span 1;text-align:center}
#grading ol{padding-left:1.5rem}#grading li::marker{font-weight:700}
@media(max-width:760px){nav{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media print{nav{display:none}}
</style>"""
    return head + f"""
<header><div><b aria-hidden="true">A</b><strong>Autograde</strong><span>전산 담당자용 · Python 수업 평가판</span></div></header>
<main id="top">
<p class="eyebrow">기존 서버 갱신 · 같은 장비</p>
<h1>{escape(heading)}</h1>
<p>{escape(summary)}</p>
<section class="intro" aria-label="지원하는 버전">
<div><small>현재 설치</small><b>{old}</b></div><span aria-hidden="true">→</span>
<div><small>갱신 후</small><b>{new}</b></div>
<div><small>유지하는 자료</small><b>수업 · 답안 · 점수</b></div></section>
<nav aria-label="작업 순서">
<a href="#prepare">1. 준비</a><a href="#plan">2. 계획</a><a href="#backup">3. 백업</a>
<a href="#apply">4. 갱신</a><a href="#verify">5. 점검</a>{handoff_link}
<a href="#rollback">직전 버전 복귀</a><a href="#recover">{interruption}</a></nav>
<aside><b>별도 시험 장비에서만 사용하세요.</b> 파일럿 실행 환경, 신규 설치, 장비 이전이나 설치판 변경에는 사용할 수 없습니다. 수업 중단 시간을 확보하고 강의실 접속을 다시 열기 전까지 외부 쓰기를 막으세요.</aside>

<section id="prepare"><h2>1. 현재 설치판과 파일 확인</h2>
<p>기존 설치 폴더에 <code>deployment.json</code>, <code>installation.json</code>, <code>source</code>, <code>.venv</code>가 모두 있어야 합니다. 원래 설치한 판을 선택하세요. 플러그인을 꺼도 설치판 종류는 같습니다.</p>
<fieldset><legend>설치판 선택</legend><div class="choices">
<label><input id="standard" type="radio" name="edition" checked><span><b>표준판</b><small>학번과 비밀번호로 로그인</small></span></label>
<label><input id="google" type="radio" name="edition"><span><b>Google 연동판</b><small>Google 연동 기능이 포함된 설치판</small></span></label>
</div></fieldset>
<p>새 설치 ZIP은 압축을 풀지 마세요. <code>{kit}</code>과 <code>{kit}-Update</code> 두 폴더를 같은 디렉터리에 두세요. 설치 소유자의 일반 계정으로 설치 폴더 밖에서 새 Bash를 열고 <code>root</code>와 <code>media</code>를 실제 절대 경로로 바꾸세요.</p>
{selection("standard", "표준판")}
{selection("google", "Google 연동판")}
<p>두 파일 모두 별도 경로로 받은 지문과 대조하세요. 다르면 중단하세요. 지문만으로 발행자는 확인할 수 없습니다. 설치판 선택을 바꿨다면 이 단계의 명령을 다시 실행하세요.</p>
</section>

<section id="plan"><h2>2. 변경 계획만 조회</h2>
<p>같은 Bash 창에서 실행하세요. Python 3.12와 SQLite 3.37 이상, Node.js와 npm, 설치 의존성, Docker와 채점 이미지가 필요합니다. 시스템 Python, 임시 폴더, 도구와 ZIP은 설치 폴더 밖에 있어야 합니다. 링크를 거치지 않는 경로를 사용하세요.</p>
{_block('''classroom_update() {
  python3.12 -ISB "$tool" --root "$root" --installer "$zip" "$@"
}
classroom_server() {
  python3.12 -B "$root/source/scripts/deploy/deploy.py" "$@" --profile "$root/deployment.json"
}
classroom_update upgrade-plan''')}
<p class="gate"><b>진행 조건</b> · <code>upgrade-available</code>, <code>installed_version={old}</code>, <code>requested_version={new}</code>과 선택한 판이 일치해야 합니다. 새 빌드, 직전 실행 환경과 백업·복원 연습에 쓸 여유 공간을 확인하세요.</p>
<p><code>up-to-date</code>이면 여기서 마칩니다. 중단 기록이 있으면 <a href="#recover">중단 복구</a>로 이동하세요. 계획 조회에서는 백업을 검사하지 않습니다.</p>
</section>

<section id="backup"><h2>3. 수업 중지와 새 백업</h2>
<p>신규 접수를 막고 대기·실행 중인 채점이 끝날 때까지 기다리세요. 설치 원본, 설정, 인증서와 키는 별도로 안전하게 보관하세요. 명령이 실패하면 다음 단계로 넘어가지 마세요.</p>
{_block('classroom_server stop && classroom_server status')}
<h3 id="archive">중지 상태에서 백업과 복원 연습</h3>
<p><code>running=false</code>인지 확인합니다. 설치 폴더 밖의 보호된 새 위치에 백업하세요.</p>
{_block('''vault=$(mktemp -d "$HOME/autograde-backup.XXXXXXXX") &&
  classroom_server backup --destination "$vault"''')}
<p>응답의 <code>result.archive</code>와 <code>result.sha256</code>을 별도 대장에 기록하세요. 방금 기록한 두 값을 아래 명령의 안내에 따라 입력합니다.</p>
{_block(_REHEARSE)}
<p class="gate"><b>진행 조건</b> · 복원 연습에 성공해야 합니다. 설정이나 자료가 바뀌었거나 다른 백업을 만들었다면 다시 백업하세요. 복귀를 준비 중이라면 <a href="#rollback">복귀 명령</a>으로 돌아가세요.</p>
</section>

<section id="apply"><h2>4. {escape(apply_title)}</h2>
<p>서비스가 멈춰 있고 방금 검증한 백업을 사용하는지 확인하세요.</p>
{_block('classroom_update upgrade --backup "$archive" --backup-sha256 "$digest"')}
<p class="gate"><b>완료 조건</b> · <code>upgraded</code>, <code>installed_version={new}</code>, <code>backup_checks=2</code>, <code>data_restored=false</code>를 모두 확인하세요. 백업은 변경 전후 자료를 대조하는 데 사용합니다. 서버는 아직 중지 상태입니다.</p>
</section>

<section id="verify"><h2>5. 수업을 다시 열기 전 점검</h2>
<p>지금 설치된 버전에서 <a href="#archive">새 백업과 복원 연습</a>을 한 번 더 마친 뒤 이곳으로 돌아오세요. 기존 프록시를 유지한 채 시험망에서 실행하세요.</p>
{_block('classroom_server start && classroom_server status && classroom_server check')}
<ul><li><code>internal</code>과 <code>https</code>의 모든 항목을 확인합니다. 오류가 있으면 접수를 열지 마세요.</li>
<li>모의 학생으로 로그인하고 기존 과제와 답안을 엽니다. 모의 과제에 재제출해 새 접수번호, 최신 점수와 이전 최고점을 대조합니다.</li>
<li>교수자 화면에서 제출 원본과 최신·최고점 내보내기를 대조합니다. {verification}</li></ul>
<p>{escape(note)}</p>
</section>{handoff}

<section id="rollback"><h2>직전 버전으로 복귀</h2>
<p>이번 도구로 갱신한 기록과 직전 실행 환경이 있어야 합니다. 프로그램만 되돌리며, 갱신 후 받은 제출물도 유지합니다. 같은 갱신 도구와 <b>{new} ZIP</b>을 계속 사용하세요.{escape(rollback_note)}</p>
<p>외부 쓰기를 막고 채점이 끝나면 서비스를 중지하세요. <code>running=false</code>를 확인한 뒤 계획을 조회합니다.</p>
{_block('classroom_server stop && classroom_server status')}
{_block('classroom_update rollback-plan')}
<p><code>rollback-available</code>과 <code>requested_version={old}</code>을 확인한 뒤 <a href="#archive">현재 판에서 새 백업과 복원 연습</a>을 수행하세요. <b>갱신 전에 받은 백업을 재사용하지 마세요.</b></p>
{_block('classroom_update rollback --backup "$archive" --backup-sha256 "$digest"')}
<p class="gate"><b>완료 조건</b> · <code>rolled-back</code>, <code>installed_version={old}</code>, <code>backup_checks=2</code>, <code>data_restored=false</code>를 확인하세요. <a href="#verify">5단계 점검</a>을 반복하고 갱신 후 제출한 답안도 확인합니다.</p>
</section>

<section id="recover"><h2>전환 도중 작업이 멈췄을 때</h2>
<p><b>중단 기록이 남았을 때만</b> 이전 갱신·복귀 명령과 하위 빌드가 모두 종료됐는지 확인합니다. 서버가 중지된 상태에서 같은 도구와 새 ZIP을 사용하세요.</p>
{_block('classroom_update recover-upgrade && classroom_update upgrade-plan')}
<ul><li><code>previous-restored</code> · 전환 시작 시점의 프로그램을 복구했습니다.</li>
<li><code>switch-completed</code> · 이미 확정한 변경을 유지합니다.</li>
<li><code>no-pending-upgrade</code> · 처리할 중단 기록이 없습니다.</li></ul>
<p>실제 설치 버전을 확인한 뒤 <a href="#verify">5단계 점검</a>을 마치세요. 설치판이 불명확하거나 복구가 실패하면 서비스 중지 상태를 유지하세요. 설정, 설치 기록, DB는 직접 바꾸지 말고 전환 기록과 백업, <code>releases</code>의 직전 실행 환경을 보존하세요.</p>
</section>
<a class="back" href="#top">처음으로 돌아가기 ↑</a>
</main></html>
"""


_REHEARSE = r'''read -r -p '백업 파일의 절대 경로  ' archive &&
  read -r -p '기록한 SHA-256  ' digest &&
  "$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore \
    "$archive" --sha256 "$digest" --compare-data-root "$root/data"'''


_HEAD = """<!doctype html>
<html lang="ko">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Autograde · @TITLE@</title>
<style>
*{box-sizing:border-box}
:root{--bg:#f3f6fa;--ink:#17243c;--surface:#fff;--muted:#405470;--accent:#204fa9;--edge:#ced9ea;--tint:#edf4ff;--warn:#fff4dc;--amber:#754009}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}
header{background:var(--surface);border-bottom:1px solid var(--edge)}
header div,main{width:min(944px,92%);margin:auto}
header div{display:flex;align-items:center;gap:10px;padding:14px 0}
header b{display:grid;place-items:center;background:#2454af;color:#fff;width:34px;min-width:34px;height:34px;border-radius:6px}
header strong{font-size:19px}
header span{margin-left:auto;color:var(--muted);font-size:14px;text-align:right}
h1,h2,h3,p{margin:0}
h1,h2,h3{line-height:1.38}
h1{font-size:clamp(25px,4vw,34px);letter-spacing:-.025em}
h2{font-size:22px}
h3{font-size:18px;margin-top:22px}
p,li{color:var(--muted);margin-top:10px}
small{display:block;font-size:14px;color:var(--muted)}
ul{padding-left:22px}
li::marker{color:var(--accent)}
a{color:var(--accent);font-weight:650;text-underline-offset:4px}
section{padding:clamp(16px,3vw,26px);background:var(--surface);border:1px solid var(--edge);border-radius:10px;margin:18px 0}
section:target,h3:target{outline:2px solid var(--accent);outline-offset:2px}
section,h3{scroll-margin:16px}
.eyebrow{font-weight:650;color:var(--accent);margin:26px 0 6px}
.intro{display:flex;align-items:center;justify-content:space-around;gap:10px;padding:16px}
.intro span{color:var(--accent)}
.intro b{font-size:17px}
nav{display:flex;flex-wrap:wrap;gap:6px}
nav a,.back{background:var(--surface);border:1px solid var(--edge);min-height:44px;display:flex;align-items:center;padding:8px 14px;border-radius:7px;text-decoration:none}
nav a:hover,.back:hover{background:var(--tint);text-decoration:underline}
.back{width:fit-content;margin-bottom:40px}
aside,.gate{border-left:4px solid;padding:12px 16px}
aside{background:var(--warn);color:var(--amber);margin:18px 0}
.gate{background:var(--tint);border-color:var(--accent)}
fieldset{padding:0;margin:18px 0;border:0;min-width:0}
legend{font-weight:700;padding:0;margin-bottom:8px}
.choices{display:grid;grid-template-columns:1fr 1fr;gap:10px}
label{display:flex;border:1px solid var(--edge);gap:10px;padding:12px;border-radius:7px;cursor:pointer}
label:has(:checked){background:var(--tint);border:2px solid var(--accent);padding:11px}
label:focus-within,a:focus-visible{outline:3px solid #ca730b;outline-offset:3px}
input{width:20px;height:20px;flex-shrink:0;accent-color:var(--accent)}
fieldset:has(#standard:checked)~.google,fieldset:has(#google:checked)~.standard{display:none}
code{font: .92em/1.6 ui-monospace,monospace;word-break:break-word}
pre,.pin{display:block;margin:8px 0 12px;padding:12px 14px;border-radius:6px;user-select:all}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#152744;color:white}
.pin{background:var(--bg);letter-spacing:.02em}
@media(max-width:640px){
header span{max-width:9em}.choices{grid-template-columns:1fr}
.intro{display:grid;grid-template-columns:1fr auto 1fr}
.intro b{font-size:14px}.intro div:last-child{grid-column:1/-1;border-top:1px solid var(--edge);padding-top:8px}
nav{display:grid;grid-template-columns:repeat(6,minmax(0,1fr))}nav a{grid-column:span 2;padding:7px;justify-content:center;text-align:center;font-size:14px}
nav a:nth-child(n+4){grid-column:span 3}
}
@media(prefers-color-scheme:dark){:root{--bg:#101b2c;--ink:#f3f6fc;--surface:#182841;--muted:#cfddf3;--accent:#a8cbff;--edge:#435772;--tint:#213d65;--warn:#3e321d;--amber:#ffda98}pre{background:#091320}}
@media print{body{background:white;color:#111;font-size:12px}header,nav,.back{display:none}pre,.pin{background:white;color:#111;padding:0;break-inside:avoid}h2,h3{break-after:avoid}}
</style>
"""
