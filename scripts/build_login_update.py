"""Produce the complete offline login update kit in a new directory."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_progress_update as builder
from scripts.institution_receiving.receive import _write
from scripts.portal_update import login_guide, login_release
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Update-" + login_release.COMMITS[2][:12] + ".pyz"
PIN = "0420d15e324aa7ee3febf71037261b963375d82d41e63525ea10896c38a77cb4"


def package():
    raw = builder.package(login_release)
    _require(sha256(raw).hexdigest() == PIN, "갱신 프로그램이 검증된 버전과 다릅니다.")
    return raw


def files():
    data = {NAME: package(), "START.html": login_guide.render(PIN).encode()}
    data["SHA256SUMS"] = "".join(f"{sha256(raw).hexdigest()}  {name}\n"
                                 for name, raw in sorted(data.items())).encode()
    return data


def build(output):
    _require(output.is_absolute() and output.parent.resolve(strict=True) == output.parent
             and ".." not in output.parts, "실제 경로 아래의 새 출력 폴더를 지정하세요.")
    contents = files()
    output.mkdir(mode=0o700)
    for name, data in contents.items():
        _write(output / name, data)
    _require(all(_read(output / name, 1 << 20) == data for name, data in contents.items()),
             "갱신 도구를 저장한 뒤 원본 대조에 실패했습니다.")


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=_cli_path, help="아직 없는 갱신 도구 폴더")
    args = parser.parse_args()
    try:
        build(args.output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(PIN, NAME, sep="  ")
