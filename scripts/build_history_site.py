"""Build or verify the offline operations and report field kit for 3405e7cc80d5."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_site_review as review
from scripts.qa_files import _cli_path, _read, _require

VERSION = "3405e7cc80d5"
FOLDER = "Autograde-Portal-Site-Check-" + VERSION
COMMAND = "check_history_site.py"
PIN = "9cd0f8d920d048825240754ae76a377561a94f154dd8a1184bcd2f676b180958"
ERROR = "운영 이력·보고서 현장 점검 도구의 버전과 파일을 확인하세요."
# The installed manifest is serialized differently from the copy in the installer.
# Use deploy.release_id's canonical JSON, independently recomputed for both ZIPs.
MANIFESTS = {
    "standard": "0ad88b327a9f92300c2816a68307742d5fe1501b504b447fb3d685238929563d",
    "google": "4f838f86eedd63efb554342c10622f05155b38f3a60a127992736cbf862dc1b4",
}
# Pin the three R2 templates before embedding the deployment-specific workflow.
R2 = {
    "app.js": "f661e9357d74f0826f13985e941cc6ba3f5fb81a4e9b3b58fb19a1a2d6d41804",
    "index.html": "e5edf2294b44b76c3d9e3ea54c6d3928a2d7b55c19ecd77632a6d43f349526f3",
    "style.css": "b9e2d3ccb6420b944844e4f2fda557d051f99090e4bf192fd013e28759b9744b",
}
TASKS = [
    ["보고서만 저장", "보고서를 켠 Python 시험 과제에서 첫 학생이 초안만 저장했습니다. 담당 교수자가 학생별 작성 현황에서 보고서 저장과 코드 미제출을 확인했습니다."],
    ["과제 수령과 채점", "두 학생이 IDE에서 같은 과제를 받아 실행하고 제출해 각자의 결과를 확인했습니다."],
    ["코드만 제출", "두 번째 학생은 보고서를 쓰지 않았습니다. 교수자가 보고서 미저장과 코드 접수를 확인했습니다."],
    ["재제출과 보고서", "첫 학생이 첫 제출본을 보고서에 연결하고 재제출했습니다. 최신 점수와 이전 최고점이 구분되고 작성본의 최근 저장 이력에 첫 제출본이 남았습니다."],
    ["관리자 점검 이력", "개인 관리자가 서버·실습실 운영 → 수업 준비 → 점검 이력에서 같은 조건의 두 점검을 비교했습니다. 이력을 TXT로 저장하고 완료 시각과 항목별 결과를 대조했습니다."],
]


def _command():
    text = review.base._command().replace(review.VERSION, VERSION)
    text = review.base._once(text, review.COMMAND, COMMAND)
    for edition, old in review.base.MANIFESTS.items():
        text = review.base._once(text, old, MANIFESTS[edition])
    _require(sha256(text.encode()).hexdigest() == PIN, ERROR)
    compile(text, COMMAND, "exec")
    return text.encode()


def _template(name, text):
    once = review.base._once
    if name == "app.js":
        text = once(text, review.COMMAND, COMMAND)
        rows = ",\n".join("    " + json.dumps(row, ensure_ascii=False) for row in TASKS)
        text = review._section(text, '    ["과제 수령과 채점",', '    ["성적표 복원",', rows + ",")
        return once(text, "담당 교수자에게 관리자용 세부 진단은 보이지 않습니다.",
                    "담당 교수자는 관리자용 세부 진단과 점검 이력에 접근할 수 없습니다.")
    if name == "index.html":
        text = once(text, "현장 도구 2판 · <b>", "검토판 · <b>")
        text = once(text, "합성 분반과 테스트 학생 두 명을 사용하세요.",
                    "시험 분반과 학생 계정 두 개를 준비하세요. 첫 학생은 보고서를 먼저 저장하고 두 번째 학생은 코드만 제출합니다.")
        return once(text, '<fieldset><legend>설치판</legend>',
                    '<p class="tip">판 이름 미등록이 보이면 설치·지원에서 설치본 지문을 대조하세요. '
                    f'표준판 <code>{MANIFESTS["standard"][:16]}</code> · '
                    f'Google 연동판 <code>{MANIFESTS["google"][:16]}</code></p>\n'
                    '<fieldset><legend>설치판</legend>')
    return text


def _input(path, limit):
    if path == review.base.BASE / COMMAND:
        body = _command()
    elif path.parent == review.base.BASE / "gradebook_site" and path.name in R2:
        original = review._input(path, limit)
        _require(sha256(original).hexdigest() == R2[path.name], ERROR)
        body = _template(path.name, original.decode()).encode()
    else:
        return _read(path, limit)
    _require(0 < len(body) <= limit, ERROR)
    return body


def _packager():
    # Each call gets a private, pinned packager. Older verifiers keep their own inputs.
    pack = review.base._packager()
    pack.VERSION, pack.FOLDER, pack.COMMAND = VERSION, FOLDER, COMMAND
    pack.PIN, pack.ERROR, pack._read = PIN, ERROR, _input
    return pack


def files():
    return _packager().files()


def build(folder, *, check=False):
    return _packager().build(folder, check=check)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.output, check=args.check), sort_keys=True, indent=2))
    except (OSError, ValueError, KeyError):
        cli.error(ERROR)
