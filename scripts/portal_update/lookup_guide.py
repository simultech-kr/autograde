"""Offline operator and faculty guidance for the .62 to .63 receipt lookup update."""
from .fit_guide import UpdateGuide
from .start_guide import render_course
from ..build_web_maintenance import replace_once


LIMITS = ("기존 R10.49.62 기관 시험 설치 전용입니다. 별도 시험망에서 모의 계정만 사용하세요. "
          "운영 서버, Git 파일럿, 수정한 설치본에는 적용하지 마세요. 미서명 내부 시험본으로 판매와 외부 배포는 승인 전입니다.")
TOOLS = ("이 ZIP은 학생용 확장을 설치하지 않습니다. 시험 PC에는 VS Code용 Autograde 0.5.39를 별도로 준비하세요. "
         "갱신 후 서버 기동과 점검에는 이 안내의 deploy.py를, 백업과 복원 연습에는 동봉한 classroom.py를 사용하세요. "
         "R10.49.62 전용 운영 도구는 해당 판에서만 사용하세요.")
MENU = ("VS Code용 Autograde 0.5.39에 ‘접수 확인 필요’가 뜨면 같은 창의 학습 홈에서 ‘접수 여부 확인’을 선택하세요. "
        "답안을 다시 보내지 않고 이번 전송의 접수번호를 조회합니다. "
        "번호가 아직 없으면 처리 중일 수 있습니다. 잠시 후 다시 조회하세요. 마감 시간은 그대로입니다.")
GUIDE = UpdateGuide(63, "학생용 API에서 IDE로 보낸 답안의 접수번호를 확인할 수 있습니다. 웹 화면은 그대로입니다.", MENU)
ARCHIVE = GUIDE.ARCHIVE
PROBE = ("기동 후 모의 학생의 접수번호와 제출 시각을 교수자 화면에서 대조하세요. "
         "접수 조회만으로 제출 이력이나 채점 대기 건수가 늘지 않아야 합니다. 접수 후에도 채점이 끝날 때까지 기다려야 합니다.")
BACKUP = ("갱신과 복귀 모두 IDE 저장본과 확장 배포 이력도 대조합니다. "
          "기록이 다르면 서버를 중지한 채 기존 설치 원본과 최신 백업을 보존하세요.")
RETURN = ("R10.49.62로 복귀한 뒤 조회 경로가 404 not_found를 반환하면 확장 0.5.39는 제출 이력에서 같은 파일을 찾습니다. "
          "다른 창에서 보낸 파일일 수 있어 이번 전송의 접수를 확정하지 않습니다. 교수자와 제출 시각을 대조하세요.")
HELP = ("‘같은 요청으로 다시 보내기’는 답안을 전송합니다. 이미 접수됐다면 원래 번호가 돌아오고, "
        "미접수 상태라면 마감 전에 새로 접수될 수 있습니다. 파일을 바꾸면 별도 제출이 될 수 있습니다.")
SUPPORT = ("기록이 다르거나 조회가 계속 실패하면 재전송을 멈추고 교수자에게 과제명과 전송 시각을 알려 주세요. "
           "수령 코드와 로그인 정보는 보내지 마세요.")
API = ("학생 API의 `GET /v1/assignments/{assignment_id}/submission-receipt` 경로를 확인하세요. "
       "프록시가 `Authorization`과 `Idempotency-Key` 헤더를 전달하고 응답을 캐시하지 않아야 합니다. "
       "키를 주소나 로그에 남기지 마세요. 접수 조회 응답에는 점수가 포함되지 않습니다.")


def render(name):
    text = render_course(name, GUIDE, PROBE, "IDE에서 접수번호 확인")
    help_html = f"<h3>재전송 전 확인할 점</h3>\n<p>{HELP}</p>\n<p>{SUPPORT}</p>"
    if name == "START.html":
        text = replace_once(text, "<b>시험 장비에서 모의 계정만 사용하세요.</b> 운영 서버, Git 파일럿, 수정한 설치본에는 적용하지 마세요. "
                            "이전 판 복귀는 갱신을 완료한 서버에만 적용합니다.", LIMITS)
        text = replace_once(text, "백업 폴더는 담당자만 열 수 있도록 관리하세요.",
                            BACKUP + " 백업 폴더는 담당자만 열 수 있도록 관리하세요.")
        text = replace_once(text, LIMITS + "</div>", LIMITS + f"</div>\n<p>{TOOLS}</p>")
        text = replace_once(text, "새로 설치한 R10.49.63에는 복귀할 프로그램이 없습니다.", RETURN)
        marker = '<p class="small" id="meaning">'
        return replace_once(text, marker, help_html + "\n" + marker)
    if name == "README.md":
        text = replace_once(text, "신규 시험 설치는 별도 통합 설치 ZIP의 `START.html`을 여세요.",
                            "신규 시험에는 R10.49.62 통합 설치 ZIP이 별도로 필요합니다.")
        text = replace_once(text, "## 작업 전", f"## 작업 전\n\n{LIMITS}\n\n{TOOLS}\n\n{BACKUP}")
        text = replace_once(text, PROBE, PROBE + "\n\n" + API)
        return replace_once(text, "## 프로그램만 이전 판으로 복귀",
                            f"### 학생에게 안내할 내용\n\n{HELP}\n\n{SUPPORT}\n\n## 프로그램만 이전 판으로 복귀\n\n{RETURN}")
    return replace_once(text, "</ol>", "</ol>\n" + help_html)
