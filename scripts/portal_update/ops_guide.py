"""Offline .50 ↔ .51 trial instructions. Only the issuer's pinned templates are inputs."""
from html import escape

from . import guide
from ..build_web_maintenance import replace_once

ARCHIVE = "Autograde-Portal-Update-R10.49.51.zip"
READINESS = ("관리자와 함께 서버·실습실 운영 → 준비 상태 점검을 실행하세요. 교수자·학생 포털, 채점 작업자와 "
             "백업 상태를 확인합니다. 문제가 있으면 ‘점검 내용·해결 방법’을 펼치세요.")
LIMITS = ("R10.49.50은 새 백업 상태를 모두 구분하지 못합니다. 복귀 후에는 화면에 표시된 성공 시각만으로 "
          "판단하지 마세요. 새 백업과 최신 파기 이력을 별도로 보관하고 복원 연습을 확인하세요.")
TRIAL = "별도 시험망에서 모의 분반과 모의 계정만 사용하세요. 운영 서버와 실제 학생 자료는 사용하지 마세요."
INCOMPLETE = ("이전 판에서 잠금 파일과 이름이 비슷한 수업 자료가 백업에서 빠질 수 있습니다. "
              "파일 대조가 실패하면 접근 권한과 누락 원인을 확인하세요. 수업 자료를 지우거나 이름을 바꿔 검사를 통과시키지 마세요.")


def _box(key, label, command):
    # Match the existing copy buttons and no-JavaScript fallback. No external assets.
    return (f'<div class="box"><div class="cap"><span>{label}</span></div>'
            f'<pre><code id="{key}">{escape(command.strip(), quote=False)}</code></pre></div>')


def _rollback():
    plan = _box("return-plan", "현재 판과 보관된 이전 판 확인", """read -r -p '실제 설치 폴더의 절대 경로  ' root &&
test -n "$root" &&
python3.12 -ISB maintain.py --root "$root" rollback-plan""")
    backup = _box("return-backup", "복귀 직전 R10.49.51 백업과 복원 연습", """test -n "$root" &&
read -r -p '복귀 직전 백업용 새 보호 폴더의 절대 경로  ' revault &&
test -n "$revault" &&
python3.12 -ISB classroom.py backup --root "$root" --vault "$revault"
""")
    apply = _box("return-apply", "R10.49.50 프로그램으로 복귀", """test -n "$root" && test -n "$revault" &&
read -r -p '복귀 직전 snapshot_id  ' snapshot &&
[[ "$snapshot" =~ ^[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}$ ]] &&
read -r -p '복귀 직전 backup_sha256  ' digest &&
[[ "$digest" =~ ^[a-f0-9]{64}$ ]] &&
archive="$revault/autograde-backup-$snapshot.tar.gz" &&
python3.12 -ISB maintain.py --root "$root" rollback --backup "$archive" --backup-sha256 "$digest"
""")
    check = _box("return-check", "설치 판과 복귀 직전 수업 기록 대조", """test -n "$root" && test -n "$archive" && test -n "$digest" &&
python3.12 -ISB maintain.py --root "$root" upgrade-plan &&
"$root/.venv/bin/python" -IB -m autograde.operations_cli rehearse-restore "$archive" \\
  --sha256 "$digest" --compare-data-root "$root/data"
""")
    save = _box("return-save", "복귀한 R10.49.50에서 새 백업과 복원 연습", """test -n "$root" &&
read -r -p '복귀 후 새 보호 폴더의 절대 경로  ' postvault &&
test -n "$postvault" &&
python3.12 -ISB classroom.py prepare --root "$root" --vault "$postvault"
""")
    return f"""<section class="card" id="rollback" aria-labelledby="return-title">
<h2 id="return-title">선택 사항 · 이전 판 복귀</h2>
<p>R10.49.50에서 갱신을 완료한 시험 서버에 문제가 있을 때만 사용합니다. 새로 설치한 R10.49.51에는 복귀할 프로그램이 없습니다.</p>
<div class="warning"><b>프로그램만 되돌립니다.</b> R10.49.51에서 생긴 제출·점수·파기 이력은 유지합니다. 이전 백업으로 DB를 덮어쓰지 마세요. 전환 중단 기록이 남았다면 먼저 <a href="#recovery">중단 처리</a>를 확인하세요.</div>
<h3>복귀할 수 있는지 확인</h3>
<p>같은 Bash 창에서 진행하세요. 새 창이면 <a href="#prepare">배포 파일 확인</a>과 설치 경로 확인부터 다시 진행합니다. 새 접수를 닫고 채점·저장을 마친 뒤 외부 쓰기와 서버를 중지하세요.</p>
{plan}
<p><code>rollback-available</code>과 현재 R10.49.51, 대상 R10.49.50을 확인하세요. 이전 프로그램이 없거나 변경되었으면 중단하세요.</p>
<h3>복귀 직전에 한 번 더 백업</h3>
<p>설치·갱신 도구 밖의 새 경로를 사용하세요. 갱신 전 백업이나 이미 사용한 폴더는 사용할 수 없습니다.</p>
{backup}
<p><code>backed-up</code>이면 <code>snapshot_id</code>, <code>backup_sha256</code>, <code>closure_sha256</code>, <code>plan_sha256</code>을 별도로 보관하세요. 백업 후 쓰기가 있었다면 새 폴더로 다시 백업합니다.</p>
<h3>프로그램 복귀 및 대조</h3>
<p>복귀 직전에 기록한 백업 번호와 백업 파일의 SHA-256을 사용하세요. 아래 첫 명령은 프로그램을 교체합니다.</p>
{apply}
<p><code>rolled-back</code>, <code>data_restored=false</code>와 백업 번호를 확인한 뒤 서버를 시작하기 전에 아래 명령으로 대조합니다.</p>
{check}
<p>설치판 R10.49.50의 <code>upgrade-available</code>은 정상입니다. 갱신을 실행하지 마세요. 백업 번호와 과제·제출·계정·좌석·파기 이력 대조 결과를 확인합니다.</p>
<h3>복귀한 판에서 백업</h3>
<p>{LIMITS}</p>
{save}
<p><code>prepared</code>와 새 해시를 기록하세요. <b>여기서 멈추세요.</b> <code>apply</code>는 다시 갱신하는 명령입니다. 백업 대조가 실패하면 서버를 중지한 채 수업 자료와 복귀 직전 백업을 보존하세요. 정상인 경우에만 시험망에서 기동하고 마지막 제출과 파기 이력을 대조하세요.</p>
<div class="next"><a href="#prepare">처음 단계로 돌아가기 ↑</a></div>
</section>"""


def _start(text):
    # Keep the reviewed script and all forward command blocks. The optional
    # fourth entry needs 4 columns on tablets and two rows on narrow screens.
    text = replace_once(text, "repeat(3,minmax(0,1fr))", "repeat(4,minmax(0,1fr))")
    text = replace_once(text, "@media(max-width:540px){",
                        "@media(max-width:540px){\n  nav{grid-template-columns:repeat(2,minmax(0,1fr))}")
    text = replace_once(text, "sha256-YO/kSIZzPB6HHRcLAh054S2oqdBg96AcShEJbGXwOJI=",
                        "sha256-sBUTf+ZPvQIc9RP7jgmTLYVKzLh52FIy54Qr10TXZEU=")
    text = replace_once(text, "</nav>",
                        '<a href="#rollback"><span aria-hidden="true">↶</span>이전 판 복귀</a>\n</nav>')
    text = replace_once(text, '<a href="#sheet">교수자 점검표</a>',
                        '<div class="tools"><a href="#sheet">교수자 점검표</a><a href="#recovery">중단 처리</a></div>')
    text = replace_once(text, "기존 수업·자료·성적을 유지하고 포털 메뉴를 갱신합니다. 채점기는 그대로입니다.",
                        "기존 수업·자료·성적을 유지하면서 수업 준비 점검과 백업 검증을 개선합니다.")
    text = replace_once(text, "전환을 완료하면 자동으로 이전 판으로 돌아갈 수 없습니다.",
                        "이전 판 복귀는 갱신을 완료한 서버에만 적용합니다.")
    text = replace_once(text, "설치 소유자 계정으로 가상환경을 끄고", "발행자 서명이 없는 시험판입니다. 설치 소유자 계정으로 가상환경을 끄고")
    text = replace_once(text, "기존 판의 백업과 복원 연습</h3>", f'기존 판의 백업과 복원 연습</h3>\n<p class="small">{INCOMPLETE}</p>')
    text = replace_once(text, "<details><summary>도중에 중단되었을 때", '<details id="recovery"><summary>갱신·복귀 도중에 중단되었을 때')
    text = replace_once(text, "새 버전과 이력을 다시 확인할 때까지 접수를 열지 마세요.",
                        "실제 설치판을 다시 확인하세요. 복귀 중 <code>previous-restored</code>가 나오면 R10.49.51이 유지됩니다.")
    text = replace_once(text, "먼저 전산 담당자가 시험 장비만 접근할 수 있도록 제한합니다.",
                        '시험 장비만 접근할 수 있도록 제한합니다.')
    text = replace_once(text, "하나라도 확인할 수 없으면 기동하지 마세요.",
                        '모두 확인했다면 <a href="#new-backup">새 버전으로 백업</a>하고 복원 연습을 마친 뒤 기동하세요.')
    text = replace_once(text, "<h3>검증을 마친 뒤 새 버전으로 백업", '<h3 id="new-backup">새 버전으로 백업 · 첫 기동 전과 재제출 후')
    text = replace_once(text, "R10.49.50 백업과 분리된 새 보호 폴더를 사용합니다.",
                        "매번 새 보호 폴더를 사용합니다. 첫 백업 후에는 <a href=\"#resume\">제한 기동</a>으로 돌아가세요.")
    text = replace_once(text, guide.PORTAL, guide.PORTAL + " " + READINESS)
    text = replace_once(text, "접수가 한 건만 늘었는지 확인합니다.", "접수 한 건만 늘고 채점 상태와 결과가 보이는지 확인합니다.")
    return replace_once(text, "</section>\n</div>\n</div>\n</main>", "</section>\n" + _rollback() + "\n</div>\n</div>\n</main>")


def _manual(text):
    text = replace_once(text, "기존 수업·자료·성적, Python 채점기와 SQLite 스키마 28을 유지합니다.",
                        "수업 준비 점검과 백업 검증을 개선합니다. SQLite 스키마 28과 기존 수업 기록을 유지합니다. " + TRIAL)
    text = replace_once(text, "새 버전 백업 단계만 사용할 수 있습니다. 프로그램을 다시 설치하지 마세요.",
                        "새 백업을 만들 수 있습니다. 이전 판 복귀는 이 도구로 갱신한 설치에만 해당합니다.")
    text = replace_once(text, "신규 시험 설치에는 별도 Setup 패키지를 사용합니다.",
                        "신규 시험 설치는 별도 설치 파일의 START-HERE.md를 따르세요.")
    text = replace_once(text, "내부 목록만으로 발급자 신원을 보장할 수 없습니다.", "이 시험판에는 발행자 서명이 없습니다.")
    text = replace_once(text, "`maintain.py upgrade-plan`", '`python3.12 -ISB maintain.py --root "$root" upgrade-plan`')
    text = replace_once(text, "## 수업 재개", """## 모의 수업 확인

첫 기동 전에 START.html의 ‘새 버전으로 백업’을 실행하고 `backed-up`과 해시를 확인합니다. 기존 판의 백업만 있으면 파기 이력을 대조할 수 없다는 경고가 나올 수 있습니다. 파기 이력을 지우지 말고 새 판에서 백업하세요.

백업 후 36시간이 지났거나 수업을 보관·삭제했다면 다시 백업하세요. 운영 화면의 상태만으로 외부 백업 매체와 최신 제출의 복원 가능성을 확인할 수 없습니다.""")
    text = replace_once(text, guide.PORTAL, READINESS + " " + guide.PORTAL)
    text = replace_once(text, "담당자가 확인한 뒤 별도 절차에 따라 기동하고 접속을 허용하세요.",
                        "최신 파기 이력과 백업을 분리해 보관합니다.")
    text = replace_once(text, "수업 기록이 일치하지 않으면 실사용을 열지 않습니다.", "기록이 다르면 시험을 중지합니다.")
    text = replace_once(text, "## 중단 또는 불일치", f"""## 프로그램만 이전 판으로 복귀

시험망에서 갱신을 완료한 뒤 문제가 확인되면 **START.html → 이전 판 복귀**를 따르세요. 같은 판의 보관된 R10.49.50 프로그램만 되돌립니다. R10.49.51에서 생긴 제출·성적·파기 이력을 유지합니다. 갱신 전 백업으로 DB를 교체하지 마세요.

1. 서버와 외부 쓰기를 중지합니다. `rollback-plan`이 `rollback-available`로 응답하는지 확인합니다. 이전 프로그램이 없거나 바뀌었으면 멈추세요.
2. 복귀 직전 `classroom.py backup`으로 별도 폴더에 새 R10.49.51 백업을 만들고 복원 연습을 확인합니다. `rollback`에 이 백업과 별도로 기록한 `backup_sha256`을 지정하세요.
3. `rolled-back` 후 설치판이 R10.49.50인지 확인하고 위 백업과 다섯 이력을 대조합니다. `upgrade-available`이어도 재적용하지 마세요.
4. `classroom.py prepare`로 R10.49.50의 새 백업과 복원 연습을 마치고 `prepared`에서 멈추세요. `apply`를 실행하면 다시 갱신됩니다. {LIMITS}

## 중단 또는 불일치

갱신과 복귀에 동일한 중단 처리 명령을 사용합니다. `previous-restored`는 작업 시작 시점의 판으로 돌아갔다는 뜻입니다. 갱신 중에는 R10.49.50, 복귀 중에는 R10.49.51입니다. 전환 직전 백업과 아래 절차로 대조한 뒤 현재 판에서 새 백업을 만드세요.""")
    text = replace_once(text, "또는 적용 결과가 없는데 이미 .51", "또는 적용 결과가 없음")
    text = replace_once(text, "| 준비 기록·파일 해시 불일치 |",
                        f"| 수업 파일 전체 대조 실패 | {INCOMPLETE} |\n| 준비 기록·파일 해시 불일치 |")
    text = replace_once(text, "확인서를 받지 못했을 때는 **접수를 닫고 .51 서버를 중지한 상태**에서",
                        "중단 후에는 **접수를 닫고 현재 서버를 중지한 상태**에서")
    return replace_once(text, "갱신 전 백업 tar.gz", "갱신 또는 복귀 직전 백업 tar.gz")


def render(name: str) -> str:
    text = guide.render(name).replace("R10.49.47", "R10.49.51").replace("R10.49.46", "R10.49.50")
    if name == "README.md":
        return _manual(text.replace(" .47", " .51").replace(" .46", " .50"))
    if name == "START.html":
        return _start(text)
    text = replace_once(text, guide.PORTAL, guide.PORTAL + " " + READINESS)
    return replace_once(text, "전산 담당자가 시험망에서 먼저 서버를 시작한 뒤 교수자와 모의 학생 계정으로 확인하세요.",
                        "전산 담당자가 새 백업과 복원 연습을 확인한 뒤 시험망에서 시작합니다. " + TRIAL)
