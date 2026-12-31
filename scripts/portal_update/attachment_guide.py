"""Self-contained operations guide for the reviewed school-to-transfer transition."""
import re

from .classwork_guide import JS, _action, snippet
from .deadlines_guide import _BACKUP, _DRILL, _SETUP
from .interruptions_guide import _STYLE_SHEET, _hash

REHEARSAL = "0598a012081f6c330e91f82cb64710e2378e194af6a4784d05361db84c4d0a93"
DIAGNOSTIC = "95278ca3732d09bd892a8a3ba3cd6dee17fb26be0b784da500f9a07a0d62c24d"
STYLE = _STYLE_SHEET + """
ol{padding-left:1.4em;color:var(--muted)}
h3:target{scroll-margin-top:16px}
#delivery+ol strong{color:var(--ink)}
#plan .pin{margin-bottom:6px}
button{min-height:44px}
@media(max-width:380px){.route b{font-size:.78rem}}
"""


def _pins(edition, new, pin, release, checker):
    installer = release.INSTALLERS[edition, 2]
    if not all(re.fullmatch("[a-f0-9]{64}", p) for p in (pin, installer, REHEARSAL)):
        raise ValueError("도구와 설치 ZIP의 지문을 확인하세요.")
    name = "표준판" if edition == "standard" else "Google 연동판"
    code = f'''umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
cache="$HOME/autograde-cache"
ready="$HOME/verified/classroom/ready"
tool="$media/Autograde-Portal-Maintenance-{new}/Autograde-Update-{new}.pyz"
zip="$media/Autograde-Portal-Review-{new}/candidate/portal/Autograde-Portal-{edition}.zip"
unset archive digest checked_archive checked_digest checked_root checked_zip
check_files() {{
  test -s "$root/deployment.json" && test -s "$root/installation.json" &&
  test "$({checker} "$tool" | cut -d ' ' -f 1)" = "{pin}" &&
  test "$({checker} "$zip" | cut -d ' ' -f 1)" = "{installer}"
}}
check_files && echo "경로와 지문 확인 완료 · {name}"'''
    return f'''<div class="{edition}"><h3>{name} · 새 서버 ZIP의 SHA-256</h3>
<code class="pin">{installer}</code>{snippet(name + " 경로와 지문 확인", code)}</div>'''


def _rehearse(checker, new):
    return f'''classroom_build() {{
  local trial="$media/Autograde-Build-Check-{new}.pyz"
  check_files &&
    test "$({checker} "$trial" | cut -d ' ' -f 1)" = "{REHEARSAL}" ||
    {{ echo "설치판과 빌드 연습 도구의 지문을 확인하세요." >&2; return 1; }}
  if test -d "$cache"; then
    python3.12 -ISB "$trial" --installer "$zip" --cache "$cache"
  else
    python3.12 -ISB "$trial" --installer "$zip" --cache "$cache" --from-kit "$ready/Portal-Offline.pyz"
  fi
}}
classroom_build'''


def _separate(checker, old, new, pin, release):
    inputs = "".join(_pins(ed, new, pin, release, checker) for ed in ("standard", "google"))
    prepare = f'''<p>정상 기동한 학교판 <code>{old}</code>에서만 바로 갱신합니다. 표준판과 Google 연동판은 각각 같은 판으로 진행하세요.
중간 검토판, 개발 서버와 스키마 28은 지원하지 않습니다.</p>
<p>설치 소유자 계정으로 <code>bash</code>를 열고 같은 창에서 진행합니다. 유지보수 ZIP만 풀어 두세요.
새 서버 ZIP은 기존 ZIP과 이름이 같습니다. 담당자에게 별도로 받은 지문과 대조하세요.</p>
<h3>갱신 도구의 SHA-256</h3><code class="pin">{pin}</code>
<p>설치 폴더 <code>root</code>, 전달 자료 <code>media</code>, 캐시 <code>cache</code>를 실제 경로로 바꾸세요.
캐시가 없다면 새 경로를 지정하고 <code>ready</code>에 기존 학교판의 같은 기종·설치판 수령 폴더를 넣으세요.</p>
<fieldset><legend>현재 설치판</legend><div class="choices">
<label><input type="radio" name="edition" id="standard" autocomplete="off" checked>표준판</label>
<label><input type="radio" name="edition" id="google" autocomplete="off">Google 연동판</label>
</div></fieldset>{inputs}
<p class="check">‘경로와 지문 확인 완료’와 선택한 설치판이 표시돼야 합니다. 판을 바꾸면 이 단계부터 다시 진행하세요.</p>'''
    build_note = f'별도 전달된 <code>Autograde-Build-Check-{new}.pyz</code>를 <code>media</code>에 두세요.'
    grading = f'''<p>별도 배포한 <code>Autograde-Grading-Check-29-v3.zip</code>의 SHA-256을 대조한 뒤 압축을 푸세요.</p>
<code class="pin">{DIAGNOSTIC}</code>
<p>점검기 폴더에서 <code>{checker} -c SHA256SUMS</code>를 확인한 뒤 <code>python3.12 -ISB check_grading.pyz --root "$root"</code>를 실행하세요.'''
    transfer = snippet("점검기 3판 폴더에서 전송 중단 집계", 'python3.12 -ISB check_transfers.py < "$root/logs/portal.log"')
    return prepare, build_note, grading, transfer


_SINGLE_STYLE = """
.steps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;padding:0;margin:14px 0;list-style:none}
.steps li{background:var(--paper);border:1px solid var(--line);border-radius:8px;margin:0;padding:12px 16px}
.steps strong{display:block;color:var(--link);margin-bottom:4px}
@media(max-width:820px){.steps{grid-template-columns:1fr;gap:6px}.steps li{padding:8px 12px}}
@media print{.steps{break-inside:avoid;grid-template-columns:1fr}}
"""


def _bundled(edition, checker, old, new, pin, release):
    label = {"standard": "표준판", "google": "Google 연동판"}[edition]
    folder = f"Autograde-Service-{new}-{edition}"
    installer = release.INSTALLERS[edition, 2]
    if not all(re.fullmatch("[a-f0-9]{64}", p) for p in (pin, installer, REHEARSAL)):
        raise ValueError("도구와 설치 ZIP의 지문을 확인하세요.")
    steps = f"""<ol class="steps">
<li><strong>1 · 한 번에 압축 풀기</strong>받은 묶음만 한 번 풀고 안쪽 서버 ZIP은 그대로 둡니다.</li>
<li><strong>2 · 설치판 확인</strong>기존 학교판 <code>{old}</code>의 {label} 전용입니다.</li>
<li><strong>3 · 파일 검사</strong><a href="#prepare">전체 파일 검사 명령</a>으로 경로와 SHA-256을 확인합니다.</li>
</ol>"""
    code = f"""umask 077
root="$HOME/autograde-server"
media="$HOME/{folder}"
cache="$HOME/autograde-cache"
ready="$HOME/verified/classroom/ready"
tool="$media/Autograde-Portal-Maintenance-{new}/Autograde-Update-{new}.pyz"
zip="$media/Autograde-Portal-Review-{new}/candidate/portal/Autograde-Portal-{edition}.zip"
unset archive digest checked_archive checked_digest checked_root checked_zip
check_files() {{
  test -s "$root/deployment.json" && test -s "$root/installation.json" &&
  test "$({checker} "$tool" | cut -d ' ' -f 1)" = "{pin}" &&
  test "$({checker} "$zip" | cut -d ' ' -f 1)" = "{installer}" &&
  (cd -- "$media" && {checker} -c SHA256SUMS >/dev/null) ||
    {{ echo "설치 경로와 묶음의 파일 지문을 다시 확인하세요." >&2; return 2; }}
}}
check_files && echo "전체 파일 검사 완료 · {label}" """
    prepare = f"""<p>담당자에게 따로 받은 SHA-256과 <code>{folder}.zip</code>의 지문을 먼저 대조하세요.
압축을 푼 폴더에 갱신 도구와 점검기 3판, 빌드 연습 도구, 새 서버 ZIP이 모두 들어 있습니다.
내부 파일을 따로 옮기거나 풀지 마세요.</p>
<p>정상 기동한 학교판 <code>{old}</code>과 같은 {label}에만 사용합니다. 설치판이 다르면 진행을 멈추세요.
중간 검토판, 개발 서버와 스키마 28은 지원하지 않습니다.</p>
<p>설치 소유자 계정으로 <code>bash</code>를 열고 같은 창을 유지하세요. 설치 폴더 <code>root</code>,
압축을 푼 폴더 <code>media</code>, 기존 캐시 <code>cache</code>를 실제 절대 경로로 바꾸세요.
캐시가 없으면 새 경로를 지정하고 <code>ready</code>에 기존 학교판의 같은 기종·설치판 수령 폴더를 지정하세요.</p>
{snippet("전체 파일 검사", code)}
<p class="check">‘전체 파일 검사 완료 · {label}’를 확인하세요. 오류가 있으면 서버를 유지하고 설치 경로와 묶음 원본을 확인하세요.</p>"""
    build_note = f'묶음의 <code>Autograde-Build-Check-{new}.pyz</code>로 빌드를 확인합니다.'
    command = 'check_files && python3.12 -ISB "$media/Autograde-Grading-Check-29-v3/'
    grading = snippet("채점 상태 집계", command + 'check_grading.pyz" --root "$root"') + "<p>"
    transfer = snippet("전송 중단 집계", command + 'check_transfers.py" < "$root/logs/portal.log"')
    return prepare, build_note, grading, transfer, steps, label


def page(*, mac: bool, pin: str, release, bundled_edition: str | None = None) -> bytes:
    old, new = (release.COMMITS[n][:12] for n in (1, 2))
    if (old, new) != ("3d1ca87cd4ba", "81c570880dc0"):
        raise ValueError("학교판과 연습 ZIP 전송 개선판의 전환 경로를 확인하세요.")
    platform, alternate, other, manager, checker = (
        ("Mac · Apple Silicon", "Ubuntu 안내", "START.html", "launchd", "shasum -a 256") if mac else
        ("Ubuntu 24.04 · AMD64 / ARM64", "Mac 안내", "Mac.html", "systemd", "sha256sum"))
    if bundled_edition is None:
        prepare, build_note, grading, transfer = _separate(checker, old, new, pin, release)
        style, steps, label = STYLE, "", ""
    else:
        if bundled_edition not in ("standard", "google"):
            raise ValueError("묶음의 설치판을 확인하세요.")
        prepare, build_note, grading, transfer, steps, label = _bundled(
            bundled_edition, checker, old, new, pin, release)
        style = STYLE + _SINGLE_STYLE
        label = " · " + label
    setup = _SETUP.replace('  python3.12 -ISB "$tool"',
                           '  check_files || { echo "경로와 지문을 다시 확인하세요." >&2; return 1; }\n'
                           '  python3.12 -ISB "$tool"')
    clear = "unset checked_archive checked_digest checked_root checked_zip\n"
    drill = (clear + _DRILL.rstrip() + ' &&\n  checked_archive="$archive" checked_digest="$digest"'
             ' checked_root="$root" checked_zip="$zip"')
    return f'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{_hash(style)}'; script-src 'sha256-{_hash(JS)}'; base-uri 'none'; form-action 'none'">
<title>연습 ZIP 전송 개선판으로 갱신 · {platform}{label} · Autograde</title>
<style>{style}</style></head>
<body id="top"><header><div><strong>Autograde</strong><a class="platform" href="{other}">{alternate} ↗</a></div></header>
<main><p id="result" class="screen" role="status"></p>
<div class="mark">{platform}{label} · 기관 평가용</div>
<h1>연습 ZIP 전송 개선판으로 갱신</h1>
<div class="route"><div><small>기존 학교판</small><b>{old}</b></div><span>→</span>
<div><small>새 프로그램</small><b>{new}</b></div><strong>SQLite 29 유지</strong></div>
{steps}<p>학생 포털에서 연습 ZIP을 받다가 끊기면 한 번 더 시도합니다. 관리자는 <a href="#delivery">웹 첨부파일 전송 현황</a>에서
중단 건수를 확인할 수 있습니다. 기존 제출물과 성적은 유지합니다.</p>
<p class="warning"><b>시험 장비에서 모의 수업으로 진행하세요.</b> 기관 운영 서버에는 적용하지 마세요.
전환 중 전원이 꺼졌다면 <a href="#recover">전환 복구</a>를, 채점이 멈췄다면 <a href="#grading">미해결 접수 점검</a>을 확인하세요.</p>
<div class="layout"><nav aria-label="작업 순서"><a href="#prepare">1. 파일 확인</a><a href="#plan">2. 빌드 연습과 계획</a>
<a href="#archive">3. 백업과 복원 연습</a><a href="#apply">4. 갱신 실행</a>
<a href="#verify">5. 기동과 전송 점검</a><a href="#rollback">이전 판 복귀</a><a href="#recover">전환 복구</a></nav>
<div><section id="prepare"><h2><span>01</span>설치판과 파일 확인</h2>
{prepare}</section>
<section id="plan"><h2><span>02</span>빌드 연습과 갱신 계획</h2>
<p>Python 3.12와 venv, Node.js 24.15 이상 24.x 또는 26.x, npm, Git, Nginx, Docker와 기존 채점 이미지가 필요합니다.
프로그램 두 판, 백업과 임시 빌드 공간을 확보하세요.</p>
<h3>서비스를 중지하기 전</h3>
<p>{build_note}
기존 캐시를 사용하거나 학교판 <code>Portal-Offline.pyz</code>에서 검증된 의존성으로 새 캐시를 준비합니다.
연습 도구가 기존 수업을 열거나 서버를 시작하지 않습니다.</p>
<small>빌드 연습 도구의 SHA-256</small><code class="pin">{REHEARSAL}</code>
{snippet("빌드 연습", _rehearse(checker, new))}
<p>결과의 <code>release</code>가 <code>{new}</code>인지, <code>edition</code>과 <code>target</code>이 맞는지 확인하세요.
<code>ok</code>, <code>web_verified</code>, <code>temporary_removed</code>가 모두 <code>true</code>일 때만 갱신을 진행합니다.
실패하면 <code>phase</code>와 안내를 확인하고 기존 서버와 캐시를 유지하세요.</p>
<h3 id="environment">오프라인 환경 설정</h3>
<p>복귀나 복구를 위해 새 창을 열었다면 1단계와 아래 환경 설정을 다시 실행하세요. 이때는 빌드 연습을 생략할 수 있습니다.</p>
{snippet("오프라인 환경 설정", setup)}
<p>이전 전환이 중단됐다면 <a href="#recover">전환 복구</a>로 이동하세요. 새 갱신은 아래 명령으로 조회하세요.</p>
{snippet("계획 조회", "classroom_update upgrade-plan")}
<p><code>upgrade-available</code>과 설치판을 확인한 뒤 진행합니다. 계획 조회만으로 DB 상태는 확인되지 않습니다.
<code>up-to-date</code>이면 <a href="#verify">기동 점검</a>으로 이동하세요.</p></section>
<section id="archive"><h2><span>03</span>접수 중지와 백업</h2>
<p>담당 교수자와 함께 마지막 접수 및 미해결 채점을 확인하세요. 학생의 저장과 제출이 끝나면 쓰기 요청을 닫고 대기·진행 중인 작업이 끝날 때까지 기다리세요.</p>
<p>자동 재시작을 중지하세요. {manager} 관리 환경에서는 등록한 인스턴스를 중지하고 <code>classroom_server status</code>로 확인합니다.
직접 시작한 서버만 아래 명령을 사용하세요.</p>
{snippet("직접 실행한 서버 중지", "classroom_server stop && classroom_server status")}
<h3>채점 중단 점검기 3판</h3>
{grading}
작업자 중단과 격리 실행 오류의 합계, 대기, 채점 중, 기타 실패를 각각 기록하세요. 종료값 1은 중단 또는 기타 실패를 뜻합니다. 2이면 집계 실패이므로 진행을 멈추세요.</p>
{snippet("별도 폴더로 백업", clear + _BACKUP)}
<p>응답의 <code>result.archive</code>와 <code>result.sha256</code>을 기록한 뒤 아래 명령의 입력란에 순서대로 넣으세요.</p>
{snippet("복원 연습과 원본 비교", drill)}
<p class="check"><code>offline_checks_passed=true</code>와 원본 비교 결과를 확인하세요. 복원 연습은
<code>restored=false</code>가 정상입니다. 내용이 바뀌면 새 백업부터 반복하세요.</p></section>
<section id="apply"><h2><span>04</span>프로그램 갱신</h2>
<p>서버 중지 상태에서 진행합니다. 복귀 중이면 <a href="#rollback">이전 판 복귀</a>로 이동하세요.</p>
{_action("upgrade", "갱신")}
<p><code>upgraded</code>, <code>backup_checks=2</code>, <code>started=false</code>를 확인합니다.
Nginx 설정은 유지됩니다. DB를 직접 편집하거나 수강 명단을 다시 가져오지 마세요.</p></section>
<section id="verify"><h2><span>05</span>기동과 전송 점검</h2>
<h3 id="counts">재시작 전 대조</h3>
<p>학생 접수는 닫아 두세요. 갱신·복귀 응답의 <code>grading_at_switch</code>에서 중단 <code>interrupted</code>,
대기 <code>waiting</code>, 진행 <code>running</code>, 기타 실패 <code>other_failures</code>를 확인합니다.
3단계 점검기로 전환 전후 수치를 대조하고, 현재 판에서 <a href="#archive">백업과 복원 연습</a>을 다시 하세요.</p>
<p class="check">집계 미확인이나 불일치가 있으면 재시작을 보류하세요. 전환 도구가 중단된 답안을 자동 재채점하지 않습니다.</p>
<p>{manager} 관리 환경은 등록한 인스턴스를 시작하고 <code>classroom_server status</code>와 <code>classroom_server check</code>만 실행하세요.</p>
{snippet("직접 서버 시작과 점검", "classroom_server start && classroom_server status && classroom_server check")}
<h3 id="delivery">연습 ZIP 한 건으로 확인</h3>
<ol><li><strong>개인 관리자</strong> 계정에서 <b>서버·실습실 운영 → 웹·IDE 요청 처리 → 웹 첨부파일 전송</b>을 열고 현재 세 수치를 기록합니다.</li>
<li><strong>시험 학생</strong> 계정으로 공개된 모의 과제의 연습 ZIP을 한 번 받으세요. 새 폴더에 압축을 풀고 실습 파일을 열어 보세요.</li>
<li><strong>관리자</strong> 화면에서 15초 뒤 또는 <b>현황 새로고침</b>으로 비교합니다.
다른 요청이나 재시도가 없으면 서버 쓰기 완료가 1건 늘고 전송 중단과 그중 시간 초과는 그대로여야 합니다.</li></ol>
<p>서버가 쓰기를 마쳐도 학생 기기의 저장 완료 여부는 알 수 없습니다. 재시도는 별도 건으로 집계하고 재시작하면 수치가 초기화됩니다.
두 번 끊겼을 때 표시되는 마지막 요청 ID와 발생 시각으로 <code>http_attachment_interrupted</code>를 확인하세요.
수령 코드와 로그인 정보는 전달하지 마세요.</p>
{transfer}
<p>전송 점검의 종료값 0은 중단 기록이 있는 경우입니다. 1이면 일치하는 기록이 없으므로 프록시와 실습실 연결을 확인하세요.
2이면 입력과 로그 위치를 확인하세요. 로그 원문은 외부에 보내지 마세요.</p>
<h3 id="grading">미해결 접수 점검</h3>
<p>관리자는 <b>서버·실습실 운영 → 수업별 채점 중단 확인</b>에서 분반을 대조하세요.
담당 교수자는 <b>수업 개요 → 중단된 채점 확인 → 답안·복구 확인</b>에서 원접수와 이후 제출을 확인합니다.
이전 작업 종료와 채점 환경 정상 동작을 확인한 뒤 <b>이 접수로 채점 복구</b>를 한 건만 요청하고 학생 화면에서 공개 결과를 확인하세요.</p>
<p class="check">학생 웹과 IDE에서 개인 마감과 이전 제출을 확인하세요. 보고서와 재제출 후 최신·최고점을 비교합니다.
최종 상태를 백업하고 복원 연습을 마친 뒤 다시 시작하세요.</p></section>
<section id="rollback"><h2>이전 판 복귀</h2>
<p class="warning">이 도구로 갱신한 직전 <code>{old}</code> 프로그램으로만 복귀합니다. 신규 설치나 빈 장비에 복원한 경우에는 복귀할 수 없습니다.
수업 기록은 유지되지만 이전 판에는 연습 ZIP 자동 재시도와 전송 집계, 수업별 채점 중단 집계, 보고서 백업 경고가 없습니다.</p>
<p>같은 도구와 <b>새 서버 ZIP</b>을 사용하세요. 1단계와 <a href="#environment">환경 설정</a>을 마치고 서버를 중지한 뒤 조회합니다.</p>
{snippet("복귀 계획 확인", "classroom_update rollback-plan")}
<p><code>rollback-available</code>이면 <a href="#archive">3단계</a>에서 현재 상태로 새 백업과 복원 연습을 마친 뒤 돌아오세요.</p>
{_action("rollback", "이전 판 복귀")}
<p><code>rolled-back</code>과 서버 중지를 확인하세요. 복귀한 판에서 새 백업과 복원 연습, <a href="#counts">건수 대조</a>를 마치고 기동하세요.
이전 판에서는 학생이 직접 ZIP 수신을 확인하고 담당 교수자가 수업에서 중단된 접수와 점수를 대조하세요.</p></section>
<section id="recover"><h2>전환 복구</h2>
<p>전환 중 중단됐다면 자동 재시작과 서버를 중지하세요. 같은 경로와 새 ZIP을 유지합니다.
새 창이면 1단계와 <a href="#environment">환경 설정</a>을 실행하세요.</p>
{snippet("전환 기록 확인 및 복구", "classroom_update recover-upgrade")}
<p><code>classroom_update upgrade-plan</code>으로 현재 판을 확인하세요.
<code>previous-restored</code>면 직전 프로그램으로 복귀했고 <code>switch-completed</code>면 전환을 마쳤습니다.
두 경우 모두 기동 전에 현 상태에서 새 백업과 복원 연습을 진행하세요.</p>
<p><code>no-pending-upgrade</code>는 처리할 전환 기록이 없다는 뜻입니다. 오류가 계속되면 DB와 설치 기록, 전환 기록, 백업을 보존하고 오류 코드만 전달하세요.</p>
<a class="back" href="#top">맨 위로 ↑</a></section></div></div>
</main><script>{JS}</script></body></html>'''.encode()
