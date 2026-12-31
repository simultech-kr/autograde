"""Build the read-only, offline installer check for the schema 28 and 29 editions."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_deadlines_site as site, build_history_inspect as prior
from scripts.build_gradebook_delivery import _private
from scripts.portal_update import deadlines_release as release
from scripts.qa_files import _cli_path, _require

VERSION = release.COMMITS[2][:12]
PREVIOUS = release.COMMITS[1][:12]
FOLDER = "Autograde-Portal-Install-Check-" + VERSION
COMMAND = prior.COMMAND
PIN = "03009bef54086da17a02a8c4e614b63da12b61840e7d7be8ac5d48394f9f87ab"
MANIFEST_PIN = "f33aaa63da57436fdf782275eda55a8b181389b645e6b444f4c0035902c567ee"
DEPLOY_PIN = "b3393acc4cc7ae02bc0fc074c7ba1782b53abf8c080245c4b9c4d446ef39d824"
ERROR = "학생별 마감판과 직전 판의 설치 지문, 신규 설치 점검 도구 및 출력 경로를 확인하세요."


def manifests():
    # These are the release_id digests of sorted JSON, not the compact
    # encoding used by the migration engine. Bind both to the same ZIPs.
    before = prior.manifests()[PREVIOUS]
    _require(VERSION == site.VERSION and PREVIOUS == site.prior.VERSION == prior.VERSION
             and before == site.prior.MANIFESTS and set(before) == set(site.MANIFESTS) == {"standard", "google"}
             and all(prior.release.INSTALLERS[ed, 2] == release.INSTALLERS[ed, 1] for ed in before), ERROR)
    pair = {PREVIOUS: before, VERSION: dict(site.MANIFESTS)}
    _require(sha256(json.dumps(pair, sort_keys=True).encode()).hexdigest() == MANIFEST_PIN, ERROR)
    return pair


def _guide(raw):
    _require(sha256(raw).hexdigest() == prior.GUIDE_PIN, ERROR)
    text = raw.decode().replace(prior.original.current.VERSION, VERSION)
    text = text.replace(prior.original.previous.RELEASE, PREVIOUS)
    heading = "## 1. 점검 도구 준비"
    _require(text.count(heading) == 1 and text.count("release=" + VERSION) == 1, ERROR)
    return text.replace(heading, f"""## 설치판 선택

두 버전에서 같은 ZIP 이름을 씁니다. 최초에 전달받은 상위 폴더와 설치 당시의 판을 확인하세요.
아래 명령은 학생별 마감판 `{VERSION}`의 표준판 예시입니다. 직전 운영 이력판은
`release={PREVIOUS}`, Google 연동판은 `edition=google`을 사용합니다.

`record_mismatch`가 나오면 버전과 판, 최초 설정을 대조하세요. 설치 기록은 편집하지 마세요.
수업 자료가 있거나 이미 운영 중인 서버에서 신규 설치를 실행하지 마세요.

**갱신이 멈췄다면 여기서 중단하세요.** 서버와 자동 재시작을 중지하고 전환 작업 종료를
확인한 뒤 같은 갱신 도구와 대상 ZIP으로 `recover-upgrade` 절차를 따르세요.
스키마 29로 이전한 DB는 구판으로 열 수 없습니다. 이 점검 도구는 갱신 복구를 실행하지 않습니다.

{heading}""").encode()


def files():
    pins = manifests()
    # Only the two read-only deploy helpers are embedded. Their text is
    # identical in all four installer ZIPs. Never import a site's deploy.py.
    engine = _private(prior.original, prior.ENGINE_PIN)
    engine.PINS["scripts/deploy/deploy.py"] = DEPLOY_PIN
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
    package = prior.original.current._packager()
    package.VERSION, package.FOLDER, package.COMMAND = VERSION, FOLDER, COMMAND
    package.ERROR, package.PIN = ERROR, PIN
    package.files = lambda: payload
    return package.build(folder, check=check)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.output, check=args.check), sort_keys=True, indent=2))
    except (OSError, ValueError, KeyError, RuntimeError):
        cli.error(ERROR)
