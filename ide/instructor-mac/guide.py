"""Derive the offline Autograde Class app guide from the reviewed R10.14 presentation."""
from hashlib import sha256


# Pins the input of adapt(), including the CSP and all four embedded demonstration screens.
_SHOWCASE_SHA256 = "84ddb044d4d33be2040c4ca71c63668df8219422f466c6a310dc123c629539a9"

_STYLE = """
.start .path{margin:10px 0 0;font-weight:650;color:#075d57}
.routes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:22px 42px;
  padding:18px 0 22px;margin:18px 0;border-block:1px solid #d9e2e7}
.routes h3{margin:0 0 6px;color:#075d57}
.routes p{font-size:15px}
.routes p+p{margin-top:10px}
@media(max-width:760px){.routes{grid-template-columns:minmax(0,1fr);gap:18px}}
@media print{.routes,li{break-inside:avoid}}
"""

_START = """<div class="start"><strong>교수자용 Mac 앱 설치와 실행</strong>
<p>Apple Silicon Mac(arm64) · macOS 13 이상</p>
<p>시연할 교수자 계정으로 ZIP을 풉니다. Finder에서 <b>이동 → 홈</b>을 선택하고 내 응용 프로그램 폴더
(<code>~/Applications</code>)에 <b>Autograde Class.app</b>을 넣어 여세요.
폴더가 없다면 홈에 Applications 폴더를 만드세요. 앱이 수업 환경을 자동 점검합니다.</p>
<p>교수자용 앱에는 정답이 포함됩니다. 다른 계정과 공유하는 응용 프로그램 폴더나 학생 좌석에는 넣지 마세요.</p>
<p class="path">실습 선택 → 반복문 → 브라우저 또는 IDE → 수업 시작</p></div>
<details><summary>학기 실습 10개를 준비하려면</summary>
<p>앱 상단의 <b>학기 실습 10개</b>에서 문제와 채점 항목을 살펴보세요. 학생에게 보낼 실습의 <b>학생용 연습 ZIP</b>을 받습니다. 이 과정은 오프라인으로 진행할 수 있습니다.</p>
<p>다음 수업까지 저장하려면 개인 Mac에서 <b>내 과제 이어 쓰기</b>를 켜고 <b>수업 시작</b>을 누르세요.
교수자 화면 <b>과제 소개 → 학기 실습 10개 구성</b>에서 필요한 실습을 고르고 <b>선택 실습으로 초안 만들기</b>를 누릅니다.
기본 예제와 별개로 비공개 초안이 생깁니다. 각 과제의 일정과 채점 기준을 확인하고 검증 후 공개하세요.</p>
<p>일괄 등록한 실습이 있는 보관함은 R10.18부터 지원합니다. 이전 버전이 필요하면 업그레이드 전에 보관 파일을 따로 복사하세요.</p></details>
<details><summary>직접 만든 과제를 다음 수업에서도 편집하려면</summary>
<p>수업을 시작하기 전에 <b>내 과제 이어 쓰기</b>를 켭니다. 기본값은 꺼짐입니다.
정답도 파일에 담기므로 교수자 개인 Mac에서만 사용하세요.</p>
<p>과제 편집 화면에서 영역별로 <b>저장</b>한 뒤 교수자 시연 화면의 보관 개수를 확인합니다.
기본 예제, 저장하지 않은 입력, 모의 학생의 제출물과 점수는 보관하지 않습니다. 과제를 삭제하면 보관함에서도 삭제됩니다.</p>
<p>다음 수업에서도 같은 옵션을 켜고 <b>비공개 초안 열기</b>를 누릅니다. 일정을 다시 확인하고 검증 후 공개하세요.
마감 후 결과 공개 방식만 마감 시각을 유지합니다. 다른 수업의 성적과 제출물은 별도로 내려받으세요.</p>
<p>앱에서 <b>보관 파일 보기</b>로 위치를 확인합니다. 보관 파일을 지우려면 수업과 앱을 종료한 뒤 휴지통으로 옮깁니다.
학생용 ZIP에는 이 보관 파일이 들어가지 않습니다.</p></details>"""

_ROUTES = """<p>앱의 <b>실습 선택</b>에서 반복문, 조건문, 리스트, 딕셔너리 중 하나를 고르세요.
이 안내의 네 화면과 점수는 <b>반복문</b> 실습 예시입니다.</p>
<div class="routes">
<div><h3>브라우저에서 연습만 할 때</h3>
<p>Python이나 Docker가 없어도 <b>연습 화면 열기</b>로 일부 오류가 있는 예제를 실행할 수 있습니다.
Chrome을 권장하며, 설치되어 있지 않으면 기본 브라우저로 열립니다.</p>
<p><b>학생용 ZIP 저장</b>을 누르면 선택한 실습 한 개의 시작 코드만 제공하는 연습 파일을 받습니다.
정답과 채점 자료가 든 교수자 앱은 공유하지 마세요.</p></div>
<div><h3>학생 답안을 채점할 때</h3>
<p>arm64 Python 3.12와 Git을 준비하세요. Docker Desktop에서 로컬 Linux 엔진과 containerd 이미지 저장소를 사용합니다.
처음 설치할 때는 3 GiB 이상의 여유 공간이 필요합니다.</p>
<p>자동 점검에서 안내한 문제를 해결한 뒤 <b>다시 점검</b>을 누르세요. 준비가 되면 <b>수업 시작</b>을 누릅니다.</p></div>
</div>
<h3>브라우저로 시연하기</h3>
<p>수업 시작 전에 <b>브라우저</b>를 선택합니다. 학생 IDE를 설치하지 않고 모의 학생으로 제출합니다.
<b>학생 실습 → 브라우저에서 수령하기</b>를 누르고 코드를 작성하거나 저장한 main.py를 가져오세요.
<b>답안 제출</b> 후 점수와 힌트를 읽고 코드를 고쳐 <b>수정 답안 재제출</b>을 누르세요.
<b>결과 분석</b>에서 최신 점수와 이전 최고점을 확인합니다. 필요한 파일을 저장한 뒤 <b>수업 종료</b>를 누릅니다.</p>
<h3>학생 IDE로 시연하기</h3>
<ol><li><h3>반복문 예제 실행하기</h3>
<p>앱에서 <b>연습 화면 열기</b>를 선택하고 브라우저에서 <b>예제 실행</b>을 누릅니다.
3개 중 2개 통과를 확인하고 <b>저장 → 파일 저장</b>으로 main.py를 과제 폴더 밖에 저장하세요.</p></li>
<li><h3>학생 IDE로 과제 받기</h3>
<p>교수자 화면의 <b>학생 실습 → 학생 IDE 열기</b>를 누릅니다. 제한 모드에서는 이번에 열린 빈 작업 폴더만 신뢰하세요.
화면 공유를 멈추고 <b>학생 실습 → 수령 코드 발급</b>에서 코드를 복사합니다. 학습 홈에 붙여 넣고 <b>코드로 연결</b>을 누르세요.</p></li>
<li><h3>첫 답안 공식 제출하기</h3>
<p><b>연습한 .py 가져오기</b>로 기존 코드와 비교한 뒤 <b>main.py에 적용</b>하고 ⌘S로 저장합니다.
공개 예제를 실행한 뒤 <b>공식 제출 · 서버 채점 → 본인 작업물 확인 후 제출</b>을 누릅니다.</p></li>
"""

_FINISH = """<li><h3>교수자 화면에서 대조하기</h3>
<p>교수자 탭을 닫았다면 앱의 <b>교수자 화면 열기</b>로 돌아갑니다.
<b>결과 분석 → 학기 과제 정산</b>에서 기준을 정한 뒤 제출물 ZIP과 CSV를 받아 점수와 제출 코드를 대조하세요.</p></li>
<li><h3>학생 IDE부터 종료하기</h3>
<p>학생 IDE에서 <b>공용 실습 종료 · 저장 확인</b>을 누릅니다.
IDE가 닫힌 뒤 교수자 앱에서 <b>수업 종료</b>를 누르세요. 브라우저에서 받은 답안과 클립보드는 직접 정리합니다.</p></li></ol>
"""

_INSTALL = """<details><summary>설치나 점검이 중단될 때</summary>
<p>이 앱은 로컬 임시 서명한 교수자 시험판입니다. macOS가 실행을 제한하면 기관의 승인된 설치 절차를 이용하세요.
앱이 열리면 점검 결과를 확인하세요. Docker Desktop을 사용하는 경우 엔진이 시작될 때까지 기다린 뒤 <b>다시 점검</b>을 누르세요.</p></details>
"""


def _mode_checks(page: str) -> str:
    """Keep previous reviewed guides intact while explaining the new mode checks."""
    page = page.replace(
        "<p>Apple Silicon Mac(arm64) · macOS 13 이상</p>",
        """<p>Apple Silicon Mac(arm64)에서 실행합니다.</p>
<p><b>브라우저 제출</b> · macOS 13.0 이상<br><b>학생 IDE 제출</b> · macOS 13.5 이상</p>""")
    page = page.replace(
        "실습 선택 → 반복문 → 브라우저 또는 IDE → 수업 시작",
        "실습 선택 → 반복문 → 제출 방식 선택 → 수업 시작")
    page = page.replace(
        "처음 설치할 때는 3 GiB 이상의 여유 공간이 필요합니다.</p>",
        """두 방식 모두 시스템 임시 공간에 1 GiB 이상 필요합니다. 사용자 캐시에는 학생 IDE 첫 설치 시 3 GiB,
이미 설치한 IDE를 다시 쓰거나 브라우저로 제출할 때는 1 GiB 이상 필요합니다.</p>
<p><b>제출과 자동채점</b>에서 제출 방식을 바꾸면 <b>수업 환경</b>을 다시 점검합니다.
macOS 13.0~13.4에서는 <b>브라우저로 전환</b>을 누르세요.</p>""")
    page = page.replace(
        "준비가 되면 <b>수업 시작</b>을 누릅니다.",
        "<b>수업 준비 완료</b>가 표시되면 <b>수업 시작</b>을 누릅니다.")
    return page.replace(
        "<h3>학생 IDE로 시연하기</h3>",
        """<h3>학생 IDE로 시연하기</h3>
<p>교수자 앱에서 여는 학생 IDE 0.5.38은 이 Mac의 시연 서버(<code>127.0.0.1</code>)에 연결합니다.
이 시연에서는 주변 서버 자동 검색이 꺼져 있습니다. 학습 홈에서 서버를 찾거나 주소를 입력할 필요가 없습니다.</p>""")


def adapt(original: bytes, *, release="R10.18") -> bytes:
    """Update launch instructions only. Reject any unreviewed template or screen change."""
    if not isinstance(original, bytes) or sha256(original).hexdigest() != _SHOWCASE_SHA256:
        raise ValueError("R10.14 시연 안내와 승인된 화면이 일치하지 않습니다.")
    page = original.decode("utf-8")
    page = page.replace("반복문 실습 시연 · Autograde Python", "Mac 수업 시연 · Autograde Class")
    page = page.replace("<b>Autograde <i>Python</i></b>", "<b>Autograde <i>Class</i></b>")
    page = page.replace("</style>", _STYLE + "</style>")
    page = page.replace("교수자 시연 · 반복문과 조건문", "Python 수업 시연 · 반복문 예시")
    page = page[:page.index('<div class="start">')] + _START + page[page.index("</section>"):]
    page = page[:page.index("<p>교수자 Mac에는")] + _ROUTES + page[page.index("<li><h3>힌트를 읽고"):]
    page = page[:page.index("<li><h3>교수자 화면에서")] + _FINISH + page[page.index("</section>\n<details>"):]
    page = page[:page.index("<details><summary>설치가")] + _INSTALL + page[page.index("</main>"):]
    if release in ("R10.19", "R10.20", "R10.21", "R10.22", "R10.23"):
        page = page.replace("화면 공유를 멈추고", "폴더 신뢰 설정이 열려 있으면 닫고 <b>Autograde 학습 홈</b>으로 돌아갑니다. 화면 공유를 멈추고")
        page = page.replace("기존 코드와 비교한 뒤", "과제명과 함수를 비교합니다. 다른 과제의 함수가 보이면 <b>다른 파일 선택</b>을 누르세요. 파일이 맞으면")
        page = page.replace("점수와 제출 코드를 대조하세요.", "점수와 제출 코드를 대조하세요. 예를 들어 80점, 100점, 80점 순서라면 <b>최신 제출</b>은 3차 답안, <b>공개 최고점</b>은 2차 답안입니다.")
    elif release != "R10.18":
        raise ValueError("지원하지 않는 교수자 앱 버전입니다.")
    if release in ("R10.20", "R10.21", "R10.22", "R10.23"):
        page = _mode_checks(page)
    if release in ("R10.21", "R10.22", "R10.23"):
        page = page.replace("필요한 실습을 고르고 <b>선택 실습으로 초안 만들기</b>를 누릅니다.",
                            "실습을 고릅니다. 첫 수령 시작과 마감을 입력하고 <b>주간 일정 미리보기</b>를 누릅니다. "
                            "휴강 주에는 <b>한 주 미루기</b>를 누르고 날짜를 확인한 뒤 초안을 만듭니다. "
                            "일정은 비워 두고 나중에 정해도 됩니다. <b>과제 관리 → Python 학기 일정</b>에서 상태를 확인합니다.")
        page = page.replace("일괄 등록한 실습이 있는 보관함은 R10.18부터 지원합니다.",
                            "일정이 있는 학기 실습 초안을 저장한 보관함은 R10.21부터 열 수 있습니다.")
        page = page.replace("마감 후 결과 공개 방식만 마감 시각을 유지합니다.",
                            "학기 실습 구성으로 만든 비공개 초안의 날짜는 유지됩니다. 이미 공개한 과제와 개별 등록 과제는 "
                            "마감 후 결과 공개에 필요한 마감 시각만 남깁니다.")
    if release in ("R10.22", "R10.23"):
        page = page.replace("학기 일정</b>에서 상태를 확인합니다.",
                            "학기 일정</b>에서 <b>기본 실습 일괄 검증</b>을 엽니다. 학생과 화면 공유를 멈추고 "
                            "선택할 회차의 코드와 예상 점수를 확인한 뒤 검증합니다. 검증 후에도 과제는 비공개입니다. "
                            "직접 수정한 초안과 새 버전은 개별 검증하세요.")
        page = page.replace("비공개 초안의 날짜는 유지됩니다.",
                            "비공개 초안의 날짜는 유지됩니다. 같은 회차의 여러 버전은 각각 저장하며 "
                            "학기 일정에는 최신 비공개 초안이 우선 연결됩니다.")
    if release == "R10.23":
        page = page.replace("직접 수정한 초안과 새 버전은 개별 검증하세요.",
                            "검증 실패나 중단이 표시되면 해당 회차를 열어 원인을 확인하세요. "
                            "<b>기본 실습 일괄 검증</b>에서 실패한 회차만 다시 선택할 수 있습니다. "
                            "마감이 지난 초안은 일정을 먼저 수정하세요. 직접 수정한 초안과 새 버전은 개별 검증하세요.")
    return page.replace("R10.14 교수자 시험판", release + " 교수자 시험판").encode("utf-8")
