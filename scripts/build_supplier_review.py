"""Build or verify a local supplier dossier from the school's media and a pinned portal pair."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from tarfile import TarError
from zipfile import BadZipFile
import os
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read, _require
from scripts.school_review import packet, review


def destination(media, folder, release, output):
    _require(re.fullmatch("[a-f0-9]{40}", release), packet.ERROR)
    name = f"Autograde-Supplier-{review.school.VERSION}-{release[:12]}.html"
    path = output if output is not None else media / name
    _require(path.is_absolute() and path.name == name and path.resolve() == path
             and path.parent.is_dir() and not path.is_relative_to(folder)
             and (path.parent == media or not path.is_relative_to(media)),
             "원본을 수정하지 않도록 매체 최상위 또는 매체 밖의 별도 경로에 " + name + "을 지정하세요.")
    return path


def run(media, folder, pin, *, check, output=None):
    _require(all(p.is_absolute() and p.resolve(strict=True) == p and p.is_dir() for p in (media, folder)),
             packet.ERROR)
    review.continuity.candidate.verify(folder, pin)
    meta = review.continuity._object(_read(folder / "portal/release.json", 8192))
    path = destination(media, folder, meta["source_commit"], output)
    _require(check or not os.path.lexists(path), "기존 파일은 --check로 확인하세요. 덮어쓰지 않습니다.")
    if check:
        _read(path, packet.LIMIT)
    report, texts = review.collect(media, folder, pin)
    data, stats = packet.render(report, texts)
    _require(report["candidate"]["source_commit"] == meta["source_commit"], packet.ERROR)
    review.continuity.candidate.verify(folder, pin)
    if not check:
        with TemporaryDirectory(dir=path.parent, prefix=".supplier-") as tmp:
            staged = Path(tmp) / path.name
            receive._write(staged, data)
            _require(_read(staged, packet.LIMIT) == data, packet.ERROR)
            receive._publish(staged, path)
    _require(_read(path, packet.LIMIT) == data, packet.ERROR)
    return dict(stats, reader=path.name, file_match=True, network_used=False, messages_sent=0)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path, help="학교 수령본과 원본 자료를 보관한 폴더")
    parser.add_argument("--candidate", required=True, type=_cli_path)
    parser.add_argument("--candidate-sha256", required=True)
    parser.add_argument("--output", type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--create", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = run(args.media, args.candidate, args.candidate_sha256, check=args.check, output=args.output)
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, BadZipFile, TarError) as error:
        parser.error(str(error) if type(error) is ValueError else packet.ERROR)
    sys.stdout.buffer.write(packet.encode(result))
