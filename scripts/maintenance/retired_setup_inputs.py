"""Verify, reclaim or restore three retired Mac installer build inputs. No directory discovery."""
from argparse import ArgumentParser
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
from scripts.maintenance.verified_portal_copies import check_file
from scripts.qa_files import _require

# Each pinned setup receipt includes both the archive and unpacked payload digests.
# The .2 installer here is the full edition. The classroom edition has a different hash.
CASES = {
    "10.41.4": dict(folder="python-class-demo/python-trial-private-r1041-4",
        proof="checks/setup/setup.json", size=209585367, mtime=1797450479644024982,
        receipt="c5f184f851792632ea68d7d65aa3be07279c15cd19190c07040b563d44cc0dd3",
        manifest="a6f595c3cf36e280823387c51b13aa2a105af296a2bd64928086f57969a1a8d5"),
    "10.49.2": dict(folder="python-professor-check/live492.MYHpvP",
        proof="setup-check/setup.json", size=211095715, mtime=1798133072213948127,
        receipt="f276c9a093ec1a21bca7e51aca47fabf073a90076a10a86d5942dd416880701d", manifest=None),
    "10.49.4": dict(folder="python-professor-check/notice.yOa3Xd",
        proof="evidence/setup.json", size=128663742, mtime=1798137832821262080,
        receipt="ea4f62ab5cdc00bb1c57eb07af1501fc848082cf8f4532bc727ec27fd2a1422d",
        manifest="db15aa98b0851bec1e68755b7fb84f4902a08f928c01122a923a9717645077fc"),
}


def paths(root, key):
    case = CASES[key]
    work = root / "build" / case["folder"]
    compact = key == "10.49.4"
    kit = root.parent / "output/python-classroom-mac-1049-4" if compact else work
    edition = "Classroom" if compact else "Trial"
    prefix = "Classroom-" if compact else ""
    return (work / f"Autograde-Python-{edition}-{key}-arm64.pyz",
            kit / f"Autograde-Python-{prefix}Setup-{key}-arm64.zip", kit / case["proof"])


def _folders(root, target, kit):
    vb.protected_check(root, target.parent)
    setup.copies._git(root, [target])
    vb.folder(root.parent, kit)
    marks = {}
    for path in (target.parent, kit):
        for folder in (path, *path.parents):
            if folder == root.parent:
                break
            info = vb.stamp(folder.lstat())
            _require(not info[2] & 0o022 and not any(os.path.lexists(folder / f) for f in setup.FLAGS)
                     and (folder == root or not os.path.lexists(folder / ".git")), "보존 표시 또는 경로 확인 필요")
            marks[folder] = info[:3]
    _require(not any(os.path.lexists(str(target) + flag) for flag in setup.FLAGS), "보존 표시가 있습니다.")
    if target.parent != root / "build" / CASES["10.41.4"]["folder"]:
        _require(not os.path.lexists(target.parent / "SHA256SUMS"), "별도 작업 기록 확인 필요")
    return marks


def _originals(key, target, archive, proof, cutoff):
    case = CASES[key]
    kit = archive.parent
    vb.folder(kit, proof.parent)
    evidence = {proof: check_file(proof, cutoff, case["receipt"])}
    record = json.loads(setup.copies._read_pin(proof, case["receipt"]), object_pairs_hook=_unique)
    _require(record["passed"] is record["synthetic"] is record["progress_through_scoring"]
             is record["temporary_cleanup"] is True and record["production_approved"] is False
             and record["release"] == key, "보관한 설치 시험을 확인하세요.")
    payload = record["installer_sha256"]
    evidence[archive] = check_file(archive, cutoff, record["setup_sha256"])
    if case["manifest"]:
        sums = kit / "SHA256SUMS"
        evidence[sums] = check_file(sums, cutoff, case["manifest"])
        for line in setup.copies._read_pin(sums, case["manifest"]).decode().splitlines():
            digest, rel = line.split("  ", 1)
            entry = kit / rel
            _require(entry.is_relative_to(kit) and ".." not in entry.parts
                     and entry.relative_to(kit).as_posix() == rel, setup.CHANGED)
            if entry == target:
                _require(digest == payload, setup.CHANGED)
                continue
            vb.folder(kit, entry.parent)
            evidence[entry] = check_file(entry, cutoff, digest)
    return payload, record["setup_sha256"], evidence


def process(key, action="preview"):
    root = vb.ROOT
    _require(action in {"verify", "preview", "apply", "restore"} and key in CASES and sys.platform == "darwin"
             and os.geteuid() == os.getuid() != 0 and root.resolve(strict=True) == root, "Mac 작업 경로와 판을 확인하세요.")
    target, archive, proof = paths(root, key)
    folders = _folders(root, target, archive.parent)
    cutoff = time.time() - vb.AGE
    digest, pin, originals = _originals(key, target, archive, proof, cutoff)
    exists = os.path.lexists(target)
    if exists:
        state = setup.copies._guard(target, time.time(), 0o600)
        with _regular(target) as (src, _):
            size = setup._copy(archive, digest, compare=src)
    else:
        size = setup._copy(archive, digest)
    _require(CASES[key]["size"] == size, setup.CHANGED)

    def recheck():
        _require(_folders(root, target, archive.parent) == folders and os.path.lexists(target) == exists
                 and (not exists or setup.copies._guard(target, time.time(), 0o600) == state)
                 and all(vb.regular(path, 2 << 30, cutoff) == info for path, info in originals.items()),
                 setup.CHANGED)

    recheck()
    status = "present" if exists else "packed"
    if (exists and action in ("preview", "apply")) or (not exists and action == "restore"):
        vb.idle(target.parent)
        if exists:
            _require(state[5] == CASES[key]["mtime"] < originals[proof][5], setup.CHANGED)
            vb.idle(target)
        fd = os.open(target.parent, vb.DIRECTORY)
        try:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _require(vb.stamp(os.fstat(fd))[:3] == folders[target.parent], setup.CHANGED)
            recheck()
            if exists:
                _require(vb.stamp(os.stat(target.name, dir_fd=fd, follow_symlinks=False)) == state, setup.CHANGED)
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
    return dict(case=key, status=status, bytes=size, sha256=digest, retained_sha256=pin,
                checked=len(originals), copy=str(target.relative_to(root)),
                retained=os.path.relpath(archive, root))


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--case", choices=CASES)
    group = cli.add_mutually_exclusive_group()
    for option in ("apply", "restore", "verify"):
        group.add_argument("--" + option, action="store_const", dest="action", const=option)
    args = cli.parse_args()
    if args.action in {"apply", "restore"} and not args.case:
        cli.error("정리하거나 복원할 한 판을 지정하세요.")
    try:
        print(json.dumps([process(k, args.action or "preview") for k in ([args.case] if args.case else CASES)],
                         sort_keys=True, indent=2))
    except (OSError, BadZipFile, KeyError, ValueError) as exc:
        cli.exit(1, f"보관 원본·실행 중인 작업·보존 표시를 확인하세요. ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
