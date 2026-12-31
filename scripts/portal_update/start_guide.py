"""Operator and faculty checks for the first-class workflow in R10.49.56."""
from .fit_guide import UpdateGuide
from ..build_web_maintenance import replace_once


MENU = ("상단에서 시험 분반을 선택하세요. 수업 개요에서 과제 관리와 제출·채점 현황으로 옮겨도 "
        "수업 메뉴 순서가 같은지 확인하세요. 좁은 화면에서는 상단의 수업 메뉴를 펼치세요.")
GUIDE = UpdateGuide(56, "수업 개요에서 수강 연결과 첫 공식 제출을 안내하고 학생이 같은 화면에서 명단 반영을 확인할 수 있습니다.", MENU)
ARCHIVE = GUIDE.ARCHIVE

PROBE = ("새 모의 학생이 학번으로 신청했다면 명단 반영 후 학생 화면의 ‘수강 상태 다시 확인’을 누르세요. "
         "활성화 코드는 본인에게만 전달합니다. Google 수업은 등록 이메일과 연결 상태를 확인하세요. "
         "수업 개요의 ‘최근 제출 결과 확인’이 해당 과제로 연결되는지 확인하세요.")
RESUBMISSION = "제출 이력만 한 건 늘고 수업 개요의 공식 제출 건수는 그대로입니다."


def render(name):
    return render_course(name, GUIDE, PROBE, "분반 전환과 수업 메뉴")


def render_course(name, guide, probe, heading):
    text = guide.render(name)
    # The server-wide receipt total includes retries. The new overview counts
    # only the latest attempt per active student and ongoing assignment.
    if name == "README.md":
        text = replace_once(text, "## 모의 수업 확인", "## 모의 수업 확인\n\n" + probe)
        return replace_once(text, "제출 이력이 한 건만 늘어나는지 봅니다.",
                            "제출 이력이 한 건 늘어나는지 봅니다. 수업 개요의 공식 제출은 진행 중인 과제별로 "
                            "활성 학생의 최신 제출만 집계하므로 같은 학생이 같은 과제에 다시 제출해도 건수가 유지됩니다.")
    text = replace_once(text, "포털 메뉴와 키보드 이동", heading)
    if name == "handoff.html":
        return replace_once(text, "접수 한 건만 늘고, 최신 점수와 이전 최고점이 구분되는지 확인합니다.",
                            RESUBMISSION + " 최신 점수와 이전 최고점을 대조하세요.")
    title = '<h2 id="step3"><span class="step">3</span>수업 재개</h2>'
    text = replace_once(text, title, title + '\n<p class="small">' + probe + '</p>')
    return replace_once(text, "접수 한 건만 늘고 채점 상태와 결과가 보이는지 확인합니다.",
                        RESUBMISSION + " 채점 상태와 결과를 확인하세요.")
