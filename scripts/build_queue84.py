"""Build a read-only .62 queue monitor from the verified operator program."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))

from scripts import build_receipt_continuity as base
from scripts.build_compact_portal import archive
from scripts.institution_receiving import receive
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Queue-" + base.release.VERSION + ".pyz"
LIMIT = 128 << 10


def program(media):
    # Reuse the original installer, script fingerprints and anonymous status protocol.
    parts = base._operator(media)
    for name in ("queue_db", "queue_cli", "queue_page"):
        path = HERE / "portal_setup" / (name + ".py")
        raw = _read(path, 32 << 10)
        compile(raw, path.name, "exec", dont_inherit=True)
        parts["scripts/portal_setup/" + path.name] = raw
    parts["__main__.py"] = b"from scripts.portal_setup.queue_cli import main\nraise SystemExit(main())\n"
    data = archive(parts)
    _require(len(data) <= LIMIT, "점검 프로그램의 구성을 확인하세요.")
    return data


def build(media, output, check=False):
    _require(output.name == NAME and output.parent.resolve(strict=True) == output.parent
             and not output.is_relative_to(media / base.REPLACEMENT), "새 점검 도구 경로를 확인하세요.")
    raw = program(media)
    if not check:
        receive._write(output, raw)
    _require(_read(output, LIMIT) == raw, "발행한 프로그램이 검사 원본과 다릅니다.")
    return dict(release=base.release.VERSION, file=NAME, size=len(raw), sha256=sha256(raw).hexdigest(),
                operator_sha256=base.release.OPERATIONS_PIN, checked=check,
                production_approved=False, signed=False, redistribution_approved=False)


def main(argv=None):
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args(argv)
    try:
        print(json.dumps(build(**vars(args)), sort_keys=True))
    except (ValueError, KeyError, OSError, BadZipFile, SyntaxError):
        cli.exit(1, f"교체 도구 원본과 {NAME} 경로를 확인하세요. 기존 파일 대조는 --check를 사용하세요.\n")


if __name__ == "__main__":
    os.umask(0o077)
    main()
