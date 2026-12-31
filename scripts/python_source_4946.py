"""R10.49.46 기관 평가판의 공통 소스 425개를 대조하고 오프라인으로 복원합니다.

같은 폴더의 python_source_4930.py와 python_source_base_4946.json이 필요합니다.
제작 전용 파일 36개는 Git 개체 ID만 대조하며 파일 내용은 복원하지 않습니다.
--rebuild를 선택한 경우에만 설치 파일에 포함된 빌드 코드를 실행합니다.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import tarfile
from types import ModuleType


ENGINE = "63c61ee85db096759a62c494c2c20b3674bfa55eb5abe3f0b35da17d556fc538"
BASE = "0168c7490f60fa3690a1aa12084701d256bb8492"
BASE_HASH = "8ba6472100175dd813cc25931802e48582a6fc4e3c34a24e2eb94449c9e20e5c"
ARCHIVES = {
    "standard": (10263387, "144e2ea474e84ffda1256ae7652991591dd329b8072eedd73e6b93edabe52c8d"),
    "google": (10276416, "6dc69908824823e3bc726ac787421fcb7d09b6b26b14d11e2b876f48a8d3d4ff"),
}


def _git_id(kind, payload):
    # Git SHA-1 object format, used only for comparing an existing snapshot.
    return hashlib.sha1(kind + b" %d\0" % len(payload) + payload, usedforsecurity=False).hexdigest()


def _tree(entries):
    # In a Git tree, directory names sort as if they ended with a slash.
    children = {}
    for path, record in entries.items():
        prefix, sep, child = path.partition("/")
        if sep:
            children.setdefault(prefix + "/", {})[child] = record
        else:
            children[prefix] = record
    parts = []
    for name, entry in sorted(children.items()):
        mode, blob = ("40000", _tree(entry)) if isinstance(entry, dict) else entry
        parts.append(f"{mode} {name.rstrip('/')}".encode() + b"\0" + bytes.fromhex(blob))
    return _git_id(b"tree", b"".join(parts))


def _baseline(engine, files, release):
    raw = engine.read(Path(__file__).resolve().with_name(release.baseline), 16 << 10)
    engine.require(engine.sha(raw) == release.baseline_sha256, "기준 스냅샷의 지문이 다릅니다.")
    recorded = json.loads(raw)
    extras, executables = recorded["build_only_blobs"], recorded["executable_files"]
    engine.require(len(files) == 425 and len(extras) == 36 and not extras.keys() & files.keys()
                   and set(executables) <= files.keys(), "설치 원본과 제작 전용 목록을 확인하세요.")
    blobs = {name: engine.git_blob(data) for name, data in files.items()}
    entries = {name: ("100755" if name in executables else "100644", blob)
               for name, blob in (blobs | extras).items()}
    commit = recorded["commit_object"]
    engine.require(commit.startswith(f"tree {_tree(entries)}\n")
                   and _git_id(b"commit", commit.encode()) == recorded["source_commit"] == BASE,
                   "제작에 사용한 Git 스냅샷과 설치 원본이 다릅니다.")
    return blobs


def _archive(engine, path, edition, release):
    # The historical kit required a dirty developer checkout. This release
    # instead uses an isolated clean snapshot, independently replayed above.
    require, sha = engine.require, engine.sha
    size, pin = release.archives[edition]
    raw = engine.read(path, size)
    require(len(raw) == size and sha(raw) == pin,
            f"{edition}.tar.gz는 검토한 {release.version} 설치 파일과 다릅니다.")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as package:
        for item in package:
            name = item.name.removeprefix(engine.PREFIX)
            require(item.isfile() and not item.issparse() and name and name != item.name and name not in files
                    and not name.startswith("/") and "\\" not in name and ".." not in name.split("/")
                    and PurePosixPath(name).as_posix() == name, "잘못된 설치 파일 항목입니다.")
            files[name] = package.extractfile(item).read()
    sums = "".join(sha(files[k]) + "  " + k + "\n" for k in sorted(files) if k != "SHA256SUMS")
    meta = json.loads(files["RELEASE.json"])
    index = files["source/.autograde-source-manifest.json"]
    require(files["SHA256SUMS"] == sums.encode() and meta["schema"] == "autograde.python-installation.v1"
            and meta["source_commit"] == BASE and meta["trial"] is True
            and meta["modified"] is meta["production_approved"] is False
            and meta["manifest_sha256"] == sha(index)
            and meta.get("google_client_available", False) is (edition == "google"),
            "설치본의 판 또는 배포 근거가 다릅니다.")
    manifest = json.loads(index)
    require(len(manifest) == meta["source_files"] == release.manifest_size
            and {k for k in manifest if k.startswith("release/")} == {engine.WHEEL, engine.LOCK, engine.LAB}
            and meta["wheel_sha256"] == manifest[engine.WHEEL]
            and meta["requirements_sha256"] == manifest[engine.LOCK]
            and all(sha(files["source/" + k]) == value for k, value in manifest.items()),
            "소스와 설치 목록이 일치하지 않습니다.")
    return files, {k: files["source/" + k] for k in manifest if not k.startswith("release/")}


def load_engine():
    """Reuse the immutable offline recovery engine without importing local sibling code."""
    path = Path(__file__).resolve().with_name("python_source_4930.py")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 64 << 10:
            raise ValueError("Unexpected inspection tool")
        code = stream.read((64 << 10) + 1)
    if hashlib.sha256(code).hexdigest() != ENGINE:
        raise ValueError("Unexpected inspection tool")
    engine = ModuleType("_reviewed_quiz_recovery_source")
    engine.__file__ = str(path)
    exec(compile(code, str(path), "exec"), vars(engine))
    release = engine.Edition("R10.49.46", dict(ARCHIVES), 428, "python_source_base_4946.json",
                             BASE_HASH, dict(matched=425, missing=0, modified=0))
    engine.BASE = BASE
    engine.RELEASES = {46: release}
    engine.archive = lambda path, edition, release=release: _archive(engine, path, edition, release)
    engine.baseline = lambda files, release=release: _baseline(engine, files, release)
    return engine


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if "-h" in args or "--help" in args:
        print(__doc__)
        print("python3.12 -ISB python_source_4946.py --server SERVER [--output NEW | --check COPY]")
        print("  [--repository REPO [--require-head]] [--rebuild --setuptools WHEEL --npm-cache CACHE]")
        return 0
    try:
        engine = load_engine()
    except (OSError, ValueError):
        print(json.dumps(dict(ok=False, production_approved=False,
                              error="같은 폴더에 원본 python_source_4930.py가 있는지 확인하세요."),
                         ensure_ascii=False), file=sys.stderr)
        return 1
    return engine.main(["--target", "46", *args])


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
