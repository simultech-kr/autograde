"""Offline instructions for a new .62 classroom, sharing the reviewed .61 role and setup flows."""
from scripts import build_server_delivery as server
from scripts.classroom55.pages import block, once, setup
from scripts.classroom61 import lesson, start
from scripts.portal_setup import operator_page, page
from scripts.portal_update import receipt_install as release
from scripts.site55.guide import _hash

VERSION = release.VERSION
SEAT_TOOL = f"Autograde-Seats-{release.previous.VERSION}.pyz"
FINAL = f"Autograde-Continuity-{VERSION}.zip"
RECEIPT = (
    "웹 답안을 제출하고 <b>접수번호를 한 번 자동으로 조회합니다</b>가 보이면 이 탭을 열어 두세요. "
    "조회할 때는 답안을 다시 보내지 않습니다. 대기가 끝나도 번호가 보이지 않으면 <b>접수번호만 조회</b>를 누르세요."
)
HISTORY = (
    "접수번호가 있으면 다시 보내지 마세요. 조회해도 기록이 없으면 교수자와 접수 여부를 확인하고 "
    "필요한 경우에만 마감 전에 직접 제출하세요. 조회 중에도 마감 시각은 바뀌지 않습니다."
)
REQUESTS = (
    "웹 답안 응답이 늦으면 <b>서버·실습실 운영 → 웹·IDE 요청 처리 → 웹 답안 요청</b>에서 대기와 거절을 확인하세요. "
    "관련 지연이나 오류가 관찰된 경우에만 표시됩니다. 요청 수에는 접수번호 조회도 포함됩니다."
)
RECOVERY = (
    f"장비를 반납할 예정이면 원본을 읽을 수 있을 때 별도 최종 백업 도구 <code>{FINAL}</code>의 안내를 확인하세요. "
    "이 도구는 통합 설치 ZIP에 들어 있지 않습니다. 원본을 중지하고 마지막 변경까지 대조한 뒤 발급한 기록과 "
    "독립 대장이 있어야 합니다. 발급 뒤 서버를 다시 시작했거나 변경 여부가 불분명하면 이전 기록을 사용하지 마세요."
)


def _home(target, edition, image):
    # The original renderer checks the edition, target and full CPU-specific image digest.
    html = start.render(target, edition, image).decode()
    html = html.replace(release.previous.VERSION, VERSION)
    html = once(html, "R10.49.60을 사용 중이라면 기존 장비용 갱신 ZIP을 별도로 요청하세요.",
                "빈 장비에 이 통합 ZIP 하나로 설치합니다. 이전 판을 먼저 설치할 필요가 없습니다. "
                "기존 서버를 갱신하는 경우에는 설치를 중단하고 해당 판의 별도 갱신 절차를 사용하세요.")
    html = once(html, "이 안내는 서버 단독판과 공통입니다. 여기서는 동봉된 채점 이미지의 사용 승인을 담당자에게 확인하세요.",
                "설치를 마치면 서버 설정 파일과 원본 통합 ZIP을 별도로 보관하세요.")
    html = once(html, "학생용 PC에 좌석 점검용 <code>.pyz</code>만 복사합니다.",
                f"학생용 PC에 좌석 점검용 <code>{SEAT_TOOL}</code>만 복사합니다. "
                "좌석 점검 도구는 이전 판을 그대로 사용합니다. 서버와 설치·운영 도구는 R10.49.62입니다.")
    html = once(html, "설치 ZIP에는 정답과 비공개 채점 자료가 있습니다.",
                "설치 ZIP에는 서버·웹 소스 코드와 정답, 비공개 채점 자료가 있습니다.")
    html = once(html, "<p>작성한 보고서를 저장하고 다시 열어 보세요.",
                f"<p>{RECEIPT} {HISTORY}</p>\n  <p>작성한 보고서를 저장하고 다시 열어 보세요.")
    html = once(html, "채점이 끝났다면 마감 후 공개와 수동 공개 설정을 점검합니다.</p>",
                f"채점이 끝났다면 마감 후 공개와 수동 공개 설정을 점검합니다.</p><p>{REQUESTS}</p>")
    html = once(html, "최신 사본이 없거나 파기 이력이 다르면 중단하세요.",
                "최신 사본이 없거나 파기 이력이 다르면 직접 대조 방식의 복원을 중단하세요.")
    html = once(html, "계정 권한과 제출 기록을 확인합니다.</p>",
                f"계정 권한과 제출 기록을 확인합니다.</p><p>{RECOVERY}</p>")
    return html.encode()


def _lesson(edition):
    html = lesson.render(edition).decode()
    html = once(html, lesson.VERSION, VERSION)
    html = once(html, "접수 여부가 불확실하면 <b>접수번호만 조회</b>를 누르세요. 접수번호가 있으면 다시 보내지 마세요.",
                f"{RECEIPT}</p>\n        <p>{HISTORY}")
    html = once(html, "<h3>제출 이력 대조</h3>",
                "<h3>제출 이력 대조</h3>"
                "<p>웹 제출 응답이 끊겼다면 학생에게 자동 조회가 끝날 때까지 같은 탭을 열어 두도록 안내하세요. "
                "<b>접수번호만 조회</b>로도 확인되지 않으면 해당 과제의 제출 시각과 접수번호를 함께 대조하세요. "
                "지난 제출 건과 구분하고 이미 접수된 답안은 다시 받지 마세요.</p>")
    html = once(html, "실습실 점검 도구로 포털과 채점 API를 확인하세요.",
                f"통합 ZIP의 좌석 점검 도구 <code>{SEAT_TOOL}</code>로 포털과 채점 API를 확인하세요.")
    html = once(html, "대기와 실제 채점 시간을 구분하세요.</p>",
                f"대기와 실제 채점 시간을 구분하세요.</p><p>{REQUESTS}</p>")
    html = once(html, "복원과 재제출을 확인할 때까지 원본을 보존하세요.</p>",
                f"복원과 재제출을 확인할 때까지 원본을 보존하세요.</p><p>{RECOVERY}</p>")
    html = once(html, "내부 평가용 · 시험 분반과 모의 계정을 사용하세요.",
                "미서명 내부 시험용 · 시험 분반과 모의 계정을 사용하세요.")
    return html.encode()


def standalone_lesson():
    """The portable instructor worksheet offers both login modes and no ZIP-relative links."""
    html = once(_lesson("google").decode(),
                '  <a class="back-to-kit" href="../START.html#classroom">← 수업 점검으로 돌아가기</a>\n',
                '')
    script = block(html, "<script>", "</script>")
    current = once(script, "  header.querySelector('.back-to-kit').remove();\n", "")
    html = once(once(html, _hash(script), _hash(current)), script, current)
    return once(html, "수업 개요의 <b>링크만 복사</b>로 분반 주소를 가져오세요.",
                "실제 분반에 설정한 로그인 방식을 고르세요. 수업 개요의 <b>링크만 복사</b>로 초대 주소를 가져오세요.").encode()


def _operator(screens):
    # The .62 operator retains the .61 login readiness label and IDE history checks.
    # Its report viewer must accept only .62, including the built-in sample report.
    html = operator_page.render(release.previous.VERSION, package=screens).decode()
    script = block(html, "<script>", "</script>")
    current = script.replace(release.previous.VERSION, VERSION)
    html = once(html, _hash(script), _hash(current))
    html = html.replace(release.previous.VERSION, VERSION)
    html = once(html, '<main id="main" tabindex="-1">',
                '<main id="main" tabindex="-1"><a class="jump" href="../START.html#operate">← 통합 설치 안내로 돌아가기</a>')
    html = once(html, "시험 장비에서 설치 계정으로 터미널을 엽니다. 작업 폴더에는",
                "설치 계정으로 통합 ZIP을 푼 <code>server/</code> 폴더에 들어가세요. 이 폴더에는")
    html = once(html, "최신 자료가 없다면 담당자와 복구 가능 범위를 검토하세요.",
                f"최신 사본이 없으면 아래 명령으로 복원하지 마세요.</p><p>{RECOVERY}")
    return html.encode()


def _manual(edition):
    text = server.guide_for("README.md", "START.html", release=release).decode()
    text = once(text, "서버 ZIP에 정답과 비공개 테스트가 들어 있습니다.",
                "통합 ZIP에 서버·웹 소스 코드, 정답과 비공개 테스트가 들어 있습니다.")
    text = once(text, "이미지 저장소와 실제 SHA-256 다이제스트는 채점기 담당자에게 받으세요.",
                "[장비 준비](../START.html#prepare)에서 동봉된 이미지의 지문과 격리 실행을 확인하세요.")
    text = once(text, "시험 장비의 비공개 작업 폴더에", "통합 ZIP을 푼 비공개 작업 폴더 `server/`에")
    text = once(text, "## 4. 관리자 만들기와 서비스 시작",
                "**복원할 수업이 있다면 여기서 멈추세요.** 서버 기동과 관리자 생성 전에 "
                "[백업과 복원 절차](OPERATE.md)를 확인하세요.\n\n## 4. 관리자 만들기와 서비스 시작")
    if edition == "standard":
        begin = "**Google 연동판만**"
        text = once(text, begin + block(text, begin, '\n```sh\npython3.12 -ESB "$deploy" start'), "")
    return (text + "\n[통합 설치 절차로 돌아가기](../START.html#install) · [첫 수업 안내](../classroom/START.html#teacher)\n").encode()


def _operations(edition):
    text = server.guide_for("OPERATE.md", "OPERATE.html", release=release).decode()
    text = once(text, "작업 폴더에 `Autograde-Operate.pyz`", "통합 ZIP을 푼 `server/` 폴더에 `Autograde-Operate.pyz`")
    text = once(text, "이 도구는 최신 사본 없는 복원을 지원하지 않습니다.",
                "이 도구는 최신 사본 없는 복원을 지원하지 않습니다.\n\n" +
                RECOVERY.replace("<code>", "`").replace("</code>", "`"))
    text = once(text, "복원 연습에 성공하면 백업 ID를 기록합니다.",
                "신청과 수강 배정, 공식 접수·채점·공개 건수, IDE 저장본과 확장 배포 이력을 대조합니다. "
                "복원 연습에 성공하면 백업 ID를 기록합니다.")
    text = once(text, "같은 판, 기관 ID, 절대 경로", "같은 R10.49.62 설치판, 기종, 설치 ID, 절대 경로")
    if edition == "standard":
        text = once(text, "인증서와 Google 연동 파일은", "인증서와 키는")
    return (text + "\n[통합 설치 안내의 운영·복원](../START.html#operate) · [서버 설치 안내](README.md)\n").encode()


def render(target, edition, image) -> dict[str, bytes]:
    """Generate instructions only. The builder supplies binaries, compact notices and hashes."""
    home = _home(target, edition, image)
    screens = server.Pages(edition, target)
    return {
        "START.html": home,
        "classroom/START.html": _lesson(edition),
        "server/START.html": setup(page.render(VERSION, package=screens), image),
        "server/README.md": _manual(edition),
        "server/OPERATE.html": _operator(screens),
        "server/OPERATE.md": _operations(edition),
    }
