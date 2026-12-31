"""Operator guide for the direct school-to-interruptions maintenance kit."""
from base64 import b64encode
from hashlib import sha256

from .classwork_guide import CSS, JS, _action, _pins, snippet
from .deadlines_guide import _BACKUP, _DRILL, _SETUP, _STYLE

_STYLE_SHEET = _STYLE + CSS + """
#verify ol{padding-left:1.4em;color:var(--muted)}
#verify li::marker{font-weight:700;color:var(--link)}
#verify .check strong,#archive .check strong{display:block}
@media print{#verify .check{break-inside:avoid}}
"""


def _hash(body):
    return b64encode(sha256(body.encode()).digest()).decode()


def page(*, mac: bool, pin: str, release) -> bytes:
    old, new = (release.COMMITS[n][:12] for n in (1, 2))
    if (old, new) != ("3d1ca87cd4ba", "e27cbae6b282"):
        raise ValueError("학교판과 채점 중단 확인판의 전환 경로를 확인하세요.")
    platform, alternate, other, manager = (
        ("Mac · Apple Silicon", "Ubuntu 안내", "START.html", "launchd") if mac else
        ("Ubuntu 24.04", "Mac 안내", "Mac.html", "systemd"))
    inputs = "".join(_pins(mac, ed, new, pin, release) for ed in ("standard", "google"))
    setup = _SETUP.replace('  python3.12 -ISB "$tool"',
                           '  check_files || { echo "경로와 지문을 다시 확인하세요." >&2; return 1; }\n'
                           '  python3.12 -ISB "$tool"')
    clear = "unset checked_archive checked_digest checked_root checked_zip\n"
    drill = (clear + _DRILL.rstrip() + ' &&\n  checked_archive="$archive" checked_digest="$digest"'
             ' checked_root="$root" checked_zip="$zip"')
    return f'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{_hash(_STYLE_SHEET)}'; script-src 'sha256-{_hash(JS)}'; base-uri 'none'; form-action 'none'">
<title>수업별 채점 중단 확인판으로 갱신 · {platform} · Autograde</title>
<style>{_STYLE_SHEET}</style></head>
<body id="top"><header><div><strong>Autograde</strong><a class="platform" href="{other}">{alternate} ↗</a></div></header>
<main><p id="result" class="screen" role="status"></p>
<div class="mark">{platform} · 기관 평가용</div>
<h1>수업별 채점 중단 확인판으로 갱신</h1>
<div class="route"><div><small>기존 학교판</small><b>{old}</b></div><span>→</span>
<div><small>새 프로그램</small><b>{new}</b></div><strong>SQLite 29 유지</strong></div>
<p>관리자가 채점이 멈춘 수업을 찾고 담당 교수자가 원래 접수로 복구할 수 있습니다.
수업 기록을 유지하면서 프로그램만 교체합니다.</p>
<p class="warning"><b>시험 장비에서 모의 수업으로 진행하세요.</b>
기관 운영 서버에는 적용하지 마세요. 작업 도중 전원이 꺼졌다면 <a href="#recover">전환 복구</a>부터 확인하세요.
학생 답안의 채점 문제는 <a href="#grading">미해결 접수 점검</a>에서 처리하세요.</p>
<div class="layout"><nav aria-label="작업 순서"><a href="#prepare">1. 파일 확인</a><a href="#plan">2. 계획 조회</a>
<a href="#archive">3. 백업과 연습</a><a href="#apply">4. 갱신 실행</a>
<a href="#verify">5. 기동 점검</a><a href="#rollback">이전 판 복귀</a><a href="#recover">전환 복구</a></nav>
<div><section id="prepare"><h2><span>01</span>설치판과 경로 확인</h2>
<p>정상 기동한 학교판 <code>{old}</code>에서만 바로 갱신합니다. 표준판과 Google 연동판은 각각 같은 판으로 갱신하세요.
중간 검토판, 개발 서버와 스키마 28은 지원하지 않습니다. 최근 스키마를 29로 변경했다면 먼저 기존 서버의 첫 기동과 수업 상태를 확인하세요.</p>
<p>설치 소유자 계정으로 <code>bash</code>를 열고 같은 창을 유지하세요.
설치 폴더 <code>root</code>, 전달 자료 <code>media</code>, 오프라인 캐시 <code>cache</code>를 실제 경로로 바꾸세요.</p>
<p>유지보수 ZIP만 풀고 새 서버 ZIP은 그대로 두세요. 이전 서버 ZIP과 이름이 같으니 담당자가 따로 전달한 지문과 대조하세요.</p>
<h3>갱신 도구 SHA-256</h3><code class="pin">{pin}</code>
<fieldset><legend>현재 설치판</legend><div class="choices">
<label><input type="radio" name="edition" id="standard" autocomplete="off" checked>표준판</label>
<label><input type="radio" name="edition" id="google" autocomplete="off">Google 연동판</label>
</div></fieldset>{inputs}
<p class="check">경로와 지문 확인 완료 문구를 확인하세요. 판을 바꾸면 처음부터 다시 진행합니다.</p>
<p>Python 3.12와 venv, Linux 컨테이너용 Docker, 기존 채점 이미지, Git, Nginx, Node.js 24.15 이상 24.x 또는 26.x와 npm을 준비하세요.
두 프로그램과 백업을 함께 보관할 공간과 기종별 오프라인 캐시가 필요합니다.</p></section>
<section id="plan"><h2><span>02</span>갱신 계획 확인</h2>
<p>복구나 복귀를 위해 새 Bash 창을 열었다면 반드시 1단계와 다음 환경 설정을 다시 실행하세요.</p>
{snippet("오프라인 환경 설정",setup)}
<p>이전 전환이 중단됐다면 <a href="#recover">전환 복구</a>로 이동하세요. 새 갱신은 계획부터 조회합니다.</p>
{snippet("계획 조회","classroom_update upgrade-plan")}
<p><code>upgrade-available</code>과 설치판을 확인하고 다음 단계로 진행하세요. 계획 조회만으로 DB 상태는 확인되지 않습니다.
<code>up-to-date</code>이면 반복 설치하지 말고 <a href="#verify">기동 점검</a>을 확인하세요.</p></section>
<section id="archive"><h2><span>03</span>접수 중지와 새 백업</h2>
<p>학생이 보고서와 코드를 저장하고 제출 결과를 받았는지 확인하세요. 쓰기 요청을 닫고 대기·채점 중인 작업이 끝날 때까지 기다리세요.</p>
<div class="check"><strong>미해결 접수를 먼저 확인하세요.</strong>
담당 교수자는 수업 개요 → 중단된 채점 확인에서 접수 시각과 건수를 기록하세요.
확인할 수 없는 접수는 0건으로 간주하지 마세요. 재제출을 요청하거나 임의로 0점을 부여하지 마세요.</div>
<p>자동 재시작을 중지하세요. {manager} 관리 환경에서는 등록한 인스턴스를 중지하고
<code>classroom_server status</code>로 확인하세요. 직접 시작한 서버만 아래 명령을 사용하세요.</p>
{snippet("직접 실행한 서버 중지","classroom_server stop && classroom_server status")}
<p>중지한 서버에서 별도 배포한 <b>채점 중단 점검기 2판</b>의 지문을 대조하고, 점검기 폴더에서
<code>python3.12 -ISB check_grading.pyz --root "$root"</code>를 실행하세요.
작업자 중단과 격리 실행 오류를 합한 건수, 채점 대기, 채점 중, 기타 실패를 각각 기록합니다.
종료값 1은 중단 또는 기타 실패가 있다는 뜻입니다. 종료값 2이면 점검을 완료하지 못했으므로 설치 경로와 권한부터 확인하세요.</p>
<p>설치 경로 밖에 새 백업을 만드세요. 이전 백업도 보존합니다.</p>
{snippet("별도 폴더로 백업",clear + _BACKUP)}
<p>응답의 <code>result.archive</code>와 <code>result.sha256</code>을 안전하게 기록한 뒤 입력란에 순서대로 넣으세요.</p>
{snippet("복원 연습과 원본 비교",drill)}
<p class="check"><code>offline_checks_passed=true</code>와 원본 비교 결과를 확인하세요. 복원 연습은
<code>restored=false</code>가 정상입니다. 데이터가 바뀌면 새 백업으로 반복하세요.</p></section>
<section id="apply"><h2><span>04</span>프로그램 갱신</h2>
<p>서버가 중지된 상태에서 실행하세요. 이전 프로그램으로 되돌리는 중이라면 <a href="#rollback">이전 판 복귀</a>로 이동하세요.</p>
{_action("upgrade","갱신")}
<p><code>upgraded</code>, <code>backup_checks=2</code>, <code>started=false</code>를 확인하세요.
Nginx 설정은 유지됩니다. DB를 직접 편집하거나 명단을 다시 가져오지 마세요.</p></section>
<section id="verify"><h2><span>05</span>기동과 수업 재개 판단</h2>
<p>학생 접수를 계속 닫아 두세요. 교체 직후에는 현재 판에서 <a href="#archive">새 백업과 복원 연습</a>을 먼저 반복하세요.
이전 백업에는 보고서 비교 기준이 없을 수 있습니다.</p>
<h3>재시작 전 점검</h3>
<p id="counts">갱신·복귀 완료 응답의 <code>grading_at_switch</code>에서 중단 <code>interrupted</code>,
대기 <code>waiting</code>, 채점 중 <code>running</code>, 기타 실패 <code>other_failures</code>를 확인하세요.
3단계 점검기를 다시 실행하고 전환 전·후 수치와 대조합니다. 종료값 0이어도 대기·진행 건수는 확인해야 합니다.</p>
<ul><li>수치가 다르거나 점검이 실패하면 재시작을 보류하세요. 설치 경로·권한·원본·백업을 확인하세요.</li>
<li>기존 중단 내역이 그대로라면 학생 접수를 닫은 상태에서 기동 후 검토하세요. 갱신 도구가 답안을 자동으로 재채점하지 않습니다.</li></ul>
<p>{manager} 관리 환경은 등록한 인스턴스를 시작하고 상태와 점검만 실행하세요. 직접 시작하는 서버는 아래 명령을 사용하세요.</p>
{snippet("직접 서버 시작과 점검","classroom_server start && classroom_server status && classroom_server check")}
<h3 id="grading">미해결 접수 점검</h3>
<ol><li>개인 관리자 계정에서 <b>서버·실습실 운영 → 수업별 채점 중단 확인</b>을 열고 기존 분반과 대조하세요.
대기·진행 중이던 건은 기동 후 상태가 바뀔 수 있습니다.
미해결 채점 중단과 24시간 처리 실패는 겹칠 수 있어 더하지 않습니다.</li>
<li>담당 교수자는 <b>수업 개요 → 중단된 채점 확인 → 답안·복구 확인</b>에서 원래 접수 시각과 이후 제출을 확인하세요.
이전 작업 종료와 채점 환경 정상 동작을 확인한 뒤 <b>이 접수로 채점 복구</b>를 한 건만 요청하세요.</li>
<li>목록에서 <b>다시 확인</b>을 누르고 학생 화면에서 같은 접수의 점수와 공개 상태를 확인하세요.
목록에서 사라진 건도 채점 대기 중일 수 있습니다.</li></ol>
<div class="check"><strong>수업을 다시 열기 전에</strong>집계 미확인이나 기록 불일치가 있으면 접수를 계속 닫아 두세요.
학생 웹과 IDE에서 개인 마감과 이전 답안을 확인하세요. 보고서만 바꿔 백업 경고를 확인하고 재제출 후 최신 점수와 이전 최고점을 비교하세요.
시험을 마치면 최종 상태를 백업하고 복원 연습 후 다시 시작하세요.</div></section>
<section id="rollback"><h2>이전 판 복귀</h2>
<p class="warning">이 도구로 갱신한 직전 <code>{old}</code> 프로그램으로만 복귀할 수 있습니다.
신규 설치나 빈 장비 복원에는 직전 프로그램이 없습니다. 수업 기록은 유지되지만 이전 판에서는 수업별 채점 중단 집계, 보관 전 추가 확인과 보고서 백업 경고가 제공되지 않습니다.</p>
<p>같은 도구와 <b>새 서버 ZIP</b>을 그대로 사용합니다. 1·2단계 환경을 준비하고 서버를 중지한 뒤 조회하세요.</p>
{snippet("복귀 계획 확인","classroom_update rollback-plan")}
<p><code>rollback-available</code>일 때만 <a href="#archive">3단계</a>에서 현재 상태의 새 백업과 복원 연습을 마치고 돌아오세요.</p>
{_action("rollback","이전 판 복귀")}
<p><code>rolled-back</code>과 서버 중지를 확인하세요. 복귀한 판으로 <a href="#archive">새 백업과 복원 연습</a>을 한 뒤
<a href="#counts">전환 전후 건수 대조</a>를 마치고 기동하세요.
중단된 채점은 담당 수업에서 확인하고 제출·개인 마감·보고서와 점수를 대조하세요.</p></section>
<section id="recover"><h2>전환 복구</h2>
<p>프로그램 전환이 중단됐다면 자동 재시작을 막고 서버 중지를 확인하세요. 같은 설치 경로와 새 ZIP을 사용합니다.
새 창이면 1단계와 2단계 환경 설정을 먼저 실행하세요.</p>
{snippet("전환 기록 확인 및 복구","classroom_update recover-upgrade")}
<p><code>classroom_update upgrade-plan</code>으로 현재 판을 다시 확인하세요.
<code>previous-restored</code>면 직전 프로그램으로 돌아갔습니다.
<code>switch-completed</code>면 전환을 마쳤습니다. 두 경우 모두 기동 전에 현재 판으로
<a href="#archive">새 백업과 복원 연습</a>을 진행하세요.</p>
<p><code>no-pending-upgrade</code>는 처리할 전환 기록이 없다는 뜻입니다.
오류가 계속되면 DB·설치 기록·전환 기록·백업을 보존하고 담당자에게 오류 코드만 전달하세요.</p>
<a class="back" href="#top">맨 위로 ↑</a></section></div></div>
</main><script>{JS}</script></body></html>'''.encode()
