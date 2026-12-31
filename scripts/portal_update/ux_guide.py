"""Offline, same-edition .49 → .50 instructions using the reviewed portal templates."""
from . import next_guide
from ..build_web_maintenance import replace_once

ARCHIVE = "Autograde-Portal-Update-R10.49.50.zip"
PRIOR = ("R10.49.48은 이 도구로 바로 갱신할 수 없습니다. 먼저 해당 판의 전용 갱신 도구로 "
         "R10.49.49 전환과 백업 검증을 마치세요.")
PROXY = ("기존 Nginx 설정은 바뀌지 않습니다. 인증서와 네트워크 설정도 유지합니다. "
         "공용 IP를 사용하는 실습실에서는 시험망에서 기존 가입·인증·제출 경로를 확인하세요.")
CLASSROOM = "실습 교실과 제출·채점 현황을 오갈 때 과제 선택이 유지되고 분반을 바꾸면 해제됩니다."
STUDENT = "점수 확인 후 뒤로 가면 실습 과제의 필터와 선택한 카드가 다시 보입니다."
REVIEW = """## 수업을 다시 열기 전 확인

아래 항목은 전환 성공과 기동 점검을 확인한 뒤 모의 학생과 교수자가 각각 다른 브라우저에서 점검합니다.

| 확인할 작업 | 정상 결과 |
| --- | --- |
| 같은 분반의 공개 과제 선택 | 실습 교실과 제출·채점 현황 사이를 이동해도 같은 과제입니다. 다른 분반으로 이동하면 이전 과제와 학생 검색어가 사라집니다. |
| 제출 이력에서 코드 보기 | 상위 링크를 따라 돌아가면 과제, 상태와 정렬을 유지합니다. 상세 주소에 학번 검색어가 복사되지 않습니다. 검색 결과까지 복원하려면 브라우저에서 뒤로 가세요. |
| 학생 화면에서 점수 확인 | 뒤로 가면 실습 필터와 카드가 다시 보입니다. 학습 자료에서도 다른 탭을 방문한 뒤 뒤로 가면 같은 검색 조건과 페이지로 돌아옵니다. |
| 교실에서 확인 중인 과제에 한 번 재제출 | 아래 수업 재개 절차의 재제출을 이용합니다. 이전 접수 링크로 연 상세 창이 닫히면 ‘이 과제 최신 결과 보기’로 이동합니다. 채점 상태와 결과, 이전 최고점을 대조합니다. |

분반이 바뀌었는데 이전 학생의 기록이 보이거나 점수가 다르면 접수를 닫고 담당자에게 알리세요. 확인 과정에서 실제 학생 자료를 사용하거나 과제를 삭제할 필요가 없습니다.
"""


def render(name: str) -> str:
    # Use the hash-checked originals. Leave the CSP, inline script, print style
    # and CLI blocks untouched apart from version labels.
    text = next_guide.render(name).replace("R10.49.48", "R10.49.50").replace("R10.49.47", "R10.49.49")
    if name == "README.md":
        text = text.replace(" .48", " .50").replace(" .47", " .49")
        text = replace_once(text, "| 최초 설치, 더 오래된 판, 수정한 설치본, Git 파일럿, 클라우드 | 이 도구를 적용하지 않습니다. "
                            "신규 시험 설치에는 별도 Setup 패키지를 사용합니다. |",
                            f"| 이전 기관 설치본 | {PRIOR} |\n"
                            "| 신규 설치 | 별도 운영자 ZIP의 신규 설치 안내를 따르세요. |\n"
                            "| 수정한 설치본, Git 파일럿, 클라우드 | 이 도구를 적용하지 않습니다. |")
        text = replace_once(text, "갱신은 Nginx·TLS·기관 인증 설정을 변경하지 않습니다.", PROXY)
        text = replace_once(text, "## 수업 재개", REVIEW + "\n## 수업 재개")
        return replace_once(text, "수업 기록이 일치하지 않으면 실사용을 열지 않습니다.",
                            "수업 기록이 일치하지 않으면 접수를 열지 않습니다.")

    if name == "START.html":
        text = replace_once(text, "과제명과 이동 경로를 확인합니다.", "과제명과 이동 경로를 확인합니다. " + CLASSROOM)
        text = replace_once(text, "과제 관리 화면과 수업 시작 준비 점검을 갱신합니다.",
                            "과제 선택과 목록 복귀를 개선합니다.")
        text = replace_once(text, "이 안내서는 서버에 접속하지 않습니다.",
                            f"이 안내서는 서버에 접속하지 않습니다.</p>\n<p>{PRIOR}")
        text = replace_once(text, "갱신 도구는 Nginx와 네트워크 설정을 변경하지 않습니다.", PROXY)
        text = replace_once(text, "서버에 저장한 임시본이 그대로 보입니다.",
                            "서버에 저장한 임시본이 그대로 보입니다. " + STUDENT)
        return replace_once(text, "접수가 한 건만 늘었는지 확인합니다.",
                            "접수가 한 건만 늘고 채점 상태와 결과가 표시되는지 확인합니다.")
    text = replace_once(text, "채점 결과, 성적 공개 범위를 확인합니다.", "채점 결과, 성적 공개 범위를 확인합니다. " + CLASSROOM)
    text = replace_once(text, "과제명과 이동 경로를 확인합니다.", "과제명과 이동 경로를 확인합니다. " + STUDENT)
    return replace_once(text, "접수 한 건만 늘고, 최신 점수와 이전 최고점이 구분되는지 확인합니다.",
                        "접수가 한 건만 늘고 채점 상태와 결과가 표시되는지 봅니다. 최신 점수와 이전 최고점을 구분하세요.")
