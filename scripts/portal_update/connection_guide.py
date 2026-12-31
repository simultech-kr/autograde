"""Offline instructions for the two same-edition student connection update paths."""
import re

from scripts.portal_update.login_guide import _HEAD, _REHEARSE, _block
from scripts.portal_update.seat_guide import _BACKUP, _SETUP, _STYLE


_EXTRA = """
<style>
.review{margin-top:16px}
.review label{align-items:center;min-height:48px;font-weight:600}
.review input{margin:0}
.review label:has(:checked){background:var(--tint)}
.review p{font-size:.92em;margin:6px 0 10px}
.review:has(input:not(:checked)) pre{display:none}
#rollback h2,#recover h2{color:var(--amber)}
#verify ol{margin-bottom:0}
#verify li{padding-left:4px}
#verify li b{color:var(--ink)}
@media print{
  :root{--surface:white;--bg:white;--ink:#111;--accent:#111;--amber:#111;--edge:#888;--tint:white}
  .review:has(input:not(:checked)) pre{display:block}
  .review{break-inside:avoid}.review input,.review p{display:none}
}
</style>"""


def _confirmation(action, confirmation):
    # Nothing in this page executes commands or observes an actual installation.
    return f"""<div class="review">
<label><input type="checkbox" id="{action}-confirmed" autocomplete="off" aria-controls="{action}-command">
<span>{confirmation}</span></label>
<p>확인란을 선택하면 명령이 보입니다. 서버 작업은 터미널에서 직접 실행합니다.</p>
<div id="{action}-command">{_block(f'classroom_update {action} --backup "$archive" --backup-sha256 "$digest"')}</div>
</div>"""


def render(updater_sha256, release) -> str:
    previous, current = (release.COMMITS[n] for n in (1, 2))
    editions = (("standard", "표준판"), ("google", "Google 연동판"))
    old, new = previous[:12], current[:12]
    if ((old, new) != ("7b9bba1fb0d4", "6927bcf50145")
            or not all(re.fullmatch(r"[a-f0-9]{40}", v) for v in (previous, current))
            or not all(re.fullmatch(r"[a-f0-9]{64}", pin)
                       for pin in (updater_sha256, *(release.INSTALLERS[e, 2] for e, _ in editions)))):
        raise ValueError("검토판과 갱신 도구의 지문을 확인하세요.")

    def selection(edition, label):
        shell = f'''umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
tool="$media/Autograde-Portal-Update-{new}/Autograde-Update-{new}.pyz"
zip="$media/Autograde-Portal-Review-{new}/candidate/portal/Autograde-Portal-{edition}.zip"
shasum -a 256 "$tool" "$zip"'''
        return f"""<div class="{edition}" data-edition="{edition}">
{_block(shell)}
<small>갱신 도구 · SHA-256</small><code class="pin">{updater_sha256}</code>
<small>{label} ZIP · SHA-256</small><code class="pin">{release.INSTALLERS[edition, 2]}</code>
</div>"""

    return _HEAD.replace("@TITLE@", "수업 서버 갱신과 복귀") + _STYLE + _EXTRA + f"""
<body>
<header><div><b aria-hidden="true">A</b><strong>Autograde</strong><span>전산 담당자용 · Mac 검토판</span></div></header>
<main id="top">
<p class="eyebrow">기관 설치형 · Python 수업</p>
<h1>수업 서버 갱신과 복귀</h1>
<p>학생은 다른 자리에서 이전 IDE 연결을 끊을 수 있습니다. Google 연동판에서는 교수자가 포털에 로그인한 채 Classroom 조회를 종료할 수 있습니다.</p>
<section class="intro" aria-label="지원 버전">
<div><small>현재 설치</small><b>{old}</b></div><span aria-hidden="true">→</span>
<div><small>갱신 후</small><b>{new}</b></div><div><small>같은 서버에 보존</small><b>제출물 · 성적 · 수업 자료</b></div>
</section>
<nav aria-label="작업 순서">
<a href="#prepare">1. 설치판 선택</a><a href="#plan">2. 계획 확인</a>
<a href="#backup">3. 중지와 백업</a><a href="#apply">4. 갱신</a>
<a href="#proxy">5. 프록시 점검</a><a href="#verify">6. 수업 검증</a>
<a href="#rollback">직전 판 복귀</a><a href="#recover">중단 복구</a>
</nav>
<aside><b>승인 전 검토판입니다.</b> 별도 Mac 시험 장비에서 모의 수업으로 진행하세요.
기존 장비의 같은 설치판만 지원합니다. 파일럿 서버, 판 변경, 신규 설치와 장비 이전은 지원 범위에서 제외합니다.</aside>

<section id="prepare">
<h2>1. 현재 설치한 판을 선택하세요</h2>
<p>설치 소유자의 일반 계정으로 설치 폴더 밖에서 Bash를 여세요. <code>root</code>에는
<code>deployment.json</code>과 <code>installation.json</code>이 있는 기존 설치 폴더를,
<code>media</code>에는 새 검토판과 갱신 도구가 있는 상위 폴더를 지정합니다.
링크를 거치지 않는 실제 절대 경로를 쓰고 ZIP은 그대로 두세요.</p>
<fieldset><legend>설치판에 맞는 파일과 지문 보기</legend>
<div class="choices">
<label><input type="radio" name="edition" id="standard" checked><span><b>표준판</b><small>학번과 비밀번호로 로그인</small></span></label>
<label><input type="radio" name="edition" id="google"><span><b>Google 연동판</b><small>연동을 꺼 둔 기관도 포함</small></span></label>
</div></fieldset>
{''.join(selection(*row) for row in editions)}
<p>두 파일의 지문을 각각 별도 경로로 받은 값과 대조하세요. 다르면 실행을 중지합니다.
판을 바꾸면 경로 설정부터 다시 실행하고 계획과 백업도 다시 확인하세요.</p>
</section>
<section id="plan">
<h2>2. 서버를 변경하지 않고 계획을 확인하세요</h2>
<p>Python 3.12와 SQLite 3.37 이상, Node.js와 npm, 설치 의존성, Docker와 채점 이미지를 준비하세요.
시스템 Python과 임시 폴더, 전달 파일은 설치 폴더 밖에 두세요. 아래 명령은 같은 Bash 창에서 순서대로 실행합니다.</p>
{_block(_SETUP)}
<p class="gate"><b>진행 조건</b> · <code>upgrade-available</code>, <code>installed_version={old}</code>,
<code>requested_version={new}</code>과 선택한 판이 일치해야 합니다. 새 빌드, 복귀용 실행 환경, 백업과 복원 연습에 쓸 여유 공간을 확인하세요.</p>
<p><code>up-to-date</code>이면 갱신할 필요가 없습니다. 중단 기록이 있으면 <a href="#recover">중단 복구</a>를 따르세요.
계획 조회에서는 백업을 검사하지 않습니다.</p>
</section>
<section id="backup">
<h2>3. 수업을 중지하고 현재 자료를 백업하세요</h2>
<p>학생에게 작업을 저장하고 IDE와 브라우저를 종료하도록 안내하세요. 외부 쓰기와 신규 접수를 차단하고 대기 중인 채점까지 끝난 뒤 서버를 중지합니다.
설정, 인증서와 키, 기존 설치 원본을 별도로 보호하세요.</p>
{_block('classroom_server stop && classroom_server status')}
<h3 id="archive">백업과 복원 연습</h3>
<p><code>running=false</code>를 확인하세요. 매번 설치 폴더 밖의 새 비공개 경로에 백업합니다. 백업에는 학생 정보가 들어 있습니다.</p>
{_block(_BACKUP.strip())}
<p>출력의 <code>result.archive</code>와 <code>result.sha256</code>을 안전한 대장에 기록하세요.
방금 기록한 두 값을 아래 명령의 안내에 따라 입력합니다.</p>
{_block(_REHEARSE)}
<p class="gate"><b>진행 조건</b> · 현재 데이터와 비교한 복원 연습이 성공해야 합니다. 자료나 설정이 바뀌었다면 처음부터 다시 백업하세요.</p>
<p>다음 작업을 선택하세요. <a href="#apply">갱신 실행</a> · <a href="#rollback-action">복귀 실행</a> ·
<a href="#resume">전환 후 기동 점검</a></p>
</section>
<section id="apply">
<h2>4. 프로그램을 갱신하세요</h2>
<p>서버를 중지한 채 진행합니다. 어느 단계든 명령이 실패하면 다음 단계로 넘어가지 마세요.</p>
{_confirmation("upgrade", "서버 중지와 갱신 전 새 백업의 복원 연습을 확인했습니다.")}
<p class="gate"><b>완료 조건</b> · <code>upgraded</code>, <code>installed_version={new}</code>,
<code>backup_checks=2</code>, <code>data_restored=false</code>를 확인합니다. 아직 서버는 중지 상태입니다.</p>
<p><code>preservation</code>에서 제출 접수 건수와 보고서 버전을 대조합니다. 공통 자료는 <code>material_objects</code>,
학생별 자료는 <code>individual_material_files</code>, 시험지는 <code>exam_paper_files</code>로 확인합니다.
백업에 포함된 이전 버전도 집계하므로 파일 수와 학생 수가 다를 수 있습니다.</p>
</section>
<section id="proxy">
<h2>5. 기존 Nginx 연결을 점검하세요</h2>
<p>두 버전의 Nginx 예시는 동일합니다. 이 도구는 기존 설정을 변경하지 않습니다.
<code>$root/source/config/nginx-autograde-portal.conf.example</code>을 참고해 기관의 HTTPS 주소와 인증서를 유지하고,
학생 포털과 같은 출처에서 다음 요청이 Python 서버에 전달되는지 확인하세요.</p>
<div class="meter"><div><b>로그인 확인</b><span>수업 쿼리 문자열 유지</span></div><div><code>GET /student/api/session</code></div></div>
<div class="meter"><div><b>IDE 연결 확인과 해제</b><span>수업별 경로에서 POST 허용</span></div>
<div><code>POST /student/api/course/수업코드/ide-connection</code></div></div>
<div class="meter"><div><b>Google 인증 사용 기관</b><span>인증 시작과 같은 포털 프로세스로 전달</span></div>
<div><code>/auth/google/callback</code></div></div>
<p>학생별 응답의 캐시와 인증 정보 기록을 끄고 오류 응답이 로그인 HTML로 바뀌지 않게 하세요. 기존 설정을 예제로 덮어쓰지 마세요.</p>
</section>
<section id="verify">
<h2>6. 수업 데이터와 접속 상태를 검증하세요</h2>
<p>갱신·복귀·중단 복구 후에도 서버를 중지한 상태에서 <a href="#archive">현재 판의 새 백업과 복원 연습</a>을 완료하세요.</p>
<h3 id="resume">기동 점검</h3>
<p>기존 HTTPS 프록시를 유지하고 외부 접수를 막은 시험망에서 진행하세요.</p>
{_block('classroom_server start && classroom_server status && classroom_server check')}
<ol>
<li><b>서버와 교수자</b> · <code>internal</code>과 <code>https</code>의 모든 항목이 성공하면 교수자로 다시 로그인해 분반과 명단을 확인하세요.</li>
<li><b>과제와 성적</b> · 모의 학생의 답안과 보고서, 개인별 자료를 대조하세요. 갱신 후 재제출한 점수와 이전 최고점을 각각 확인합니다.</li>
<li><b>갱신판의 좌석 교대</b> · 학생이 다른 브라우저 프로필에서 다시 로그인하면 이전 화면에서 학번이 사라집니다.
기존 IDE 연결은 유지됩니다. 작업을 저장하고 분반을 확인한 뒤 <b>IDE 연결 관리 → 이 수업의 IDE 연결 해제</b>를 누르세요.
해당 수업의 모든 IDE에서 재인증을 요청하고 웹에는 제출물과 성적이 남아 있어야 합니다.</li>
<li><b>Google 연동을 사용한다면</b> · 갱신판에서 활성화한 기능만 확인합니다. 학생 Google 로그인과 교수자 Classroom 조회는 각각 설정합니다.
교수자가 <b>Classroom 조회 종료</b>를 눌러도 포털 로그인과 이미 가져온 명단은 유지됩니다.</li>
</ol>
<p>IDE 연결을 해제해도 로컬 파일이나 브라우저 로그인이 남을 수 있습니다. 각 화면에서 로그아웃하고 실습실의 파일 정리 정책을 확인하세요.</p>
</section>
<section id="rollback">
<h2>직전 판으로 복귀</h2>
<p>갱신 후 받은 제출물과 점수를 유지하면서 프로그램을 되돌립니다.
갱신 기록과 <code>releases</code>의 직전 실행 환경이 필요합니다. 같은 갱신 도구와 <b>{new} ZIP</b>을 사용하세요.
접수를 막고 채점 종료 후 서버를 중지합니다.</p>
{_block('classroom_server stop && classroom_server status')}
<p><code>running=false</code>를 확인합니다.</p>
{_block('classroom_update rollback-plan')}
<p><code>rollback-available</code>, <code>requested_version={old}</code>이면
<a href="#archive">현재 판의 새 백업과 복원 연습</a>을 마치세요. <b>갱신 전 백업은 재사용하지 마세요.</b></p>
<h3 id="rollback-action">복귀 실행</h3>
{_confirmation("rollback", "갱신 이후 제출물까지 포함한 새 백업의 복원 연습을 확인했습니다.")}
<p class="gate"><b>완료 조건</b> · <code>rolled-back</code>, <code>installed_version={old}</code>,
<code>backup_checks=2</code>, <code>data_restored=false</code>를 확인합니다.</p>
<p><a href="#verify">기동 전 백업과 시험</a>을 반복하세요. 직전 판에서는 학생이 직접 IDE 연결을 해제할 수 없습니다.
갱신 후 제출한 답안이 유지되고 이미 해제한 IDE 연결이 다시 유효해지지 않는지 확인합니다.</p>
</section>
<section id="recover">
<h2>전환 중단 복구</h2>
<p>중단 기록이 남은 경우에만 사용합니다. 이전 작업과 빌드가 종료됐는지 확인하고, 서버를 중지한 채 같은 도구와 새 ZIP으로 실행합니다.</p>
{_block('classroom_update recover-upgrade && classroom_update upgrade-plan')}
<p><code>previous-restored</code>이면 전환 시작 시점의 프로그램이 복구됐습니다.
<code>switch-completed</code>이면 확정된 변경을 유지합니다. <code>no-pending-upgrade</code>이면 중단 기록이 없습니다.</p>
<p>설치 버전을 확인한 뒤 <a href="#verify">기동 전 백업과 시험</a>으로 이동하세요. 실패하면 서버를 중지한 채 백업과 전환 기록을 보존합니다.
DB, 설정, 잠금 파일은 직접 변경하지 마세요.</p>
</section>
<a class="back" href="#top">처음으로 돌아가기 ↑</a>
</main></body></html>
"""
