"""Entrypoint for the read-only v2 diagnostic. Run only in a standalone process."""
import json
from pathlib import Path
import sys

from scripts.grading_check import cli, report
from scripts.operations_check import profile
from scripts.portal_setup.queue_db import Failure

SCHEMA = "autograde.grading-check.v2"


def check(root, course=None, receipt=None):
    row = cli.check(root, course, receipt)
    row["schema"] = SCHEMA
    # A pre-upgrade worker could not generate the new classifications.
    # Do not attribute later log records to the old runtime after a rollback.
    if row["release"] != profile.RELEASE[:12]:
        hints = row["events"]
        for name in profile.PHASES:
            hints["unknown"] += hints[name]
            hints[name] = 0
    return row


def main(argv=None):
    profile.activate()
    args = cli._parse(argv)
    try:
        root = Path(args.root)
        row = check(root, args.course, cli._receipt() if args.receipt_stdin else None)
        if args.json:
            print(json.dumps(row, sort_keys=True))
        elif args.html:
            print(report.render(row))
        else:
            if args.save:
                cli._save(root, args.save, report.render(row))
                print("새 HTML 보고서를 저장했습니다.")
            print(report.describe(row))
        return 0 if row["status"] == "clear" else 1
    except (Failure, ValueError, RuntimeError, TypeError, KeyError, OSError, RecursionError, OverflowError) as exc:
        code = str(exc) if isinstance(exc, Failure) and str(exc) in cli.ERRORS else "unknown"
        if args.json:
            print(json.dumps(dict(schema=SCHEMA, status="unavailable", error=code, production_approved=False)))
        else:
            print(cli.ERRORS[code], file=sys.stderr)
        return 2
