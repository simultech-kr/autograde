"""Ubuntu ARM64 guest only. Measure publication-to-HTTPS lag for both .59 waves."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import traceback
from unittest.mock import patch


def exercise(stage, args):
    # Use the isolated guard, verified wheel and installer of the .58 harness.
    import check_capacity_release as capacity
    from scripts.portal_update import refresh_release as spec

    target = "ubuntu-arm64"
    capacity.pin_client_package(args.media, args.edition, stage, release=spec, target=target)
    capacity.set_up_modules()
    assert capacity.install.host() == target
    import check_portal_latency as probe

    course = capacity.install._course
    polls = probe.Polls("candidate")
    checks = []

    def checked_course(source, *rest, **kwargs):
        # Evaluate the exact TypeScript module installed by this edition.
        with patch.object(probe, "ROOT", source):
            checks.append(probe.verify_candidate())
        return course(source, *rest, **kwargs)

    with (patch.object(capacity, "Monitor", lambda: polls),
          patch.object(capacity.install, "_course", checked_course)):
        report = capacity.exercise(stage, args.media, args.edition, args.students, spec=spec, target=target)
    assert checks == [72] and len(polls.lags) == 2 * args.students
    assert len(polls.reads) == len(polls.lags) + sum(polls.pauses.values())
    seconds = capacity.clients._seconds
    report["refresh"] = {
        "timer_checks": checks[0],
        "samples": len(polls.lags),
        "pauses": dict(polls.pauses),
        "pauses_after_minute": dict(polls.after_minute),
        "published_after_minute": len(polls.late_lags),
        "publication_to_visible_seconds": seconds(polls.lags),
        "late_publication_to_visible_seconds": seconds(polls.late_lags) if polls.late_lags else None,
    }
    return report


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--students", type=int, choices=(40,), required=True)
    parser.add_argument("--release", type=int, choices=(59,), required=True)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.platform == "linux" and sys.flags.isolated and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() == 1000
            and os.uname().machine == "aarch64" and Path("/dev/vdb").is_block_device()
            and Path("/dev/vdc").is_block_device() and os.listdir("/sys/class/net") == ["lo"]
            and args.output.parent.resolve(strict=True) == args.output.parent and not os.path.lexists(args.output)
            and args.media.resolve(strict=True) == args.media and not args.output.is_relative_to(args.media)):
        parser.error("Use the disposable Ubuntu ARM64 rehearsal guest and a fresh output path.")
    os.umask(0o077)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from institution_guard import exclusive_rehearsal

    try:
        with (exclusive_rehearsal(), TemporaryDirectory(prefix="ag-setup-", dir="/tmp") as stage,
              redirect_stdout(sys.stderr)):
            report = exercise(Path(stage), args)
    except Exception as error:  # Never log synthetic identities, passwords or session tokens.
        trace = [(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)]
        print(json.dumps({"ok": False, "error": type(error).__name__, "locations": trace}), file=sys.stderr)
        return 1
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, sort_keys=True, indent=2, allow_nan=False)
        output.write("\n")
    print(json.dumps({"ok": True, "release": report["release"], "edition": args.edition, "students": args.students}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
