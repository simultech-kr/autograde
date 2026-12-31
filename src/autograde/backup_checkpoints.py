"""Offline verification of retained IDE work, independent of official submissions."""
import hashlib
import io
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tarfile
import tempfile

from .backup_integrity import SnapshotCheckError
from .learning_checkpoints import LearningCheckpointStore as Store
from .platform_bundle import BUNDLE_MANIFEST_NAME, BundleError, BundleStore
from .settings import AppPaths


def _require(valid):
    if not valid:
        raise ValueError


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size


def _empty_owner(owner):
    """A rejected first upload may leave an empty archives directory but no version."""
    before = _stamp(os.fstat(owner))
    with os.scandir(owner) as entries:
        for entry in entries:
            info = entry.stat(follow_symlinks=False)
            if entry.name != "archives":
                _require(entry.name in {"lock", "owner.json", "index.json"}
                         and stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                continue
            _require(stat.S_ISDIR(info.st_mode))
            fd = os.open("archives", os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=owner)
            try:
                with os.scandir(fd) as files:
                    _require(next(files, None) is None)
                _require(_stamp(info) == _stamp(os.fstat(fd))
                         == _stamp(os.stat("archives", dir_fd=owner, follow_symlinks=False)))
            finally:
                os.close(fd)
    _require(before == _stamp(os.fstat(owner)))


def _read(path, limit, *, dir_fd=None):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(fd)
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit)
        data = source.read(limit + 1)
        _require(len(data) == info.st_size)
        return data


def _versions(scope, index):
    """Normalize the retained work for both live and offline comparisons."""
    course = assignment = None
    if scope is not None:
        data = json.loads(scope)
        _require(isinstance(data, dict) and set(data) == {"course_key", "assignment_id"})
        course, assignment = data["course_key"], data["assignment_id"]
        _require(isinstance(course, str) and 0 < len(course) <= 256)
    elif index is not None:
        # Indexes created before owner.json still carry the assignment.
        raw = json.loads(index)
        if raw["checkpoints"]:
            assignment = raw["checkpoints"][0]["assignment_id"]
    if assignment is not None or course is not None:
        _require(isinstance(assignment, str) and re.fullmatch(r"[a-zA-Z0-9._~-]{1,256}", assignment))
    if index is None:
        return (course, assignment), []
    ledger = Store._decode_ledger(index, assignment)
    items = ledger["checkpoints"]
    _require((not items or assignment) and len(items) <= Store.MAX_VERSIONS
             and len(ledger["keys"]) <= Store.MAX_IDEMPOTENCY_KEYS
             and sum(i["compressed_bytes"] for i in items) <= Store.MAX_ARCHIVE_BYTES
             and sum(i["source_bytes"] for i in items) <= Store.MAX_SOURCE_BYTES)
    # Replay keys may change without creating a version. A Git repack can
    # likewise change physical files without changing a single saved byte.
    return (course, assignment), items


def _history(paths):
    root = paths.database.with_name(paths.database.name + ".learning-checkpoints")
    if not os.path.lexists(root):
        return
    _require(stat.S_ISDIR(root.lstat().st_mode))
    for owner in sorted(root.iterdir()):
        if stat.S_ISREG(owner.lstat().st_mode):
            # Old standalone work files have no version ledger.
            _require(not re.fullmatch("[a-f0-9]{64}", owner.name))
            with os.fdopen(os.open(owner, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
                info = os.fstat(source.fileno())
                _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                digest = hashlib.sha256()
                for chunk in iter(lambda: source.read(1 << 20), b""):
                    digest.update(chunk)
            yield owner.name, digest.digest(), []
            continue
        initial = owner.lstat()
        _require(stat.S_ISDIR(initial.st_mode) and re.fullmatch("[a-f0-9]{64}", owner.name))
        scope = owner / "owner.json"
        index = owner / "index.json"
        identity, items = _versions(_read(scope, 4096) if os.path.lexists(scope) else None,
                                   _read(index, 1 << 20) if os.path.lexists(index) else None)
        if not items:
            fd = os.open(owner, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
            try:
                _empty_owner(fd)
                _require(_stamp(initial) == _stamp(os.fstat(fd)) == _stamp(owner.lstat()))
            finally:
                os.close(fd)
            continue
        yield owner.name, identity, items


def _git_id(kind, data):
    return hashlib.sha1(kind + b" " + str(len(data)).encode() + b"\0" + data).digest()


def _tree(entries):
    records = []
    for name, entry in sorted(entries.items(), key=lambda pair: pair[0] + (b"/" if isinstance(pair[1], dict) else b"")):
        mode, oid = (b"40000", _tree(entry)) if isinstance(entry, dict) else entry
        records.append(mode + b" " + name + b"\0" + oid)
    return _git_id(b"tree", b"".join(records))


def _archive_tree(store, owner, item):
    # Validate payload paths, sizes, file digests and modes before the second,
    # streaming pass that reconstructs the tree. Never check out student code.
    _require(item["compressed_bytes"] <= store.max_compressed_bytes)
    path = Store._verify_archive(owner, item)
    metadata = store._validate_archive(path)
    Store._validate_tree_shape(metadata)
    canonical = json.dumps(metadata.manifest_dict(), sort_keys=True, separators=(",", ":")).encode()
    _require(metadata.kind == "submission" and metadata.file_count == item["file_count"]
             and metadata.expanded_bytes == item["source_bytes"]
             and hashlib.sha256(canonical).hexdigest() == item["content_sha256"])
    files = {entry.path: entry for entry in metadata.files}
    entries = {BUNDLE_MANIFEST_NAME.encode(): (b"100644", _git_id(b"blob", canonical))}
    with tarfile.open(path, "r|gz") as archive:
        for member in archive:
            if member.isdir() or member.name == BUNDLE_MANIFEST_NAME:
                continue
            entry = files.pop(member.name)
            digest = hashlib.sha1(b"blob " + str(member.size).encode() + b"\0")
            with archive.extractfile(member) as source:
                for chunk in iter(lambda: source.read(1 << 20), b""):
                    digest.update(chunk)
            cursor = entries
            *parents, name = entry.path.encode().split(b"/")
            for part in parents:
                cursor = cursor.setdefault(part, {})
            cursor[name] = (b"100755" if entry.executable else b"100644", digest.digest())
    _require(not files)
    return _tree(entries).hex().encode()


def _verify_git(repo, empty, items, trees):
    objects = repo / "objects"
    _require(objects.is_dir() and (repo / "HEAD").is_file() and (repo / "refs").is_dir())
    _require(not any(os.path.lexists(objects / "info" / f) for f in ("alternates", "http-alternates"))
             and not any((objects / "pack").glob("*.promisor")))
    packed = {}
    if (repo / "packed-refs").exists():
        for line in _read(repo / "packed-refs", 1 << 20).splitlines():
            if not line.startswith((b"#", b"^")):
                oid, ref = line.split(b" ")
                _require(ref not in packed)
                packed[ref] = oid
    commits = []
    for item in items:
        ref = "refs/checkpoints/" + item["checkpoint_id"]
        actual = _read(repo / ref, 64).rstrip(b"\n") if (repo / ref).exists() else packed.get(ref.encode())
        _require(actual == item["git_commit"].encode())
        commits.append(item["git_commit"])

    # Read only staged objects from a separate, empty repository. No restored
    # config, replace refs, hooks, remote helpers or credentials are consulted.
    env = dict(PATH=os.environ.get("PATH", os.defpath), LC_ALL="C",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
               GIT_OBJECT_DIRECTORY=str(objects.absolute()), GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0")

    def git(*args, data=b"", output=subprocess.PIPE):
        return subprocess.run(
            ["git", "--git-dir=" + str(empty), "-c", "core.hooksPath=" + os.devnull,
             "-c", "protocol.allow=never", *args], env=env, cwd=empty, input=data, stdout=output,
            stderr=subprocess.DEVNULL, check=True, timeout=30).stdout

    git("fsck", "--strict", "--full", "--no-reflogs", "--no-dangling", "--no-progress",
        *commits, output=subprocess.DEVNULL)
    query = ("\n".join(commits) + "\n").encode()
    headers = git("cat-file", "--batch-check", data=query).splitlines()
    _require(len(headers) == len(items))
    for commit, header in zip(commits, headers):
        oid, kind, size = header.split()
        _require(oid == commit.encode() and kind == b"commit" and 0 < int(size) <= 2048)
    result = io.BytesIO(git("cat-file", "--batch", data=query))
    for item, tree, header in zip(items, trees, headers):
        _require(result.readline() == header + b"\n")
        body = result.read(int(header.split()[-1]))
        _require(result.read(1) == b"\n" and body.startswith(b"tree " + tree + b"\nauthor ")
                 and body.endswith(b"\n\nLearning checkpoint " + item["checkpoint_id"].encode() + b"\n"))
    _require(not result.read())


def inspect_checkpoints(paths, previous):
    compared = previous is not None
    total = 0
    try:
        with tempfile.TemporaryDirectory(prefix="ag-work-check-") as scratch:
            empty = Path(scratch).resolve()
            (empty / "HEAD").write_bytes(b"ref: refs/heads/main\n")
            (empty / "refs").mkdir()
            (empty / "objects").mkdir()
            store = BundleStore(empty / "bundles", max_compressed_bytes=25 << 20, max_expanded_bytes=100 << 20)
            other = _history(AppPaths(previous)) if compared else ()
            for saved, current in zip_longest(_history(paths), other):
                if compared and saved != current:
                    raise SnapshotCheckError("checkpoint_history_mismatch",
                        "학생 IDE 작업 저장 이력이 다릅니다. 마지막 저장 이후의 백업과 최신 사본을 확인하세요.")
                name, _, items = saved
                if items:
                    owner = paths.database.with_name(paths.database.name + ".learning-checkpoints") / name
                    trees = [_archive_tree(store, owner, item) for item in items]
                    _verify_git(owner / "source.git", empty, items, trees)
                    total += len(items)
    except SnapshotCheckError:
        raise
    except (BundleError, OSError, ValueError, TypeError, KeyError, IndexError, OverflowError,
            RecursionError, EOFError, tarfile.TarError, subprocess.SubprocessError):
        raise SnapshotCheckError("checkpoint_history_invalid",
            "IDE 작업 저장본을 확인할 수 없습니다. 저장 목록·원본 압축 파일·Git 이력과 Git 설치를 점검하세요.") from None
    return dict(learning_checkpoints=total, checkpoint_history_compared=compared)
