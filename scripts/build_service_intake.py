"""Build or verify the institution-specific first-install receiver. Never issue or sign an order."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys
from tarfile import TarError
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.service_school import distribution
from scripts.qa_files import _cli_path


def main():
    os.umask(0o077)
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--review", action="store_true", help="채점기와 설치판별 고지 원문을 다시 대조합니다.")
    args = cli.parse_args()
    try:
        distribution.order.intake.environment()
        report = distribution.build(args.media, args.output or args.media / distribution.ZIP,
                                    check=args.check, review=args.review or not args.check)
    except (OSError, RuntimeError, ValueError, KeyError, EOFError, BadZipFile, TarError):
        cli.error(distribution.ERROR)
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
