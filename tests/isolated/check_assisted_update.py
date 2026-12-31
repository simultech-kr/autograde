"""Run the reviewed Mac synthetic lesson with the support tool and verify its refusal receipts."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
import check_connection_update as lesson
from scripts import build_assisted_update as assisted
from scripts.institution_receiving.receive import _write
from scripts.portal_update.assisted_diagnostics import failure
from scripts.qa_files import _cli_path, _read, _require


def check(args):
    folder = args.output
    args.updater = args.media / assisted.FOLDER / assisted.NAME
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(folder))
            or folder.parent.resolve(strict=True) != folder.parent
            or folder.parent.stat().st_uid != os.geteuid() or folder.parent.stat().st_mode & 0o077
            or os.path.lexists(folder) or folder.is_relative_to(args.offline.resolve())):
        raise ValueError("전용 모의 수업 경로가 필요합니다.")
    assisted.build(args.updater.parent, check=True)
    old = _read(HERE / "check_connection_update.py", 64 << 10)
    _require(sha256(old).hexdigest() == "c26bef5559544e8968b2516bb941dad50b0021f3c2d67d041aed125027b32641",
             "모의 수업 원본을 확인하세요.")
    reports = []

    def observe(cmd, **kw):
        result = subprocess.run(cmd, **kw)
        if cmd[2] == args.updater and result.returncode:
            assert result.returncode == 1 and not result.stdout
            info = json.loads(result.stderr)
            assert type(info["elapsed_seconds"]) is int and info["elapsed_seconds"] >= 0
            assert cmd[7] in ("upgrade", "rollback")
            expected = failure(cmd[7], "backup_mismatch · backup_not_latest · synthetic",
                               elapsed=info["elapsed_seconds"])
            assert info == expected, (info["code"], info["state"])
            assert result.stderr == (json.dumps(expected, ensure_ascii=False) + "\n").encode()
            reports.append(info)
        return result

    original, runner = lesson.package, lesson.update.subprocess
    try:
        lesson.package = assisted.package
        lesson.update.subprocess = SimpleNamespace(run=observe)
        lesson.run(args)
    finally:
        lesson.package, lesson.update.subprocess = original, runner
    assert [row["operation"] for row in reports] == ["upgrade", "rollback"]
    assisted.build(args.updater.parent, check=True)
    summary = _read(folder / "summary.json", 65536)
    trial = json.loads(summary)
    assert trial["passed"] and trial["updater_sha256"] == assisted.PIN
    assert trial["current"] == [60, 100] and trial["previous_best"] == [100, 60]
    assert trial["ide_access_refused_after_rollback"] and trial["final_backup_receipts"] == 4
    proof = dict(edition=args.operator, checked_refusals=reports, summary_sha256=sha256(summary).hexdigest(),
                 synthetic=True, production_approved=False)
    _write(folder / "support.json", (json.dumps(proof, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode())


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--operator", choices=("standard", "google"), required=True)
    for key in ("output", "media", "offline"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    options = cli.parse_args()
    if (not __debug__ or sys.version_info[:2] != (3, 12) or not sys.flags.isolated
            or not sys.flags.dont_write_bytecode or os.geteuid() == 0 or (
            sys.platform, platform.machine()) != ("darwin", "arm64")):
        cli.error("Apple Silicon 일반 계정에서 Python 3.12 -IB로 실행하세요.")
    os.umask(0o077)
    check(options)
