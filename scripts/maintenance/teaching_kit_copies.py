"""Check, retire or restore the six reviewed R10 Python kit working copies on Mac."""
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

from scripts.delivery_signature.verify import _regular, _unique
from scripts.maintenance import qa_run, retired_trial_copies as copies, verified_builds as vb
from scripts.maintenance.rehearsal_guide_copies import _inspect
from scripts.qa_files import _read, _require


NAME = "Autograde-Python-Class.zip"
ERROR = "교수자 배포 ZIP, 배포 목록, 작업 사본, 복원 기록과 사용 상태를 확인하세요."
# Old working file and preserved instructor copy mtime_ns, then SHA256SUMS
# binding delivery.json, which in turn pins the complete ZIP and each 8 MiB chunk.
CHECKS = {
    "R10.3": (1797371567047276107, 1797371769855971137,
              "4f442803e06d6e3b10ad8b0079d9618c07990f60cb23ba17e72c888b557f8f91"),
    "R10.5": (1797373080039332772, 1797373260083993236,
              "7358a58e2eaebd8e788922bbd0af110850ff0f306ddd649c72a2a29dc1b9e3f3"),
    "R10.6": (1797374312383934715, 1797374510074288294,
              "6cc9eb885194ca7e081b88059d29171de2a82d545858ea20fa4febf9e98cd43c"),
    "R10.7": (1797375039994345639, 1797375222274259372,
              "93455e5440436d2d8a7272fb7629eab8c0900af6b772470aae56e973356b8fb2"),
    "R10.9": (1797377653263698317, 1797377803595586590,
              "003450e7539b56ab18870400fbecabdb12fdbdc7b4dbe5ca0ef24d13c4b6b3ee"),
    "R10.12": (1797381288585268521, 1797381459457726163,
               "ee9020dfb604ca9b3506c136dd085aed3fbf6ed76be80c8d34fad6f727b18412"),
}


def _artifact(key, pin, sums, proof, source):
    lines = copies._read_pin(sums, pin).decode().splitlines()
    raw = _read(proof, 128 << 10)
    evidence = sha256(raw).hexdigest()
    _require(lines.count(f"{evidence}  delivery.json") == 1, ERROR)
    data = json.loads(raw, object_pairs_hook=_unique)
    _require(data["schema"] == "autograde.delivery.v1" and data["production_approved"] is False, ERROR)
    item, = (a for a in data["artifacts"] if a["audience"] == "instructor")
    _require(item["release"] == key and item["name"] == NAME, ERROR)
    with _regular(source) as (f, size):
        _require(size == item["size"] and [sha256(buf).hexdigest() for buf in iter(
            lambda: f.read(8 << 20), b"")] == item["chunks"], ERROR)
    return item, evidence


def run(root, key, *, apply=False, restore=False, verify=False):
    _require(key in CHECKS and sum((apply, restore, verify)) <= 1
             and root.is_absolute() and root.resolve() == root, ERROR)
    moment, original_time, pin = CHECKS[key]
    base = root / copies.BASE
    work = base / ("teaching-r" + key[1:].replace(".", ""))
    delivery = work / "delivery" / key
    source = delivery / "instructor" / NAME
    target = (work / "verified" if key == "R10.12" else work) / NAME
    sums, proof = (delivery / "verification" / p for p in ("SHA256SUMS", "delivery.json"))
    record = base / f".teaching-kit-{key}.json"
    paths = [source, sums, proof, target, record]
    vb.folder(root, base)
    with vb.exclusive(base), ExitStack() as stack:
        cutoff = time.time() - vb.AGE
        folders = _inspect(root, paths)
        existing, recorded = os.path.lexists(target), os.path.lexists(record)
        _require((existing or recorded) and not (verify and existing), ERROR)
        if not verify:
            vb.idle(target.parent)
        state = {p: copies._guard(p, cutoff, 0o600) for p in (source, sums, proof)}
        _require(state[source][5] == original_time, ERROR)
        row, evidence = _artifact(key, pin, sums, proof, source)
        item = copies.Copy(str(source.relative_to(base)), str(target.relative_to(base)),
                           row["sha256"], row["size"], 0o600, 0o600, pin, evidence)
        if existing:
            state[target] = copies._guard(target, cutoff, item.mode)
            _require(state[target][:2] != state[source][:2] and state[target][5] == moment, ERROR)
        receipt = copies._receipt("teaching-kit-" + key, item, state[source], moment, folders[target.parent])
        raw = (json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        if recorded:
            state[record] = copies._guard(record, time.time(), 0o600)
            _require(_read(record, 4096) == raw, ERROR)

        fd = os.open(base, vb.DIRECTORY)
        stack.callback(os.close, fd)
        parent = os.open(target.parent, vb.DIRECTORY)
        stack.callback(os.close, parent)

        def check():
            if not verify:
                vb.idle(source)
                if existing:
                    vb.idle(target)
            _require(_inspect(root, paths) == folders and folders[base] == vb.stamp(os.fstat(fd))[:3]
                     and folders[target.parent] == vb.stamp(os.fstat(parent))[:3]
                     and all(copies._guard(p, time.time()) == s for p, s in state.items())
                     and os.path.lexists(record) == (record in state)
                     and os.path.lexists(target) == existing, ERROR)
            if existing:
                _require(vb.stamp(os.stat(NAME, dir_fd=parent, follow_symlinks=False)) == state[target], ERROR)

        if restore and not existing:
            copies._restore(parent, NAME, source, state[source], item, moment, check)
            status = "restored"
        else:
            copies._compare(source, state[source], item, target if existing else None, state.get(target))
            check()
            status = ("present" if restore else "eligible") if existing else "retired"
            if apply and existing:
                if not recorded:
                    qa_run._record(fd, record.name, receipt)
                    state[record] = copies._guard(record, time.time(), 0o600)
                    _require(_read(record, 4096) == raw, ERROR)
                check()
                os.unlink(NAME, dir_fd=parent)
                os.fsync(parent)
                status = "removed"
    return dict(case=key, status=status, bytes=item.size, sha256=item.digest, chunks=len(row["chunks"]),
                source=item.source, copy=item.target, receipt=record.name, delivery_sha256=evidence)


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--case", choices=CHECKS)
    mode = parser.add_mutually_exclusive_group()
    for action in ("apply", "restore", "verify", "dry-run"):
        mode.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    if (args.apply or args.restore) and not args.case:
        parser.error("--apply 및 --restore 작업에는 --case가 필요합니다.")
    if sys.platform != "darwin" or os.getuid() != os.geteuid() or not os.getuid():
        parser.error("Mac 일반 계정에서 실행하세요.")
    for key in ([args.case] if args.case else CHECKS):
        try:
            row = run(vb.ROOT, key, apply=args.apply, restore=args.restore, verify=args.verify)
        except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError):
            parser.error(key + " " + ERROR)
        print(json.dumps(row, sort_keys=True))


if __name__ == "__main__":
    main()
