"""Reproduce the two reviewed editions' common offline student seat updater. No server changes."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_progress_update as builder
from scripts.institution_receiving.receive import _write
from scripts.portal_update import seat_guide, seat_release
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Update-" + seat_release.COMMITS[2][:12] + ".pyz"
PIN = "271beab84897cd3258f6d650374d7ebb79a1925389599943cf4cb6347b01a73f"
GUIDE = "f14289f2edfe79318d5ad40ecee00459fc2b4fb3d17dc62e3e507fdd919d0332"


def package():
    raw = builder.package(seat_release)
    _require(sha256(raw).hexdigest() == PIN, "공용 좌석 갱신 프로그램이 검증된 판과 다릅니다.")
    return raw


def files():
    guide = seat_guide.render(PIN, seat_release).encode()
    _require(sha256(guide).hexdigest() == GUIDE, "갱신 안내와 승인된 파일 지문을 다시 확인하세요.")
    data = {NAME: package(), "START.html": guide}
    data["SHA256SUMS"] = "".join(f"{sha256(raw).hexdigest()}  {name}\n"
                                 for name, raw in sorted(data.items())).encode()
    return data


def build(output, *, check=False):
    _require(output.is_absolute() and output.parent.resolve(strict=True) == output.parent
             and ".." not in output.parts, "실제 경로 아래에 갱신 도구 폴더를 지정하세요.")
    contents = files()
    if not check:
        output.mkdir(mode=0o700)
        for name, data in contents.items():
            _write(output / name, data)
    _require(output.resolve(strict=True) == output and {p.name for p in output.iterdir()} == contents.keys()
             and all(_read(output / name, len(data)) == data for name, data in contents.items()),
             "갱신 프로그램과 지문 목록을 다시 확인하세요.")


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=_cli_path, help="갱신 프로그램을 담을 새 폴더")
    parser.add_argument("--check", action="store_true", help="기존 프로그램·안내·목록을 변경 없이 대조합니다.")
    args = parser.parse_args()
    try:
        build(args.output, check=args.check)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(PIN, NAME, sep="  ")
