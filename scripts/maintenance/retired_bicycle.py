"""Retire only four old Mac Python previews after a byte-for-byte ZIP check."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
from zipfile import BadZipFile, ZipFile
import zlib

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.delivery_signature.verify import _regular, _unique
from scripts.institution_receiving.receive import _publish
from scripts.maintenance import retired_handouts as handouts, verified_builds as vb
from scripts.qa_files import _read

APP = "Autograde Python.app"
ZIP = "Autograde-Python-Mac-Preview.zip"
PREFIX = "Autograde-Python-Bicycle-Mac-"
# The paired desktop/server verifier still requires 1.5 and later on disk.
# The unversioned demo has no independent receipt. Neither can be selected.
TRIALS = {
    "1.1": ("0d08587bab016a026f56497e002b31ffbe8c5c1bdf368637f671822d702ea8ce", "python-bicycle-mac", "handoff"),
    "1.2": ("498a75951a5fa6ca5cc9600237aa4c703890919e0a26ccc937efdbd19478228a", "python-tariff", "app"),
    "1.3": ("79370b39bf4546320dada8de95033e903bd0f9bcb922b906d4c7bff931a9e46e", "python-first-tariff", "mac"),
    "1.4": ("6217d538aa6e4c06a215db63265a3bf537750d70eeb8357a72cf5af8a30f5867", "python-tariff-class", "mac_preview"),
}
LIMIT = 192 << 20
MARKERS = (ZIP, "CHECK.json", "README.md", "SHA256SUMS")


def _originals(root, folder, version, cutoff):
    pin, evidence, key = TRIALS[version]
    proof = root / "docs/operations/evidence" / evidence / "check.json"
    stamps = {p: vb.regular(p, LIMIT, cutoff) for p in (proof, *(folder / n for n in MARKERS))}
    sums = {}
    for name in MARKERS:
        path = folder / name
        vb.require(stamps[path][2] == stat.S_IFREG | 0o600, "원본 권한 변경")
        with _regular(path) as (stream, _):
            sums[name] = file_digest(stream, "sha256").hexdigest()
    expected = "".join(f"{sums[n]}  {n}\n" for n in MARKERS[:-1])
    vb.require(sums["SHA256SUMS"] == pin and _read(folder / "SHA256SUMS", 1024) == expected.encode(),
               "원본 지문 불일치")
    receipt = json.loads(_read(folder / "CHECK.json", 65536), object_pairs_hook=_unique)
    check = json.loads(_read(proof, 1 << 20), object_pairs_hook=_unique)
    vb.require(receipt == check[key] and receipt["changed_after_trial"] is False
               and receipt["signature"] == "ad-hoc" and receipt["notarized"] is False
               and receipt["production_approved"] is False and receipt["classroom_stages"][-1] == "PASSED"
               and receipt["name"] == ZIP and receipt["sha256"] == sums[ZIP]
               and receipt["size_bytes"] == stamps[folder / ZIP][3], "시험 기록 불일치")
    return stamps, receipt


def _compare(target, cutoff, stamp):
    """Bind every file, executable bit and directory to the already pinned ZIP."""
    snapshot = {}
    count = total = 0
    with _regular(target.parent / ZIP) as (stream, _), ZipFile(stream) as archive:
        vb.require(vb.stamp(os.fstat(stream.fileno())) == stamp, "ZIP 교체")
        entries = {i.filename.rstrip("/"): i for i in archive.infolist()}
        vb.require(len(entries) == len(archive.infolist()), "중복 항목")
        for base, names, fd in vb.walk(None, target, APP, bottom_up=False, snapshot=None):
            for name in (["."] if base == APP else []) + names:
                key = base if name == "." else base + "/" + name
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                item = entries.pop(key, None)
                vb.require(item and item.filename == item.orig_filename == key + ("/" if item.is_dir() else "")
                           and item.external_attr >> 16 == info.st_mode and info.st_dev == stamp[0]
                           and info.st_uid == os.getuid() and not getattr(info, "st_flags", 0)
                           and max(info.st_mtime, info.st_ctime) <= cutoff, "파일 목록·권한·변경 시각 확인 필요")
                snapshot[key] = vb.stamp(info)
                if item.is_dir():
                    vb.require(info.st_mode == stat.S_IFDIR | 0o700 and item.file_size == 0, "폴더 불일치")
                    continue
                vb.require(info.st_mode in (stat.S_IFREG | 0o600, stat.S_IFREG | 0o700)
                           and info.st_nlink == 1 and info.st_size == item.file_size, "파일 유형·크기·연결 확인 필요")
                opened = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                with os.fdopen(opened, "rb") as current, archive.open(item) as original:
                    vb.require(vb.stamp(os.fstat(opened)) == snapshot[key], "파일 교체")
                    while chunk := original.read(1 << 20):
                        vb.require(current.read(len(chunk)) == chunk, "ZIP 내용 불일치")
                    vb.require(not current.read(1) and vb.stamp(os.fstat(opened)) == snapshot[key], "파일 변경")
                total += info.st_size
                count += 1
        vb.require(not entries, "누락된 파일 또는 폴더")
    return snapshot, count, total


def _metadata(target, snapshot):
    vb.check_metadata(target)
    if sys.platform == "darwin":
        # A full application exceeds the per-command argument limit of ls.
        keys = list(snapshot)
        for i in range(0, len(keys), 128):
            batch = [str(target.parent / key) for key in keys[i:i+128]]
            info = subprocess.run(["/bin/ls", "-lde", *batch], capture_output=True, timeout=15)
            vb.require(info.returncode == 0 and not info.stderr and
                       len(info.stdout.splitlines()) == len(batch), "추가 권한 확인 필요")
    elif hasattr(os, "listxattr"):
        vb.require(all(not os.listxattr(target.parent / key, follow_symlinks=False)
                       for key in snapshot), "추가 메타데이터 확인 필요")


def _process(root, folder, version, apply, identity):
    cutoff = time.time() - vb.AGE
    target = folder / APP
    saved = vb.stamp(folder.lstat())[:2]

    def guard(child):
        handouts._guard(folder.parent, folder.name, identity)
        vb.folder(folder.parent, child)
        vb.require(vb.stamp(folder.lstat())[:2] == saved and folder.lstat().st_mode == stat.S_IFDIR | 0o700
                   and set(os.listdir(folder)) == {*MARKERS, child.name}, "작업 폴더 또는 별도 자료 확인 필요")
        if child != target:
            vb.require(set(os.listdir(child)) == {APP} and not os.path.lexists(target), "작업 경로 재사용")

    def recheck(path):
        vb.inspect_tree(path, cutoff, previous=snapshot, kit=APP)
        _metadata(path, snapshot)
        vb.idle(path)
        vb.idle(folder / ZIP)
        guard(path if path == target else path.parent)
        vb.require(all(vb.regular(p, LIMIT, cutoff) == s for p, s in stamps.items()), "대조 중 원본 변경")
        vb.inspect_tree(path, cutoff, previous=snapshot, kit=APP)

    guard(target)
    stamps, receipt = _originals(root, folder, version, cutoff)
    snapshot, count, size = _compare(target, cutoff, stamps[folder / ZIP])
    vb.require((count, size) == (receipt["application_files"], receipt["prepared_files_bytes"]), "시험 크기 불일치")
    recheck(target)
    if apply:
        scratch = Path(tempfile.mkdtemp(dir=folder, prefix=".retiring-"))
        staged = scratch / APP
        try:
            _publish(target, staged)
        except BaseException:
            scratch.rmdir()
            raise
        try:
            current = vb.stamp(staged.lstat())
            vb.require(current[:-1] == snapshot[APP][:-1], "작업 폴더 변경")
            snapshot[APP] = current
            recheck(staged)
        except Exception as exc:
            try:
                _publish(staged, target)
                scratch.rmdir()
            except Exception:
                raise vb.ReviewRequired(scratch.name) from exc
            raise
        try:
            vb.discard(staged, snapshot)
            scratch.rmdir()
        except Exception as exc:
            raise vb.ReviewRequired(scratch.name) from exc
    return dict(status="removed" if apply else "eligible", files=count, bytes=size, sha256=receipt["sha256"])


def sweep(root, *, apply=False):
    vb.require(root.is_absolute() and root.resolve(strict=True) == root and root.is_dir(), "실제 저장소 필요")
    media = root.parent / "output"
    vb.folder(root.parent, media)
    rows = []
    with vb.exclusive(media):
        identity = vb.stamp(media.lstat())[:2]
        for version in TRIALS:
            folder = media / (PREFIX + version)
            if not os.path.lexists(folder):
                continue
            try:
                vb.folder(media, folder)
                if not os.path.lexists(folder / APP):
                    vb.require(not any(p.name.startswith(".retiring-") for p in folder.iterdir()), "이전 격리 폴더 확인 필요")
                    continue
                with vb.exclusive(folder):
                    row = _process(root, folder, version, apply, identity)
            except vb.ReviewRequired as exc:
                row = dict(status="review_required", folder=str(exc))
            except (ValueError, OSError, KeyError, IndexError, TypeError, RuntimeError, EOFError,
                    subprocess.SubprocessError, BadZipFile, zlib.error) as exc:
                row = dict(status="retained", reason=str(exc) if type(exc) is ValueError else type(exc).__name__)
            rows.append(dict(copy=folder.name, archive=ZIP, **row))
            if row["status"] == "review_required":
                break
    return rows


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--apply", action="store_true", help="대조를 통과한 Mac Python 1.1~1.4의 전개본만 정리합니다.")
    args = cli.parse_args()
    if not (sys.platform == "darwin" and os.getuid() == os.geteuid() != 0 and sys.version_info[:2] == (3, 12)
            and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        cli.error("Mac 일반 계정에서 python3.12 -ISB를 사용하세요.")
    result = sweep(vb.ROOT, apply=args.apply)
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))
    sys.exit(int(any(row["status"] in ("retained", "review_required") for row in result)))
