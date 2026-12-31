"""Compare or remove only the four verified teaching app expansions. Never remove the ZIP."""
import argparse
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.maintenance import retired_trial_copies as copies
from scripts.qa_files import _require

# Load a private copy. The IDE cleanup helper and its historical test pins
# must keep using their own bundle name, including during concurrent scans.
spec = spec_from_file_location("_class_demos", Path(__file__).with_name("verified_builds.py"))
vb = module_from_spec(spec)
spec.loader.exec_module(vb)
vb.APP = "Autograde Class.app"
ZIP = "Autograde-Class-Mac-arm64.zip"
ERROR = "시연 앱, 보존 표식, ZIP과 원래 시험 기록을 확인하세요."
# All three hashes come from the original synthetic class, never the running app.
CASES = {
    "R10.15": ("mac-class-r1015", "delivery", "live3.json",
               "1eff75250b9eca21cb2caeed8ffcb830bb1a09e65cc59bf7d601b7f46cf536fe",
               "4045278e090b03c137a010ff3ea1494a744063da516eba411bf19fdcfc61e21d",
               "29a8e708294775d4c5130d20729bfb84dbad71f7a65e341132d9f36990951594"),
    "R10.16": ("mac-class-r1016", "delivery", "live.json",
               "dbccb53cc5a21bacb2f80dad5a10b37506df547bddb40d3253392883bbc6c022",
               "c3d53fec362706400e4edadcfe755b6c06ff312e4f2ca04d3e2190faca13c56a",
               "19922ce64be353a8b07569c01bb9f81703df90a8c3ac75eb61e3776acd5f90d2"),
    "R10.17": ("python-semester-r1017", "delivery/mac", "ide-mode.json",
               "56b48a303c054a0001f489184575f30ca0eb72f6bde917aac26115635481416f",
               "49175d2b9ab4eae0964256b3c05e96f5dc2ec9bc7eedf39af85eae3c3f5bea82",
               "6b8b0e973e8ffd36631244794ac84bbec91ee1b4077ad14a71c35fe32463657a"),
    "R10.18": ("python-semester-r1018", "delivery/mac", "results.json",
               "6e4838fe6d4fe3f1fd127fe5ce88712aaf46cb3acc77002d8529f2df6ba7d4c2",
               "66dd59c0c1f3c98efa12b7ad7f45e053679b70a00cda43f3f88f2267365652fa",
               "b4558f1cdb9500debafc3428142e19d044ee2e53cabd192f7e44e01300c2852b"),
}


def _signature(target, raw, digest):
    receipt = json.loads(raw)
    _require(receipt["approved_for_production"] is False, ERROR)
    if receipt.get("release") == "R10.18":
        _require(receipt["synthetic_only"] is True and receipt["app_sha256"] == digest, ERROR)
        receipt = receipt["results"]["batch"]
        _require(receipt["revised"] == 100 and receipt["temporary_home_removed"] is True, ERROR)
    else:
        _require(len(receipt["topics"]) == 4 and all(t["closed"] is True and t["revised"] == 100
                                                    for t in receipt["topics"].values()), ERROR)
    _require(receipt["synthetic"] is True, ERROR)
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", target],
                   capture_output=True, timeout=60, check=True)
    info = subprocess.run(["/usr/bin/codesign", "-dv", "--verbose=4", target],
                          capture_output=True, timeout=30, check=True, text=True)
    _require("CandidateCDHashFull sha256=" + receipt["cdhash"] in info.stderr.splitlines(), ERROR)


def _paths(root, paths):
    folders = copies._paths(root, paths)
    copies._git(root, paths)
    _require(not any(os.path.lexists(folder / flag) for folder in (root, *folders)
                     for flag in (".preserve", ".retain", ".in-use")), ERROR)
    return folders


def run(root, key, *, apply=False):
    _require(key in CASES and root.is_absolute() and root.resolve(strict=True) == root, ERROR)
    folder, location, name, digest, sums_pin, qa_pin = CASES[key]
    home = root / copies.BASE / folder
    target = home / "시연" / vb.APP
    source = home / location / ZIP
    sums, proof = source.with_name("SHA256SUMS"), home / "qa" / name
    paths = (target, source, sums, proof)
    cutoff = time.time() - vb.AGE
    vb.folder(root, root / copies.BASE)
    with vb.exclusive(root / copies.BASE):
        folders = _paths(root, paths)
        markers = {p: copies._guard(p, cutoff) for p in (source, sums, proof)}
        _require(copies._read_pin(sums, sums_pin).decode().splitlines().count(f"{digest}  {ZIP}") == 1, ERROR)
        raw = copies._read_pin(proof, qa_pin)
        info = dict(release=key, source=str(source.relative_to(root)), sha256=digest,
                    copy=str(target.relative_to(root)), qa_sha256=qa_pin)
        present = os.path.lexists(target)
        _require(set(os.listdir(target.parent)) == ({vb.APP} if present else set()), ERROR)
        with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
            _require(vb.stamp(os.fstat(stream.fileno())) == markers[source]
                     and hashlib.file_digest(stream, "sha256").hexdigest() == digest, ERROR)
            if present:
                vb.protected_check(root, target)
                vb.idle(target)
                vb.check_metadata(target)
                with ZipFile(stream) as archive:
                    snapshot, size = vb.inspect_tree(target, cutoff, archive)
                _signature(target, raw, digest)
        _require(_paths(root, paths) == folders and
                 all(vb.regular(p, 2 << 30, cutoff) == s for p, s in markers.items()), ERROR)
        if not present:
            _require(not os.listdir(target.parent), ERROR)
            return dict(info, status="absent", bytes=0)
        vb.idle(source)
        vb.idle(target)
        vb.inspect_tree(target, cutoff, previous=snapshot)
        if apply:
            _require(_paths(root, paths) == folders and os.listdir(target.parent) == [vb.APP], ERROR)
            vb.retire(target, snapshot, markers, cutoff)
        return dict(info, status="removed" if apply else "eligible", bytes=size, entries=len(snapshot))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("release", choices=CASES)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if sys.platform != "darwin" or os.getuid() != os.geteuid() or not os.getuid():
        parser.error("Mac 일반 계정으로 실행하세요.")
    try:
        print(json.dumps(run(vb.ROOT, args.release, apply=args.apply), ensure_ascii=False, sort_keys=True))
    except vb.ReviewRequired as error:
        parser.error(f"정리 중 변경을 감지했습니다. 격리 폴더를 확인하세요. {error}")
    except (BadZipFile, KeyError, ValueError, RuntimeError, OSError, subprocess.SubprocessError):
        parser.error(ERROR)
