"""Build or verify the offline post-installation and post-upgrade checklist for schema 29."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_history_site as prior
from scripts.build_readiness_update import _archive
from scripts.portal_update import deadlines_release as release
from scripts.qa_files import _cli_path, _read, _require

VERSION = "3d1ca87cd4ba"
FOLDER = "Autograde-Portal-Site-Check-" + VERSION
COMMAND = "check_deadlines_site.pyz"
PIN = "6663c1ef26a94b25086a33fece905e289f5ad4d8a49ec55e30df2f1e4745f9fc"
ERROR = "학생별 마감판 현장 점검 도구의 판과 지문을 확인하세요."

# deploy.release_id serializes sorted JSON with spaces. The update engine
# independently pins the compact representation in deadlines_release.RELEASES.
MANIFESTS = {
    "standard": "3448a0899a9553350b44655139e0c56a0da4ab6b011f385b733773d894dca394",
    "google": "5b6dce664de9ddc385800455dc088416a418e72c332fff80b2c3713d98e560ca",
}
TEMPLATES = {
    "app.js": "bd2a4299449a1dbbddfddadae5b0a06727d9371b79507ec45a17c73afc1ec44d",
    "index.html": "9c9382129bfc73e90a88b1ce7dfe07c1626c2791ab3164105daeb6a6fac1777d",
    "style.css": "b9e2d3ccb6420b944844e4f2fda557d051f99090e4bf192fd013e28759b9744b",
}
TASKS = [
    ["학생 한 명의 마감 연장", "과제 관리에서 학생별 마감 연장·이력을 열고 첫 학생만 45분 연장했습니다. 분반 전체 마감이 그대로이며 이력에 변경 전후 시각이 남았습니다."],
    ["학생 화면과 제출", "두 학생의 포털과 IDE에 각자 적용되는 마감만 표시됩니다. 연장 사유는 보이지 않으며 분반 마감 직후에는 첫 학생만 다시 제출할 수 있습니다."],
    ["마감 후 점수 공개", "마감 후 공개 과제에서 두 번째 학생의 결과는 분반 마감 뒤에, 첫 학생의 결과는 개인 마감 뒤에만 보입니다."],
    ["재시작 후 대조", "시험 서버를 재시작한 뒤 개인 마감, 기존 접수와 점수, 미공개 성적표 및 보고서 이력을 대조했습니다."],
]


def _program():
    _require(release.COMMITS[1][:12] == prior.VERSION and release.COMMITS[2][:12] == VERSION, ERROR)
    once = prior.review.base._once
    text = prior._command().decode().replace(prior.VERSION, VERSION)
    text = once(text, prior.COMMAND, COMMAND)
    for edition, old in prior.MANIFESTS.items():
        text = once(text, old, MANIFESTS[edition])
    compact = {name: digest for digest, (name, revision) in release.RELEASES.items() if revision == 2}
    _require(set(compact) == MANIFESTS.keys(), ERROR)
    # Only the canonical source manifest can advance from the release check
    # to the edition check. Never consult a student's DB or execute site code.
    text = once(text, '            stage = "source"', f'''            sealed = {compact!r}
            require(sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                    == sealed[expected])
            require("src/autograde/student_deadlines.py" in manifest
                    and "src/autograde/instructor_student_deadlines.py" in manifest)
            stage = "source"''')
    return _archive({"__main__.py": text.encode()}, python=True)


def _command():
    data = _program()
    _require(sha256(data).hexdigest() == PIN, ERROR)
    return data


def _template(name):
    raw = prior._input(prior.review.base.BASE / "gradebook_site" / name, 64 << 10)
    _require(sha256(raw).hexdigest() == TEMPLATES[name], ERROR)
    text = raw.decode()
    once = prior.review.base._once
    if name == "app.js":
        text = once(text, prior.COMMAND, COMMAND)
        rows = "".join("    " + json.dumps(row, ensure_ascii=False) + ",\n" for row in TASKS)
        marker = '    ["관리자 점검 이력",'
        text = once(text, marker, rows + marker)
        text = once(text, '설치 상태 확인", "진행 중인 갱신이나 복구 작업이 있는지 확인하세요.',
                    '설치 상태 확인", "갱신이 중단됐다면 서버를 중지하고 갱신 도구의 recover-upgrade 절차를 확인하세요.')
    if name == "index.html":
        for edition, old in prior.MANIFESTS.items():
            text = once(text, old[:16], MANIFESTS[edition][:16])
        text = once(text, '<h2>1. 서버에서 확인</h2>', '''<h2>1. 서버에서 확인</h2>
<p class="tip">갱신 후에는 새 서버를 처음 시작해야 DB가 29로 이전됩니다.
파일 점검만으로는 DB 이전 여부를 알 수 없습니다. 첫 기동 뒤 파일과 접속을 확인하고 아래 실습을 진행하세요.
이전 프로그램으로 새 DB를 열지 마세요.</p>''')
        text = once(text, "시험 분반과 학생 계정 두 개를 준비하세요. 첫 학생은 보고서를 먼저 저장하고 두 번째 학생은 코드만 제출합니다.",
                    "시험 분반과 학생 계정 두 개를 준비하세요. 보고서 과제에서는 첫 학생이 보고서를 먼저 저장하고 두 번째 학생은 코드만 제출합니다.</p>"
                    "<p><b>개인 마감 시험</b>에는 ‘마감 후 공개’로 설정한 별도 과제를 사용하세요. 분반 마감 전에 두 학생 모두 제출해 "
                    "채점이 끝나도 점수가 보이지 않는지 확인합니다. 그다음 첫 학생만 45분 연장하세요.")
    return text.encode()


def _input(path, limit):
    base = prior.review.base.BASE
    if path == base / COMMAND:
        body = _command()
    elif path.parent == base / "gradebook_site" and path.name in TEMPLATES:
        body = _template(path.name)
    else:
        return _read(path, limit)
    _require(0 < len(body) <= limit, ERROR)
    return body


def _packager():
    pack = prior.review.base._packager()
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
