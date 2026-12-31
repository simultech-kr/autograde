"""Assemble or compare a school review supplement without issuing or changing an order."""
from argparse import ArgumentParser
from pathlib import Path
import os
import sys
from tarfile import TarError
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.qa_files import _cli_path, _read, _require
from scripts.school_evidence import bundle


def run(media, *, check, output=None):
    destination = output if output is not None else media / bundle.NAME
    _require(destination.is_absolute() and destination.resolve() == destination
             and destination.parent.is_dir() and destination.name == bundle.NAME
             and (destination.parent == media or not destination.is_relative_to(media)),
             "원본 폴더 바로 아래 또는 별도 검증 경로에 판 번호가 있는 HTML 파일을 지정하세요.")
    _require(check or not os.path.lexists(destination), "기존 파일은 --check로 대조하세요. 덮어쓰지 않습니다.")
    page, evidence = bundle.assemble(media)
    if not check:
        io = bundle.school.order.io
        with TemporaryDirectory(dir=destination.parent, prefix=".school-evidence-") as stage:
            candidate = Path(stage) / bundle.NAME
            io._write(candidate, page)
            _require(_read(candidate, bundle.LIMIT) == page, bundle.ERROR)
            io._publish(candidate, destination)
    _require(_read(destination, bundle.LIMIT) == page, bundle.ERROR)
    return dict(evidence, verified=True, orders_created=0)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--output", type=_cli_path, help="별도 검증 경로에 둘 때 사용")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--create", action="store_true")
    options = parser.parse_args()
    os.umask(0o077)
    try:
        result = run(options.media, check=options.check, output=options.output)
    except (ValueError, KeyError, OSError, RuntimeError, TarError, BadZipFile) as exc:
        parser.error(str(exc) if type(exc) is ValueError else bundle.ERROR)
    sys.stdout.buffer.write(bundle.encode(result))
