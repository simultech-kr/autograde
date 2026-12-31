"""Render the offline start page for one new server and its local grader."""

from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path

from scripts.classroom55 import BUILD_RELEASES as RELEASES
from scripts.classroom_trial import IMAGES

ASSETS = Path(__file__).resolve().parent / "assets"
TARGETS = {
    "macos-arm64": (
        "macOS · Apple Silicon",
        "Mac에서 Linux ARM64 컨테이너를 실행하는 로컬 Docker를 준비하세요.",
    ),
    "ubuntu-amd64": (
        "Ubuntu 24.04 · x86-64",
        "Ubuntu에서 python3.12-venv와 로컬 Linux x86-64 Docker를 준비하세요.",
    ),
    "ubuntu-arm64": (
        "Ubuntu 24.04 · ARM64",
        "Ubuntu에서 python3.12-venv, libatomic1과 로컬 Linux ARM64 Docker를 준비하세요.",
    ),
}
EDITIONS = {"standard": "표준판", "google": "Google 연동판"}


def _asset(name):
    return (ASSETS / name).read_text(encoding="utf-8")


def _hash(source):
    return (
        "'sha256-" + b64encode(sha256(source.encode()).digest()).decode("ascii") + "'"
    )


def _command(name, title, body):
    return (
        f'<div class="recipe"><div class="toolbar"><h3>{title}</h3>'
        f'<button type="button" disabled data-copy="{name}" aria-label="{title} 명령 복사">복사</button></div>'
        f'<pre tabindex="0" aria-label="{title} 명령"><code id="{name}">{escape(body)}</code></pre></div>'
    )


def render(target, edition, runner_image, *, number=55) -> bytes:
    """Only the selected, CPU-matched image may appear in the reference panel."""
    if (
        type(number) is not int or number not in RELEASES
        or not isinstance(target, str)
        or target not in TARGETS
        or not isinstance(edition, str)
        or edition not in EDITIONS
    ):
        raise ValueError("설치 대상과 판을 확인하세요.")
    digest = IMAGES[target.split("-")[1]]
    if (
        runner_image
        != f"docker.io/library/autograde-kit-python-312-{digest[:16]}@sha256:{digest}"
    ):
        raise ValueError("설치 기종과 채점 이미지 지문을 확인하세요.")
    setup = "python3.12 -ISB Autograde-Setup.pyz "
    check = "python3.12 -ISB check.py "
    css = _asset("guide.css")
    js = _asset("guide.js")
    policy = (
        "default-src 'none'; base-uri 'none'; connect-src 'none'; form-action 'none'; "
        f"style-src {_hash(css)}; script-src {_hash(js)}"
    )
    page = _asset("guide.html")
    page = page.replace("R10.49.55", f"R10.49.{number}").replace("R10.49.54", f"R10.49.{number - 1}")
    if number >= 57:
        # Leave the previous installation media byte-identical.
        anchor = '<h3 class="group">학생용 PC 두 대에서 시험</h3>'
        if page.count(anchor) != 1:
            raise ValueError("공용 PC 안내의 위치를 확인하세요.")
        page = page.replace(
            anchor,
            '<h3 class="group">교수자 공용 PC에서 확인</h3>'
            '<p>개인 교수자 계정으로 두 탭을 열고 한 탭에서 <strong>계정·포털 → 로그아웃</strong>을 누르세요. '
            '다른 탭으로 돌아가 이전 성적이 보이지 않는지 확인하세요. 연결이 끊겼다면 다시 연결해 로그아웃을 확인하세요.</p>'
            '<p>자동 새로고침 중에도 30분간 직접 사용하지 않으면 로그인이 끝납니다. '
            '계속 작업할 때는 종료 안내에서 <strong>계속 사용</strong>을 누르세요. 자리를 비울 때는 직접 로그아웃하세요.</p>'
            + anchor,
        )
    if number >= 58:
        page = page.replace(
            anchor,
            '<h3 class="group">수업 중 상태 확인</h3>'
            '<p>기관 관리자는 <strong>서버·실습실 운영</strong>에서 채점 현황, 수업 준비, 서버·백업, '
            '실습실 기기로 이동합니다. 기기 목록과 채점 현황은 화면을 보는 동안 15초마다 함께 갱신합니다. '
            '접수번호가 있다면 재제출에 앞서 대기와 진행 시간을 확인하세요.</p>'
            '<p>학생은 <strong>내 수업</strong>에서 분반을 열고 실습 과제, 학습 자료, 내 점수를 확인합니다. '
            '기관에서 사용할 수 있는 기능만 표시합니다.</p>' + anchor,
        )
    if number >= 59:
        page = page.replace(
            anchor,
            '<p>명단에 연결한 모의 학생이 <strong>내 수업</strong>에서 분반을 열 수 있는지 확인하세요. '
            '같은 과제를 다시 제출한 뒤 내 점수에서 이번 제출과 이전 최고점을 비교하세요. '
            '마감 후 공개 또는 수동 공개를 선택한 답안은 공개 전까지 이번 점수가 미확정으로 표시됩니다.</p>'
            '<p>채점이 늦으면 관리자가 <strong>채점 현황</strong>에서 작업자 부족과 동시 채점 한도 사용 중을 구분하세요. '
            '같은 답안을 반복 제출할 필요가 없습니다.</p>' + anchor,
        )
    if number == 60:
        page = page.replace(
            anchor,
            '<h3 class="group">학생이 교대하기 전에 확인</h3>'
            '<p>모의 학생으로 두 탭을 열고 한 탭에서 보고서를 작성하세요. 다른 탭에서 로그아웃을 누르고 '
            '확인창이 뜨면 <strong>계속 작업하기</strong>를 선택하세요. 원래 탭에서 보고서를 저장하고 '
            '다시 열어 작성한 내용이 남았는지 확인하세요.</p>'
            '<p>저장과 제출 접수 여부를 확인한 뒤 로그아웃하세요. 다음 모의 학생으로 로그인한 뒤에도 '
            '이전 탭에 새 학생의 수업이나 점수가 보이지 않아야 합니다.</p>' + anchor,
        )
    entries = {
        "__CSP__": policy,
        "__STYLE__": css,
        "__SCRIPT__": js,
        "__TARGET_KEY__": target,
        "__EDITION_KEY__": edition,
        "__TARGET__": TARGETS[target][0],
        "__REQUIREMENTS__": TARGETS[target][1],
        "__EDITION__": EDITIONS[edition],
        "__IMAGE__": escape(runner_image),
        "__LOGIN__": (
            "포털 계정을 사용하는 분반은 학생 로그인에서 학번·비밀번호를 선택하세요."
            if edition == "standard"
            else "분반에 맞게 학번·비밀번호 또는 Google 계정을 선택하세요. Google Classroom 명단 연결은 별도 설정입니다."
        ),
        "__GOOGLE__": (
            ""
            if edition == "standard"
            else "<p>Google 연동판은 기동 전에 설치 안내에 따라 클라이언트를 설정하고 "
            "<code>check-google</code>로 점검하세요. 실제 외부 계정 연결은 별도로 확인합니다.</p>"
        ),
        "__VERIFY__": _command("verify", "키트 파일 대조", check + "--verify-only"),
        "__CHECK__": _command("check", "장비와 채점기 확인", check + "--check"),
        "__GRADER__": _command(
            "grader", "채점 이미지 등록과 재검사", check + "--install-grader"
        ),
        "__DIRECTORY__": _command("directory", "설치 도구 폴더로 이동", "cd server"),
        "__PREFLIGHT__": _command("preflight", "설치 전 점검", setup + "check"),
        "__SETUP__": _command("setup", "새 서버 설치", setup + "install"),
        "__INSPECT__": _command("inspect", "설치 결과 대조", setup + "inspect"),
    }
    for key, value in entries.items():
        if page.count(key) != 1:
            raise ValueError("설치 안내 양식의 연결 지점을 확인하세요.")
        page = page.replace(key, value)
    return page.encode("utf-8")
