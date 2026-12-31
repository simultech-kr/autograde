"""Run at most one x86-64 Ubuntu board VM at a time. A clean receipt prevents a rebuild."""
from argparse import ArgumentParser
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_board_x86 import execute
from scripts.qa_files import _cli_path, _require

EDITIONS = ("standard", "google")
ERROR = "전용 경로나 앞선 시험의 증빙과 정리 상태를 확인하세요. 기존 파일을 보존합니다."


def pair(media, output, work=None, node=None, *, verify=False):
    import fcntl

    _require(verify == (work is None and node is None) and (verify or (work and node)), ERROR)
    _require(output.is_absolute() and output.resolve() == output, ERROR)
    for protected in (media, work, node):
        if protected:
            path = protected.resolve(strict=True)
            _require(not output.is_relative_to(path) and not path.is_relative_to(output), ERROR)
    if not verify and not os.path.lexists(output):
        output.mkdir(mode=0o700)
    parent = os.open(output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
        root = os.fstat(parent)
        _require(root.st_uid == os.getuid() and (verify or not root.st_mode & 0o077), ERROR)

        def inspect():
            _require(output.resolve(strict=True) == output and os.path.samestat(root, output.lstat()), ERROR)
            names = set(os.listdir(parent))
            _require(names in [set(EDITIONS[:n]) for n in range(len(EDITIONS)+1)], ERROR)
            for name in names:
                child = output / name
                _require(child.resolve(strict=True) == child and child.is_dir() and child.stat().st_uid == root.st_uid,
                         ERROR)
            return names

        present = inspect()
        if verify:
            _require(present == set(EDITIONS), ERROR)
        for i, edition in enumerate(EDITIONS):
            target = output / edition
            if edition not in present:
                _require(not verify and inspect() == set(EDITIONS[:i]), ERROR)
                execute(media, edition, target, work, node)
            _require(edition in inspect(), ERROR)
            # Re-read both the pinned inputs and the completion record. Busy,
            # incomplete, modified or unrecognised runs must not start a new VM.
            execute(media, edition, target, verify=True)
        _require(inspect() == set(EDITIONS), ERROR)
    finally:
        os.close(parent)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "work", "node"):
        cli.add_argument("--" + key, type=_cli_path, required=key in ("media", "output"))
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as a regular user")
    os.umask(0o077)
    pair(**vars(args))
