"""Adapt the issued .48 guide for the same-edition .48 to .49 update."""
from . import next_guide
from ..build_web_maintenance import replace_once

ARCHIVE = "Autograde-Portal-Update-R10.49.49.zip"
GRADING = """## 채점 결과 확인

학생 화면은 제출 접수 후 첫 1분 동안 채점 중이면 1초마다, 대기 중이거나 점수 공개를 기다릴 때는
3초마다 상태를 조회합니다. 평소 조회 간격은 15초입니다. 이 간격은 채점 완료 시간을 보장하지 않습니다.

같은 채점기에서 동일한 실행 이미지 검사가 이미 진행 중이면 그 결과를 함께 사용합니다.
검사가 끝난 뒤에는 결과를 저장해 두지 않습니다. 채점 기준은 유지하며 Docker 이미지를 교체하지 않습니다.
"""
PROXY = """## 공용 IP 실습실의 Nginx 설정 검토

R10.49.49 신규 설치용 Nginx 예시는 학생 가입과 수강 인증의 요청 한도를 로그인과 분리합니다.
**이번 갱신은 기존 Nginx 설정을 변경하지 않습니다.** 기존 서버에서는 전산 담당자가 다음 내용을 검토하세요.

1. R10.49.48의 기본 전용 설정을 사용한다면 별도로 검증한
   `Autograde-Portal-Lab-Proxy-R10.49.48.zip`의 안내에 따라 `portal_lab_proxy.py`로 검토용 사본을 만듭니다.
   학교 공용 프록시, 수정한 설정 또는 이미 두 경로를 분리한 설정에는 도구를 적용하지 마세요.
2. 이미 분리한 설정도 담당자가 직접 검토합니다. 적용 중인 설정을 신규 설치 예시 또는 검토용 사본과 비교하세요.
   학생 웹 서버의 `/student/api/register`와 `/student/api/activate`에
   각각 별도 요청 제한을 두고, 로그인 한도·접근 제어·인증서·전달 주소가 유지되는지 확인하세요.
3. 기관의 변경 절차에 따라 별도 시험망에서 문법과 접속을 검증합니다. 같은 IP의 모의 학생으로
   가입, 수강 인증, 재로그인과 제출을 차례로 확인하세요. 문제가 생기면 접수를 닫고 기존 설정을 보존하세요.
"""


def render(name):
    text = next_guide.render(name).replace("R10.49.48", "R10.49.49").replace("R10.49.47", "R10.49.48")
    if name == "README.md":
        text = text.replace(" .48", " .49").replace(" .47", " .48")
        text = replace_once(text, "기존 수업·자료·성적, Python 채점기와 SQLite 스키마 28을 유지합니다.",
                            "기존 수업·자료·성적과 SQLite 스키마 28을 유지합니다. 학생의 채점 상태 조회를 개선합니다.")
        text = replace_once(text, "별도 Setup 패키지를", "별도 운영자 ZIP에서 선택한 설치판을")
        return replace_once(text, "## 준비와 전환", GRADING + "\n" + PROXY + "\n## 준비와 전환")
    if name == "START.html":
        text = replace_once(text, "과제 관리 화면과 수업 시작 준비 점검을 갱신합니다. 채점기는 그대로입니다.",
                            "학생의 채점 상태 조회를 개선합니다.")
        text = replace_once(text, "갱신 도구는 Nginx와 네트워크 설정을 변경하지 않습니다.",
                            "기존 Nginx 설정은 바뀌지 않습니다. 신규 설치의 학생 가입·수강 인증 한도 분리는 "
                            "README.md의 공용 IP 실습실 안내에 따라 별도로 검토하세요.")
        return replace_once(text, "접수가 한 건만 늘었는지 확인합니다.",
                            "채점 상태와 결과가 표시되고 접수가 한 건만 늘었는지 확인합니다.")
    return replace_once(text, "접수 한 건만 늘고, 최신 점수와 이전 최고점이 구분되는지 확인합니다.",
                        "접수가 한 건만 늘고 채점 상태와 결과가 표시되는지 봅니다. 최신 점수와 이전 최고점을 구분하세요.")
