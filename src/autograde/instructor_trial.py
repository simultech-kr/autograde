"""Read-only guidance for the built-in Python addition exercise."""
from html import escape

from .instructor_trial_files import STUDENTS


KIT_STYLE = """
.trial-kit{min-width:0;line-height:1.65;overflow-wrap:anywhere}
.trial-kit p{margin:4px 0 12px}
.trial-kit .trial-files{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0}
.trial-kit .trial-files a{display:inline-flex;align-items:center;justify-content:center;box-sizing:border-box;
min-height:44px;max-width:100%;padding:8px 14px;border:1px solid currentColor;border-radius:5px;font-weight:600}
.trial-kit .trial-files a:focus-visible{outline:3px solid currentColor;outline-offset:2px}
.trial-kit ol{padding:0 0 0 1.5em;margin:12px 0}
.trial-kit li{padding:10px 0 0 4px;break-inside:avoid}
.trial-kit li::marker{font-weight:700}
.trial-kit code{white-space:normal;overflow-wrap:anywhere}
.trial-kit .trial-outcomes{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:12px}
.trial-kit .trial-outcomes p{border-inline-start:3px solid var(--accent,currentColor);padding-inline-start:12px}
@media(max-width:600px){.trial-kit .trial-files a{flex:1 1 100%;min-height:48px}}
"""


def can_offer_kit(web) -> bool:
    """Only on the authenticated instructor controller, with the full rehearsal available."""
    principal = web.principal
    if principal is not None:
        teacher = principal.role == "instructor" and principal.courses
        if principal.read_only or (principal.role != "admin" and not teacher):
            return False
    return (getattr(getattr(web, "assignments", None), "python_enabled", False) is True
            and getattr(web, "student_materials", None) is not None and getattr(web, "gradebook", None) is not None)


def kit_body(*, offline: bool = False) -> str:
    """One set of steps for the signed-in portal and the extracted, offline instructor bundle."""
    a, b = map(escape, STUDENTS)
    files = (("roster.csv", "수강 명단 CSV"), ("materials.zip", "학생별 자료 ZIP"), ("grades.xlsx", "성적표 XLSX"))
    downloads = []
    if not offline:
        downloads.append('<a class="ui-action primary" href="/instructor/trial-kit" download>모두 받기 · ZIP</a>')
    for filename, label in files:
        href = filename if offline else "/instructor/trial-kit?file=" + filename
        downloads.append(f'<a class="ui-action" href="{escape(href)}" download>{escape(label)}</a>')
    return (
        '<div class="trial-kit">'
        '<p><strong>시험 서버의 빈 분반에서만 진행하세요.</strong> 실제 수업에 올리면 명단이 바뀌거나 '
        '기존 성적표가 교체될 수 있습니다. 파일을 받는 것만으로는 아무것도 등록되지 않습니다.</p>'
        '<div class="trial-files" role="group" aria-label="교수자용 모의 수업 파일">'
        + "".join(downloads) + '</div>'
        '<p>전체 묶음은 먼저 풀고, 안에 있는 <code>materials.zip</code>은 그대로 사용하세요.</p>'
        '<ol><li><strong>모의 학생 두 명 등록</strong>'
        '<p>관리자가 학번과 비밀번호로 참여하는 시험 분반을 준비합니다. '
        '담당 교수자는 <b>명단·본인 확인 → 수강 명단 등록</b>에서 <code>roster.csv</code>를 반영하세요. '
        f'A({a})와 B({b})만 있는지 확인하세요. '
        '수업 개요에서 운영을 시작하고 초대 링크로 두 계정의 가입과 본인 확인을 마치세요. '
        '화면 공유를 끄고 활성화 코드를 개별 전달하세요.</p></li>'
        '<li><strong>덧셈 과제 제출과 재제출</strong>'
        '<p><b>과제 관리 → 새 과제 등록</b>에서 <b>두 좌석으로 수업 점검하기</b>를 펼쳐 보세요. '
        '<b>덧셈 초안 만들기</b>로 마감과 분반을 확인하고 채점 직후 점수가 공개되도록 설정합니다. '
        '검증을 마치면 시험 분반에 공개하세요. '
        '교수자만 정답·오답 원본을 내려받으세요. A만 정답으로 먼저 제출하고 100점 공개 후 오답으로 다시 제출합니다. '
        'B는 미제출 상태로 두세요.</p></li>'
        '<li><strong>개인별 PDF 배포</strong>'
        '<p>두 계정 모두 수강 중이면 <b>학생별 자료 배포</b>에서 초안을 저장하세요. '
        '<code>materials.zip</code>을 압축된 채로 일괄 등록합니다. '
        '두 PDF의 파일명과 학번이 맞으면 <b>검토한 2명에게 반영</b> 후 학생별 자료를 공개하세요.</p></li>'
        '<li><strong>시험 성적표 공개</strong>'
        '<p><b>성적표 관리</b>에서 <code>grades.xlsx</code>를 올리세요. '
        '학생 한 명이 한 행이고 학번 열은 <b>학번</b>입니다. <b>중간고사</b>와 <b>개인 확인 문구</b>만 선택하세요. '
        '학생 화면 미리보기에서 <b>교수자 메모</b>가 보이지 않을 때만 공개하세요.</p></li></ol>'
        '<p><strong>학생 화면에서 확인할 결과</strong> · 과제 점수와 중간고사는 별개입니다.</p>'
        '<div class="trial-outcomes">'
        f'<p><strong>A · {a}</strong><br>최신 60점 · 이전 최고 100점<br>'
        f'중간고사 72점 · <code>SEAT_ALPHA</code><br><code>{a}.pdf</code></p>'
        f'<p><strong>B · {b}</strong><br>과제 미제출<br>'
        f'중간고사 98점 · <code>SEAT_BRAVO</code><br><code>{b}.pdf</code></p></div>'
        '<p>공용 PC에서는 로그아웃하고 IDE를 종료한 뒤 같은 브라우저로 다음 학생이 로그인하세요. '
        '이전 학생의 코드·점수·자료나 교수자 메모가 보이면 사용을 중단하고 관리자에게 알려 주세요.</p></div>'
    )


def kit_panel(*, first_visit: bool) -> str:
    expanded = " open" if first_visit else ""
    return (f'<details data-testid="instructor-trial-kit"{expanded}>'
            '<summary>모의 수업 준비 · 두 학생의 명단, 자료, 성적표 받기</summary>'
            + kit_body() + '</details>')


def render(base: str) -> str:
    """The picker has no draft ID. Keep grading files behind the draft's own controls."""
    return (
        '<details data-testid="two-seat-trial"><summary>두 좌석으로 수업 점검하기</summary>'
        '<p><strong>시험 분반에서만 진행하세요.</strong> 모의 학생 A와 B 두 명만 등록하고 '
        '각자 다른 좌석에 로그인하세요. 공식 제출은 성적에 기록됩니다.</p>'
        '<ol>'
        '<li><strong>교수자</strong> · ‘덧셈 초안 만들기’를 누르세요. 화면 공유를 끄고 '
        '초안의 ‘등록 파일·제출물 다운로드’에서 ‘정답 코드 원본’과 ‘오답 코드 원본’ ZIP을 '
        '각각 받으세요. ZIP은 교수자 PC에만 보관하세요.</li>'
        '<li>코드를 검토하고 기본 설정 그대로 검증한 뒤 시험 분반에 공개하세요. '
        '아래 점수는 수정하지 않은 예제 기준입니다.</li>'
        '<li><strong>좌석 A</strong> · 학생 포털에서 수령 코드를 받아 IDE로 과제를 여세요. '
        '수업 개요 → 수업 현황판 열기에서 IDE 수락 1명, 전체 제출 0명을 확인하세요.</li>'
        '<li>교수자가 A의 <code>main.py</code>에 정답 원본의 내용을 넣고 저장한 뒤 공식 제출하세요. '
        '100점이 공개되면 오답 원본으로 바꿔 다시 제출하세요.</li>'
        '<li><strong>좌석 B</strong> · 과제를 수락하거나 제출하지 마세요. 학생 포털에서 A의 점수가 '
        '보이지 않는지 확인하세요.</li>'
        '</ol>'
        '<p><strong>수업 개요 → 진행 중인 과제 → 제출 현황</strong><br>'
        '전체 제출 1명, 미제출 1명입니다. 현황판에서 재제출 1명과 최신 결과 공개 1명을 확인하세요. 두 결과가 모두 공개되면 A는 최신 60점, 이전 최고 100점이고 '
        'B는 미제출입니다. 채점·공개 대기나 처리 오류가 표시되면 기존 접수를 먼저 확인하세요.</p>'
        '<p>선택 점검 · A의 마지막 출력문을 <code>print(0)</code>으로 바꿔 제출하세요. '
        '결과 공개 후 A의 0점과 B의 미제출이 구분되어야 합니다.</p>'
        '<p>점검을 마치면 두 계정에서 로그아웃하고 IDE를 종료하세요.</p>'
        f'<p><a href="{escape(base, quote=True)}">이 분반 수업 개요로 이동</a></p></details>'
    )
