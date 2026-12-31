"""Check the two reviewed Mac trial PYZ copies against their retained installer ZIPs."""
import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time
import zipfile
import zlib

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.delivery_signature.verify import _regular
from scripts.maintenance import verified_builds as vb
from scripts.maintenance import verified_portal_copies as portal

MEMBER = "Autograde Python Setup.app/Contents/Resources/Trial.pyz"
# Staging path -> retained package, installer ZIP digest, embedded Trial.pyz digest.
# The full manifest pins and the reviewed installer paths live in portal.SETS.
TRIALS = {
    "package.NQ3HNT/mac/Autograde-Python-Trial-10.49.0-arm64.pyz": (
        "python-professor-delivery",
        "25393d30ccac014f2ddaf12b1800949f6e803bf24d3535bca02b1aed04c62da7",
        "0daedece939f2c5efa9c3d8d21e49640181a1fc1fabd3c4779991153f4fb4a55"),
    "live492.MYHpvP/Autograde-Python-Classroom-10.49.2-arm64.pyz": (
        "python-classroom-mac-1049-2",
        "dc4af797609e215212506bd5cde57762015ab9ebbc460322c2c45a6da7eb4452",
        "367a807937955a43fbd6edf621b4e65c104a7e238ae64a7ada17a6dfafb0fc53"),
}


def protected_path(root, target):
    # Protect the entire staging folder from tracked files and active builds.
    vb.protected_check(root, target.parent)
    for folder in target.parents:
        if folder == root:
            break
        vb.require(not folder.stat().st_mode & 0o022 and not any(
            os.path.lexists(folder / marker) for marker in (".keep", ".building", "SHA256SUMS", ".git")),
            "보존 표시 또는 경로 확인 필요")


def guard(root, target, cutoff):
    protected_path(root, target)
    state = vb.regular(target, 256 << 20, cutoff)
    vb.require(stat.S_IMODE(state[2]) == 0o600, "작업 파일 권한 확인 필요")
    vb.check_metadata(target)
    vb.idle(target.parent)
    return state


def check_member(archive, snapshot, copy, pin):
    with _regular(archive) as (stream, _), zipfile.ZipFile(stream) as source:
        vb.require(vb.stamp(os.fstat(stream.fileno())) == snapshot, "설치 파일 변경")
        entries = [info for info in source.infolist() if info.filename == MEMBER]
        vb.require(len(entries) == 1, "설치 파일의 Trial.pyz 누락 또는 중복")
        entry = entries[0]
        vb.require(entry.orig_filename == MEMBER and not entry.flag_bits & 1
                   and entry.external_attr >> 16 == copy[2] and entry.file_size == copy[3],
                   "Trial.pyz 형식, 권한 또는 크기 불일치")
        with source.open(entry) as payload:
            vb.require(file_digest(payload, "sha256").hexdigest() == pin, "Trial.pyz 내용 불일치")


def verify(root, name, cutoff, apply):
    package, zip_pin, payload_pin = TRIALS[name]
    manifest_pin, installer, folders = portal.SETS[package]
    rel = Path(name)
    vb.require(not rel.is_absolute() and ".." not in rel.parts and rel.suffix == ".pyz"
               and str(rel.parent) in folders, "검토한 작업 사본 경로 필요")
    target = root / "build/python-professor-check" / rel
    initial = guard(root, target, cutoff)
    parent = target.parent.lstat()
    expected, originals = portal.delivery(root, package, manifest_pin, installer, cutoff)
    vb.require(expected == zip_pin, "검토한 설치 ZIP과 불일치")
    archive = root.parent / "output" / package / installer
    check_member(archive, originals[archive], initial, payload_pin)
    vb.require(portal.check_file(target, cutoff, payload_pin) == initial, "작업 사본 변경")
    # Probe before opening our own directory handle, which lsof would also report.
    vb.require(guard(root, target, cutoff) == initial, "재검사 중 작업 사본 변경")
    fd = os.open(target.parent, vb.DIRECTORY)
    try:
        # The open-file probe may have waited while a new build started.
        protected_path(root, target)
        vb.require(all(vb.regular(p, portal.SIZE_LIMIT, cutoff) == s for p, s in originals.items())
                   and vb.stamp(os.fstat(fd)) == vb.stamp(parent) == vb.stamp(target.parent.lstat())
                   and vb.stamp(os.stat(target.name, dir_fd=fd, follow_symlinks=False)) == initial,
                   "재검사 중 변경")
        if apply:
            os.unlink(target.name, dir_fd=fd)
    finally:
        os.close(fd)
    return dict(status="removed" if apply else "eligible", bytes=initial[3], sha256=payload_pin,
                delivery=f"{package}/{installer}", archive_sha256=zip_pin, member=MEMBER,
                files_verified=len(originals) - 1)


def sweep(root, apply=False):
    vb.require(root.is_absolute() and root.resolve(strict=True) == root, "실제 저장소 경로 필요")
    cutoff = time.time() - vb.AGE
    rows = []
    for name in TRIALS:
        path = Path("build/python-professor-check") / name
        if not os.path.lexists(root / path):
            continue
        try:
            result = verify(root, name, cutoff, apply)
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError,
                zipfile.BadZipFile, EOFError, zlib.error) as exc:
            result = dict(status="retained", reason=str(exc) if type(exc) is ValueError else type(exc).__name__)
        rows.append(dict(copy=str(path), **result))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--apply", action="store_true", help="검증된 작업용 PYZ 두 파일만 정리합니다.")
    args = parser.parse_args()
    if sys.platform != "darwin" or os.getuid() == 0:
        parser.error("Mac 일반 계정으로 실행하세요.")
    results = sweep(vb.ROOT, args.apply)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    sys.exit(1 if any(row["status"] == "retained" for row in results) else 0)
