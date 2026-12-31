"""Package read-only grading and web transfer checks for an offline school installation."""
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

from scripts import build_operations_check as old
from scripts.build_readiness_update import _archive
from scripts.build_web_maintenance import replace_once
from scripts.institution_receiving.receive import _write
from scripts.portal_update import attachment_release as release
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Grading-Check-29-v3"
PROGRAM = old.PROGRAM
PROBLEM = "점검기 3판의 경로와 원본을 확인하세요. 기존 파일은 그대로 유지합니다."
OLD_PIN = "838424720bca3d424a784843428c0dda10c83a4a04ab2ba76b925935fb7e3c12"


def program():
    # Keep the v2 JSON schema. The new edition emits the same event phases.
    body = old.program()
    _require(sha256(body).hexdigest() == OLD_PIN, PROBLEM)
    with ZipFile(BytesIO(body)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    key = "scripts/operations_check/profile.py"
    files[key] += b"""
from scripts.portal_update import attachment_release as target
COMMITS[4] = target.COMMITS[2]
for (edition, number), pin in target.INSTALLERS.items():
    if number == 2:
        INSTALLERS[edition, 4] = pin
for pin, (edition, number) in target.RELEASES.items():
    if number == 2:
        RELEASES[pin] = edition, 4
DETAILS = (RELEASE[:12], COMMITS[4][:12])
"""
    files["scripts/portal_update/attachment_release.py"] = _read(
        ROOT / "scripts/portal_update/attachment_release.py", 16 << 10)
    key = "scripts/operations_check/cli.py"
    files[key] = replace_once(files[key].decode(), 'row["release"] != profile.RELEASE[:12]',
                             'row["release"] not in profile.DETAILS').encode()
    return _archive(files, python=True)


def assemble():
    label = release.COMMITS[2][:12]
    guide = _read(ROOT / "scripts/operations_check/START.txt", 32 << 10).decode()
    guide = replace_once(guide, "점검 2판", "점검 3판")
    guide = replace_once(guide, "기관 설치판 e27cbae6b282", f"기관 설치판 {label}, e27cbae6b282")
    guide = replace_once(guide, "e27cbae6b282에서는", f"{label}와 e27cbae6b282에서는")
    guide += f"""
웹 첨부파일 전송 중단 · {label} 전용
  설치 폴더에서 로그를 찾습니다. 별도 로그 경로를 쓴다면 아래 파일명을 조정하세요.
  점검기 폴더에서 실행하세요. 서버를 중지할 필요가 없습니다.

  python3.12 -ISB check_transfers.py < "$ROOT/logs/portal.log"
  read -r request_id
  python3.12 -ISB check_transfers.py --request-id "$request_id" < "$ROOT/logs/portal.log"

  read에서 학생 화면에 표시된 마지막 요청 ID 32자리를 입력합니다.
  종료값 0은 중단 기록 있음, 1은 일치하는 기록 없음, 2는 입력 확인입니다.
  서버의 쓰기 완료나 기록 없음만으로 학생 기기의 저장 성공을 판단할 수 없습니다.
  학생에게는 받은 파일을 열어 보도록 안내하세요. 원문 로그를 공유하지 마세요.
"""
    files = {PROGRAM: program(), "START.txt": guide.encode(),
             "check_transfers.py": _read(ROOT / "scripts/maintenance/attachment_log.py", 32 << 10)}
    files["SHA256SUMS"] = "".join(
        f"{sha256(files[k]).hexdigest()}  {k}\n" for k in sorted(files)).encode()
    archive = _archive({NAME + "/" + k: data for k, data in files.items()})
    info = dict(archive_sha256=sha256(archive).hexdigest(), tool_sha256=sha256(files[PROGRAM]).hexdigest(),
                transfers_sha256=sha256(files["check_transfers.py"]).hexdigest(), bytes=len(archive),
                verified=True, production_approved=False)
    return archive, info


def build(path, *, check=False):
    _require(path.is_absolute() and path.parent.resolve(strict=True) == path.parent
             and path.name == NAME + ".zip", PROBLEM)
    raw, result = assemble()
    if not check:
        _require(not os.path.lexists(path), PROBLEM)
        _write(path, raw)
    _require(_read(path, 1 << 20) == raw, PROBLEM)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=_cli_path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.output, check=args.check), sort_keys=True, indent=2))
    except (ValueError, OSError, RuntimeError):
        parser.error(PROBLEM)
