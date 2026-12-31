"""Retain byte-recoverable diagnostics from stopped AMD64 source fixtures.

The caller holds the trial root lock. Only a failed source with empty result
disks qualifies. A boot result, a transfer, a replacement, or a changed
workspace is never handled here.
"""
from argparse import ArgumentParser
import base64
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import first_x86_failure as codec
from scripts.delivery_signature.verify import _unique
from scripts.maintenance import qa_run, stable_run, verified_builds as builds
from scripts.qa_files import _cli_path, _read, _require

ROOT = HERE.parents[2]
ERROR = "실패 진단의 원본·복원·점유 상태를 확인할 수 없어 작업 파일을 보존합니다."
NAME = re.compile(r"work-[0-9a-f]{16}")
FILES = {"ag-init", "assemble", "classroom-test.service", "verify-guest.py", "input.tar",
         "node.tgz", "seed/report.raw", "report.raw", "guest.log"}
LIMIT = 512 << 10


def key_for(work, media, edition):
    from check_first_class_x86 import machine, materials, retry_key
    return retry_key(edition, machine(), materials(media, edition), work)


def _private(p):
    st = p.lstat()
    _require(p.resolve(strict=True) == p and stat.S_ISDIR(st.st_mode)
             and stat.S_IMODE(st.st_mode) == 0o700 and st.st_uid == os.getuid(), ERROR)
    return qa_run._identity(st)


@contextmanager
def _guard(path, *, exclusive=True):
    key = _private(path)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        _require(qa_run._identity(os.fstat(fd)) == key, ERROR)
        yield fd
    finally:
        os.close(fd)


def _store(output):
    return output.with_name(output.name + "-failures")


def _digest(files):
    _require(set(files) == FILES and all(isinstance(b, bytes) and b for b in files.values()), ERROR)
    return {n: sha256(data).hexdigest() for n, data in files.items()}


def _pack(source, media, node, ticket):
    raw = codec.encode(source, media, node)
    restored = codec.read_restore(raw, media, node)
    contents = _digest(restored)
    _require(set(source.parent.iterdir()) == {source}
             and {p.relative_to(source).as_posix() for p in source.rglob("*")} == FILES | {"seed"}
             and all(stat.S_ISDIR(p.lstat().st_mode) for p in (source, source / "seed")), ERROR)
    for name, data in restored.items():
        path = source / name
        info = path.lstat()
        _require(path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                 and info.st_uid == os.getuid() and _read(path, len(data)) == data, ERROR)
    return dict(schema="first-x86-failure-v1", source_files=contents, original_bytes=sum(map(len, restored.values())),
                ticket=ticket, recovered=True, successful_trial=False, packet=base64.b64encode(raw).decode("ascii"))


def _verify(path, media, node, expected=None):
    info = path.lstat()
    _require(NAME.fullmatch(path.stem) and path.suffix == ".json" and path.resolve(strict=True) == path
             and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1, ERROR)
    data = _read(path, LIMIT)
    record = json.loads(data, object_pairs_hook=_unique)
    _require(type(record) is dict and (expected is None or data == stable_run._encoded(expected))
             and set(record) == {"schema", "source_files", "original_bytes", "ticket",
                                 "recovered", "successful_trial", "packet"}
             and record["schema"] == "first-x86-failure-v1" and record["recovered"] is True
             and record["successful_trial"] is False and type(record["original_bytes"]) is int, ERROR)
    ticket = record["ticket"]
    _require(type(record["packet"]) is str and isinstance(ticket, dict)
             and set(ticket) == {"schema", "scratch", "fingerprint", "retry_key"}
             and ticket["schema"] == "web-retry-v1" and ticket["scratch"] == path.stem
             and all(type(ticket[k]) is str and re.fullmatch("[0-9a-f]{64}", ticket[k])
                     for k in ("fingerprint", "retry_key")), ERROR)
    restored = codec.read_restore(base64.b64decode(record["packet"], validate=True), media, node)
    _require(_digest(restored) == record["source_files"] and sum(map(len, restored.values())) == record["original_bytes"]
             and _read(path, LIMIT) == data == stable_run._encoded(record)
             and builds.stamp(path.lstat()) == builds.stamp(info), ERROR)
    return dict(original_bytes=record["original_bytes"], retained_bytes=len(data), recovered_files=len(restored),
                console_sha256=record["source_files"]["guest.log"], packet_sha256=sha256(data).hexdigest())


def verify(output, media, node):
    archive = _store(output)
    with _guard(archive, exclusive=False) as afd:
        names = sorted(os.listdir(afd))
        _require(names, ERROR)
        return [_verify(archive / name, media, node) for name in names]


def compact(output, media, work, node, edition, *, apply=False):
    _require(edition == "standard" and type(apply) is bool, ERROR)
    origin = _private(output)
    folder = output / edition
    archive = _store(output)
    parent_key = _private(folder)
    _require(all(p.is_absolute() and p.resolve(strict=True) == p
                 and not any(p.is_relative_to(q) or q.is_relative_to(p) for q in (output, archive))
                 for p in (media, work, node)), ERROR)
    builds.protected_check(ROOT, folder)
    key = key_for(work, media, edition)
    with _guard(folder) as fd:
        entries = set(os.listdir(fd))
        names = sorted(n for n in entries if NAME.fullmatch(n))
        _require(names and entries == set(names) | {stable_run._marker(n) for n in names}, ERROR)
        plans = {}

        def guard(name):
            _require(_private(output) == origin and _private(folder) == parent_key
                     and set(os.listdir(fd)) == entries and _private(folder / name)[0] == parent_key[0], ERROR)
            qa_run._available(folder, fd)
            return stable_run._review(folder, fd, media, key, name)

        for name in names:
            stamps = guard(name)
            builds.idle(folder / name)
            builds.idle(folder / stable_run._marker(name))
            ticket = json.loads(_read(folder / stable_run._marker(name), 1024), object_pairs_hook=_unique)
            packet = _pack(folder / name / "source", media, node, ticket)
            _require(guard(name) == stamps and len(stable_run._encoded(packet)) <= LIMIT, ERROR)
            plans[name] = (packet, stamps)
        if not apply:
            return [dict(original_bytes=p["original_bytes"], retained_bytes=len(stable_run._encoded(p)))
                    for p, _ in plans.values()]
        archive.mkdir(mode=0o700, exist_ok=True)
        with _guard(archive) as afd:
            _require(os.fstat(afd).st_dev == parent_key[0], ERROR)
            saved = set(os.listdir(afd))
            _require(all(re.fullmatch(r"work-[0-9a-f]{16}\.json", n) for n in saved), ERROR)
            prior = {}
            for filename in sorted(saved):
                path = archive / filename
                before = builds.stamp(path.lstat())
                _verify(path, media, node)
                _require(builds.stamp(path.lstat()) == before, ERROR)
                prior[path] = before
            stats = []
            for name, (packet, stamps) in plans.items():
                filename = name + ".json"
                if filename not in saved:
                    qa_run._record(afd, filename, packet)
                    saved.add(filename)
                stats.append(_verify(archive / filename, media, node, packet))
                _require(guard(name) == stamps, ERROR)
            os.fsync(afd)
            ancestor = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(ancestor)
            finally:
                os.close(ancestor)
            _require(key_for(work, media, edition) == key, ERROR)
            for name, (packet, stamps) in plans.items():
                marker = stable_run._marker(name)
                builds.protected_check(ROOT, folder)
                builds.idle(folder / name)
                builds.idle(folder / marker)
                _require(_private(archive) == qa_run._identity(os.fstat(afd)) and set(os.listdir(afd)) == saved
                         and _read(archive / (name + ".json"), LIMIT) == stable_run._encoded(packet)
                         and all(builds.stamp(p.lstat()) == pin for p, pin in prior.items())
                         and guard(name) == stamps, ERROR)
                qa_run._discard(fd, name, stamps[0])
                entries.remove(name)
                _require(builds.stamp(os.stat(marker, dir_fd=fd, follow_symlinks=False)) == stamps[1], ERROR)
                os.unlink(marker, dir_fd=fd)
                entries.remove(marker)
            _require(not os.listdir(fd) and _private(folder) == parent_key and _private(output) == origin, ERROR)
            os.rmdir(folder)
            return stats


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("output", "media", "work", "node"):
        cli.add_argument("--" + name, required=name != "work", type=_cli_path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and args.output.is_relative_to(ROOT / "build") and args.output.resolve() == args.output, ERROR)
    os.umask(0o077)
    if args.verify:
        report = verify(args.output, args.media, args.node)
    else:
        _require(args.work, ERROR)
        with _guard(args.output):
            report = compact(args.output, args.media, args.work, args.node, "standard", apply=args.apply)
    print(json.dumps(report, sort_keys=True))
