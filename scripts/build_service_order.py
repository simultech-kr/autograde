"""One selected, signed installation for a new school. Never stage a previous portal."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_history_inspect as inspector, build_offline_order as prior
from scripts import build_service_delivery as original, build_service_offline as cache
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _require

CATALOG = "ca321d507b46a88cc40a3260e6faf6dc96ff4cba5e7631d4c3b7f1ee6693318f"
INSPECTOR = "5e63a9d3789840c09afe2803cf4d0de00a4658d42247516d7e9022034e85bfcb"
DEPLOY = "3ec8342fc9f99d9ed989774edbb79c5da0972932e51b579dc69f7ddcc78b311e"
PROFILES_PIN, profiles = cache.PROFILES_PIN, cache.profiles
TOOL, digest, ERROR = prior.TOOL, prior.digest, prior.ERROR
intake = original.intake
FOLDER = "Autograde-Offline-Intake-" + intake.RELEASE
offline = _private(prior.offline, "847f2fab79f957801ce3db64324d1b88f20067b6436f8bb34f97379a8320a251")
offline.intake = intake
io, trust = offline.io, offline.trust
_require(intake.RELEASE == cache.VERSION and intake.COUNTS == cache.lab.SOURCE_COUNTS
         and set(offline.TARGETS) == set(cache.TARGETS) and set(offline.LABELS) == set(cache.PYTHON), ERROR)


def _with_inspection(files):
    """Embed the reviewed, read-only inspector. No import of the installed server."""
    engine = _private(inspector.original, inspector.ENGINE_PIN)
    engine.PINS["scripts/deploy/deploy.py"] = DEPLOY
    # The template accepts two versions. This receiver admits exactly one.
    engine.current = engine.previous = SimpleNamespace(
        RELEASE=intake.RELEASE, VERSION=intake.RELEASE, MANIFESTS=cache.lab.MANIFESTS)
    code = engine.files()[inspector.COMMAND]
    _require(digest(code) == INSPECTOR, ERROR)
    with ZipFile(BytesIO(code)) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    parts["inspection.py"] = parts.pop("__main__.py")
    _require(not parts.keys() & files.keys(), ERROR)
    main = """import sys
if sys.argv[1:2] == ['inspect']:
    from inspection import main as inspect
    raise SystemExit(inspect())
if sys.argv[1:] in (['--help'], ['-h']):
    print('설치 중단 점검은 inspect --help에서 확인하세요.')
""".encode() + files["__main__.py"]
    compile(main, "__main__.py", "exec", dont_inherit=True)
    return prior._bundle({**files, **parts, "__main__.py": main})


def guide(edition, target):
    """A received order displays only the selected OS, architecture, edition and kit."""
    offline.names(edition, target)
    key = edition + "-" + target
    record = profiles()[key]
    page = replace_once(prior.guide(edition, target).decode(), prior.intake.RELEASE, intake.RELEASE)
    page = replace_once(page, "Python 수업 서버를 새 시험 장비에 설치합니다. 준비한 설치판과 장비가 맞는지 확인하세요.",
                        "새 시험 장비 전용입니다. START-HERE.md 1~2단계에서 채점 이미지와 기관 설정을 먼저 준비하세요.")
    page = replace_once(page, "설치 도우미의 ‘설치 중단 점검’을 먼저 실행하세요.",
                        f"설치 작업이 끝난 뒤 아래 명령으로 최초 설정과 설치 기록을 대조하세요. "
                        f"준비 폴더에서 실행하며 <code>receiver</code>는 확인한 수령 도구의 절대 경로입니다."
                        f'<pre>python3.12 -ISB "$receiver" inspect --source "$PWD/Autograde-Institution-Python/source" '
                        f'--profile "$PWD/Autograde-Institution-Python/classroom.local" --release {intake.RELEASE} '
                        f'--expect {edition}</pre>점검은 설치를 다시 실행하거나 파일을 변경하지 않습니다.')
    script, = re.findall(r"<script>(.*?)</script>", page, re.S)
    previous, = re.findall(r"^const records = (.+);$", script, re.M)
    current = replace_once(script, previous, json.dumps({key: [record["sha256"], record["bytes"]]}, separators=(",", ":")))
    current = replace_once(current, "Apple Silicon에서 두 판의 신규 설치와 반복 설치를 확인했습니다.",
                           "Apple Silicon Mac에서 파일 확인부터 시작하세요. 설치가 끝날 때까지 학생 접속을 닫아 두세요.")
    current = replace_once(current, "ARM64 가상 서버에서 두 판의 설치, HTTPS 접속과 모의 수업 채점을 확인했습니다.",
                           "이 버전은 설치 입력만 확인했습니다. Ubuntu 24.04 ARM64 시험 장비에서 단계를 확인하세요.")

    def csp(body):
        return "script-src 'sha256-" + b64encode(sha256(body.encode()).digest()).decode() + "'"

    return replace_once(replace_once(page, script, current), csp(script), csp(current)).encode()


# Keep the original four-file receiver and two-signature transaction. The issuer
# creates a single cache inside its staging directory only after both checks.
_engine = _private(prior, "042b09fb3a35a4c661c6fcb67a61e184f4e8bc2bb5f2863ef8a185ecb5cd153d")
_engine.intake, _engine.offline, _engine.original = intake, offline, original
_engine.build_portal_offline, _engine._bundle = cache, _with_inspection
_engine.FOLDER, _engine.CATALOG = FOLDER, CATALOG
_engine.guide, _engine.profiles = guide, profiles
catalog, handout, publish, issue, main = _engine.catalog, _engine.handout, _engine.publish, _engine.issue, _engine.main


if __name__ == "__main__":
    raise SystemExit(main())
