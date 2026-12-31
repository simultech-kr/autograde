"""Review 13 superseded Python handouts. Retain every original ZIP and checksum."""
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
from unicodedata import normalize
from zipfile import BadZipFile, ZipFile
import zlib

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.delivery_signature.verify import _regular
from scripts.institution_receiving.receive import _publish
from scripts.maintenance import verified_builds as vb

# Reviewed ZIP pins, never inferred from the files being retired. Only Setup
# archives contain an outer folder. All other ZIPs restore into a new folder.
PREFIX = "Autograde-Python-"
HANDOUTS = {
    PREFIX + "Bicycle": "794c24271666ac0ba58a257f61a2c8085752ebafc2733eeaef76ea47b759fd26",
    PREFIX + "Demo": "25d92c88f76d3d0f28a83dc750eecd2f9dfd19ee48fae5e033516967b182d23a",
    PREFIX + "Maintenance-R10.49.39": "4edc202605fb94cc6cea2669ed186c91356778f4b6b3dd454abda1e8bfbefff3",
    PREFIX + "R10.49.20": "2a1be02f15859aec3ed282a8eadcdc0506d349454af851c791f6798c5707d710",
    PREFIX + "Setup-R10.49.41": "1eabfec5b0dde08b0589fb272d1966b3d3a64e8707af240d6837fe09616b71ac",
    PREFIX + "Setup-R10.49.42": "c2558fe388d81292f84313ddaa13aef6a3e3a7630532143f177415aa1ef45d02",
    PREFIX + "Setup-R10.49.44": "6980f82c12539871d1139d290cd7daabacc087a57a9190a58306317e55d8a7dc",
    PREFIX + "Setup-R10.49.45": "95e808fb8a8f614522083663e511dd24a0838a7edf2ceae966771a04b5f1901b",
    PREFIX + "Setup-R10.49.46": "96d9f1452e0caeb653e962e4b0eec23762c69e2dc8e7ae7f29b79be753202a49",
    PREFIX + "Teaching-R10.49.20": "b318765c394a363dc5ee1916d74ada69011d45c7e77a55e7f853881a58df9f6e",
    PREFIX + "Update-R10.49.46": "fff68ba17f12cb91e7cd06648c288f364db5ed63d628f57bd33bbaa9311f2157",
    PREFIX + "Visit-R10.49.29": "a0c1a7e18766f5aa3e3be9d44a1686f5ef7611a398ee5ee2712fc59cab89a2e9",
    PREFIX + "Visit-R10.49.29.1": "9d453fe64cc12976516fbdd955d663fc371568694ccf49c4dc6d4446e652b732",
}
NO_SIDECAR = {PREFIX + n for n in ("Bicycle", "Demo", "Visit-R10.49.29", "Visit-R10.49.29.1")}
FLAGS = (".keep", ".building", ".preserve", ".retain", ".in-use")
LIMIT = 64 << 20


def _guard(media, name, identity):
    vb.folder(media.parent, media)
    meta = media.lstat()
    vb.require(vb.stamp(meta)[:2] == identity and not meta.st_mode & 0o022, "전달 폴더 변경 또는 권한 오류")
    vb.require(not any(os.path.lexists(folder / flag) for folder in (media, media.parent) for flag in FLAGS)
               and not any(os.path.lexists(media / (name + flag)) for flag in FLAGS), "보존 표시")
    # The reviewed output is a sibling, outside any Git tree. Preserve it in full
    # if moved inside a repository or linked worktree, even when ignored.
    vb.require(not any(os.path.lexists(folder / ".git") for folder in (media, *media.parents))
               and not any(os.getenv(k) for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")), "Git 보호 경로")
    probe = subprocess.run(["git", "-C", str(media), "rev-parse", "--git-dir"], env=dict(os.environ, LC_ALL="C"),
                           capture_output=True, timeout=10)
    vb.require(probe.returncode == 128 and not probe.stdout
               and probe.stderr.startswith(b"fatal: not a git repository"), "Git 보호 경로")


def _members(bundle, name):
    """Account for implied directories and canonical Mac filename decomposition."""
    prefix = name + "/" if name.startswith(PREFIX + "Setup-") else ""
    files, dirs = {}, {""}
    for item in bundle.infolist():
        path = normalize("NFC", item.filename.removeprefix(prefix))
        vb.require(item.orig_filename == item.filename and item.filename.startswith(prefix)
                   and item.external_attr >> 16 == stat.S_IFREG | 0o600 and not item.flag_bits & 1
                   and "\\" not in path and all(p not in ("", ".", "..") for p in path.split("/"))
                   and path not in files and 0 < item.file_size <= LIMIT, "ZIP 항목 또는 권한 불일치")
        files[path] = item
        dirs.update(str(p) for p in Path(path).parents if p != Path("."))
    vb.require(files and not files.keys() & dirs, "ZIP 구조 불일치")
    return files, dirs


def _compare(target, bundle, cutoff, archived):
    files, dirs = _members(bundle, target.name)
    snapshot = {}
    total = count = 0
    for base, names, fd in vb.walk(None, target, target.name, bottom_up=False, snapshot=None):
        for child in (["."] if base == target.name else []) + names:
            key = base if child == "." else base + "/" + child
            path = normalize("NFC", key[len(target.name) + 1:])
            s = os.stat(child, dir_fd=fd, follow_symlinks=False)
            vb.require(s.st_dev == archived[0] and s.st_uid == os.getuid() and not getattr(s, "st_flags", 0)
                       and max(s.st_mtime, s.st_ctime) <= cutoff, "소유자·볼륨·최근 변경 확인 필요")
            snapshot[key] = vb.stamp(s)
            if s.st_mode == stat.S_IFDIR | 0o700:
                vb.require(path in dirs, "다른 폴더 또는 보존 표시")
                dirs.remove(path)
                continue
            item = files.pop(path, None)
            vb.require(item and s.st_mode == stat.S_IFREG | 0o600 and s.st_nlink == 1
                       and s.st_mtime_ns <= archived[5] and s.st_size == item.file_size, "변경·추가 파일 또는 링크")
            descriptor = os.open(child, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(descriptor, "rb") as local, bundle.open(item) as source:
                vb.require(vb.stamp(os.fstat(descriptor)) == snapshot[key], "파일 교체")
                while chunk := source.read(1 << 20):
                    vb.require(local.read(len(chunk)) == chunk, "ZIP 내용 불일치")
                vb.require(not local.read(1) and vb.stamp(os.fstat(descriptor)) == snapshot[key], "파일 변경")
            total += s.st_size
            count += 1
    vb.require(not files and not dirs, "파일 또는 폴더 누락")
    return snapshot, count, total


def _metadata(target, snapshot):
    vb.check_metadata(target)
    if sys.platform == "darwin":
        # Reject non-trivial ACLs that a ZIP would not preserve.
        attrs = subprocess.run(["/bin/ls", "-lde", *[str(target.parent / key) for key in snapshot]],
                               capture_output=True, timeout=15)
        vb.require(attrs.returncode == 0 and not attrs.stderr
                   and len(attrs.stdout.splitlines()) == len(snapshot), "추가 권한 확인 필요")
    elif hasattr(os, "listxattr"):
        vb.require(all(not os.listxattr(target.parent / key, follow_symlinks=False) for key in snapshot),
                   "추가 메타데이터 확인 필요")


def _verify(target, cutoff, markers):
    name = target.name
    archive = target.parent / (name + ".zip")
    archived = markers[archive] = vb.regular(archive, LIMIT, cutoff)
    vb.require(archived[2] == stat.S_IFREG | 0o600 and archive.lstat().st_ctime <= cutoff, "원본 ZIP 변경")
    side = archive.with_suffix(".zip.sha256")
    if name not in NO_SIDECAR or os.path.lexists(side):
        markers[side] = vb.regular(side, 512, cutoff)
        with _regular(side) as (stream, _):
            vb.require(stream.read(513) == f"{HANDOUTS[name]}  {archive.name}\n".encode(), "원본 지문 불일치")
    with _regular(archive) as (stream, _):
        vb.require(vb.stamp(os.fstat(stream.fileno())) == archived
                   and file_digest(stream, "sha256").hexdigest() == HANDOUTS[name], "원본 ZIP 지문 불일치")
        with ZipFile(stream) as bundle:
            return _compare(target, bundle, cutoff, archived)


def _recheck(target, media, identity, markers, snapshot, cutoff):
    _metadata(target, snapshot)
    vb.idle(target)
    vb.idle(media / (target.name + ".zip"))
    _guard(media, target.name, identity)
    vb.require(all(vb.regular(item, LIMIT, cutoff) == expected for item, expected in markers.items()), "원본 변경")
    vb.inspect_tree(target, cutoff, previous=snapshot, kit=target.name)


def _retire(target, identity, markers, snapshot, cutoff):
    """Quarantine with exclusive renames, recheck, then discard only matched leaves."""
    media = target.parent
    scratch = Path(tempfile.mkdtemp(dir=media, prefix=".retiring-handout-"))
    staged = scratch / target.name
    try:
        _publish(target, staged)
    except BaseException:
        scratch.rmdir()
        raise
    try:
        current = vb.stamp(staged.lstat())
        vb.require(current[:-1] == snapshot[target.name][:-1], "폴더 교체")
        snapshot[target.name] = current
        _recheck(staged, media, identity, markers, snapshot, cutoff)
        vb.require(not os.path.lexists(target), "작업 경로 재사용")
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


def sweep(root, apply=False):
    vb.require(root.is_absolute() and root.resolve(strict=True) == root and root.is_dir(), "실제 저장소 경로 필요")
    media = root.parent / "output"
    vb.folder(root.parent, media)
    identity = vb.stamp(media.lstat())[:2]
    cutoff = time.time() - vb.AGE
    rows = []
    with vb.exclusive(media):
        for name in HANDOUTS:
            target = media / name
            if not os.path.lexists(target):
                continue
            try:
                _guard(media, name, identity)
                vb.folder(media, target)
                first = vb.stamp(target.lstat())
                markers = {}
                snapshot, count, total = _verify(target, cutoff, markers)
                vb.require(snapshot[name] == first, "작업 폴더 교체")
                _recheck(target, media, identity, markers, snapshot, cutoff)
                if apply:
                    _retire(target, identity, markers, snapshot, cutoff)
                row = dict(status="removed" if apply else "eligible", files=count, bytes=total)
            except vb.ReviewRequired as exc:
                row = dict(status="review_required", folder=str(exc))
            except (ValueError, OSError, KeyError, RuntimeError, BadZipFile, zlib.error, EOFError,
                    subprocess.SubprocessError) as exc:
                row = dict(status="retained", reason=str(exc) if type(exc) is ValueError else type(exc).__name__)
            rows.append(dict(copy=name, archive=name + ".zip", sha256=HANDOUTS[name], **row))
            if row["status"] == "review_required":
                break
    return rows


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--apply", action="store_true", help="원본과 일치하는 구버전 압축 해제 폴더만 정리합니다.")
    args = parser.parse_args()
    if sys.platform != "darwin" or os.getuid() == 0:
        parser.error("Mac 일반 계정으로 실행하세요.")
    try:
        results = sweep(vb.ROOT, args.apply)
    except (OSError, ValueError, subprocess.SubprocessError):
        parser.error("경로와 실행 중인 작업을 확인하세요.")
    print(json.dumps(results, indent=2, ensure_ascii=False))
    sys.exit(int(any(item["status"] in ("retained", "review_required") for item in results)))
