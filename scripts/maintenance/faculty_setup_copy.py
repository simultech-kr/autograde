"""Keep the R10.48.1 Mac setup and trial evidence. Compact only the original loose PYZ."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import sys
import time
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.delivery_signature.verify import _regular, _unique
from scripts.maintenance import setup_payloads as setup, verified_builds as vb
from scripts.qa_files import _require

# This release's 83-entry manifest also includes the receipt, unlike the older inventory.
FOLDER = "python-faculty-r1048-1"
TARGET = "Autograde-Python-Trial-10.48.1-arm64.pyz"
ARCHIVE = "Autograde-Python-Setup-10.48.1-arm64.zip"
RECEIPT = "checks/setup/setup.json"
PINS = dict(sums="1d30c1fab862503464b1efeb6c7f99bff947f1983ec34e24ec4363663e25bfa9",
            receipt="06613c086aed91d6657db1aa6718a8d4091752b8bf7b57b47e48414beac59bab",
            size=210914434, mtime=1797907081834854985, entries=83)
ERROR = setup.CHANGED


def inventory(directory):
    manifest = directory / "SHA256SUMS"
    receipt = directory / RECEIPT
    pins = {manifest: PINS["sums"]}
    for line in setup.copies._read_pin(manifest, PINS["sums"]).decode().splitlines():
        digest, name = line.split("  ", 1)
        path = directory / name
        _require(name and ".." not in path.parts and path.is_relative_to(directory)
                 and path.relative_to(directory).as_posix() == name and path not in pins, ERROR)
        pins[path] = digest
    _require(len(pins) == PINS["entries"] + 1 and pins.get(receipt) == PINS["receipt"], ERROR)
    proof = json.loads(setup.copies._read_pin(receipt, PINS["receipt"]), object_pairs_hook=_unique)
    _require(proof["release"] == "10.48.1" and proof["production_approved"] is False
             and all(proof[k] is True for k in ("passed", "synthetic", "temporary_cleanup", "progress_through_scoring",
                                                "installed_targets_checked_twice", "setup_and_installed_signature_checked"))
             and pins[directory / TARGET] == proof["installer_sha256"]
             and pins[directory / ARCHIVE] == proof["setup_sha256"], ERROR)
    return pins


def process(action="preview"):
    root = vb.ROOT
    _require(sys.platform == "darwin" and os.getuid() == os.geteuid() != 0
             and action in ("verify", "preview", "apply", "restore") and root.resolve(strict=True) == root, ERROR)
    directory = root / setup.copies.BASE / FOLDER
    target, archive = directory / TARGET, directory / ARCHIVE
    vb.protected_check(root, directory)
    vb.folder(root, (directory / RECEIPT).parent)
    pins = inventory(directory)
    folders = setup._guard(root, pins)
    exists = os.path.lexists(target)
    cutoff = time.time() - vb.AGE
    state = {}
    for path, pin in pins.items():
        if path == target:
            continue
        state[path] = vb.regular(path, 2 << 30, cutoff)
        with _regular(path) as (stream, _):
            _require(file_digest(stream, "sha256").hexdigest() == pin, ERROR)
    digest = pins[target]
    if exists:
        state[target] = setup.copies._guard(target, time.time(), 0o600)
        with _regular(target) as (stream, _):
            size = setup._copy(archive, digest, compare=stream)
    else:
        size = setup._copy(archive, digest)
    _require(size == PINS["size"], ERROR)

    def recheck():
        _require(setup._guard(root, pins) == folders and os.path.lexists(target) == exists
                 and all(vb.regular(p, 2 << 30, time.time()) == info for p, info in state.items()), ERROR)

    recheck()
    status = "present" if exists else "packed"
    if (exists and action in ("preview", "apply")) or (not exists and action == "restore"):
        import fcntl
        vb.idle(directory)
        fd = os.open(directory, vb.DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _require(vb.stamp(os.fstat(fd))[:3] == folders[directory], ERROR)
            if exists:
                _require(state[target][5] == PINS["mtime"] < state[directory / RECEIPT][5]
                         and state[target][5] < cutoff * 10**9, ERROR)
                vb.idle(target)
                vb.check_metadata(target)
                recheck()
                _require(vb.stamp(os.stat(target.name, dir_fd=fd, follow_symlinks=False)) == state[target], ERROR)
                status = "eligible"
                if action == "apply":
                    os.unlink(target.name, dir_fd=fd)
                    os.fsync(fd)
                    status = "removed"
            else:
                setup._restore(fd, target.name, archive, digest, recheck)
                status = "restored"
        finally:
            os.close(fd)
    return dict(status=status, sha256=digest, retained_sha256=pins[archive], bytes=size,
                checked=len(pins)-1, retained=str(archive.relative_to(root)), copy=str(target.relative_to(root)))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = cli.add_mutually_exclusive_group()
    for action in ("verify", "apply", "restore"):
        actions.add_argument("--" + action, action="store_const", dest="action", const=action)
    args = cli.parse_args()
    try:
        print(json.dumps(process(args.action or "preview"), sort_keys=True, indent=2))
    except (ValueError, OSError, KeyError, RuntimeError, BadZipFile) as exc:
        cli.exit(1, f"10.48.1 보관 원본과 검증·보존 상태를 확인하세요. ({type(exc).__name__})\n")
