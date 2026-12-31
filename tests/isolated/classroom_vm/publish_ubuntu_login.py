"""Render or recheck a pair of Ubuntu upgrade receipts without running an installer."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_ubuntu_login_update import verify
from scripts.institution_receiving.receive import _write
from scripts.portal_installer.login_update_report import render
from scripts.qa_files import _cli_path, _read, _require


def report(media, standard, google):
    a = verify(media, "standard", standard)
    b = verify(media, "google", google)
    _require(a["guest"]["boot_id"] != b["guest"]["boot_id"], "두 시험의 가상 서버가 같아 결과를 보존할 수 없습니다.")
    return render(a, b)


def publish(media, standard, google, path, *, read_only):
    expected = report(media, standard, google)
    if not read_only:
        _require(path.is_absolute() and path.parent.resolve(strict=True) == path.parent
                 and path.suffix.lower() == ".html" and not os.path.lexists(path),
                 "새 HTML 파일의 실제 경로를 지정하세요.")
        _write(path, expected)
    _require(_read(path, 256 << 10) == expected, "결과 화면과 검증한 설치판 기록이 다릅니다.")
    return sha256(expected).hexdigest()


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    for name in ("media", "standard", "google"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.geteuid() == os.getuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user")
    os.umask(0o077)
    location = args.output or args.verify
    pin = publish(args.media, args.standard, args.google, location, read_only=bool(args.verify))
    print(pin, location.name, sep="  ")


if __name__ == "__main__":
    main()
