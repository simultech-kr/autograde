"""Review the two R10.41 Mac setup intermediates predating the double-install test.

Keep both immutable ZIPs, all sidecars, manifests and original trial evidence.
Only an explicitly selected, idle, byte-identical original PYZ can be retired.
"""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from zipfile import BadZipFile
import zlib

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.delivery_signature.verify import _regular, _unique
from scripts.maintenance import setup_payloads as setup, verified_builds as vb
from scripts.qa_files import _require

# The first run stored the two sidecars in different directories. The next
# combined them in a manifest that also covers its three source inputs.
CASES = {
    "10.41.2": dict(
        work="python-trial-install-r1041-2", kit="python-trial-setup-r1041-2",
        mtime=1797447897547833481, size=196494008,
        setup="1a1b00a3c1fc96b3c16071a496ee8e3e3d696a7bccca7795d5fb11bf588bc175",
        demo="e7b8dcfd7559aaa96c839e38bca115183a153486ad93fd9e6c1d9f5c8d82c49b",
        sums=("545dd611b774ef97846564f898098076f8201d91c98360e130b879a4b31f98f5",
              "66d84b63d1d06686de7539ffb3af13734d7357cd78cd53b45006e425985b6bed")),
    "10.41.3": dict(
        work="python-trial-review-r1041-3", kit="python-trial-review-r1041-3",
        mtime=1797449759297184274, size=196501112,
        setup="5a8f811469c6fe7409018952283c147364c192919f5a92bc2a66761100882226",
        demo="a8ddca0ee2ff8069643dd6de16033c4d1c915b73bad2b955cc5e9850d8ee447b",
        sums=("4496b45975a5bb4dea65fefe5405f22c670a433bbf7dd05386f48a23af2744f5",)),
}


def records(root, key):
    case = CASES[key]
    base = root / setup.copies.BASE
    work, kit = base / case["work"], base / case["kit"]
    target = work / f"Autograde-Python-Trial-{key}-arm64.pyz"
    archive = kit / f"Autograde-Python-Setup-{key}-arm64.zip"
    receipt = kit / ("checks/setup.json" if key == "10.41.2" else "checks/setup/setup.json")
    demo = kit / "checks/demo/trial.json"
    pins = {receipt: case["setup"], demo: case["demo"]}
    # The original signed setup test binds both container and payload hashes.
    # The separate local demo records scoring and recovery, not a second install.
    test, lesson = [json.loads(setup.copies._read_pin(path, pin), object_pairs_hook=_unique)
                    for path, pin in pins.items()]
    _require(all(row["passed"] is row["synthetic"] is True and row["production_approved"] is False
                 for row in (test, lesson)) and test["release"] == key and lesson["release"] == "R10.41"
             and test["setup_and_installed_signature_checked"] is test["progress_through_scoring"] is True
             and test["temporary_cleanup"] is lesson["temporary_directories_removed"] is True
             and lesson["scores_after_recovery"] is True and lesson["scores"] == [60, 100, 60],
             "보관한 설치·수업 시험을 확인하세요.")
    lists = ([Path(str(p) + ".sha256") for p in (target, archive)] if key == "10.41.2"
             else [kit / "SHA256SUMS"])
    for path, pin in zip(lists, case["sums"], strict=True):
        pins[path] = pin
        for row in setup.copies._read_pin(path, pin).decode("ascii").splitlines():
            digest, name = row.split("  ", 1)
            entry = path.parent / name
            _require(re.fullmatch("[a-f0-9]{64}", digest) and not Path(name).is_absolute()
                     and ".." not in entry.parts and entry not in pins, setup.CHANGED)
            pins[entry] = digest
    _require(pins[target] == test["installer_sha256"] and pins[archive] == test["setup_sha256"], setup.CHANGED)
    return target, archive, receipt, pins


def process(key, action="preview"):
    root = vb.ROOT
    _require(action in ("apply", "restore", "verify", "preview") and key in CASES
             and sys.platform == "darwin" and os.getuid() == os.geteuid() != 0
             and root.resolve(strict=True) == root, "개발용 Mac의 일반 계정과 검토한 판을 사용하세요.")
    target, archive, receipt, pins = records(root, key)
    folders = setup._guard(root, pins)
    exists = os.path.lexists(target)
    cutoff = time.time() - vb.AGE
    state = {}
    for path, pin in pins.items():
        if path != target:
            state[path] = setup.copies._guard(path, cutoff)
            with _regular(path) as (src, _):
                _require(file_digest(src, "sha256").hexdigest() == pin, setup.CHANGED)
    if exists:
        state[target] = setup.copies._guard(target, time.time(), 0o600)
        with _regular(target) as (src, _):
            size = setup._copy(archive, pins[target], compare=src)
    else:
        size = setup._copy(archive, pins[target])
    _require(size == CASES[key]["size"], setup.CHANGED)

    def recheck():
        _require(setup._guard(root, pins) == folders and os.path.lexists(target) == exists
                 and all(vb.regular(p, 2 << 30, time.time()) == stamp for p, stamp in state.items()),
                 setup.CHANGED)

    recheck()
    status = "present" if exists else "packed"
    compact = exists and action in ("preview", "apply")
    restore = not exists and action == "restore"
    if compact or restore:
        import fcntl
        for folder in {target.parent, archive.parent}:
            vb.idle(folder)
        parent = os.open(target.parent, vb.DIRECTORY)
        try:
            fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _require(vb.stamp(os.fstat(parent))[:3] == folders[target.parent], setup.CHANGED)
            if restore:
                setup._restore(parent, target.name, archive, pins[target], recheck)
                status = "restored"
            else:
                _require(state[target][5] == CASES[key]["mtime"] < cutoff * 10**9
                         and state[target][5] < state[receipt][5], setup.CHANGED)
                vb.check_metadata(target)
                vb.idle(target)
                recheck()
                _require(vb.stamp(os.stat(target.name, dir_fd=parent, follow_symlinks=False)) == state[target],
                         setup.CHANGED)
                status = "eligible"
                if action == "apply":
                    os.unlink(target.name, dir_fd=parent)
                    os.fsync(parent)
                    status = "removed"
        finally:
            os.close(parent)
    return dict(case=key, status=status, copy=str(target.relative_to(root)), retained=str(archive.relative_to(root)),
                bytes=size, sha256=pins[target], retained_sha256=pins[archive], checked=len(pins))


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--case", choices=CASES)
    options = cli.add_mutually_exclusive_group()
    for action in ("verify", "apply", "restore"):
        options.add_argument("--" + action, dest="action", action="store_const", const=action)
    cli.set_defaults(action="preview")
    args = cli.parse_args()
    if args.action in ("apply", "restore") and not args.case:
        cli.error("정리하거나 복원할 한 판을 --case로 지정하세요.")
    rows = []
    for key in ([args.case] if args.case else CASES):
        try:
            rows.append(process(key, args.action))
        except (OSError, ValueError, TypeError, KeyError, BadZipFile, RuntimeError,
                EOFError, subprocess.SubprocessError, zlib.error) as exc:
            rows.append(dict(case=key, status="check", reason=str(exc) if type(exc) is ValueError else type(exc).__name__))
    print(json.dumps(dict(action=args.action, member=setup.MEMBER, copies=rows, removed_bytes=sum(
        row["bytes"] for row in rows if row["status"] == "removed")), indent=2, ensure_ascii=False))
    return int(any(row["status"] == "check" for row in rows))


if __name__ == "__main__":
    sys.exit(main())
