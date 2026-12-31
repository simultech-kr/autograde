"""Retire only the three historical, unpacked teacher ZIP copies. Keep each original and manifest."""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.maintenance import retired_trial_copies as copies, verified_builds as vb, qa_run
from scripts.qa_files import _read, _require

NAME = "Autograde-Python-Offline-macOS-arm64.zip"
# Byte count, reviewed file, original 0.5.34/SHA256SUMS, independent extracted manifest.
CHECKS = {
    "R9.0": (51381768, "23cbace8f3d688157a7f60e1f79de91297889cd3023bc27719db19977b6101fb",
             "48729eee10e1c1e89efec005c111d032af99942aca9a5dd680ffaac86c146aa5",
             "692ea78d446b9b40d14578cc09ae1395177f9d8450bf3fe144793cfba7b4c9e0"),
    "R9.1": (51383077, "7f285318aefff3fd3df579cfcd6689b1f6dfdb56b852810c0058d355c5f31c9f",
             "3ecba6b517b0a977a6b2f5f5a5410791be252525d3ff93fae677e2e20c0882da",
             "62590385394a4de52b344bad958928054b88027bf7cd0acb0f82a61a55fb037c"),
    "R9.2": (51385445, "02ee5c620e615419cf50c903f1f55ba176a287d849cbcb265cb759b7b3e564b2",
             "838048e62423810bcb8987a15449b722fe9143446f429f40831dd2069d83c738",
             "390723c303154630da6a2a7a6af4a10d106306bbc20232b9251c72717cabb788"),
}
ERROR = "교수자 원본, 검증 사본, 원래의 지문 목록 또는 복원 기록이 다릅니다. 보존 표식과 사용 여부도 확인하세요."


def _inspect(root, paths):
    folders = copies._paths(root, paths)
    copies._git(root, paths)
    _require(not any(os.path.lexists(folder / flag) for folder in (root, *folders)
                     for flag in (".in-use", ".preserve", ".retain")), ERROR)
    return folders


def run(root, key, *, apply=False, restore=False):
    _require(key in CHECKS and not (restore and apply) and root.is_absolute() and root.resolve() == root, ERROR)
    size, digest, pin, review = CHECKS[key]
    base = root / copies.BASE
    home = base / ("teaching-r" + key[1:].replace(".", ""))
    source = home / "0.5.34/teacher" / NAME
    target = home / "verified/Autograde-Python-0.5.34" / NAME
    sums = source.parent.parent / "SHA256SUMS"
    proof = target.parent / "SHA256SUMS"
    record = base / (".teacher-check-" + key + ".json")
    item = copies.Copy(str(source.relative_to(base)), str(target.relative_to(base)),
                       digest, size, 0o600, 0o600, pin, review)
    vb.folder(root, base)
    with vb.exclusive(base), ExitStack() as stack:
        cutoff = time.time() - vb.AGE
        paths = [source, target, sums, proof, record]
        folders = _inspect(root, paths)
        vb.idle(target.parent)
        existing, recorded = os.path.lexists(target), os.path.lexists(record)
        _require(existing or recorded, ERROR)
        state = {p: copies._guard(p, cutoff, 0o600 if p == source else None) for p in (sums, proof, source)}
        original = copies._read_pin(sums, pin).decode().splitlines()
        _require(original.count(f"{digest}  teacher/{NAME}") == 1, ERROR)
        entries = copies._read_pin(proof, review).decode().splitlines()
        _require(entries.count(f"{digest}  {NAME}") == 1, ERROR)
        members = {"SHA256SUMS"}
        for line in entries:
            expected, name = line.split("  ", 1)
            _require(name not in members and Path(name).name == name and name not in (".", ".."), ERROR)
            if name != NAME:
                path = target.parent / name
                state[path] = vb.regular(path, 16 << 20, cutoff)
                _require(sha256(_read(path, 16 << 20)).hexdigest() == expected, ERROR)
                members.add(name)
        if existing:
            state[target] = copies._guard(target, cutoff, item.mode)
            _require(state[target][:2] != state[source][:2], ERROR)
            members.add(NAME)
        if recorded:
            state[record] = copies._guard(record, time.time(), 0o600)
            raw = _read(record, 4096)
            moment = json.loads(raw)["mtime_ns"]
            _require(type(moment) is int and 0 < moment <= cutoff * 10**9
                     and (not existing or state[target][5] == moment), ERROR)
        else:
            moment = state[target][5]
        _require(moment > 0, ERROR)
        receipt = copies._receipt("teacher-" + key, item, state[source], moment, folders[target.parent])
        if recorded:
            _require(raw == (json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode(), ERROR)
        fd = os.open(base, vb.DIRECTORY)
        stack.callback(os.close, fd)
        parent = os.open(target.parent, vb.DIRECTORY)
        stack.callback(os.close, parent)

        def check():
            vb.idle(source)
            vb.check_metadata(source)
            if existing:
                vb.idle(target)
                vb.check_metadata(target)
            _require(_inspect(root, paths) == folders and folders[base] == vb.stamp(os.fstat(fd))[:3]
                     and folders[target.parent] == vb.stamp(os.fstat(parent))[:3]
                     and all(vb.regular(p, 2 << 30, time.time()) == s for p, s in state.items())
                     and os.path.lexists(record) == (record in state)
                     and os.path.lexists(target) == existing, ERROR)
            if existing:
                _require(vb.stamp(os.stat(NAME, dir_fd=parent, follow_symlinks=False)) == state[target], ERROR)

        _require(set(os.listdir(parent)) == members, ERROR)
        status = "retired"
        if restore and not existing:
            copies._restore(parent, NAME, source, state[source], item, moment, check)
            status = "restored"
        else:
            copies._compare(source, state[source], item, target if existing else None, state.get(target))
            check()
            if existing:
                status = "present" if restore else "eligible"
            if apply and existing:
                if not recorded:
                    qa_run._record(fd, record.name, receipt)
                    state[record] = copies._guard(record, time.time(), 0o600)
                    _require(json.loads(_read(record, 4096)) == receipt, ERROR)
                check()
                _require(set(os.listdir(parent)) == members, ERROR)
                os.unlink(NAME, dir_fd=parent)
                os.fsync(parent)
                status = "removed"
    return dict(release=key, status=status, bytes=size, sha256=digest, checked_entries=len(entries),
                source=item.source, copy=item.target, receipt=record.name)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("release", choices=CHECKS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--restore", action="store_true")
    args = parser.parse_args()
    if sys.platform != "darwin" or os.getuid() != os.geteuid() or not os.getuid():
        parser.error("Mac 일반 계정에서 실행하세요.")
    try:
        result = run(vb.ROOT, args.release, apply=args.apply, restore=args.restore)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError):
        parser.error(ERROR)
    print(json.dumps(result, sort_keys=True))
