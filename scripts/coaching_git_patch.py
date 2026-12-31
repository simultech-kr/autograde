"""개발자 검토용 R10.49.32 패치를 두 설치본과 기준 Git 커밋에서 오프라인으로 만듭니다.

실제 저장소에는 패치를 적용하지 않습니다. 출력은 새 비공개 파일로만 저장하세요.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

# Python -ISB does not put the script directory on the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import python_source_4930 as receipt
finally:
    sys.path.pop(0)


def index_entries(git):
    entries = {}
    for line in git("ls-files", "--stage", "-z").split(b"\0"):
        if line:
            info, name = line.split(b"\t", 1)
            mode, oid, stage = info.split()
            receipt.require(stage == b"0", "임시 Git 인덱스에 충돌이 있습니다.")
            entries[os.fsdecode(name)] = (mode, oid)
    return entries


def checked_patch(stage, objects, source, differences):
    """Only the temporary bare repository has a writable index and object database."""
    env = dict(PATH=os.environ.get("PATH", os.defpath), LC_ALL="C", HOME=str(stage),
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="",
               GIT_TERMINAL_PROMPT="0")

    def git(*args, data=b""):
        try:
            return subprocess.run(["git", *args], input=data, cwd=stage, env=env, timeout=60,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout
        except (OSError, subprocess.SubprocessError):
            raise receipt.Stop(f"임시 Git 저장소에서 {args[0]} 작업에 실패했습니다.") from None

    git("init", "--bare", "--template=", "--object-format=sha1", ".")
    env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = str(objects)
    git("read-tree", receipt.BASE)
    expected = index_entries(git)
    updates = bytearray()
    for name, change in sorted(differences.items()):
        mode, old = expected.get(name, (b"100644", None))
        receipt.require(mode in (b"100644", b"100755") and
                        (old.decode() if old else None) == change["git_blob"], "기준 Git 항목이 다릅니다.")
        oid = git("hash-object", "-w", "--stdin", "--no-filters", data=source[name]).strip()
        receipt.require(oid == change["released_git_blob"].encode(), "설치본의 Git 개체가 다릅니다.")
        expected[name] = mode, oid
        updates.extend(mode + b" " + oid + b"\t" + os.fsencode(name) + b"\0")
    git("update-index", "-z", "--index-info", data=updates)
    patch = git("diff", "--cached", "--binary", "--full-index", "--no-renames", "--no-color",
                "--no-textconv", "--no-ext-diff", "--diff-algorithm=myers", receipt.BASE, "--")

    # Start over from the exact base. Compare the entire index, including unrelated paths and modes.
    git("read-tree", receipt.BASE)
    git("apply", "--cached", "--whitespace=nowarn", "-", data=patch)
    actual = index_entries(git)
    receipt.require(actual == expected and all(actual[k][1] == receipt.git_blob(v).encode()
                                              for k, v in source.items()), "패치 재적용 결과가 다릅니다.")
    return patch


def export(server, repository, output):
    repo = repository.absolute()
    objects = repo / ".git/objects"
    receipt.require(objects.resolve(strict=True) == objects and objects.is_dir()
                    and os.pathsep not in str(objects), "일반 Git 저장소의 루트를 지정하세요.")
    receipt.require(output.is_absolute() and output.parent.resolve(strict=True) == output.parent
                    and not os.path.lexists(output) and ".git" not in (p.lower() for p in output.parts)
                    and not output.is_relative_to(server.resolve(strict=True))
                    and (not output.is_relative_to(repo) or output.is_relative_to(repo / "build")),
                    "설치본과 작업 폴더 밖 또는 build 아래에 새 파일의 절대 경로를 지정하세요.")
    release = receipt.COACHING
    source, _ = receipt.reviewed_sources(server, release=release)
    commit, tree = receipt.git_tree(repo, source, release=release)
    receipt.require(commit == receipt.BASE, "Git HEAD가 기준 커밋과 다릅니다.")
    comparison = receipt.compare(source, tree, commit)
    receipt.require(comparison["counts"] == release.counts, "설치본과 기준 커밋의 차이가 다릅니다.")
    changes = comparison["differences"]
    with TemporaryDirectory(prefix=".ag-patch-", dir=output.parent) as temp:
        stage = Path(temp)
        patch = checked_patch(stage, objects, source, changes)
        receipt.require(receipt.git_tree(repo, source, release=release) == (commit, tree),
                        "패치 생성 중에 Git HEAD가 바뀌었습니다.")
        # Publish an already complete file atomically. link() cannot overwrite a file or symlink.
        private = stage / "review.patch"
        with os.fdopen(os.open(private, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
            stream.write(patch)
        os.link(private, output)
    return dict(ok=True, trial=True, production_approved=False, version=release.version, base_commit=commit,
                source_files=len(source), base_comparison=comparison["counts"], patch_files=len(changes),
                patch_bytes=len(patch), patch_sha256=receipt.sha(patch), verified=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        receipt.require(sys.platform in ("linux", "darwin"), "Ubuntu 또는 macOS를 사용하세요.")
        result = export(args.server, args.repository, args.output)
    except (OSError, ValueError, KeyError, tarfile.TarError, RuntimeError) as exc:
        message = str(exc) if isinstance(exc, receipt.Stop) else "입력과 출력 경로 및 Git 설치를 확인하세요."
        print(json.dumps(dict(ok=False, production_approved=False, error=message), ensure_ascii=False),
              file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
