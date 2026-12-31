"""Run the classwork release checks plus the interruption flow, importing each archived wheel."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_classwork_release as checks

EXTRA = ("operations_interruptions", "interruption_board", "operations_queue", "operations_readiness",
         "grading_recovery", "fixed_stdio_grader", "platform_bundle_worker")
EXTRA_PROBE = """
for basename in ('operations_interruptions', 'operations_live_view', 'operations_support', 'operations_web',
                 'platform_grader', 'platform_bundle_worker', 'grading_recovery'):
    assert 'autograde.' + basename in loaded
"""


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument('--candidate', required=True, type=checks._cli_path)
    cli.add_argument('--candidate-sha256', required=True)
    cli.add_argument('--output', required=True, type=checks._cli_path)
    cli.add_argument('--attachments', action="store_true", help="Exercise bounded download transport and web telemetry too")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        cli.error("Run with -IB and assertions enabled")
    os.umask(0o077)
    checks.candidate.verify(args.candidate, args.candidate_sha256)
    # Extend the archived test driver only in this isolated command. Its wheel
    # comparison, test collection, import-origin checks and exit policy still apply.
    checks.MODULES += tuple(f"unit/test_{name}.py" for name in EXTRA)
    checks.PROBE += EXTRA_PROBE
    if args.attachments:
        checks.MODULES += tuple(f"unit/test_{name}.py" for name in (
            "attachment_delivery", "attachment_log", "platform_binary_response", "platform_events", "platform_asgi",
            "asgi_server", "http_admission", "operations", "operations_support",
            "python_lab_browser", "python_lab_sharing", "python_lab_export"))
        checks.PROBE += """
for basename in ('platform_http', 'platform_asgi', 'platform_events', 'asgi_server',
                 'operations', 'python_lab_browser', 'python_lab_sharing'):
    assert 'autograde.' + basename in loaded
"""
    with checks.qa_run.attempt(args.output, args.candidate, preserve_busy=True) as (scratch, record):
        results = checks.check(args.candidate, args.candidate_sha256, scratch)
        record.update(passed=True, synthetic=True, production_approved=False, actual_google_signin=False,
                      candidate_sha256=args.candidate_sha256, editions=results, modules=checks.MODULES, skipped=0)
    assert json.loads(checks._read(args.output / "summary.json", 8192))["scratch_removed"] is True
    print({k: v["tests"] for k, v in results.items()})


if __name__ == "__main__":
    main()
