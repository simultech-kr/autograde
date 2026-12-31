"""Offline Git snapshots for two reviewed institutional evaluations (macOS/Ubuntu).

The caller must supply approved, complete source trees and distribute the resulting
bundle digest via a trusted channel. These synthetic commits do not assert original
authorship, release dates or production approval. Their UTC timestamps are fixed to
2000-01-01 00:00:41 and 00:00:42 respectively, for deterministic object IDs.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
from tempfile import TemporaryDirectory

REVISIONS = ("R10.49.41", "R10.49.42")
_IDENTITY = "Autograde Evaluation Archive <archive@autograde.invalid>"
_BRANCH = "refs/heads/main"
_MAX_TREE = 64 << 20
_MAX_BUNDLE = 3 * _MAX_TREE


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _physical(path):
    path = Path(path).absolute()
    _require(path.resolve(strict=True) == path, "링크나 상위 경로를 사용할 수 없습니다.")
    return path


def _new(path):
    path = Path(path).absolute()
    _physical(path.parent)
    _require(not os.path.lexists(path), "기존 자료를 덮어쓰지 않습니다.")
    return path


def _read(path, limit, *, dir_fd=None):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags, dir_fd=dir_fd), "rb") as stream:
        before = os.fstat(stream.fileno())
        _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit,
                 "단일 일반 파일과 허용 크기를 확인하세요.")
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        _require(before.st_size == len(data) == after.st_size and before.st_mtime_ns == after.st_mtime_ns,
                 "읽는 동안 파일이 변경되었습니다.")
        return data, before.st_mode


def _validate_name(name):
    for part in name.split("/"):
        _require(re.fullmatch(r"[A-Za-z0-9._-]{1,255}", part) and not part.endswith(".")
                 and part.lower() not in (".git", ".gitmodules", ".gitattributes"),
                 "허용되지 않는 소스 경로입니다.")


def _raise(error):
    raise error


def _files(root):
    remaining = _MAX_TREE
    entries = {}
    for base, dirs, files, fd in os.fwalk(root, onerror=_raise, follow_symlinks=False):
        prefix = Path(base).relative_to(root)
        _require(len({n.lower() for n in dirs + files}) == len(dirs) + len(files),
                 "파일 이름의 대소문자가 충돌합니다.")
        for dirname in dirs:
            _validate_name(dirname)
            _require(stat.S_ISDIR(os.stat(dirname, dir_fd=fd, follow_symlinks=False).st_mode),
                     "연결된 하위 폴더는 허용되지 않습니다.")
        for filename in files:
            name = (prefix / filename).as_posix()
            _validate_name(name)
            _require(stat.S_ISREG(os.stat(filename, dir_fd=fd, follow_symlinks=False).st_mode),
                     "일반 파일만 허용됩니다.")
            data, mode = _read(filename, remaining, dir_fd=fd)
            remaining -= len(data)
            entries[name] = ("100755" if mode & stat.S_IXUSR else "100644", data)
    _require(entries, "소스 폴더가 비어 있습니다.")
    return entries


def _git(repo, *args, data=b""):
    # No inherited repository, templates, transports, global filters or hooks.
    env = dict(PATH=os.environ.get("PATH", os.defpath), LC_ALL="C", TZ="UTC",
               HOME=str(repo.parent), GIT_CEILING_DIRECTORIES=str(repo.parent),
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1",
               GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1")
    cmd = ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.autocrlf=false",
           "-c", "pack.threads=1", *args]
    try:
        return subprocess.run(cmd, cwd=repo, env=env, check=True, input=data,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Git 작업 실패 ({args[0]})") from exc


def _init(temp, *, bare):
    repo = Path(temp) / "repository"
    repo.mkdir(mode=0o700)
    _git(repo, "init", "--template=", "-b", "main", "--object-format=sha1", *(["--bare"] if bare else []))
    return repo


def _message(revision):
    return f"Reconstructed evaluation snapshot {revision}\n".encode()


def _identity(revision):
    return f"{_IDENTITY} {946684800 + int(revision[-2:])} +0000"


def _snapshot(repo, root, revision):
    # fast-import receives only counted byte strings. It never visits a worktree,
    # so filters, ignored files and the vendor checkout's Git history cannot leak.
    message = _message(revision)
    stream = bytearray(f"commit {_BRANCH}\ncommitter {_identity(revision)}\ndata {len(message)}\n".encode())
    stream += message
    if revision != REVISIONS[0]:
        stream += f"from {_BRANCH}^0\n".encode()
    stream += b"deleteall\n"
    for name, (mode, data) in sorted(_files(root).items()):
        stream += f"M {mode} inline {name}\ndata {len(data)}\n".encode()
        stream += data
        stream += b"\n"
    _git(repo, "fast-import", "--quiet", data=bytes(stream) + b"\ndone\n")
    commit = _git(repo, "rev-parse", "--verify", "HEAD").decode().strip()
    _git(repo, "update-ref", "refs/tags/" + revision, commit)
    return commit


def create_bundle(older: Path, newer: Path, output: Path) -> dict:
    """Record both prepared trees in a new, self-contained bundle without a remote."""
    roots = (_physical(older), _physical(newer))
    output = _new(output)
    _require(all(not output.is_relative_to(root) for root in roots), "출력 파일은 소스 폴더 밖에 두세요.")
    with TemporaryDirectory(dir=output.parent) as temp:
        repo = _init(temp, bare=True)
        commits = {rev: _snapshot(repo, root, rev) for root, rev in zip(roots, REVISIONS, strict=True)}
        bundle = Path(temp) / "history.bundle"
        _git(repo, "bundle", "create", "--version=2", str(bundle), _BRANCH,
             *("refs/tags/" + rev for rev in REVISIONS), "HEAD")
        data, _ = _read(bundle, _MAX_BUNDLE)
        bundle.chmod(0o600)
        os.link(bundle, output)  # atomic, refuses an existing file
    return {"commits": commits, "sha256": hashlib.sha256(data).hexdigest()}


def _import(repo, bundle):
    _git(repo, "bundle", "verify", str(bundle))
    heads = _git(repo, "bundle", "unbundle", str(bundle)).decode("ascii").splitlines()
    refs = {}
    for line in heads:
        oid, ref = line.split(" ")
        _require(re.fullmatch("[a-f0-9]{40}", oid) and ref not in refs, "잘못된 Git 참조입니다.")
        refs[ref] = oid
    _require(refs.keys() == {_BRANCH, "HEAD", *("refs/tags/" + rev for rev in REVISIONS)}
             and refs["HEAD"] == refs[_BRANCH] == refs["refs/tags/" + REVISIONS[-1]],
             "두 평가본과 main만 포함한 번들이 필요합니다.")
    parent = ""
    for revision in REVISIONS:
        tag = "refs/tags/" + revision
        commit = refs[tag]
        tree = _git(repo, "rev-parse", "--verify", commit + "^{tree}").decode().strip()
        identity = _identity(revision)
        expected = (f"tree {tree}\n{parent}author {identity}\ncommitter {identity}\n\n".encode()
                    + _message(revision))
        _require(_git(repo, "cat-file", "commit", commit) == expected, "평가본 이력이 다릅니다.")
        files = _git(repo, "ls-tree", "-rz", tree).rstrip(b"\0").split(b"\0")
        for record in files:
            metadata, name = record.split(b"\t", 1)
            _require(re.fullmatch(rb"100(?:644|755) blob [a-f0-9]{40}", metadata), "일반 파일만 허용됩니다.")
            _validate_name(name.decode("ascii"))
        _git(repo, "update-ref", tag, commit)
        parent = f"parent {commit}\n"
    _git(repo, "update-ref", _BRANCH, refs["HEAD"])
    _require(not _git(repo, "fsck", "--strict", "--full", "--no-reflogs", "--no-progress", "--unreachable"),
             "평가 이력 외의 Git 개체가 있습니다.")
    return refs


def checkout(bundle: Path, sha256: str, destination: Path, revision: str = REVISIONS[-1]) -> str:
    """Verify the external pin first, then restore a new local checkout without remotes."""
    _require(revision in REVISIONS, "지원하지 않는 평가본입니다.")
    destination = _new(destination)
    data, _ = _read(_physical(bundle), _MAX_BUNDLE)
    _require(hashlib.sha256(data).hexdigest() == sha256, "번들 SHA-256이 일치하지 않습니다.")
    with TemporaryDirectory(dir=destination.parent) as temp:
        copy = Path(temp) / "history.bundle"
        copy.write_bytes(data)
        repo = _init(temp, bare=False)
        refs = _import(repo, copy)
        commit = refs["refs/tags/" + revision]
        if revision != REVISIONS[-1]:
            _git(repo, "update-ref", "--no-deref", "HEAD", commit)
        _git(repo, "read-tree", "HEAD")
        _git(repo, "checkout-index", "--all")
        _require(not _git(repo, "status", "--porcelain", "--untracked-files=all"), "작업 사본이 다릅니다.")
        destination.mkdir(mode=0o700)
        for child in repo.iterdir():
            child.rename(destination / child.name)
    return commit
