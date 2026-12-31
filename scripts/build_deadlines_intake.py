"""Publish or validate the guided intake used for newly issued school evaluation shipments."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys
from tarfile import TarError
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.deadlines_school import distribution as current
from scripts.qa_files import _cli_path


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--review", action="store_true", help="채점기와 6개 기종별 자료를 원본에서 다시 대조합니다.")
    args = cli.parse_args()
    try:
        current.order.intake.environment()
        result = current.build(args.media, args.output or args.media / current.ZIP,
                               check=args.check, review=args.review or not args.check)
    except (OSError, ValueError, KeyError, RuntimeError, TarError, BadZipFile):
        cli.error(current.ERROR)
    print(json.dumps(result, sort_keys=True, indent=2))
