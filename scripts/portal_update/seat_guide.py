"""Offline operator instructions for the shared-seat update, in Korean."""
import re

from scripts.portal_update.login_guide import _HEAD, _REHEARSE, _block

_STYLE = """
<style>
:root{--bg:#f5f7fa;--edge:#d9e0eb;--tint:#eaf2ff}
html{scroll-padding-top:12px}header div,main{max-width:920px}
header b{font:700 21px/1 ui-monospace,monospace;letter-spacing:-.1em}
.eyebrow{margin-top:32px;display:flex;gap:8px;align-items:center;font-size:.9rem}
.eyebrow::before{content:"";width:8px;height:8px;background:currentColor;border-radius:50%}
h1,h2,h3{letter-spacing:-.035em;text-wrap:balance}
.intro{display:grid;grid-template-columns:1fr auto 1fr 1.5fr;gap:16px 24px;align-items:center;padding:18px 24px}
.intro div:last-child{border-left:1px solid var(--edge);padding-left:24px}
.intro span{font-size:24px}.intro div:nth-child(3) b{color:var(--accent)}
.intro div:not(:last-child) b{font-family:ui-monospace,monospace}
nav{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
nav a,nav a:nth-child(n+4){grid-column:span 1;padding:8px;justify-content:center;text-align:center;font-size:15px}
nav a:nth-child(n+7){color:var(--amber);background:var(--warn)}
section{margin:16px 0}aside{font-size:15px;margin-bottom:24px}
section:target{outline-offset:1px}
.pin{font-size:14px;letter-spacing:0;word-break:break-all}
code{overflow-wrap:anywhere}pre{padding:15px;border-radius:8px}
pre:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
.meter{display:grid;grid-template-columns:1.4fr 1fr;gap:8px 16px;align-items:start;
  border-top:1px solid var(--edge);margin-top:14px;padding-top:14px}
.meter span{display:block;color:var(--muted);font-size:14px}
.meter b{font-size:15px}ol{padding-left:1.4em}li::marker{font-weight:bold}
@media(max-width:760px){
nav{grid-template-columns:repeat(2,minmax(0,1fr))}
.intro{grid-template-columns:1fr auto 1fr;padding:14px;gap:8px}
.intro div:last-child{grid-column:1/-1;border:0;border-top:1px solid var(--edge);padding:8px 0 0}
.intro b{font-size:14px}.intro span{font-size:18px}
.meter{grid-template-columns:1fr}.meter div:last-child{color:var(--accent)}
}
@media(max-width:375px){.intro b{font-size:13px}pre{padding:10px}header span{font-size:12px}}
@media(prefers-color-scheme:dark){:root{--bg:#101b2c;--edge:#40536d;--tint:#213b60}}
@media print{nav,aside + a,fieldset{display:none}body,p,li,small,.meter span,.intro div:nth-child(3) b{color:black}
section{border:0;padding:0}.choices,section:target{outline:none}aside,.gate,.meter,.pin,pre{break-inside:avoid;color:black}
[data-edition]{break-inside:avoid}.eyebrow,a,li::marker{color:black}pre{white-space:pre-wrap}}
</style>
"""


_SETUP = """classroom_update() {
  python3.12 -ISB "$tool" --root "$root" --installer "$zip" "$@"
}
classroom_server() {
  python3.12 -B "$root/source/scripts/deploy/deploy.py" "$@" --profile "$root/deployment.json"
}
classroom_update upgrade-plan"""
_BACKUP = """unset archive digest
vault=$(mktemp -d "$HOME/autograde-backup.XXXXXXXX") &&
  classroom_server backup --destination "$vault" """


def render(updater_sha256, release) -> str:
    """Bind displayed versions and file hashes to the exact same-edition tool."""
    previous, current = (release.COMMITS[n] for n in (1, 2))
    editions = (("standard", "표준판"), ("google", "Google 연동판"))
    if (not all(re.fullmatch(r"[a-f0-9]{40}", v) for v in (previous, current))
            or not all(re.fullmatch(r"[a-f0-9]{64}", pin)
                       for pin in [updater_sha256, *(release.INSTALLERS[e, 2] for e, _ in editions)])):
        raise ValueError("설치판과 갱신 도구의 지문을 확인하세요.")
    old, new = previous[:12], current[:12]

    def select(edition, label):
        setup = f'''umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
tool="$media/Autograde-Portal-Update-{new}/Autograde-Update-{new}.pyz"
zip="$media/Autograde-Portal-Review-{new}/candidate/portal/Autograde-Portal-{edition}.zip"
shasum -a 256 "$tool" "$zip"'''
        return f"""<div data-edition="{edition}" class="{edition}">
{_block(setup)}
<small>갱신 도구 · SHA-256</small><code class="pin">{updater_sha256}</code>
<small>{label} 설치 ZIP · SHA-256</small><code class="pin">{release.INSTALLERS[edition, 2]}</code>
</div>"""

    return _HEAD.replace("@TITLE@", "공용 실습실 서버 갱신") + _STYLE + f"""
<body>
<header><div><b aria-hidden="true">A</b><strong>Autograde</strong><span>전산 담당자용 · Mac 시험 설치</span></div></header>
<main id="top">
<p class="eyebrow">기관 설치형 · Python 수업</p>
<h1>공용 실습실 서버 갱신</h1>
<p>좌석을 바꿀 때 이전 학생의 점수와 자료를 가리고, 여러 학생이 동시에 로그아웃할 때 요청이 몰리는 문제를 줄입니다.</p>
<section class="intro" aria-label="갱신 대상"><div><small>현재 설치</small><b>{old}</b></div>
<span aria-hidden="true">→</span><div><small>갱신 후</small><b>{new}</b></div>
<div><small>같은 장비에 유지</small><b>수업 · 제출물 · 점수</b></div></section>
<nav aria-label="작업 순서"><a href="#prepare">1. 설치판 선택</a><a href="#plan">2. 계획 확인</a>
<a href="#backup">3. 중지와 백업</a><a href="#apply">4. 프로그램 갱신</a>
<a href="#proxy">5. Nginx 점검</a><a href="#verify">6. 좌석 교대 시험</a>
<a href="#rollback">직전 버전 복귀</a><a href="#recover">중단 복구</a></nav>
<aside><b>운영 승인 전 검토판입니다.</b> 별도의 Mac 시험망에서 모의 수업으로만 진행하세요.
기존 설치와 같은 판으로 갱신합니다. 파일럿 서버, 신규 설치, 장비 이전은 대상에서 제외됩니다.</aside>

<section id="prepare"><h2>1. 기존 설치판 선택</h2>
<p>설치 소유자 계정으로 설치 폴더 밖에서 Bash를 여세요. <code>root</code>에는 기존 <code>deployment.json</code>과
<code>installation.json</code>이 있는 폴더, <code>media</code>에는 전달받은 두 폴더의 공통 상위 경로를 지정합니다.
링크를 거치지 않는 실제 절대 경로를 사용하세요. 새 ZIP은 풀지 않습니다.</p>
<fieldset><legend>처음 설치한 판을 선택하세요</legend><div class="choices">
<label><input type="radio" id="standard" name="edition" checked><span><b>표준판</b><small>학번·비밀번호 로그인</small></span></label>
<label><input type="radio" id="google" name="edition"><span><b>Google 연동판</b><small>현재 연동을 꺼 둔 경우도 포함</small></span></label>
</div></fieldset>
{''.join(select(*item) for item in editions)}
<p>두 값 모두 별도 경로로 받은 지문과 대조하세요. 불일치하면 실행을 중지합니다. 판을 바꿨다면 위 명령을 다시 실행하세요.</p>
</section>
<section id="plan"><h2>2. 변경 없이 계획 확인</h2>
<p>같은 Bash 창을 유지합니다. Python 3.12, SQLite 3.37 이상, Node.js와 npm, 설치 의존성, Docker와 채점 이미지를 준비합니다.
시스템 Python, 임시 폴더와 전달 파일은 기존 설치 폴더 밖에 둡니다.</p>
{_block(_SETUP)}
<p class="gate"><b>진행 조건</b> · <code>upgrade-available</code>, 선택한 설치판,
<code>installed_version={old}</code>, <code>requested_version={new}</code>을 확인합니다.
새 빌드와 직전 실행 환경, 백업 및 복원 연습을 보관할 용량도 확보하세요.</p>
<p><code>up-to-date</code>이면 갱신을 건너뜁니다. 중단 기록이 있으면 <a href="#recover">중단 복구</a>로 이동하세요.</p>
</section>
<section id="backup"><h2>3. 서비스 중지와 새 백업</h2>
<p>학생이 작업을 저장한 뒤 로그아웃하고 웹과 IDE를 종료했는지 확인하세요. 이미 열린 이전 화면에는 새 보호 기능이 적용되지 않습니다.
신규 접수와 외부 쓰기를 막고 대기 중인 채점까지 끝나면 서비스를 중지하세요.
설치 원본, 설정, 인증서와 키는 별도로 보호하세요.</p>
{_block('classroom_server stop && classroom_server status')}
<h3 id="archive">백업과 복원 연습</h3>
<p><code>running=false</code>를 확인한 뒤 현재 판에서 매번 새 백업을 만드세요.
설치 폴더 밖의 비공개 경로를 사용합니다. 백업에는 학생 자료가 포함됩니다.</p>
{_block(_BACKUP.strip())}
<p>출력의 <code>result.archive</code>와 <code>result.sha256</code>을 안전한 대장에 따로 기록한 뒤 아래 명령의 안내에 따라 입력하세요.</p>
{_block(_REHEARSE)}
<p class="gate"><b>진행 조건</b> · 복원 연습이 성공해야 합니다. 수업 자료나 설정이 바뀌면 새로 백업합니다.
복귀 중이라면 <a href="#rollback-action">복귀 실행</a>으로, 전환을 마쳤다면 <a href="#resume">기동 점검</a>으로 돌아가세요.</p>
</section>
<section id="apply"><h2>4. 프로그램 갱신</h2>
<p>서비스를 중지한 상태에서 방금 검증한 백업으로 진행하세요. 명령이 실패하면 다음 단계로 넘어가지 마세요.</p>
{_block('classroom_update upgrade --backup "$archive" --backup-sha256 "$digest"')}
<p class="gate"><b>완료 조건</b> · <code>upgraded</code>, <code>installed_version={new}</code>,
<code>backup_checks=2</code>, <code>data_restored=false</code>가 표시됩니다. 서비스는 아직 중지 상태입니다.</p>
<p><code>preservation</code>에서 제출 접수 건수와 보고서 버전을 확인하세요.
<code>material_objects</code>는 공통 수업 자료의 객체 수입니다. 학생별 배포 파일은
<code>individual_material_files</code>, 시험지 파일은 <code>exam_paper_files</code>로 집계합니다.
백업에 남아 있는 이전 버전도 포함하므로 학생 수와 다를 수 있습니다.</p>
</section>
<section id="proxy"><h2>5. 실습실 Nginx 요청 한도 점검</h2>
<p><b>기존 Nginx 설정은 자동으로 바뀌지 않습니다.</b> 담당자가 기존 설정을 보관한 뒤 별도 사본에서
<code>$root/source/config/nginx-autograde-portal.conf.example</code>과 비교하세요.
기존 파일을 예제로 덮어쓰지 마세요. 기관의 주소·인증서·접근 범위를 유지합니다.</p>
<div class="meter"><div><b>GET · 로그인 확인</b><span><code>/student/api/session</code></span></div>
<div><code>portal_session</code><span>24r/s · burst 160</span></div></div>
<div class="meter"><div><b>GET · 수업 화면</b><span>학생 홈, 계정, 과제, 점수, 자료와 시험지</span></div>
<div><code>portal_pages</code><span>20r/s · burst 160</span></div></div>
<div class="meter"><div><b>POST · 로그아웃</b><span>학생·수업 화면과 <code>/student/api/logout</code>이 함께 사용</span></div>
<div><code>portal_logout</code><span>10r/s · burst 64</span></div></div>
<p>같은 IP를 사용하는 좌석에 적용됩니다. <code>http</code>의 영역 선언과 수업 웹 서버의 <code>location</code> 순서,
메서드 제한, 캐시·로그 비활성화를 함께 대조하세요. 로그인 시도 제한은 유지합니다.
담당자가 <code>nginx -t</code>로 적용 대상 구성을 검증한 뒤 시험망에만 반영하세요.</p>
</section>
<section id="verify"><h2>6. 수업과 좌석 교대 시험</h2>
<p>전환 후에도 중지 상태에서 <a href="#archive">새 백업과 복원 연습</a>을 마치세요.</p>
<h3 id="resume">기동 점검</h3>
<p>기관의 HTTPS 프록시가 기존 시험 주소로 서비스에 연결할 수 있는지 확인하고, 외부 접수를 막은 상태에서 진행합니다.</p>
{_block('classroom_server start && classroom_server status && classroom_server check')}
<ol><li><code>internal</code>과 <code>https</code>의 모든 항목이 성공해야 합니다. 오류가 있으면 외부 접수를 막은 채 원인을 확인하세요.</li>
<li>모의 학생 A의 기존 답안과 개인 자료를 엽니다. 재제출 후 새 접수번호, 이번 점수와 이전 최고점을 교수자 화면과 비교합니다.</li>
<li>갱신판에서 수업 탭에 점수와 자료를 열어 둔 뒤 학생 포털에서 로그아웃합니다.
기존 탭이 가려지고 다음 학생 B가 자기 자료만 볼 수 있어야 합니다.</li></ol>
<p>연결 오류로 가려진 화면은 로그아웃 완료를 보장하지 않습니다. 연결을 복구해 로그아웃을 확인하고 다운로드한 파일도 따로 정리하세요.</p>
</section>
<section id="rollback"><h2>직전 버전으로 복귀</h2>
<p>갱신 기록과 <code>releases</code>의 직전 실행 환경이 필요합니다. 새 제출물은 유지하고 프로그램을 되돌립니다.
같은 갱신 도구와 <b>{new} ZIP</b>을 사용하세요. 접수를 차단하고 채점 종료 후 중지합니다.</p>
{_block('classroom_server stop && classroom_server status')}
<p><code>running=false</code>를 확인합니다.</p>
{_block('classroom_update rollback-plan')}
<p><code>rollback-available</code>과 <code>requested_version={old}</code>을 확인한 뒤
<a href="#archive">현재 판의 새 백업과 복원 연습</a>을 진행하세요. <b>갱신 전 백업은 재사용하지 마세요.</b></p>
<h3 id="rollback-action">복귀 실행</h3>
{_block('classroom_update rollback --backup "$archive" --backup-sha256 "$digest"')}
<p class="gate"><b>완료 조건</b> · <code>rolled-back</code>, <code>installed_version={old}</code>,
<code>backup_checks=2</code>, <code>data_restored=false</code>를 확인하세요.</p>
<p>보관한 프록시 설정과 호환성을 검토하고 <a href="#verify">기동 전 백업과 시험</a>을 반복합니다.
갱신 후 제출한 답안도 확인하세요. 직전 판에는 새 좌석 보호 기능이 없으므로 실습실을 열지 마세요.</p>
</section>
<section id="recover"><h2>전환 중단 복구</h2>
<p>중단 기록이 남았을 때만 사용합니다. 이전 작업과 빌드가 모두 종료됐는지 확인하고, 서비스를 중지한 채 같은 도구와 새 ZIP으로 실행합니다.</p>
{_block('classroom_update recover-upgrade && classroom_update upgrade-plan')}
<p><code>previous-restored</code>이면 전환 시작 시점의 프로그램이 복구됐습니다.
<code>switch-completed</code>이면 확정된 변경을 유지합니다. <code>no-pending-upgrade</code>이면 중단 기록이 없습니다.</p>
<p>설치판을 확인하고 <a href="#verify">기동 전 백업과 시험</a>을 진행하세요.
복구 실패 시 서비스를 중지한 채 백업과 전환 기록을 보존합니다. DB, 설정, 잠금 파일을 직접 변경하지 마세요.</p>
</section>
<a class="back" href="#top">처음으로 돌아가기 ↑</a>
</main></body></html>
"""
