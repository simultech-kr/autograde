"""R10.19 review copy over the byte-pinned R10.18 catalog, CSP and print template."""
from hashlib import sha256
from pathlib import Path


_BASE = "43141cb83f17f43ca1afe15db2d702e378276e580470ff1281b46c2fdc5c8c84"

_HANDOFF = """<div id="audiences">
<p><b>학생</b>　해당 회차의 연습용 ZIP 한 개만 전달하세요. 연습 결과는 성적에 반영되지 않습니다.</p>
<p><b>교수자</b>　전용 파일 4개에는 정답과 비공개 채점 자료가 있습니다. 수업 폴더에 공유하지 마세요.</p>
<p><b>전산 담당자</b>　아래 원본 14개와 기관 전용 검토 ZIP 한 개를 배포 폴더의 VERIFY.html에서 대조하세요. 외부 배포 목록은 총 15개입니다. 검토 ZIP에는 원본 14개가 들어 있지 않습니다.</p>
</div>
"""

_REGRESSION = """<div id="regression">
<h3>Mac 학생 IDE 0.5.37 · 10회차 축제 매장별 정산</h3>
<p>과제를 수령한 뒤 연습 답안을 불러와 세 번 제출했습니다. 공개 예제 2개를 모두 통과해도 비공개 사례에서 감점될 수 있습니다.</p>
<dl class="attempts">
<div><dt>1차 제출</dt><dd>80점<small>이전 기록 없음</small></dd></div>
<div><dt>2차 제출</dt><dd>100점<small>이전 최고 80점</small></dd></div>
<div><dt>3차 제출</dt><dd>80점<small>이전 최고 100점</small></dd></div>
</dl>
<p><b>교수자 정산 기준</b>　최신 제출은 3차 80점, 공개 최고점은 2차 100점입니다. 두 기준 모두 CSV의 점수와 ZIP의 제출본이 일치했습니다. 개별 다운로드 3건도 제출 원본과 대조했습니다.</p>
<p>교수자 화면에 제출 내역이 자동 반영됐습니다. 정상 종료 후 임시 좌석과 작업 폴더가 정리됐습니다.</p>
<h3>브라우저 수업 · 같은 과제로 별도 시험</h3>
<p>비공개 초안 10개를 다음 수업에 새 ID로 복원하고 중복 선택을 차단했습니다. 정산 과제 한 개만 공개해 <b>첫 제출 80점 → 재제출 100점</b>과 이전 최고 80점을 확인했습니다.</p>
<p>IDE와 브라우저 모두 다른 회차의 답안을 선택하면 경고가 표시됐고 불러오기를 취소하면 작업 중인 코드가 유지됐습니다.</p>
<div class="links"><a href="verification/live.json">IDE 제출·정산 기록</a><a href="verification/batch.json">브라우저 수업 기록</a></div>
</div>
<h3>오프라인 연습 · 기존 HTML과 학생 ZIP 10개 재검증</h3>
<p>R10.18과 동일한 교수자용 HTML에서 회차별 예시 오답과 정답을 다시 실행했습니다. 공개 예제 2개와 비공개 사례 3개를 각 20점으로 계산한 모의 점수입니다.</p>
"""

_STYLE = """
#audiences p,#regression p{margin-top:8px}
.attempts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:16px 0}
.attempts div{background:var(--bg);border-radius:10px;padding:12px 16px}
.attempts div:last-child{background:var(--soft);color:var(--teal)}
.attempts dt{font-size:14px;font-weight:600}
.attempts dd{margin:0;font-size:24px;font-weight:700}
.attempts small{display:block;font-weight:400}
@media(max-width:550px){
 .attempts{grid-template-columns:1fr;gap:6px}
 .attempts div,.attempts dd{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
 .attempts div{padding:10px}.attempts dd{font-size:19px}.attempts small{font-size:13px}
}
"""


def index(release="R10.19") -> str:
    """Leave the data and CSP placeholders for the release builder to fill and hash."""
    raw = Path(__file__).with_name("semester_release_review.html").read_bytes()
    if sha256(raw).hexdigest() != _BASE:
        raise ValueError("R10.18 review template changed")
    page = raw.decode().replace("R10.18", "R10.19").replace("10.18.0", "10.19.0")
    page = page.replace("</style>", _STYLE + "</style>")
    page = page[:page.index("<p>교수자 파일 4개")] + _HANDOFF + page[page.index('<div class="files" id="downloads">'):]
    page = page[:page.index("<h3>Mac 앱에서")] + _REGRESSION + page[page.index('<ul id="scores">'):]
    page = (page[:page.index("<h3>Mac 시연용 IDE 실행")] +
            '<div class="links"><a href="verification/results.json">오프라인 재검증 기록</a>' +
            page[page.index('<a href="verification/delivery.json">'):])
    if release == "R10.20":
        page = (page.replace("R10.19", release).replace("10.19.0", "10.20.0").replace("0.5.37", "0.5.38")
                .replace("R10.18과 동일한 교수자용 HTML에서", "선택한 실습으로 바로 연결되는 교수자용 HTML에서")
                .replace("<h3>브라우저 수업", """<h3>한 대로 시연할 때</h3>
<p>학생 IDE에서 주변 서버 검색이 꺼지고 신뢰 서버 목록이 비어 있는지 확인했습니다.
임시 좌석에서 학생 창을 중단시켜 교수자 안내를 확인한 뒤 다시 열고 정상 종료했습니다.
학생 IDE는 Apple Silicon Mac과 macOS 13.5 이상이 필요합니다. 13.0~13.4에서는 브라우저로 제출하세요.</p>
<h3>브라우저 수업"""))
    elif release != "R10.19":
        raise ValueError("지원하지 않는 검토 버전입니다.")
    return page.replace(
        "비공개 초안 10개 복원 · 종합 실습 80점 → 100점 · 이전 최고 80점 · CSV와 제출물 ZIP 대조",
        "정산 실습 · IDE 최신 제출 3차 80점 · 공개 최고점 2차 100점 · CSV와 제출물 ZIP 대조",
    )
