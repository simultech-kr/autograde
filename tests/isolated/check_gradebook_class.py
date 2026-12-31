"""Run one synthetic 40-seat class on a verified, private Mac installation."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import sys
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_gradebook_release as release
import check_rubric_installation as kit
from check_installed_shared_seat import IMAGE
from check_mac_pair import _size
import gradebook_class_load
from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
from scripts.qa_files import _cli_path, _read


def run(args):
    dest = args.output
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
            or dest.parent.resolve(strict=True) != dest.parent or os.path.lexists(dest)
            or dest.parent.stat().st_uid != os.getuid() or dest.parent.stat().st_mode & 0o077
            or dest.is_relative_to(args.offline.resolve())):
        raise ValueError("새 전용 모의 수업 경로가 필요합니다.")
    source = release.check(args.media)
    args.archive = release.location(args.media) / "portal" / f"Autograde-Portal-{args.operator}.zip"
    args.sha256 = source["editions"][args.operator]["installer_sha256"]
    args.image = IMAGE
    RunnerImageAvailabilityChecker().check(normalize_runner_image(IMAGE))
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(dest, args.media, mac_grading=True) as (work, log):
        app = kit.Installation(work, args, log)
        assert log["source_commit"] == source["source_commit"]
        assert log["google_available"] is (args.operator == "google")
        app.install()
        owner, password = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
        app.accounts(owner, password)
        gradebook_class_load.exercise(app, demo, owner, password)
        assert (log["students"], log["web"], log["ide"]) == (40, 20, 20)
        assert log["published"] == log["submissions"] == 80
        app.backup(0, receipts=80)
        assert release.check(args.media) == source
        log.update(passed=True, synthetic=True, production_approved=False, local_https=True,
                   verified_backup_receipts=80, hardware_seats=0, bytes=_size(work))
    summary = json.loads(_read(dest / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(work)
    else:
        assert summary == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert _size(work) == 0 and all(p.is_dir() and not p.is_symlink() for p in work.rglob("*"))
    print("Verified", args.operator, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "offline"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    cli.add_argument("--operator", choices=release.EDITIONS, required=True)
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Apple Silicon 개발 Mac에서 일반 계정으로 Python 3.12 -IB를 사용하세요.")
    os.umask(0o077)
    try:
        run(cli.parse_args())
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
