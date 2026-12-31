"""Revisit only the superseded seat141 recovery trial, never a running VM.

The old local queue locked the source directory. Use that same lock, fixed
identities and content pins. Preserve serial.log and the complete replay kit.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.maintenance import qa_run, verified_builds as guard
from scripts.qa_files import _read, _require

HOME = Path("build/seat141")
SOURCE = HOME / "servers/standard/trial/work-4e63736532854f3a/source"
HOME_ID = (16777232, 245287351)
SOURCE_ID = (16777232, 245287766)
DISK = (16777232, 245287770, 0o100600, 15032385536, 1, 1798527977529097147, 1798527977529097147)
IMAGE_HASH = "b7b520015bc8be0d8a7c20e419fc789bb311b93e1f4a0072ca6a3eb0e3eb64d2"
LOG_HASH = "d21911279418ef6ae83be27348b0f24637a9282164ab5c6a9fc59ac4f72dbbdd"
PROOF_HASH = "2a969c5199895d1d9a73b13edc46c1c4e15abc696f9aea9a337f462ffae9104f"
KIT_HASH = "ed0c6b88fa700bd859a2f3076d945404c4280f58a09e4cc5376a2e393b8495fb"
CHECKER_HASH = "030dd97cccd1770a51e88e54543a6910162b7affcdf450ae18c83a56aeb7d050"
LIMIT = 86400
ERROR = "대기 중인 시험 사본, 원본, 보존 표시 또는 검증 기록이 달라 자동 정리를 중단했습니다."
EXIT = {"ready": 0, "absent": 0, "removed": 0, "busy": 2, "locked": 3, "expired": 4}


def authorize(root):
    """Replay the two successful replacement servers using only saved evidence."""
    proof = root / "docs/testing/assets/seat141"
    media = root.parent / "output"
    checker = root / "tests/isolated/check_vault_delivery.py"
    inventory = proof / "SHA256SUMS"
    pins = _read(inventory, 16 << 10)
    _require(sha256(pins).hexdigest() == PROOF_HASH, ERROR)
    # Only the fixed, reviewed manifest may supply these relative names.
    files = {inventory: PROOF_HASH, checker: CHECKER_HASH,
             media / "Autograde-Ubuntu-Continuity-f199b2ad85c3.zip": KIT_HASH}
    for line in pins.decode().splitlines():
        digest, name = line.split("  ")
        files[proof / name] = digest
    stamps = {}
    cutoff = time.time()
    for path, pin in files.items():
        stamps[path] = guard.regular(path, 8 << 20, cutoff)
        _require(sha256(_read(path, 8 << 20)).hexdigest() == pin, ERROR)
    run = subprocess.run([sys.executable, "-ISB", checker, "--media", media, "--verify", proof],
                         cwd=root, capture_output=True, stdin=subprocess.DEVNULL, timeout=240)
    _require(run.returncode == 0 and not run.stderr, ERROR)
    return stamps


def _receipt():
    return {"synthetic": True, "removed": True, "bytes": DISK[3], "image_sha256": IMAGE_HASH,
            "evidence_sha256": PROOF_HASH, "physical_reclaimed_bytes": None}


def _check_dirs(root, base, source):
    guard.folder(root, root / SOURCE)
    for fd, path, identity in ((base, root / HOME, HOME_ID), (source, root / SOURCE, SOURCE_ID)):
        current = os.fstat(fd)
        _require(os.path.samestat(current, path.lstat()) and guard.stamp(current)[:2] == identity
                 and stat.S_IMODE(current.st_mode) == 0o700 and current.st_uid == os.getuid(), ERROR)
    for folder in (root / SOURCE, *(root / SOURCE).parents):
        _require(not any(os.path.lexists(folder / flag) for flag in (".keep", ".building")), ERROR)
        if folder == root:
            break
    _require(".removed.json.part" not in os.listdir(base), ERROR)


def _snapshot(root, base, source):
    _check_dirs(root, base, source)
    folder = root / SOURCE
    guard.protected_check(root, folder)
    _require("removed.json" not in os.listdir(base) and set(os.listdir(source)) == {"root.img", "serial.log"}, ERROR)
    log = guard.regular(folder / "serial.log", 16384, time.time())
    _require(sha256(_read(folder / "serial.log", 16384)).hexdigest() == LOG_HASH, ERROR)
    st = os.stat("root.img", dir_fd=source, follow_symlinks=False)
    _require(guard.stamp(st) == DISK and st.st_uid == os.getuid(), ERROR)
    return log


def _hash_image(source):
    fd = os.open("root.img", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=source)
    with os.fdopen(fd, "rb") as stream:
        _require(guard.stamp(os.fstat(fd)) == DISK and os.fstat(fd).st_uid == os.getuid(), ERROR)
        _require(file_digest(stream, "sha256").hexdigest() == IMAGE_HASH and guard.stamp(os.fstat(fd)) == DISK, ERROR)


def _locked(root, base, source, apply):
    _check_dirs(root, base, source)
    if "root.img" not in os.listdir(source):
        # The previous local supervisor used a shorter record. Neither a missing
        # image nor a receipt alone proves that retirement completed.
        raw = _read(root / HOME / "removed.json", 4096)
        old = json.dumps(dict(synthetic=True, bytes=DISK[3], removed=True)).encode()
        current = (json.dumps(_receipt(), sort_keys=True, indent=2) + "\n").encode()
        _require(raw in (old, current) and set(os.listdir(source)) == {"serial.log"}
                 and sha256(_read(root / SOURCE / "serial.log", 16384)).hexdigest() == LOG_HASH, ERROR)
        return "removed"
    disk = root / SOURCE / "root.img"
    original = _snapshot(root, base, source)
    evidence = authorize(root)
    deadline = time.monotonic() + LIMIT
    while True:
        _require(_snapshot(root, base, source) == original, ERROR)
        if apply and time.monotonic() >= deadline:
            return "expired"
        try:
            guard.idle(disk)
            guard.check_metadata(disk.parent)
            _hash_image(source)
            if apply:
                _require(authorize(root) == evidence, ERROR)
            # Hashing the image takes time. An application may have opened
            # it again. Treat a confirmed handle as busy at either check.
            guard.idle(disk)
        except guard.StillOpen:
            if not apply:
                return "busy"
            time.sleep(min(300, max(0, deadline - time.monotonic())))
            continue
        _require(all(guard.stamp(p.lstat()) == key for p, key in evidence.items()), ERROR)
        _require(_snapshot(root, base, source) == original, ERROR)
        if not apply:
            return "ready"
        if time.monotonic() >= deadline:
            return "expired"
        os.unlink("root.img", dir_fd=source)
        os.fsync(source)
        qa_run._record(base, "removed.json", _receipt())
        return "removed"


def sweep(root, *, apply=False, wait=0):
    import fcntl
    _require(type(apply) is bool and type(wait) is int and wait == (LIMIT if apply else 0), ERROR)
    _require(root.is_absolute() and root.resolve(strict=True) == root, ERROR)
    if not os.path.lexists(root / HOME):
        return "absent"
    guard.folder(root, root / SOURCE)
    base = os.open(root / HOME, guard.DIRECTORY)
    try:
        source = os.open(root / SOURCE, guard.DIRECTORY)
        try:
            try:
                fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return "locked"
            return _locked(root, base, source, apply)
        finally:
            os.close(source)
    finally:
        os.close(base)


def main(argv=None):
    cli = ArgumentParser(description="기존 seat141 합성 시험 디스크 한 개만 대조합니다.", allow_abbrev=False)
    cli.add_argument("--apply", action="store_true", help="--wait 86400과 함께 지정해야 정리합니다.")
    cli.add_argument("--wait", type=int, help="기존 대기 작업이 끝난 후에만 86400초로 지정합니다.")
    args = cli.parse_args(argv)
    if args.wait != (LIMIT if args.apply else None):
        cli.error("조회는 옵션 없이, 대기와 정리는 --apply --wait 86400으로 실행하세요.")
    if not (__debug__ and sys.platform == "darwin" and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        cli.error("시험한 Mac의 일반 계정에서 python3.12 -ISB를 사용하세요.")
    os.umask(0o077)
    try:
        status = sweep(ROOT, apply=args.apply, wait=args.wait or 0)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        print(ERROR, file=sys.stderr)
        return 1
    print(json.dumps({"status": status}))
    return EXIT[status]


if __name__ == "__main__":
    raise SystemExit(main())
