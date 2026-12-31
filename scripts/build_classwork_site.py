"""Offline site verification for the same-schema classroom update and clean installations."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_deadlines_site as prior
from scripts.build_readiness_update import _archive
from scripts.portal_update import classwork_release as release
from scripts.qa_files import _cli_path, _read, _require

VERSION = "7e38d1d20d87"
FOLDER = "Autograde-Portal-Site-Check-" + VERSION
COMMAND = "check_classwork_site.pyz"
PIN = "c97204abcbeacf719ec6dbc6444a2dc5d93358264f84fad3b62b7933683338de"
ERROR = "과제·보고서 보호판의 현장 점검 도구와 설치본 지문을 확인하세요."
# Installation IDs use sorted JSON with spaces, independent of the compact manifest
# pins enforced by the release updater. Verify both before inspecting the installation.
MANIFESTS = {
    "standard": "12c9859ed4858b936d5bb7370585f34846ead8b309bfce94fa89a6a0014fc9de",
    "google": "3830243a47d9f45fee7733a47dbaedf72ba4709036b56baca7fc06df29e0ada7",
}
TEMPLATES = {
    "app.js": "46c93cb642df87f57d697c836b7a720dee94aa4d9c40f11e7196cf79053f0198",
    "index.html": "c459e5f11608d18db30cccf064098fc623072230f0bf8b948bbf2296e9ec3d0c",
    "style.css": "b9e2d3ccb6420b944844e4f2fda557d051f99090e4bf192fd013e28759b9744b",
}
ONCE = prior.prior.review.base._once
BASE = prior.prior.review.base.BASE


def _program():
    _require(release.COMMITS[1][:12] == prior.VERSION and release.COMMITS[2][:12] == VERSION, ERROR)
    with ZipFile(BytesIO(prior._command())) as archive:
        _require(archive.namelist() == ["__main__.py"], ERROR)
        text = archive.read("__main__.py").decode()
    text = ONCE(text.replace(prior.VERSION, VERSION), prior.COMMAND, COMMAND)
    compact = {name: digest for digest, (name, revision) in release.RELEASES.items() if revision == 2}
    _require(compact.keys() == MANIFESTS.keys(), ERROR)
    for edition, old in prior.MANIFESTS.items():
        text = ONCE(text, old, MANIFESTS[edition])
        old_compact, = (digest for digest, row in release.RELEASES.items() if row == (edition, 1))
        text = ONCE(text, old_compact, compact[edition])
    text = ONCE(text, '            stage = "source"', '''            require({"src/autograde/assignment_admin.py", "src/autograde/instructor_web.py",
                     "src/autograde/backup_report_health.py", "src/autograde/backup_health.py",
                     "src/autograde/deployment_backup.py"}.issubset(manifest))
            stage = "source"''')
    compile(text, COMMAND, "exec")
    return _archive({"__main__.py": text.encode()}, python=True)


def _command():
    data = _program()
    _require(sha256(data).hexdigest() == PIN, ERROR)
    return data


TASKS = [
    ["보고서만 수정한 뒤 경고 확인",
     "백업 당시와 접수 건수가 같은 상태에서 첫 학생이 보고서만 수정했습니다. 관리자가 수업 시작 준비 점검 → 백업 상태에서 "
     "‘백업 이후 실습 보고서 양식·저장 이력’이 ‘변경 없음’에서 ‘변경 있음’으로 바뀐 것을 확인했습니다."],
    ["새 백업에 보고서 반영",
     "시험 서버를 정상 중지하고 새 백업을 만들었습니다. 원본과 복원 연습 결과가 일치하고, 재기동 후 ‘변경 없음’이 표시됩니다. "
     "학생 화면에서 마지막 저장본도 확인했습니다."],
    ["보관 전 남은 개인 마감 확인",
     "연장 중인 별도 시험 과제에서 과제 관리와 일괄 보관 미리보기의 남은 인원과 마지막 마감이 일치합니다. "
     "보관하면 제출이 중단된다는 안내와 추가 확인란이 보입니다."],
    ["변경 전 보관 요청 거부",
     "개인 마감을 바꾼 뒤 이전 화면에서 보관을 시도했습니다. 재확인이 요청됐고 과제는 공개 상태로 남았습니다. "
     "연장받은 학생이 새 마감 전에 다시 제출했습니다."],
]


def _template(name):
    raw = prior._template(name)
    _require(sha256(raw).hexdigest() == TEMPLATES[name], ERROR)
    text = raw.decode()
    if name == "app.js":
        text = ONCE(text, prior.COMMAND, COMMAND)
        # Preserve the existing classroom checks and final timed sign-off.
        for marker, tasks in (("학생 한 명의 마감 연장", TASKS[:2]), ("재시작 후 대조", TASKS[2:])):
            start = f'    ["{marker}",'
            rows = "".join("    " + json.dumps(row, ensure_ascii=False) + ",\n" for row in tasks)
            text = ONCE(text, start, rows + start)
    elif name == "index.html":
        for edition, old in prior.MANIFESTS.items():
            text = ONCE(text, old[:16], MANIFESTS[edition][:16])
        text = ONCE(text, "<h1>수업 서버 현장 점검</h1>", "<h1>과제·보고서 보호판 현장 점검</h1>")
        text = ONCE(text, """갱신 후에는 새 서버를 처음 시작해야 DB가 29로 이전됩니다.
파일 점검만으로는 DB 이전 여부를 알 수 없습니다. 첫 기동 뒤 파일과 접속을 확인하고 아래 실습을 진행하세요.
이전 프로그램으로 새 DB를 열지 마세요.""",
                    "이 판은 SQLite 스키마 29를 유지합니다. 갱신 직후 서버를 중지한 상태에서 새 백업과 복원 연습을 마친 뒤 "
                    "서버를 시작하세요. 이전 판으로 복귀했다면 해당 판의 도구를 사용하세요.")
        text = ONCE(text, "첫 학생만 45분 연장하세요. 실제로 확인한 항목만 선택합니다.</p>",
                    """첫 학생만 45분 연장하세요.</p>
<details><summary>보고서 백업과 보관 요청을 시험하는 순서</summary>
<p><b>보고서</b> · 시험 분반의 제출과 채점이 끝나면 서버를 정상 중지하고 백업과 복원 연습을 마칩니다.
재기동 후 학생이 보고서만 수정합니다. 관리자는 백업 상태의 ‘점검 내용·해결 방법’을 열고 다음 갱신까지 기다리세요.
‘비교 불가’라면 백업 시점과 설치판을 확인하고 새 백업으로 다시 점검합니다.</p>
<p><b>보관 요청</b> · 실제 수업과 분리한 시험 과제로만 진행하세요. 첫 학생의 마감을 연장하고 과제 관리 화면을 열어 둡니다.
다른 탭에서 같은 학생의 마감을 더 연장합니다. 10분 안에 원래 탭에서 두 확인란을 선택하고 보관을 시도합니다.
재확인이 나오면 멈추세요. 새 화면에서 보관을 확정하면 제출이 중단됩니다.</p></details>
<p>실제로 확인한 항목만 선택하세요. 서버를 다시 시작하기 전에 진행 기록을 저장하세요.</p>""")
    return text.encode()


def _input(path, limit):
    if path == BASE / COMMAND:
        body = _command()
    elif path.parent == BASE / "gradebook_site" and path.name in TEMPLATES:
        body = _template(path.name)
    else:
        return _read(path, limit)
    _require(0 < len(body) <= limit, ERROR)
    return body


def _packager():
    packager = prior._packager()
    packager.VERSION, packager.FOLDER, packager.COMMAND = VERSION, FOLDER, COMMAND
    packager.PIN, packager.ERROR, packager._read = PIN, ERROR, _input
    return packager


def files():
    return _packager().files()


def build(folder, *, check=False):
    """The on-site kit is always built together with its distribution archive."""
    return _packager().build(folder, check=check)


def pack(folder, *, check=False):
    """Return the companion archive digest and filename; never overwrite existing files."""
    result = build(folder, check=check or os.path.lexists(folder))
    return result["zip_sha256"], folder.with_suffix(".zip").name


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
