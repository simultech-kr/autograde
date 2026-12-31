"""Self-contained, per-machine entry point for the internal R10.49.61 classroom."""
from html import escape
from pathlib import Path
import re

from scripts.classroom55.guide import EDITIONS, TARGETS
from scripts.classroom_trial import IMAGES
from scripts.qa_files import _read
from scripts.site55.guide import _hash


ASSETS = Path(__file__).resolve().parent / "start_assets"
CHECK = "python3.12 -ISB check.py "
SETUP = "python3.12 -ISB Autograde-Setup.pyz "
DEPLOY = 'python3.12 -ESB "$deploy" {action} --profile "$profile"'
LOCATION = r"""root=$(python3.12 -ISB -c 'import json; print(json.load(open("classroom.json", encoding="utf-8"))["install_dir"])')
printf '%s\n' "$root"
deploy="$root/source/scripts/deploy/deploy.py"
profile="$root/deployment.json" """
# Finish reading both values in a single compound command before the shell runs it.
# Do not put a default identity or credentials in the clipboard or in the guide.
ADMIN = """(
  printf '관리자 아이디 입력 → ' &&
  IFS= read -r admin_id &&
  printf '표시 이름 입력 → ' &&
  IFS= read -r admin_name &&
  """ + DEPLOY.format(action="init-admin") + ' --username "$admin_id" --name "$admin_name"\n)'


def _asset(filename):
    return _read(ASSETS / filename, 48 << 10).decode("utf-8").replace("\r\n", "\n")


def _command(key, title, content):
    return (f'<div class="recipe"><div class="bar"><h3>{title}</h3>'
            f'<button type="button" data-copy="{key}" disabled aria-label="{title} 명령 복사">복사</button></div>'
            f'<pre hidden tabindex="0" aria-label="{title} 명령"><code id="{key}">{escape(content)}</code></pre></div>')


def render(target, edition, runner_image) -> bytes:
    """Only choices from the pinned host/edition matrix are rendered into the HTML."""
    if (type(target) is not str or target not in TARGETS
            or type(edition) is not str or edition not in EDITIONS):
        raise ValueError("지원하는 장비와 설치판을 선택하세요.")
    digest = IMAGES[target.split("-")[1]]
    image = f"docker.io/library/autograde-kit-python-312-{digest[:16]}@sha256:{digest}"
    if type(runner_image) is not str or runner_image != image:
        raise ValueError("장비와 채점 이미지의 지문이 일치하지 않습니다.")
    style, script = _asset("start.css"), _asset("start.js")
    policy = ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
              f"style-src {_hash(style)}; script-src {_hash(script)}")
    google = ""
    login = "모의 학생의 학번과 비밀번호로 로그인합니다."
    if edition == "google":
        google = (
            '<h3>Google 로그인 연결</h3>'
            '<p>설치 폴더의 <code>source/docs/operations/google-classroom.md</code>에서 웹 클라이언트와 '
            '리디렉션 주소를 확인합니다. 소유자만 읽도록 설정한 <code>google-oauth.local.json</code>을 설치 폴더에 두세요.</p>'
            + _command("google", "Google 설정 확인", DEPLOY.format(action="check-google"))
            + '<p>이 명령은 로컬 설정만 점검합니다. 기관 플러그인을 설정한 뒤 모의 계정으로 외부 로그인을 확인하세요.</p>'
        )
        login = "분반에 설정한 학번·비밀번호 또는 Google 계정으로 로그인합니다. Google Classroom 명단 연결은 별도로 설정합니다."
    values = dict(
        CSP=policy, STYLE=style, SCRIPT=script, TARGET_KEY=target, EDITION_KEY=edition,
        TARGET=TARGETS[target][0], REQUIREMENTS=TARGETS[target][1], EDITION=EDITIONS[edition],
        IMAGE=escape(image), LOGIN=login, GOOGLE=google,
        VERIFY=_command("verify", "설치 파일 대조", CHECK + "--verify-only"),
        CHECK=_command("check", "격리 실행 확인", CHECK + "--check"),
        GRADER=_command("grader", "채점 이미지 등록과 재검사", CHECK + "--install-grader"),
        DIRECTORY=_command("directory", "도구 폴더로 이동", "cd server"),
        PREFLIGHT=_command("preflight", "설치 전 점검", SETUP + "check"),
        SETUP=_command("setup", "서버 설치", SETUP + "install"),
        INSPECT=_command("inspect", "설치 결과 대조", SETUP + "inspect"),
        LOCATION=_command("location", "설치 경로 확인", LOCATION.strip()),
        ADMIN=_command("admin", "개인 관리자 생성", ADMIN),
        START=_command("start", "서비스 시작", DEPLOY.format(action="start")),
        RUNNING=_command("running", "실행 상태 확인", DEPLOY.format(action="status")),
        NEWPROXY=_command("new-proxy", "독립 프록시 시작", DEPLOY.format(action="proxy-start")),
        PROBE=_command("probe", "포털과 채점 API 확인", DEPLOY.format(action="check")),
        HEALTH=_command("health", "설치 상태와 접속 경로 점검", "python3.12 -ISB Autograde-Operate.pyz status"),
    )
    template = _asset("start.html")
    marker = r"__([A-Z_]+)__"
    if sorted(re.findall(marker, template)) != sorted(values):
        raise ValueError("설치 안내에 빠지거나 중복된 항목이 있습니다.")
    return re.sub(marker, lambda m: values[m[1]], template).encode("utf-8")
