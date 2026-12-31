"""Retire or restore reviewed development copies while preserving the original release trees."""
from argparse import ArgumentParser
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.maintenance import qa_run, retired_trial_copies as copies, verified_builds as vb
from scripts.maintenance.rehearsal_guide_copies import _inspect
from scripts.qa_files import _read, _require


INDEX = Path(__file__).with_suffix(".json")
PIN = "86ae2eef578c07a1bbb5b872745f3ab89c31fcbbc7ede9d017f56caa694da92b"
CHECKS = json.loads(copies._read_pin(INDEX, PIN))
ERROR = "원본 배포 목록, 복원 기록, 작업 사본 및 사용 상태를 확인하세요."


def run(root, key, action="dry-run"):
    _require(root.is_absolute() and root.resolve() == root and key in CHECKS
             and action in ("dry-run", "verify", "apply", "restore"), ERROR)
    entry = CHECKS[key]
    original, moment = entry["original_ns"], entry["copy_ns"]
    item = copies.Copy(entry["source"], entry["target"], entry["digest"], entry["size"],
                       0o600, 0o600, entry["manifest_pin"], entry.get("proof_pin", ""))
    base = root / copies.BASE
    source, target = base / item.source, base / item.target
    manifest = base / entry["manifest"]
    receipt = base / (".check-copy-" + key + ".json")
    paths = [source, target, manifest, receipt]
    if item.evidence:
        proof = base / entry["proof"]
        paths.append(proof)
    vb.folder(root, base)
    with vb.exclusive(base), ExitStack() as stack:
        cutoff = time.time() - vb.AGE
        folders = _inspect(root, paths)
        exists = os.path.lexists(target)
        recorded = os.path.lexists(receipt)
        _require((exists or recorded) and (action != "verify" or not exists), ERROR)
        files = {source: copies._guard(source, cutoff, item.source_mode), manifest: copies._guard(manifest, cutoff)}
        if item.evidence:
            files[proof] = copies._guard(proof, cutoff)
            delivery = json.loads(copies._read_pin(proof, item.evidence))
            _require(any(row["audience"] == "instructor" and row["name"] == source.name
                         and row["size"] == item.size and row["sha256"] == item.digest
                         for row in delivery["artifacts"]), ERROR)
        member = target if item.evidence else source
        line = f"{item.digest}  {member.relative_to(manifest.parent).as_posix()}".encode()
        _require(files[source][5] == original and copies._read_pin(manifest, item.manifest).splitlines().count(line) == 1, ERROR)
        if exists:
            files[target] = copies._guard(target, cutoff, item.mode)
            _require(files[target][:2] != files[source][:2] and files[target][5] == moment, ERROR)
        data = copies._receipt(key, item, files[source], moment, folders[target.parent])
        raw = (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()

        def verify_record():
            files[receipt] = copies._guard(receipt, time.time(), 0o600)
            _require(_read(receipt, 4096) == raw, ERROR)

        if recorded:
            verify_record()
        def idle(*paths):
            # One consistent snapshot for the source and rehearsal paths.
            active = vb._open_names(base)
            for path in paths:
                name = b"/" + os.fsencode(path.relative_to(base))
                _require(not any(p == name or p.startswith(name + b"/") for p in active), ERROR)

        if action != "verify":
            idle(source, target.parent)
        fd = os.open(base, vb.DIRECTORY)
        stack.callback(os.close, fd)
        parent = os.open(target.parent, vb.DIRECTORY)
        stack.callback(os.close, parent)

        def recheck():
            if action in ("apply", "restore"):
                idle(source, target)
            _require(_inspect(root, paths) == folders and folders[base] == vb.stamp(os.fstat(fd))[:3]
                     and folders[target.parent] == vb.stamp(os.fstat(parent))[:3]
                     and os.path.lexists(receipt) == (receipt in files) and os.path.lexists(target) == exists
                     and all(copies._guard(path, time.time()) == saved for path, saved in files.items()), ERROR)
            if exists:
                _require(vb.stamp(os.stat(target.name, dir_fd=parent, follow_symlinks=False)) == files[target], ERROR)

        if action == "restore" and not exists:
            copies._restore(parent, target.name, source, files[source], item, moment, recheck)
            result = "restored"
        else:
            copies._compare(source, files[source], item, target if exists else None, files.get(target))
            recheck()
            result = ("present" if action == "restore" else "eligible") if exists else "retired"
            if action == "apply" and exists:
                if not recorded:
                    qa_run._record(fd, receipt.name, data)
                    verify_record()
                recheck()
                os.unlink(target.name, dir_fd=parent)
                os.fsync(parent)
                result = "removed"
    return dict(case=key, status=result, bytes=item.size, sha256=item.digest, source=item.source,
                copy=item.target, manifest_sha256=item.manifest, receipt=receipt.name)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--case", choices=CHECKS, metavar="ID")
    group = parser.add_mutually_exclusive_group()
    for option in ("apply", "restore", "verify", "dry-run"):
        group.add_argument("--" + option, dest="action", action="store_const", const=option)
    args = parser.parse_args()
    if sys.platform != "darwin" or os.getuid() != os.geteuid() or not os.getuid():
        parser.error("Mac 일반 계정에서 실행하세요.")
    if args.action in ("restore", "apply") and not args.case:
        parser.error("변경할 작업 사본 한 건을 --case로 지정하세요.")
    for key in ([args.case] if args.case else CHECKS):
        try:
            print(json.dumps(run(vb.ROOT, key, args.action or "dry-run"), sort_keys=True))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            parser.error(key + " " + ERROR)


if __name__ == "__main__":
    main()
