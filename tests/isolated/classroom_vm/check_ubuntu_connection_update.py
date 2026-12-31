"""Rehearse the reviewed portal update in offline Ubuntu 24.04 ARM64 guests."""
from argparse import ArgumentParser
from contextlib import contextmanager
import fcntl
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import stat
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from connection_update_payload import (COMMITS, EDITIONS, ERROR, NODE_PIN, manifest, trial,
                                       validate, vm)
from scripts.delivery_signature.verify import _regular, _unique
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require

RECORDS = {"verified.json", "summary.json"}
RELEASE = COMMITS[2][:12]


@contextmanager
def lock(root):
    fd = os.open(root, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        st = os.fstat(fd)
        _require(st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700
                 and root.resolve(strict=True) == root and os.path.samestat(st, root.lstat()), ERROR)
        yield st
    finally:
        os.close(fd)


def base_record(prep, inventory):
    stamps, size = inventory
    return vm.encode(dict(node=NODE_PIN, release=RELEASE, total=size,
                          identity={p.relative_to(prep).as_posix(): list(s) for p, s in stamps.items()}))


def prepare(media, root, node):
    with _regular(node) as (stream, size):
        _require(0 < size < 128 << 20 and file_digest(stream, "sha256").hexdigest() == NODE_PIN, ERROR)
    for edition in EDITIONS:
        manifest(media, edition)
    root.mkdir(mode=0o700)
    with lock(root):
        prep = root / "prep"
        prep.mkdir(mode=0o700)
        vm.plan._command("practice/prepare.py", "arm64", prep / "base", "--node", node)
        raw = base_record(prep, vm.plan.inventory(prep))
        _write(root / "blank.json", raw)
        pin = sha256(raw).hexdigest()
        print("Prepared · --resume", pin, flush=True)
        return pin


def record(folder, edition, pins, *, pending=False):
    """Read and compare public receipts without consulting a private machine path."""
    _require(folder.resolve(strict=True) == folder and (pending or set(os.listdir(folder)) == RECORDS), ERROR)
    raw = _read(folder / "verified.json", 96 << 10)
    proof = json.loads(raw, object_pairs_hook=_unique)
    _require(type(proof) is dict and type(proof.get("receipt")) is dict, ERROR)
    guest = proof["receipt"].get("guest_result")
    validate(guest, edition)
    size = proof.get("temporary_file_bytes")
    _require(type(size) is int and 16 << 30 < size < 17 << 30, ERROR)
    expected = dict(temporary_file_bytes=size, receipt=vm.receipt(pins, guest),
                    passed=True, synthetic=True, production_approved=False)
    full = stable_run._encoded(dict(expected, scratch_removed=True))
    _require(raw == stable_run._encoded(expected), ERROR)
    if not pending or not os.path.lexists(folder / "waiting.json"):
        _require(_read(folder / "summary.json", 96 << 10) == full, ERROR)
    return sha256(full).hexdigest(), guest["guest"]["boot_id"], size


def execute(media, output, edition, blank, before):
    pins = manifest(media, edition)
    folder = output / edition
    prep = output / "prep"
    if os.path.lexists(folder):
        _require(folder.is_dir() and folder.resolve(strict=True) == folder, ERROR)
        if os.path.lexists(folder / "verified.json"):
            record(folder, edition, pins, pending=True)
        else:
            failures = [name for name in os.listdir(folder) if name.startswith("failed-")]
            _require(len(failures) < 2, "두 차례 실패했습니다. 디스크를 더 만들기 전에 기존 시험 기록을 점검하세요.")
    if not os.path.lexists(folder) or set(os.listdir(folder)) != RECORDS:
        key = sha256(vm.encode([RELEASE, blank, edition, pins])).hexdigest()
        with stable_run.attempt(folder, media, retry_key=key) as (scratch, proof):
            if scratch is not None:
                home = scratch / "guest"
                guest, staged = vm.boot(prep / "base", home, media, edition, pins)
                _require(guest == vm.recover(home, pins, edition)
                         and pins == manifest(media, edition) and before == vm.plan.inventory(prep), ERROR)
                trial._entries(scratch, {"guest"})
                trial._entries(home, set(staged) | {"guest.log", "report.raw"})
                fd = os.open(home, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
                try:
                    _require(staged == {name: vm.arm._image_identity(fd, name) for name in staged}
                             and os.path.samestat(home.lstat(), os.fstat(fd)), ERROR)
                finally:
                    os.close(fd)
                proof.update(passed=True, synthetic=True, production_approved=False,
                             temporary_file_bytes=sum(s[2] for s in staged.values()),
                             receipt=vm.receipt(pins, guest))
    result = record(folder, edition, pins)
    _require(before == vm.plan.inventory(prep), ERROR)
    print(edition, "verified and clone retired", result[0], flush=True)
    return result


def pair(media, output):
    results = {e: record(output / e, e, manifest(media, e)) for e in EDITIONS}
    _require(len({r[1] for r in results.values()}) == len(EDITIONS), ERROR)
    return results


def summary(results, base_size):
    _require(type(base_size) is int and 16 << 30 < base_size < 17 << 30, ERROR)
    return dict(passed=True, production_approved=False, release=RELEASE, previous=COMMITS[1][:12],
                architecture="aarch64", base_bytes=base_size, disks_removed=True,
                temporary_file_bytes=base_size + sum(row[2] for row in results.values()),
                receipts={e: row[0] for e, row in results.items()})


def verify(media, output, *, private=False):
    extra = {"prep", "blank.json"} if private else set()
    trial._entries(output, set(EDITIONS) | {"result.json"} | extra)
    raw = _read(output / "result.json", 8192)
    saved = json.loads(raw, object_pairs_hook=_unique)
    _require(type(saved) is dict, ERROR)
    expected = summary(pair(media, output), saved.get("base_bytes"))
    _require(raw == vm.encode(expected), ERROR)
    if private:
        base = output / "prep/base"
        blank = Path(_read(base / "path", 4096).decode().strip())
        _require(blank.parent == base and re.fullmatch(r"autograde-classroom\.[A-Za-z0-9]{6}", blank.name), ERROR)
        trial._entries(blank, set())
        trial._entries(output / "prep", {"base"})
        trial._entries(base, {"path", "bicycle_vm", "classroom_vm", blank.name})
        for directory in ("bicycle_vm", "classroom_vm"):
            trial._entries(base / directory,
                           {Path(n).name for n in vm.plan.BASE_FILES if Path(n).parent == Path(directory)})
    return expected


def _finish(media, output, raw, current):
    """Resume only the fixed disk set of a pair whose guest results were both verified."""
    prep = output / "prep"
    blank = Path(_read(prep / "base/path", 4096).decode().strip())
    _require(blank.parent == prep / "base" and re.fullmatch(r"autograde-classroom\.[A-Za-z0-9]{6}", blank.name)
             and blank.resolve(strict=True) == blank, ERROR)
    trial._entries(output, set(EDITIONS) | {"prep", "blank.json", "finishing.json"})
    assets = vm.arm.run.ASSETS
    original = json.loads(raw, object_pairs_hook=_unique)
    identity = original["identity"]
    _require(original.get("release") == RELEASE and original.get("node") == NODE_PIN, ERROR)
    size = sum(identity[(blank / name).relative_to(prep).as_posix()][1] for name in assets)
    result = summary(pair(media, output), size)
    plan = output / "finishing.json"
    content = vm.encode(result)
    names = set(os.listdir(blank))
    # The old host may have stopped between two unlink calls. Never accept
    # arbitrary holes or any paths supplied by the receipt for deletion.
    remaining = assets[len(assets) - len(names):]
    _require(set(remaining) == names and os.path.samestat(output.lstat(), current)
             and _read(plan, 8192) == content and _read(output / "blank.json", 16384) == raw, ERROR)
    base = prep / "base"
    directories = {prep, base, base / "bicycle_vm", base / "classroom_vm", blank}
    kept = directories | {base / name for name in vm.plan.BASE_FILES}
    _require(set(identity) == {p.relative_to(prep).as_posix() for p in kept | {blank / n for n in assets}}, ERROR)
    expected = kept | {blank / n for n in remaining}
    for entry in sorted(expected):
        key = entry.relative_to(prep).as_posix()
        meta = entry.lstat()
        _require(meta.st_uid == os.getuid() and meta.st_dev == current.st_dev
                 and (stat.S_ISDIR(meta.st_mode) if entry in directories else
                      stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1)
                 and identity[key][0] == meta.st_ino
                 and (entry == blank or identity[key][1:] == [meta.st_size, meta.st_mtime_ns]), ERROR)
        if entry in directories:
            _require(set(entry.iterdir()) == {p for p in expected if p.parent == entry}, ERROR)
    fd = os.open(blank, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        def check(name):
            stable_run.verified_builds.idle(blank / name)
            vm.arm._image_identity(fd, name)
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
            _require(os.path.samestat(blank.lstat(), os.fstat(fd)) and set(os.listdir(fd)) == names
                     and os.fstat(fd).st_ino == identity[blank.relative_to(prep).as_posix()][0]
                     and [st.st_ino, st.st_size, st.st_mtime_ns] ==
                     identity[(blank / name).relative_to(prep).as_posix()], ERROR)

        for name in remaining:
            check(name)
        for name in remaining:
            check(name)
            os.unlink(name, dir_fd=fd)
            names.remove(name)
        _require(not os.listdir(fd), ERROR)
    finally:
        os.close(fd)
    _require(os.path.samestat(output.lstat(), current) and _read(plan, 8192) == content
             and not os.path.lexists(output / "result.json"), ERROR)
    plan.rename(output / "result.json")
    return dict(verify(media, output, private=True), reused=False)


def run(media, output, *, node=None, resume=None, check=False):
    _require(media.is_absolute() and media.resolve(strict=True) == media
             and output.is_absolute() and output.resolve() == output
             and not output.is_relative_to(media) and not media.is_relative_to(output), ERROR)
    if check:
        return verify(media, output)
    if node is not None and os.path.lexists(output):
        with _regular(node) as (stream, size):
            _require(0 < size < 128 << 20 and file_digest(stream, "sha256").hexdigest() == NODE_PIN, ERROR)
    _require(sys.platform == "darwin" and os.uname().machine == "arm64", ERROR)
    existing = os.path.lexists(output)
    if not existing:
        _require(node is not None and resume is None and output.parent.is_dir(), ERROR)
        resume = prepare(media, output, node)
    with lock(output) as current:
        if os.path.lexists(output / "result.json"):
            return dict(verify(media, output, private=True), reused=True)
        raw = _read(output / "blank.json", 16384)
        _require(resume and resume == sha256(raw).hexdigest(),
                 "중단된 시험입니다. 준비 시 확인한 --resume 지문을 사용하세요.")
        if os.path.lexists(output / "finishing.json"):
            return _finish(media, output, raw, current)
        _require(set(os.listdir(output)) <= set(EDITIONS) | {"blank.json", "prep"}, ERROR)
        prep = output / "prep"
        before = vm.plan.inventory(prep)
        _require(base_record(prep, before) == raw, ERROR)
        results = {e: execute(media, output, e, resume, before) for e in EDITIONS}
        _require(results == pair(media, output) and before == vm.plan.inventory(prep)
                 and os.path.samestat(current, output.lstat())
                 and _read(output / "blank.json", 16384) == raw, ERROR)
        blank = Path(_read(prep / "base/path", 4096).decode().strip())
        total = sum(before[0][blank / n][1] for n in vm.arm.run.ASSETS)
        report = summary(results, total)
        _write(output / "finishing.json", vm.encode(report))
        return _finish(media, output, raw, current)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("media", "output"):
        parser.add_argument("--" + flag, type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--resume", metavar="BLANK_SHA256")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    print(json.dumps(run(args.media, args.output, node=args.node, resume=args.resume, check=args.verify),
                     sort_keys=True))

