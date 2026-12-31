"""Recheck the sealed WSL2 evaluation and both offline portal runs without rebuilding or extracting."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.delivery_signature.verify import _require
from scripts.ide import prepare_windows_seat as build
from scripts.ide.seat_receipts import INCORRECT, match, verify_captures, verify_desktop
from scripts.qa_files import _cli_path, _read

GUEST = "sha256:1e131a4aeec7cf326ef23cae17e3d2a8e05df6cd440e1bea807fca3c92a506b9"
GRADER = ("docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:"
          "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")


def verify(archive, current, legacy):
    # The outer digest pins all six entries, including the shortcut installer.
    _require(archive.name == build.BUNDLE and build._hash(archive) == build.EXPECTED, INCORRECT)
    lib = build.delivery
    manifest = sha256(lib.sums(lib.PINS)).hexdigest()
    checks = {}
    for policy, folder in (("disabled", current), ("legacy", legacy)):
        result = json.loads(_read(folder / "summary.json", 128 << 10))
        match(result, dict(wsl_zip_sha256=build.EXPECTED, windows_tested=False,
                           wslg_tested=False, screen_share_supported=False, sandbox="user-namespace"))
        verify_desktop(result, policy, version=lib.VERSION, archive=lib.PINS[lib.seat.LINUX],
                       pin=manifest, ubuntu_image=GUEST, image=GRADER, client="wsl2-x64-x11")
        verify_captures(folder, result)
        checks[policy] = dict(submissions=result["unique_receipts"], exits=result["empty_after_exit"],
                              commands=result["api_outcomes"]["classroom-poll 200"],
                              disabled_404=result["api_outcomes"].get("screen-share disabled 404", 0))
    return dict(passed=True, production_approved=False, windows_tested=False, wslg_tested=False,
                wsl_zip_sha256=build.EXPECTED, checks=checks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=_cli_path, help="Windows 실습실 평가판 ZIP")
    parser.add_argument("--current", required=True, type=_cli_path, help="창 공유를 끈 표준판 시험 결과 폴더")
    parser.add_argument("--legacy", required=True, type=_cli_path, help="이전 표준판 시험 결과 폴더")
    try:
        print(json.dumps(verify(**vars(parser.parse_args()))))
    except (OSError, KeyError, TypeError, ValueError):
        parser.error("전달 ZIP, 두 서버의 설치 검증 기록, 점수 화면과 지문을 확인하세요.")
