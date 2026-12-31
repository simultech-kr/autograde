"""Check, retire or restore the Mac IDE in two historical R8 review trees only."""
from argparse import ArgumentParser
from hashlib import file_digest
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
from scripts.delivery_signature.verify import _regular

CHECKS = {
    "R8.6": ("institution-r8.6", "ed0f607a3d3199a89819698bb19cded73c4844e2a4a8e9c14e2c68c451610831"),
    "R8.9": ("institution-r8.9", "da097b955f832748db025063853c3997fd9b238673eecb260baae0d7e0d2e716"),
}
ERROR = "보관 원본과 검토 폴더의 파일 목록, 보존 설정 및 사용 여부를 확인하세요."


def _protocol():
    spec = spec_from_file_location("_institution_copies", Path(__file__).with_name("retired_trial_copies.py"))
    worker = module_from_spec(spec)
    spec.loader.exec_module(worker)
    original = worker.COPIES["mac-0.5.34"]
    worker.COPIES = {k: original._replace(target=name + "/verified/" + original.source, mode=0o644, evidence=pin)
                     for k, (name, pin) in CHECKS.items()}
    worker.PRACTICE = set(CHECKS)
    return worker


def run(root, key, *, apply=False, restore=False):
    _require(root.is_absolute() and root.resolve(strict=True) == root and key in CHECKS, ERROR)
    worker = _protocol()
    item = worker.COPIES[key]
    base = root / worker.BASE
    source, target = base / item.source, base / item.target
    vb.folder(root, base)
    with vb.exclusive(base):
        cutoff = time.time() - vb.AGE
        worker._paths(root, [source, target])
        for folder in (target.parent, source.parent):
            _require(not any(os.path.lexists(p / name)
                             for p in (folder, *folder.parents) if p.is_relative_to(root)
                             for name in (".preserve", ".retain", ".in-use")), ERROR)
        # Check the other original members even when the IDE lives only in the retained ZIP.
        manifest = target.parent / "SHA256SUMS"
        lines = worker._read_pin(manifest, item.evidence).decode().splitlines()
        for line in lines:
            pin, relative = line.split("  ", 1)
            path = target.parent / relative
            _require(path.is_relative_to(target.parent) and ".." not in path.parts, ERROR)
            if path == target:
                continue
            with _regular(path) as (stream, size):
                _require(0 < size < 128 << 20 and file_digest(stream, "sha256").hexdigest() == pin, ERROR)
        result = worker.process(root, key, cutoff, apply=apply, restore=restore)
    return dict(result, release=key, checked_entries=len(lines), manifest_sha256=item.evidence)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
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
        parser.error(ERROR)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
