"""Identify a deployment from matching installer records, without importing its code.

This is an operator hint, not a signature check or a measurement of the running
process. Never include the installation ID, paths or manifest entries in support data.
"""
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat


# Reviewed digests from scripts/ubuntu_release.py. An installed wheel has no build
# scripts. Compare the full digest, not the short fingerprint or enabled plugins.
_REVIEWED = {
    "62eed62eb5a566133e7cdf030d1f41152064aff4bf266cc837f9ffc0413b6ea0": ("43753621c90a", "standard"),
    "69b97103828f10268114e5fa7c6ecb7829bfd447a29e99790ee52ca30f5f3fab": ("43753621c90a", "google"),
    "4fa03db69c2584fc4dec45f1125c9b285727243ee6bd406de626a50486b2ba25": ("ac34029ae9c2", "standard"),
    "1ed77ef87cd56a252a358a561b7ff3415bb21b689cd36a8b86cefe66a0217664": ("ac34029ae9c2", "google"),
}
_MANIFEST = ".autograde-source-manifest.json"
_LIMIT = 1 << 20
_ID = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?")
_DIGEST = re.compile(r"[a-f0-9]{64}")


def _require(ok):
    if not ok:
        raise ValueError("installation metadata unavailable")


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _invalid_number(_):
    raise ValueError("non-JSON constant")


def _directory(stack, parent, name, *, owned=True):
    no_links = getattr(os, "O_NOFOLLOW_ANY", os.O_NOFOLLOW)
    fd = os.open(name, getattr(os, "O_PATH", os.O_RDONLY) | os.O_DIRECTORY | no_links, dir_fd=parent)
    stack.callback(os.close, fd)
    if owned:
        info = os.fstat(fd)
        _require(info.st_uid == os.geteuid() and not info.st_mode & 0o022)
    return fd


def _installation(stack, path):
    _require(path.anchor == "/" and ".." not in path.parts and 1 < len(path.parts) <= 64)
    # macOS can forbid links through every component in one call. This also
    # avoids needing directory-list permission on protected ancestor folders.
    if hasattr(os, "O_NOFOLLOW_ANY"):
        return _directory(stack, None, path)
    # Linux O_NOFOLLOW covers only the final path element.
    with ExitStack() as ancestors:
        fd = None
        for name in path.parts[:-1]:
            fd = _directory(ancestors, fd, name, owned=False)
        return _directory(stack, fd, path.name)


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _stat(parent, name):
    return os.stat(name, dir_fd=parent, follow_symlinks=False)


def _exists(parent, name):
    try:
        _stat(parent, name)
    except FileNotFoundError:
        return False
    return True


def _read(parent, name):
    info = _stat(parent, name)
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid()
             and not info.st_mode & 0o022 and 0 < info.st_size <= _LIMIT)
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        stamp = _stamp(info)
        _require(stamp == _stamp(os.fstat(fd)))
        raw = stream.read(info.st_size + 1)
        _require(len(raw) == info.st_size and stamp == _stamp(os.fstat(fd)))
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid_number)
    _require(isinstance(value, dict))
    return value, stamp


def _digest(record, manifest):
    _require(record["status"] == "installed" and record.get("for_restore", False) is False)
    _require(manifest and manifest == record["source_manifest"])
    for name, digest in manifest.items():
        _require(0 < len(name) <= 4096 and "\\" not in name and "\x00" not in name
                 and not {"", ".", ".."}.intersection(name.split("/"))
                 and isinstance(digest, str) and _DIGEST.fullmatch(digest))
    # Mirror deploy.release_id exactly, including the default JSON separators.
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    release = record["release_id"]
    _require(isinstance(release, str))
    identifier, _, suffix = release.rpartition("-")
    _require(_ID.fullmatch(identifier) and suffix == digest[:16])
    return digest


def _identify(data_root):
    if data_root.name != "data":
        return None
    with ExitStack() as stack:
        root = _installation(stack, data_root.parent)
        data = _directory(stack, root, "data")
        if not _exists(root, "installation.json"):
            # A checkout using a directory named data has no installer records.
            _require(not _exists(root, "deployment.json"))
            if _exists(root, "source"):
                _require(not _exists(_directory(stack, root, "source"), _MANIFEST))
            return None
        source = _directory(stack, root, "source")
        record, install_stamp = _read(root, "installation.json")
        manifest, export_stamp = _read(source, _MANIFEST)
        digest = _digest(record, manifest)
        if _exists(root, "run"):
            _require(not _exists(_directory(stack, root, "run"), "upgrade.json"))
        # A concurrent switch can replace the directory or either metadata file.
        _require(os.path.samestat(os.fstat(root), os.fstat(_installation(stack, data_root.parent)))
                 and os.path.samestat(os.fstat(source), _stat(root, "source"))
                 and os.path.samestat(os.fstat(data), _stat(root, "data"))
                 and install_stamp == _stamp(_stat(root, "installation.json"))
                 and export_stamp == _stamp(_stat(source, _MANIFEST)))
        return digest


def installation_identity(data_root: Path) -> dict:
    """Return only a computed fingerprint and, for reviewed manifests, the kit label."""
    try:
        digest = _identify(Path(data_root))
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError, AttributeError, NotImplementedError):
        return dict(state="unavailable", fingerprint=None, release=None, edition=None)
    if digest is None:
        return dict(state="untracked", fingerprint=None, release=None, edition=None)
    release, edition = _REVIEWED.get(digest, (None, None))
    return dict(state="matched", fingerprint=digest[:16], release=release, edition=edition)


if __name__ == "__main__":
    import argparse
    import sys

    class Parser(argparse.ArgumentParser):
        def error(self, message):
            # Never echo arguments or local paths in a support transcript.
            self.exit(2, "사용법  python3.12 -ISB Autograde-Installation-Info.py --directory 설치절대경로 [--json]\n")

    cli = Parser(prog="Autograde-Installation-Info.py", allow_abbrev=False, description="설치 기록만 읽어 대조합니다.")
    cli.add_argument("--directory", action="append", required=True, help="설치 폴더의 절대 경로")
    cli.add_argument("--json", action="store_true", help="지원용 JSON 한 건")
    args = cli.parse_args()
    if len(args.directory) != 1 or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        cli.error(None)
    result = installation_identity(Path(args.directory[0]) / "data")
    if args.json:
        print(json.dumps(result))
    elif result["state"] == "matched":
        label = {"standard": "표준판", "google": "Google 연동판"}.get(result["edition"], "목록 외 설치본")
        print("설치 기록 일치 ·", label, result["release"] or "")
        print("지원용 지문", result["fingerprint"], "· 실제 가동 상태와 서명은 별도로 확인하세요.")
    elif result["state"] == "untracked":
        print("설치 기록 없음 · 최초 설치 방식과 설치 폴더를 확인하세요.")
    else:
        print("설치 기록 미확인 · 설치 경로와 읽기 권한, 갱신 중인지 확인하세요.")
    sys.exit(0 if result["state"] == "matched" else 1)
