"""Package the offline interruption check for the current and preceding server installers."""
import argparse
from hashlib import sha256
from importlib.util import module_from_spec
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_portal_inspect as original
from scripts.portal_update import operations_history_release as release
from scripts.qa_files import _cli_path, _read, _require

VERSION = release.COMMITS[2][:12]
PREVIOUS = release.COMMITS[1][:12]
FOLDER = "Autograde-Portal-Install-Check-" + VERSION
COMMAND = original.COMMAND
PIN = "4e1eed9533abec39ec58f4e36fa9d71b73680868724b575ad7131d187ac09187"
ERROR = "신규 설치 중단 점검 도구의 판, 입력 파일 지문과 출력 위치를 확인하세요."
RECORD = ROOT / "docs/testing/assets/grade188/manifests.json"
RECORD_PIN = "b7ceeda4736d932683b67ba3890f91bf254e24b9117a80ad0d017545be6f8ce7"
ENGINE_PIN = "3fd34281af4ba77aade68fed45c3d1c5fc31b13e9aeccdb1eea9f5b9537e49b3"
GUIDE_PIN = "372cc39664874a34cdfdd49cb2474bec0bbea6d7494c4b0228c6646866015eed"


def manifests():
    # deploy.release_id hashes sorted JSON. Neither the ZIP nor the raw manifest
    # hash can be substituted for this value, even for the same installation.
    raw = _read(RECORD, 4096)
    _require(sha256(raw).hexdigest() == RECORD_PIN and original.current.VERSION == PREVIOUS, ERROR)
    records = json.loads(raw)["records"]
    result = {PREVIOUS: {}, VERSION: {}}
    for (edition, index), installer in release.INSTALLERS.items():
        version = release.COMMITS[index][:12]
        row = records[version + "-" + edition]
        _require(row["installer"] == installer, ERROR)
        result[version][edition] = row["canonical_sha256"]
    _require(len(records) == 4 and result[PREVIOUS] == original.current.MANIFESTS
             and result[VERSION].keys() == result[PREVIOUS].keys(), ERROR)
    return result


def _guide(raw):
    _require(sha256(raw).hexdigest() == GUIDE_PIN, ERROR)
    text = raw.decode().replace(PREVIOUS, VERSION).replace(original.previous.RELEASE, PREVIOUS)
    anchor = "## 1. 점검 도구 준비"
    _require(text.count(anchor) == 1 and text.count("release=" + VERSION) == 1, ERROR)
    return text.replace(anchor, f"""## 설치한 판 확인

처음 받은 ZIP의 상위 폴더에서 버전을 확인하세요. 두 버전의 ZIP 이름이 같습니다.
아래 예시는 운영 이력판 `{VERSION}`의 표준판입니다. 직전 수업 준비 점검판은
`release={PREVIOUS}`, Google 연동판은 `edition=google`로 지정합니다.

`record_mismatch`가 나왔다면 설치 기록을 편집하지 마세요. 설치 당시 원본과
버전, 판을 확인한 뒤 같은 설치 경로를 다시 점검하세요. 학생 제출물이나 성적이
있는 서버에서 신규 설치를 다시 시작하지 마세요.

{anchor}""").encode()


def files():
    # A fresh builder owns its two policy inputs. Earlier kits stay reproducible
    # even when checked in the same process. No code is loaded from a customer ZIP.
    pins = manifests()
    template = Path(original.__file__)
    code = _read(template, 16 << 10)
    _require(sha256(code).hexdigest() == ENGINE_PIN, ERROR)
    engine = module_from_spec(original.__spec__)
    exec(compile(code, str(template), "exec"), vars(engine))
    engine.previous = SimpleNamespace(RELEASE=PREVIOUS, MANIFESTS=pins[PREVIOUS])
    engine.current = SimpleNamespace(VERSION=VERSION, MANIFESTS=pins[VERSION])
    payload = engine.files()
    _require(sha256(payload[COMMAND]).hexdigest() == PIN, ERROR)
    payload["START-HERE.md"] = _guide(payload["START-HERE.md"])
    payload["SHA256SUMS"] = "".join(f"{sha256(payload[name]).hexdigest()}  {name}\n"
                                    for name in (COMMAND, "START-HERE.md")).encode()
    return payload


def build(folder, *, check=False):
    payload = files()
    package = original.current._packager()
    package.VERSION, package.FOLDER, package.COMMAND = VERSION, FOLDER, COMMAND
    package.ERROR = ERROR
    package.PIN = PIN
    package.files = lambda: payload
    return package.build(folder, check=check)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.output, check=args.check), sort_keys=True, indent=2))
    except (OSError, ValueError, KeyError):
        parser.error(ERROR)
