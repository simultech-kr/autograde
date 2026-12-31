"""Reconstruct and verify the four original offline Python evaluation snapshots.

Verification and restoration need only Git, Python and python_trial_history.py.
The original build recipes are imported solely when assembling a new bundle.
The commits are reproducible evaluation snapshots, not developer attribution.
"""
from __future__ import annotations

import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

if __package__:
    from . import python_trial_history as history
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import python_trial_history as history

COMMITS = {
    "R10.49.41": "f926081448a00f0cbda8e269d08d395d3d5870e4",
    "R10.49.42": "762da9f8e4fc905f94c7d3b5e1f068d3fd496489",
    "R10.49.43": "d636b448a5c1dd5e577e3cef0f905370b5b05377",
    "R10.49.44": "75481c712df20cd7190760e8632219058eab9404",
}
VERSIONS = tuple(COMMITS)
TREES = {
    "R10.49.41": "d6621d037e3d390797a80ccb644cdedeefdecc73",
    "R10.49.42": "4eeb2d4181f1799065dcd4670b2700547bce8c5a",
    "R10.49.43": "567627b66ee3b8357557122860a37b66acf17e41",
    "R10.49.44": "3f0eec26623f4a34b70fb864f1586490d022fc52",
}
_BUNDLE_LIMIT = 16 << 20
_SOURCE = "Autograde-Institution-Python/source/"
_MAIN = "refs/heads/main"
_require, _git = history._require, history._git


def _verify(repo, bundle):
    """Import a previously authenticated copy into a new, empty repository."""
    _git(repo, "bundle", "verify", str(bundle))
    refs = _git(repo, "bundle", "unbundle", str(bundle)).decode("ascii").splitlines()
    expected = {f"refs/tags/{version}": commit for version, commit in COMMITS.items()}
    expected.update({_MAIN: COMMITS[VERSIONS[-1]], "HEAD": COMMITS[VERSIONS[-1]]})
    _require(sorted(refs) == sorted(f"{oid} {ref}" for ref, oid in expected.items()),
             "평가판 태그 네 개와 main의 기준 커밋을 확인하세요.")
    parent = ""
    for version, commit in COMMITS.items():
        identity = history._identity(version)
        obj = (f"tree {TREES[version]}\n{parent}author {identity}\ncommitter {identity}\n\n".encode()
               + history._message(version))
        _require(_git(repo, "cat-file", "commit", commit) == obj, "평가판의 원본 커밋과 계보가 다릅니다.")
        _git(repo, "update-ref", "refs/tags/" + version, commit)
        parent = f"parent {commit}\n"
    _git(repo, "update-ref", _MAIN, expected[_MAIN])
    _require(not _git(repo, "fsck", "--strict", "--full", "--no-reflogs", "--no-progress", "--unreachable"),
             "평가판 외의 Git 개체가 있습니다.")


def _open(bundle, sha256, directory, *, bare):
    # Verify the bytes prior to invoking Git. Never reread the input by pathname.
    raw, _ = history._read(history._physical(bundle), _BUNDLE_LIMIT)
    _require(hashlib.sha256(raw).hexdigest() == sha256, "번들 SHA-256이 일치하지 않습니다.")
    copy = directory / "checked.bundle"
    copy.write_bytes(raw)
    root = history._init(directory, bare=bare)
    _verify(root, copy)
    return root


def check(bundle: Path, sha256: str) -> dict:
    with TemporaryDirectory() as temp:
        _open(bundle, sha256, Path(temp).resolve(), bare=True)
    return {"commits": COMMITS.copy(), "sha256": sha256}


def checkout(bundle: Path, sha256: str, destination: Path, revision: str = VERSIONS[-1]) -> str:
    """Create a clean checkout without a remote. Older versions have a detached HEAD."""
    _require(revision in COMMITS, "지원하지 않는 평가판입니다.")
    destination = history._new(destination)
    with TemporaryDirectory(dir=destination.parent) as temp:
        repo = _open(bundle, sha256, Path(temp), bare=False)
        if revision != VERSIONS[-1]:
            _git(repo, "update-ref", "--no-deref", "HEAD", COMMITS[revision])
        _git(repo, "read-tree", "HEAD")
        _git(repo, "checkout-index", "--all")
        _require(not _git(repo, "status", "--porcelain", "--untracked-files=all") and not _git(repo, "remote"),
                 "작업 사본의 변경 내역과 원격 연결을 확인하세요.")
        destination.mkdir(mode=0o700)
        moved = []
        try:
            for child in repo.iterdir():
                moved.append(child.rename(destination / child.name))
        except OSError:
            # Only undo items we moved. Never recursively delete an external destination.
            for child in moved:
                child.rename(repo / child.name)
            destination.rmdir()
            raise
    return COMMITS[revision]


def _common_sources(recipe, server):
    verified = {}
    for edition in ("standard", "google"):
        raw, _, _ = recipe.read_verified(server, edition)
        with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as package:
            manifest = json.load(package.extractfile(_SOURCE + ".autograde-source-manifest.json"))
            sources = {}
            for name, pin in manifest.items():
                if name.startswith("release/"):
                    continue
                history._validate_name(name)
                member = package.getmember(_SOURCE + name)
                _require(member.isfile(), "일반 소스 파일만 허용됩니다.")
                data = package.extractfile(member).read()
                _require(hashlib.sha256(data).hexdigest() == pin, "설치 파일의 공통 소스가 다릅니다.")
                sources[name] = data
            verified[edition] = sources
    _require(verified["standard"] == verified["google"], "두 판의 원본 코드가 다릅니다.")
    return verified["standard"]


def _recipe_patch(original):
    # The builder itself is not shipped in the server tarballs. Replay the sole
    # reviewed edit against the pinned prior recipe, independent of the checkout.
    marker = b'"autograde/workshops/python_cafe.json"}'
    _require(original.count(marker) == 1, "이전 실습 제작 파일의 자산 목록이 다릅니다.")
    return original.replace(marker, marker[:-1] + b',\n        "autograde/workshops/python_score_catalog.json"}')


def _advance(root, recipe, server, allowed, *, extra=None):
    files = _common_sources(recipe, server)
    changes = {key: raw for key, raw in files.items()
               if not (root / key).exists() or (root / key).read_bytes() != raw}
    if extra:
        changes[extra] = _recipe_patch((root / extra).read_bytes())
    _require(set(changes) == allowed, "검토된 변경 파일의 범위가 다릅니다.")
    # This routine also verifies the SHA-256 of the complete approved patch set.
    from_recipe = recipe.previous if extra else recipe
    commit = from_recipe._commit(root, changes, recipe.VERSION, recipe.PARENT, recipe.INPUTS)
    _require(commit == COMMITS[recipe.VERSION], "검토한 평가판과 소스 커밋이 다릅니다.")
    _git(root, "update-ref", "refs/tags/" + recipe.VERSION, commit)


def build(vault: Path, issued43: Path, issued44: Path, output: Path) -> dict:
    """Build from only the pinned 41–42 private vault and the four issued installers."""
    if __package__:
        from . import build_score_catalog_institution as quiz
    else:
        import build_score_catalog_institution as quiz

    previous = quiz.previous
    output = history._new(output)
    with TemporaryDirectory(dir=output.parent) as temp:
        repo = previous._checkout(vault, Path(temp))
        _advance(repo, previous, issued43, {"src/autograde/" + key for key in previous.CHANGES})
        _advance(repo, quiz, issued44, quiz.CHANGES, extra=quiz.RECIPE)
        bundle = Path(temp) / "source.bundle"
        _git(repo, "bundle", "create", "--version=2", str(bundle), _MAIN,
             *("refs/tags/" + version for version in VERSIONS), "HEAD")
        bundle.chmod(0o600)
        raw, _ = history._read(bundle, _BUNDLE_LIMIT)
        result = check(bundle, hashlib.sha256(raw).hexdigest())
        os.link(bundle, output)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="operation", required=True)
    make = commands.add_parser("build", allow_abbrev=False)
    for key in ("vault", "issued43", "issued44", "output"):
        make.add_argument("--" + key, type=Path, required=True)
    for operation in ("check", "checkout"):
        mode = commands.add_parser(operation, allow_abbrev=False)
        mode.add_argument("--bundle", type=Path, required=True)
        mode.add_argument("--sha256", required=True)
        if operation == "checkout":
            mode.add_argument("--destination", type=Path, required=True)
            mode.add_argument("--revision", choices=VERSIONS, default=VERSIONS[-1])
    args = parser.parse_args(argv)
    try:
        if args.operation == "build":
            result = build(args.vault, args.issued43, args.issued44, args.output)
        elif args.operation == "checkout":
            commit = checkout(args.bundle, args.sha256, args.destination, args.revision)
            result = {"commit": commit, "revision": args.revision}
        else:
            result = check(args.bundle, args.sha256)
        print(json.dumps(result, sort_keys=True))
    except (OSError, KeyError, ValueError, BadZipFile, tarfile.TarError) as exc:
        parser.exit(1, f"평가판 이력 대조 실패 · {exc}\n")


if __name__ == "__main__":
    os.umask(0o077)
    main()
