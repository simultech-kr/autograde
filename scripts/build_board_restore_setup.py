"""Issue the independent offline setup utility for a replacement Ubuntu classroom."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_publication_install as installer
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import BOARD, resolve

NAME = f"Autograde-Restore-Setup-{BOARD}.pyz"
ERROR = "복원 준비 도구의 버전, 이름과 원본 지문을 확인하세요."


def build():
    profile = resolve(BOARD)
    approved = installer.build(release=BOARD)
    _require(sha256(approved).hexdigest() == profile.installer, ERROR)
    with ZipFile(BytesIO(approved)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    key = "scripts/portal_installer/restore_setup.py"
    _require(key not in files, ERROR)
    files[key] = _read(ROOT / key, 32768)
    files["__main__.py"] = (
        'from scripts.portal_installer.restore_setup import main\n'
        f'raise SystemExit(main({BOARD!r}, {dict(sorted(profile.manifests.items()))!r}))\n'
    ).encode()
    for name, code in files.items():
        compile(code, name, "exec", dont_inherit=True)
    return installer._bundle(files)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", required=True, choices=[BOARD], action="append")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if len(args.release) != 1:
        parser.error("판은 한 번만 지정하세요.")
    os.umask(0o077)
    target = args.output or args.verify
    _require(target.name == NAME and target.parent.resolve(strict=True) == target.parent, ERROR)
    data = build()
    if args.output:
        _require(not os.path.lexists(target), ERROR)
        _write(target, data)
    _require(_read(target, len(data)) == data, ERROR)
    print(sha256(data).hexdigest(), NAME)


if __name__ == "__main__":
    main()
