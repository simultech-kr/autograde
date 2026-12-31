"""Assemble the offline field check for the classroom readiness release."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.qa_files import _cli_path, _read, _require

VERSION = "e0d6c0c18db4"
FOLDER = "Autograde-Portal-Site-Check-" + VERSION
COMMAND = "check_readiness_site.py"
PIN = "e8416281173351ab4a537378f6781a28c43e0353fd06105953d5f3cc8dfeab39"
ERROR = "수업 준비 점검용 배포 파일과 점검 도구의 지문을 확인하세요."
# These are deploy.release_id manifest digests (canonical JSON including spaces).
MANIFESTS = {
    "standard": "f3c3c096ccf0c347ac0c1afc2baedbcd761e915442d56b77b42cced4d8f714fc",
    "google": "d79256cd843abe43ae078d045b744e1ef1bfa99a7f89bff6d74821850ead67e0",
}
TEMPLATES = {
    "build_gradebook_site.py": "c13ccc3292e249f67ba9f557bd1109b7ffe54f3778f793e3a7b629776cf35757",
    "check_gradebook_site.py": "e650c32942d30b958a6e4b86fda8097d575caa49ce885e52a0a292c7b311e58b",
    "gradebook_site/app.js": "6baae8da6a5a3d577d266c334df599c89bf4102ed0fb76add2bf01a7d429f534",
    "gradebook_site/index.html": "6301ead40d9e3d20bd2d00c9bdc5dce50ebf115cbed4cc775926e8065afbf7fd",
    "gradebook_site/style.css": "1242305f48736eed197cd7a20d96121930ba156e571574066dbc4f021c206320",
}
BASE = ROOT / "scripts"


def _template(name):
    data = _read(BASE / name, 64 << 10)
    _require(sha256(data).hexdigest() == TEMPLATES[name], ERROR)
    return data.decode()


def _once(text, old, new):
    _require(text.count(old) == 1, ERROR)
    return text.replace(old, new)


def _command():
    text = _template("check_gradebook_site.py").replace("abc69d6ee0b9", VERSION)
    text = _once(text, "check_gradebook_site.py", COMMAND)
    text = _once(text, "df4d2dfbaa71114bf4d43cd6646f8b83e4c0f84b4c295a9ccb4849e4e2e6fe2f", MANIFESTS["standard"])
    text = _once(text, "ab44b24daeb59bc455968c04df881ee38f5fccba35ca7d37b30f443523808630", MANIFESTS["google"])
    _require(sha256(text.encode()).hexdigest() == PIN, ERROR)
    compile(text, COMMAND, "exec")
    return text


def _checklist():
    text = _once(_template("gradebook_site/app.js"), "check_gradebook_site.py", COMMAND)
    text = _once(text, '    ["실습실 두 좌석",',
        '    ["관리자 준비 상태 점검", "서버·실습실 운영에서 준비 상태 점검을 실행했습니다. '
        '제출 기록, 저장 공간, 채점 지연과 작업자 상태를 확인했습니다."],\n'
        '    ["담당 교수자 확인", "수업 개요의 수업 서버에 최근 점검 시각과 결과가 일치합니다. '
        '담당 교수자에게 관리자용 세부 진단은 보이지 않습니다."],\n'
        '    ["실습실 두 좌석",')
    return _once(text, '"서버 점검을 통과했습니다.", "이제 실습실 좌석에서 로그인과 제출을 직접 확인하세요."',
        '"설치 파일과 접속 경로가 정상입니다.", "관리자가 준비 상태를 점검한 뒤 담당 교수자가 수업 개요를 확인하세요."'
    ).replace("서버 점검 통과 · 실습실에서 남은 ", "접속 경로 통과 · 남은 ")


def _input(path, limit):
    # Supply only the four reviewed build inputs. Always re-read actual output
    # files from disk when the packager verifies them or checks for extra files.
    if path != BASE / COMMAND and path.parent != BASE / "gradebook_site":
        return _read(path, limit)
    name = path.relative_to(BASE).as_posix()
    if name == COMMAND:
        text = _command()
    elif name == "gradebook_site/app.js":
        text = _checklist()
    elif name == "gradebook_site/index.html":
        text = _once(_template(name), '<div id="tasks"></div>',
            '<p class="tip">접속 경로가 정상이어도 제출이나 채점에 문제가 있을 수 있습니다. '
            '준비 상태 점검 후 5분이 지나면 관리자가 다시 점검하고 교수자가 새로고침하세요. '
            '확인 필요가 표시되면 재제출을 요청하기 전에 접수 이력을 대조하세요.</p>\n'
            '<div id="tasks"></div>')
    else:
        text = _template(name)
    result = text.encode()
    _require(0 < len(result) <= limit, ERROR)
    return result


def _packager():
    # A private instance keeps the older kit and its verifier independently usable.
    name = "build_gradebook_site.py"
    _template(name)
    spec = spec_from_file_location("_readiness_site_packager", BASE / name)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    module.VERSION, module.FOLDER, module.COMMAND = VERSION, FOLDER, COMMAND
    module.PIN, module.ERROR, module._read = PIN, ERROR, _input
    return module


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
