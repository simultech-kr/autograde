"""Offline upgrade, rollback and interrupted-switch instructions for the schema 29 trial."""
from base64 import b64encode
from hashlib import sha256
from html import escape
import re

from .deadlines_guide import _BACKUP, _DRILL, _SETUP, _STYLE, _code

CSS = """
.route strong{font-weight:650}
.row{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px}
section:has(.review){border-top:3px solid var(--link)}
#rollback{border-color:var(--caution)}
#rollback h2 span{color:var(--caution)}
button{border:1px solid var(--line);font:inherit;color:var(--link);background:var(--paper);
  padding:7px 12px;font-size:.9rem;border-radius:6px;cursor:pointer}
button:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
button:hover{background:var(--soft)}
.snippet{margin-top:12px}
.snippet .row small{font-weight:650}
#rollback-command{display:none}
.review:has(#rollback-confirmed:checked) #rollback-command{display:block}
.screen{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
@media(max-width:820px){nav{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media print{button,.back{display:none}#rollback-command{display:block}
body:has(#standard:checked) .google,body:has(#google:checked) .standard{display:none}}
"""

JS = """
"use strict";
function resetConfirmations(){
  for (const box of document.querySelectorAll('.review input')) box.checked=false;
}
window.addEventListener("pageshow",resetConfirmations);
for (const field of document.querySelectorAll('input[type=radio]')) {
  field.addEventListener('change',()=>{
    resetConfirmations();
    document.getElementById("result").textContent="설치판을 바꿨습니다. 경로와 지문부터 다시 확인하세요.";
  });
}
for (const parent of document.querySelectorAll('.snippet')){
  const code=parent.querySelector("code");
  const name=parent.querySelector("small").textContent;
  const button=document.createElement("button");
  button.type="button";
  button.textContent="명령 복사";
  button.setAttribute("aria-label",name+" 명령 복사");
  button.onclick=async()=>{
    try{
      await navigator.clipboard.writeText(code.textContent);
      button.textContent="복사 완료";
    }catch{
      const selection=window.getSelection(), range=document.createRange();
      range.selectNodeContents(code);
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent="선택됨 · 직접 복사";
    }
    document.getElementById("result").textContent=name+" · "+button.textContent;
    setTimeout(()=>{button.textContent="명령 복사";},3500);
  };
  parent.querySelector(".row").appendChild(button);
}
"""


def snippet(name, code):
    return ('<div class="snippet"><div class="row"><small>' + escape(name) +
            '</small></div>' + _code(code) + '</div>')


def _pins(mac, edition, label, pin, release):
    name = "표준판" if edition == "standard" else "Google 연동판"
    checker = "shasum -a 256" if mac else "sha256sum"
    installer = release.INSTALLERS[edition, 2]
    if not all(re.fullmatch("[a-f0-9]{64}", p) for p in (pin, installer)):
        raise ValueError("도구와 설치 파일의 지문을 확인하세요.")
    code = f'''umask 077
root="$HOME/autograde-server"
media="$HOME/Autograde"
cache="$HOME/autograde-cache"
tool="$media/Autograde-Portal-Maintenance-{label}/Autograde-Update-{label}.pyz"
zip="$media/Autograde-Portal-Review-{label}/candidate/portal/Autograde-Portal-{edition}.zip"
unset archive digest checked_archive checked_digest checked_root checked_zip
check_files() {{
  test -s "$root/deployment.json" && test -s "$root/installation.json" &&
  test -d "$cache/wheels" && test -d "$cache/npm/_cacache" &&
  test "$({checker} "$tool" | cut -d ' ' -f 1)" = "{pin}" &&
  test "$({checker} "$zip" | cut -d ' ' -f 1)" = "{installer}"
}}
check_files && echo "경로와 지문 확인 완료 · {name}"'''
    return f'''<div class="{edition}"><h3>{name} · 새 서버 ZIP</h3>
<code class="pin">{installer}</code>{snippet(name+" 경로와 지문 확인",code)}</div>'''


def _action(action, title):
    command = f'''if test -n "${{checked_archive:-}}" && test "$checked_archive" = "$archive" &&
  test "${{checked_digest:-}}" = "$digest" && test "$checked_root" = "$root" && test "$checked_zip" = "$zip"
then
  unset checked_archive checked_digest checked_root checked_zip
  classroom_update {action} --backup "$archive" --backup-sha256 "$digest"
else
  echo "3단계에서 이 설치판의 새 백업과 복원 연습을 먼저 진행하세요." >&2
  false
fi'''
    return f'''<div class="review"><label>
<input type="checkbox" id="{action}-confirmed" aria-controls="{action}-command" autocomplete="off">
<span>{title} 전, 서버 중지와 현재 설치본의 새 백업·복원 연습을 확인했습니다.</span></label>
<small>확인하면 실행 명령이 표시됩니다. 복사한 명령은 터미널에서 직접 실행해야 합니다.</small>
<div id="{action}-command">{snippet(title,command)}</div></div>'''


def page(*, mac: bool, pin: str, release) -> bytes:
    old, new = (release.COMMITS[n][:12] for n in (1, 2))
    if (old, new) != ("3d1ca87cd4ba", "7e38d1d20d87"):
        raise ValueError("설치판 전환 경로를 확인하세요.")
    platform, alternate, other, manager = (("Mac · Apple Silicon","Ubuntu 안내","START.html","launchd") if mac
        else ("Ubuntu 24.04","Mac 안내","Mac.html","systemd"))
    inputs = "".join(_pins(mac, edition, new, pin, release) for edition in ("standard","google"))
    setup = _SETUP.replace('  python3.12 -ISB "$tool"', '  check_files || { echo "경로와 지문을 다시 확인하세요." >&2; return 1; }\n  python3.12 -ISB "$tool"')
    clear = "unset checked_archive checked_digest checked_root checked_zip\n"
    drill = (clear + _DRILL.rstrip() + ' &&\n  checked_archive="$archive" checked_digest="$digest"'
             ' checked_root="$root" checked_zip="$zip"')
    css = _STYLE + CSS
    hashed = lambda text: b64encode(sha256(text.encode()).digest()).decode()
    return f'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{hashed(css)}'; script-src 'sha256-{hashed(JS)}'; base-uri 'none'; form-action 'none'">
<title>과제·보고서 보호판으로 갱신 · {platform} · Autograde</title>
<style>{css}</style></head>
<body id="top"><header><div><strong>Autograde</strong><a class="platform" href="{other}">{alternate} ↗</a></div></header>
<main><p id="result" class="screen" role="status"></p>
<div class="mark">{platform} · 기관 평가용</div>
<h1>과제와 보고서 보호 기능으로 갱신</h1>
<div class="route"><div><small>기존 설치본</small><b>{old}</b></div><span>→</span>
<div><small>새 프로그램</small><b>{new}</b></div><strong>SQLite 29 유지</strong></div>
<p>개인 마감이 남은 과제를 보관하기 전에 영향을 확인하고 보고서만 수정된 경우에도 백업 경고를 받습니다.
표준판과 Google 연동판은 각각 같은 판으로 갱신합니다.</p>
<p class="warning"><b>시험 장비에서 모의 수업으로 진행하세요.</b>
기록을 보존한 상태에서 프로그램만 바꿉니다. DB를 직접 수정하거나 수강 명단을 다시 가져오지 마세요.
명령이 실패하거나 예상과 다르면 다음 단계로 넘어가지 말고 <a href="#recover">중단 복구</a>를 확인하세요.</p>
<div class="layout"><nav aria-label="작업 순서"><a href="#prepare">1. 파일 확인</a><a href="#plan">2. 계획 조회</a>
<a href="#archive">3. 백업과 연습</a><a href="#apply">4. 갱신 실행</a>
<a href="#verify">5. 기동 점검</a><a href="#rollback">이전 판 복귀</a><a href="#recover">중단 복구</a></nav>
<div><section id="prepare"><h2><span>01</span>설치판과 경로 확인</h2>
<p>기존 <code>{old}</code> 서버가 정상 기동된 적이 있어야 합니다. 이전 갱신으로 DB가 28에서 29로 바뀌는 경우,
먼저 기존 서버의 첫 기동과 수업 확인을 완료하세요. 계획 조회만으로 DB 이전 여부를 알 수 없습니다.</p>
<p>설치한 일반 사용자로 터미널에서 <code>bash</code>를 열고 같은 창을 유지합니다.
기존 서버 설치 폴더 <code>root</code>, 전달 자료 <code>media</code>, 설치용 캐시 <code>cache</code>를 실제 경로로 바꾸세요.</p>
<p>새 서버 ZIP은 풀지 말고 갱신 도구 폴더와 함께 준비하세요. 두 파일의 지문은 별도 경로로 받은 값과 대조합니다.</p>
<h3>갱신 도구 SHA-256</h3><code class="pin">{pin}</code>
<fieldset><legend>현재 설치판</legend><div class="choices">
<label><input type="radio" name="edition" id="standard" autocomplete="off" checked>표준판</label>
<label><input type="radio" name="edition" id="google" autocomplete="off">Google 연동판</label>
</div></fieldset>{inputs}
<p class="check">선택한 판의 경로와 지문 확인 완료 문구가 나와야 합니다. 판을 바꾸면 맨 처음부터 다시 실행하세요.</p>
<p>Python 3.12와 venv, 기존 채점 이미지, Linux Docker, Nginx, Git, Node.js 24.15 이상 24.x 또는 26.x와 npm을 준비하세요.
기종과 판에 맞는 오프라인 캐시, 현재 설치 환경을 보존하고 새 환경을 만들 공간과 백업 공간이 필요합니다.</p></section>
<section id="plan"><h2><span>02</span>갱신 계획 확인</h2>
<p>이번 Bash 창에서만 사용하는 명령을 준비합니다. 복구 또는 복귀를 위해 새 창을 열었다면 1단계와 아래 환경 설정을 다시 실행하세요.</p>
{snippet("오프라인 환경 설정",setup)}
<p>중단된 작업이 있으면 <a href="#recover">복구 단계</a>로 이동합니다. 새 갱신은 계획부터 조회합니다.</p>
{snippet("계획 조회","classroom_update upgrade-plan")}
<p><code>upgrade-available</code>과 설치판을 확인한 뒤 3단계로 진행합니다.
<code>up-to-date</code>이면 갱신을 반복하지 말고 <a href="#verify">기동 점검</a>을 확인하세요.</p></section>
<section id="archive"><h2><span>03</span>접수 중지와 새 백업</h2>
<p>쓰기 요청을 닫고 채점 대기열을 비운 뒤 자동 재시작을 중지합니다. {manager} 관리 환경에서는 등록한 인스턴스를 중지한 후
<code>classroom_server status</code>로 확인하세요. 직접 시작한 서버만 아래 중지 명령을 사용하세요.</p>
{snippet("직접 실행한 서버 중지","classroom_server stop && classroom_server status")}
<p>중지 상태를 확인한 뒤 설치 경로 밖에 새 백업을 만듭니다. 이전 백업도 보존하세요.</p>
{snippet("별도 폴더로 백업",clear + _BACKUP)}
<p>응답의 <code>result.archive</code>와 <code>result.sha256</code>을 안전하게 기록합니다.
아래 명령이 요청하는 두 값을 순서대로 입력합니다.</p>
{snippet("복원 연습과 원본 비교",drill)}
<p class="check"><code>offline_checks_passed=true</code>와 기록 일치를 확인합니다. 연습 결과는
<code>restored=false</code>입니다. 데이터가 바뀌면 새 백업으로 연습부터 반복하세요.</p></section>
<section id="apply"><h2><span>04</span>프로그램 갱신</h2>
<p>기존 서버가 중지된 상태에서 갱신합니다. 복귀 중이면 <a href="#rollback">이전 판 복귀</a>로 이동하세요.</p>
{_action("upgrade","갱신")}
<p><code>upgraded</code>와 <code>backup_checks=2</code>를 확인합니다. 프로그램 교체 후에도 서버는 중지 상태입니다.</p></section>
<section id="verify"><h2><span>05</span>기동과 수업 기록 점검</h2>
<p>학생 접수를 닫아 둡니다. 갱신 직후에는 새 버전에서 <a href="#archive">백업과 복원 연습</a>을 한 번 더 진행한 뒤 이 단계로 돌아오세요.
이전 백업에 보고서 비교 기준이 없으면 비교 불가로 표시될 수 있습니다.</p>
<p>{manager} 관리 환경은 해당 인스턴스를 시작하고 상태와 점검만 실행하세요. 직접 시작하는 서버는 아래 명령을 사용합니다.</p>
{snippet("직접 서버 시작과 점검","classroom_server start && classroom_server status && classroom_server check")}
<ul><li>학생 웹과 IDE에서 과제, 개인 마감, 이전 제출 코드와 점수를 확인합니다.</li>
<li>교수자 과제 관리에서 연장 인원과 마지막 마감이 일치하는지 확인합니다.</li>
<li>보고서만 수정하고 서버·실습실 운영에서 백업 경고를 확인합니다. 다시 제출해 최근 점수와 이전 최고점을 대조합니다.</li>
<li>시험이 끝나면 최종 상태를 백업하고 복원 연습 후 다시 시작합니다.</li></ul></section>
<section id="rollback"><h2>이전 판 복귀</h2>
<p class="warning">이 도구로 갱신한 직전의 <code>{old}</code> 프로그램으로만 복귀합니다.
새로 기록한 수업 자료는 유지됩니다. 이전 판에서는 보관 전 추가 확인과 보고서 백업 경고가 제공되지 않습니다.</p>
<p>같은 갱신 도구와 <b>새 서버 ZIP</b>을 그대로 씁니다. 1·2단계의 환경을 준비하고 서버를 중지한 뒤 계획을 조회하세요.</p>
{snippet("복귀 계획 확인","classroom_update rollback-plan")}
<p><code>rollback-available</code>일 때만 <a href="#archive">3단계</a>에서 현재 서버의 새 백업과 복원 연습을 마치고 이곳으로 돌아오세요.</p>
{_action("rollback","이전 판 복귀")}
<p><code>rolled-back</code>과 중지 상태를 확인하세요. 복귀한 판으로 <a href="#archive">새 백업과 복원 연습</a>을 한 뒤
서버를 시작합니다. 수업 기록과 학생별 마감, 보고서 및 제출 점수를 대조하세요.</p></section>
<section id="recover"><h2>중단 복구</h2>
<p>작업이 중단된 경우 재시작을 막고 서버 중지를 확인합니다. 같은 설치 경로와 새 ZIP을 사용하세요.
새 창이면 1단계와 2단계 환경 설정을 먼저 실행합니다.</p>
{snippet("전환 기록 확인 및 복구","classroom_update recover-upgrade")}
<p>복구 후 <code>classroom_update upgrade-plan</code>으로 현재 설치판을 다시 확인합니다.
<code>previous-restored</code>면 작업 직전 프로그램으로 돌아갔습니다.
<code>switch-completed</code>면 전환을 마쳤습니다. 갱신·복귀 어느 쪽이든 기동 전에 현재 판으로
<a href="#archive">새 백업과 복원 연습</a>을 진행하세요.</p>
<p><code>no-pending-upgrade</code>는 처리할 전환 기록이 없다는 뜻입니다. 서비스 상태도 별도로 확인하세요.
오류가 계속되면 DB, 설치 기록, 전환 기록, 백업을 보존하고 담당자에게 오류 코드만 전달하세요.</p>
<a class="back" href="#top">맨 위로 ↑</a></section></div></div>
</main><script>{JS}</script></body></html>'''.encode()
