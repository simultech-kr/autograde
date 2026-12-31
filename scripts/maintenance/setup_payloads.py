"""Verify, compact or restore specific retired Mac installer intermediates in build/."""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
from secrets import token_hex
import stat
import subprocess
import sys
import time
from zipfile import BadZipFile, ZipFile
import zlib

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.delivery_signature.verify import _regular, _unique
from scripts.maintenance import retired_trial_copies as copies, verified_builds as vb
from scripts.maintenance.verified_trial_staging import MEMBER
from scripts.qa_files import _require

INDEX = "4c85bbec2b500592d32bddf5532d5d3b6842a297d238b26e6c8e56f259bcc3ee"
FLAGS = (".preserve", ".retain", ".in-use", ".keep", ".building")
CHANGED = "원본, 설치 시험 기록 또는 작업 파일이 달라졌습니다."


def reviewed():
    raw = copies._read_pin(Path(__file__).resolve().with_suffix(".json"), INDEX)
    return json.loads(raw, object_pairs_hook=_unique)


def _records(directory, pin):
    sums = directory / "SHA256SUMS"
    receipt = directory / "checks/setup/setup.json"
    proof = json.loads(copies._read_pin(receipt, pin["setup"]), object_pairs_hook=_unique)
    _require(proof["passed"] is True and proof["synthetic"] is True
             and proof["production_approved"] is False and proof["installed_targets_checked_twice"] is True
             and re.fullmatch(r"10\.\d+\.\d+", proof["release"]), "설치 시험 결과를 확인하세요.")
    base = "Autograde-Python-"
    version = proof["release"] + "-arm64"
    classroom = directory.name.startswith("python-classroom-")
    target = directory / (base + ("Classroom-" if classroom else "Trial-") + version + ".pyz")
    archive = directory / (base + ("Classroom-" if classroom else "") + "Setup-" + version + ".zip")
    hashes = {sums: pin["sums"], receipt: pin["setup"]}
    for line in copies._read_pin(sums, pin["sums"]).decode().splitlines():
        digest, name = line.split("  ", 1)
        path = directory / name
        _require(re.fullmatch("[0-9a-f]{64}", digest) and path.is_relative_to(directory)
                 and path.relative_to(directory).as_posix() == name and ".." not in path.parts
                 and path not in hashes, "파일 목록을 확인하세요.")
        hashes[path] = digest
    _require(hashes.get(target) == proof["installer_sha256"] and hashes.get(archive) == proof["setup_sha256"]
             and archive in hashes and target in hashes, CHANGED)
    return target, archive, hashes


def _copy(archive, digest, *, compare=None, output=None):
    """Stream exactly one regular member. No extraction paths from the ZIP are used."""
    with _regular(archive) as (stream, _), ZipFile(stream) as package:
        entries = [item for item in package.infolist() if item.filename == MEMBER]
        _require(len(entries) == 1, "설치 ZIP에 작업 파일이 없거나 중복됩니다.")
        item = entries[0]
        _require(item.orig_filename == MEMBER and not item.flag_bits & 1
                 and item.external_attr >> 16 == stat.S_IFREG | 0o600 and 0 < item.file_size <= 256 << 20,
                 "설치 ZIP의 파일 형식 또는 권한을 확인하세요.")
        sha = sha256()
        total = 0
        with package.open(item) as source:
            while block := source.read(1 << 20):
                total += len(block)
                sha.update(block)
                if compare is not None:
                    _require(compare.read(len(block)) == block, CHANGED)
                if output is not None:
                    _require(output.write(block) == len(block), CHANGED)
        _require(total == item.file_size and sha.hexdigest() == digest
                 and (compare is None or not compare.read(1)), CHANGED)
        return total


def _restore(parent, name, archive, digest, recheck):
    # A user's restored copy has a new timestamp and is excluded from future compaction.
    temp = ".payload-" + token_hex(16)
    fd = os.open(temp, os.O_RDWR | os.O_EXCL | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=parent)
    created = os.fstat(fd)
    try:
        with os.fdopen(fd, "w+b") as out:
            _copy(archive, digest, output=out)
            out.flush()
            os.fchmod(fd, 0o600)
            os.fsync(fd)
            out.seek(0)
            _require(file_digest(out, "sha256").hexdigest() == digest, CHANGED)
            final = vb.stamp(os.fstat(fd))
        recheck()
        _require(vb.stamp(os.stat(temp, dir_fd=parent, follow_symlinks=False)) == final and final[4] == 1, CHANGED)
        os.link(temp, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        os.fsync(parent)
    finally:
        if os.path.samestat(created, os.stat(temp, dir_fd=parent, follow_symlinks=False)):
            os.unlink(temp, dir_fd=parent)
            os.fsync(parent)


def _guard(root, paths):
    folders = copies._paths(root, paths)
    _require(not any(os.path.lexists(str(p) + flag) for p in paths for flag in FLAGS)
             and not any(os.path.lexists(p / flag) for p in (*folders, root) for flag in FLAGS),
             "보존 표시가 있습니다.")
    copies._git(root, paths)
    return folders


def process(root, key, pin, *, action="preview"):
    _require(action in ("preview", "verify", "apply", "restore") and re.fullmatch(r"python-[a-z0-9-]+", key)
             and root.resolve(strict=True) == root, "작업 경로를 확인하세요.")
    directory = root / copies.BASE / key
    vb.folder(root, directory)
    target, archive, hashes = _records(directory, pin)
    folders = _guard(root, hashes)
    exists = os.path.lexists(target)
    cutoff = time.time() - vb.AGE
    state = {}
    for path, expected in hashes.items():
        if path == target:
            continue
        state[path] = copies._guard(path, cutoff)
        with _regular(path) as (src, _):
            _require(file_digest(src, "sha256").hexdigest() == expected, CHANGED)
    digest = hashes[target]
    if exists:
        state[target] = copies._guard(target, time.time(), 0o600)
        with _regular(target) as (src, _):
            size = _copy(archive, digest, compare=src)
    else:
        size = _copy(archive, digest)

    def recheck():
        _require(_guard(root, hashes) == folders and os.path.lexists(target) == exists
                 and all(vb.regular(p, 2 << 30, time.time()) == s for p, s in state.items()), CHANGED)

    recheck()
    status = "present" if exists else "packed"
    compact = exists and action in ("apply", "preview")
    restore = not exists and action == "restore"
    if compact or restore:
        if compact:
            _require(state[target][5] == pin["mtime_ns"] < cutoff * 10**9
                     and pin["mtime_ns"] < state[directory / "checks/setup/setup.json"][5], CHANGED)
        import fcntl
        vb.idle(directory)
        parent = os.open(directory, vb.DIRECTORY)
        try:
            fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _require(vb.stamp(os.fstat(parent))[:3] == folders[directory], CHANGED)
            if restore:
                _restore(parent, target.name, archive, digest, recheck)
                status = "restored"
            else:
                vb.check_metadata(target)
                vb.idle(target)
                recheck()
                _require(vb.stamp(os.stat(target.name, dir_fd=parent, follow_symlinks=False)) == state[target], CHANGED)
                status = "eligible"
                if action == "apply":
                    os.unlink(target.name, dir_fd=parent)
                    os.fsync(parent)
                    status = "removed"
        finally:
            os.close(parent)
    return dict(status=status, copy=str(target.relative_to(root)), retained=str(archive.relative_to(root)),
                sha256=digest, retained_sha256=hashes[archive], bytes=size, checked=len(hashes) - 2)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--apply", action="store_true", help="검토한 중간 파일만 정리")
    group.add_argument("--verify", action="store_true", help="복원 없이 원래 목록 전체 검사")
    group.add_argument("--restore", action="store_true", help="지정한 한 건만 복원")
    keys = reviewed()
    cli.add_argument("--case", choices=keys, help="검토한 작업 폴더 이름")
    args = cli.parse_args()
    if args.restore and not args.case:
        cli.error("복원할 작업을 --case로 지정하세요.")
    if sys.platform != "darwin" or os.getuid() == 0 or os.getuid() != os.geteuid():
        cli.error("개발용 Mac의 일반 사용자로 실행하세요.")
    action = "apply" if args.apply else "restore" if args.restore else "verify" if args.verify else "preview"
    rows = []
    for key in ([args.case] if args.case else keys):
        try:
            row = process(vb.ROOT, key, keys[key], action=action)
        except (ValueError, TypeError, KeyError, OSError, BadZipFile, RuntimeError,
                subprocess.SubprocessError, EOFError, zlib.error) as error:
            row = dict(status="check", case=key, reason=str(error) if type(error) is ValueError else type(error).__name__)
        rows.append(row)
    print(json.dumps(dict(action=action, member=MEMBER, copies=rows, removed_bytes=sum(
        row["bytes"] for row in rows if row["status"] == "removed")), indent=2, ensure_ascii=False))
    return 1 if any(row["status"] == "check" for row in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
