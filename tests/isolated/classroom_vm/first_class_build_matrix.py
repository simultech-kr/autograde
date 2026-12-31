"""Run only missing first-class Linux x64 build checks in one private directory.

Use --reports DIR for offline replay. To resume, add --work BUILDER --node24 ARCHIVE --node26 ARCHIVE.
No new container starts before every previous result matches. Failures never replace receipts.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_first_class_builds import _cli_path, _require, trial

ERROR = "점검 기록, 실행 중인 시험과 전용 폴더의 권한을 확인하세요."
CASES = tuple((name, kind) for kind in ("24", "26", "http") for name in ("standard", "google"))


@contextmanager
def directory(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        yield fd
    finally:
        os.close(fd)


def matrix(media, doctor, reports, work=None, node24=None, node26=None):
    run = work is not None
    _require((run and node24 and node26) or not any((work, node24, node26)), ERROR)
    _require(reports.resolve(strict=True) == reports and not reports.is_relative_to(media)
             and (not run or not reports.is_relative_to(work)), ERROR)
    with directory(reports) as fd:
        info = os.fstat(fd)
        if run:
            _require(info.st_uid == os.getuid() and not stat.S_IMODE(info.st_mode) & 0o077, ERROR)
        fcntl.flock(fd, (fcntl.LOCK_EX if run else fcntl.LOCK_SH) | fcntl.LOCK_NB)

        def guard():
            _require(reports.resolve(strict=True) == reports and os.path.samestat(reports.lstat(), info), ERROR)

        pending = []
        for edition, kind in CASES:
            guard()
            result = reports / f"{edition}-{kind}.json"
            options = dict(media=media, doctor=None if kind == "http" else doctor, edition=edition, kind=kind)
            if os.path.lexists(result):
                trial(**options, verify=result)
            else:
                _require(run, ERROR)
                pending.append((options, result))
        for options, path in pending:
            guard()
            trial(**options, output=path, node=node24 if options["kind"] == "24" else node26, work=work)
            guard()
            trial(**options, verify=path)
        guard()
        return len(pending)


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("media", "doctor", "reports", "work", "node24", "node26"):
        cli.add_argument("--"+flag, type=_cli_path, required=flag in ("media", "doctor", "reports"))
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    try:
        count = matrix(**vars(args))
    except (OSError, ValueError, RuntimeError) as exc:
        cli.exit(1, f"{ERROR} ({type(exc).__name__})\n")
    print(f"기존 기록 대조 {len(CASES)-count}건 · 새 시험 {count}건 · 운영 승인 별도")


if __name__ == "__main__":
    main()
