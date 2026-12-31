"""Retire or restore only two obsolete assembly copies of the Mac semester demos."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.maintenance import verified_builds as vb
from scripts.qa_files import _require

NAME = "Autograde-Class-Mac-arm64.zip"
CHECKS = {
    "R10.19": ("python-handoff-037/qa/live-01.json",
               "90316ed9f355ecbb1d78e6422037c8ecc4dab08d677239d8efbc43ecf1f90ab4"),
    "R10.20": ("python-handoff-038/checks/live.json",
               "d2675e50ab4cb508be7a7385ee820b51f320b91d70da53effef2e437142ae594"),
}
REVIEW = "이전 모의 수업 기록과 원본, 작업 사본의 보존 상태를 확인하세요."


def _protocol():
    # Keep the original 16-copy tool and its historical evidence unchanged.
    spec = spec_from_file_location("_semester_copies", Path(__file__).with_name("retired_trial_copies.py"))
    worker = module_from_spec(spec)
    spec.loader.exec_module(worker)

    def entry(original, copy, pin, size, sums):
        return worker.Copy(original + "/" + NAME, copy + "/" + NAME, pin, size, 0o600, 0o600, sums, sums)

    worker.COPIES = {
        "R10.19": entry("python-handoff-037/trial", "semester-institution-r1019/source/mac",
                        "2743e8abad0026ef9fb32e13e1e5b89514ee085c9e072534f424d95ac8f36c3c", 688393030,
                        "15411917a18bd50e9c24f238070cd0663b5d8ec555a053f3a725d66d6e93bb6a"),
        "R10.20": entry("python-handoff-038/final-trial", "semester-institution-r1020/verified-input/mac",
                        "7a202f87bdfa40a7846aabcb54bcc5c4f42afa8f543c6c992b42735405934f7a", 688434092,
                        "6b619f4f21ad74e55bc64a6d1564876c1ec8a27075d6d35782348e7613043a8e"),
    }
    worker.PRACTICE = set(worker.COPIES)
    return worker


def check(worker, root, key, cutoff):
    base = root / worker.BASE
    item = worker.COPIES[key]
    path, pin = CHECKS[key]
    live = base / path
    worker._paths(root, [live])
    worker._git(root, [live])
    worker._guard(live, cutoff)
    receipt = json.loads(worker._read_pin(live, pin))
    _require(receipt["release"] == key and receipt["mac_zip_sha256"] == item.digest
             and receipt["scores"] == [80, 100, 80] and receipt["production_approved"] is False
             and receipt["synthetic"] is receipt["receipts_match"] is receipt["seat_clean"]
             is receipt["temporary_home_removed"] is True, REVIEW)
    for folder in ((base / item.target).parent, (base / item.source).parent):
        _require(not any(os.path.lexists(p / name)
                         for p in (folder, *folder.parents) if p.is_relative_to(root)
                         for name in (".preserve", ".retain", ".in-use")), REVIEW)


def run(root, key, *, apply=False, restore=False):
    _require(root.is_absolute() and root.resolve(strict=True) == root and key in CHECKS, REVIEW)
    worker = _protocol()
    vb.folder(root, root / worker.BASE)
    with vb.exclusive(root / worker.BASE):
        cutoff = time.time() - vb.AGE
        check(worker, root, key, cutoff)
        result = worker.process(root, key, cutoff, apply=apply, restore=restore)
    return dict(result, release=key, live_sha256=CHECKS[key][1])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("release", choices=CHECKS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--restore", action="store_true")
    args = parser.parse_args()
    if sys.platform != "darwin" or os.getuid() != os.geteuid() or not os.getuid():
        parser.error("Mac 일반 계정으로 실행하세요.")
    try:
        result = run(vb.ROOT, args.release, apply=args.apply, restore=args.restore)
    except (ValueError, RuntimeError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        parser.error(REVIEW)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
