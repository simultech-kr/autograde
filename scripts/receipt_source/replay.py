"""Rebuild and compare both server editions in an empty checkout, entirely offline."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from zipfile import BadZipFile, ZipFile

from scripts.maintenance import qa_run
from scripts.receipt_source import repository as repo

digest, require = repo.digest, repo.require
UPDATE = "fb00ce12fae5086ccba31ccf1ebded7be6bb28facdcba2aa04fa37f4e675668a"
ORIGINALS = {
    "standard": "99161842715997c323541643481bd20b2c91b84de30e67858b662f74ef2ca11c",
    "google": "11e4937313d23b19ada9677b3142452a08a036ad5427dd6cd59df413f9e53dcb",
}
SETUPTOOLS = "setuptools-84.2.1-py3-none-any.whl"
TOOL_PIN = "ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2"
LAB = "source/release/Autograde-Python-Lab.zip"
WHEEL = "source/release/school_autograde-0.1.0-py3-none-any.whl"
MANIFEST = "source/.autograde-source-manifest.json"
PREFIX = "Autograde-Institution-Python/"


def read_server(data):
    """Read a bounded set of regular files as bytes. Never unpack a release into the new tree."""
    files = {}
    total = 0
    with tarfile.open(fileobj=BytesIO(data), mode="r|gz") as archive:
        for item in archive:
            name = item.name.removeprefix(PREFIX)
            repo.history._validate_name(name)
            total += item.size
            require(name != item.name and item.type == tarfile.REGTYPE and name not in files and
                    not item.linkname and not item.pax_headers and not item.sparse and
                    item.mode == (0o700 if name.endswith(".sh") else 0o600) and
                    item.uid == item.gid == item.mtime == 0 and not item.uname and not item.gname
                    and len(files) < 500 and 0 <= item.size <= 8 << 20 and total <= 24 << 20,
                    "서버 파일 목록 또는 권한을 확인하세요.")
            files[name] = archive.extractfile(item).read()
    sums = files.pop("SHA256SUMS", None)
    require(sums is not None and sums == "".join(
        f"{digest(files[name])}  {name}\n" for name in sorted(files)).encode(), "서버 파일 지문이 다릅니다.")
    return files


def originals(update):
    data = repo.pinned(update, 24 << 20, UPDATE)
    result = {}
    with ZipFile(BytesIO(data)) as package:
        for edition, pin in ORIGINALS.items():
            original = package.read(f"server/{edition}.tar.gz")
            require(digest(original) == pin, "배포한 서버 원본을 확인하세요.")
            result[edition] = read_server(original)
    require(result["standard"][LAB] == result["google"][LAB], "실습 자료가 다릅니다.")
    return result


def compare(edition, original, rebuilt):
    actual = read_server(rebuilt)
    metadata = json.loads(original["RELEASE.json"])
    require(metadata["modified"] is True and metadata["production_approved"] is False
            and metadata["trial"] is True and metadata.get("google_client_available", False) is (edition == "google")
            and metadata["source_files"] == 447 and len(original) == (460 if edition == "google" else 459),
            "배포 원본의 시험 범위를 확인하세요.")
    expected = dict(metadata, source_commit=repo.REFERENCE["commit"], modified=False)
    record = (json.dumps(expected, indent=2, ensure_ascii=False) + "\n").encode()
    require(actual == dict(original, **{"RELEASE.json": record}),
            "허용된 두 출처 필드 외에도 서버 파일에 차이가 있습니다.")
    manifest = json.loads(actual[MANIFEST])
    require(len(manifest) == 447 and all(digest(actual["source/" + k]) == pin for k, pin in manifest.items())
            and digest(actual[MANIFEST]) == expected["manifest_sha256"]
            and digest(actual[WHEEL]) == expected["wheel_sha256"], "빌드한 파일의 지문을 다시 확인하세요.")
    return dict(edition=edition, original_sha256=ORIGINALS[edition], rebuilt_sha256=digest(rebuilt),
                original_commit=metadata["source_commit"], source_commit=expected["source_commit"],
                unchanged_files=len(actual) - 1, source_files=len(manifest),
                wheel_sha256=expected["wheel_sha256"], manifest_sha256=expected["manifest_sha256"],
                requirements_sha256=expected["requirements_sha256"], clean=True, trial=True,
                production_approved=False, differing_files=["RELEASE.json", "SHA256SUMS"])


def rebuild(root, work, listing, original, edition):
    argv = [sys.executable, "-ISB", "scripts/build_python_institution.py", "--trial",
            "--python-lab", str(work / "lab.zip"), "--build-tools", str(work),
            "--output", str(work / f"{edition}.tar.gz")]
    if edition == "google":
        argv.append("--with-google")
    env = dict(PATH=os.environ.get("PATH", os.defpath), HOME=str(work), TMPDIR=str(work),
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="", GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0")
    repo.verify_tree(root, listing)
    with (work / f"{edition}.log").open("xb") as log:
        subprocess.run(argv, cwd=root, env=env, check=True, stdin=subprocess.DEVNULL,
                       stdout=log, stderr=subprocess.STDOUT, timeout=300)
    repo.verify_tree(root, listing)
    data = repo.history._read(work / f"{edition}.tar.gz", 16 << 20)[0]
    return compare(edition, original, data)


def run(bundle, listing, update, tools, output):
    repo.entries(listing)
    for source in (bundle, update, tools):
        repo.history._physical(source)
    require(tools.is_dir() and not output.is_relative_to(tools), "검사 폴더는 빌드 도구 경로 밖에 두세요.")
    issued = originals(update)
    wheel = repo.pinned(tools / SETUPTOOLS, 1 << 20, TOOL_PIN)
    with qa_run.attempt(output, bundle.parent) as (work, report):
        root = repo.restore(bundle, listing, work, repo.REFERENCE)
        (work / "lab.zip").write_bytes(issued["standard"][LAB])
        (work / SETUPTOOLS).write_bytes(wheel)
        receipts = {}
        for ed in ORIGINALS:
            print(f"{ed} · 새 Git 작업 폴더에서 빌드 및 원본 대조", file=sys.stderr, flush=True)
            receipts[ed] = rebuild(root, work, listing, issued[ed], ed)
        size = sum(p.stat().st_size for p in work.rglob("*") if p.is_file() and not p.is_symlink())
        report.update(release=repo.RELEASE, passed=True, production_approved=False, signed=False,
                      update_sha256=UPDATE, source=repo.REFERENCE, source_files=457,
                      source_listing_sha256=repo.LIST_PIN, editions=receipts, temporary_file_bytes=size)
    return output / "summary.json"


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("bundle", "update", "build-tools", "output"):
        cli.add_argument("--" + name, required=True, type=Path)
    args = cli.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode and os.name == "posix"
            and os.geteuid() == os.getuid() != 0):
        cli.error("일반 계정에서 python3.12 -ISB로 실행하세요.")
    os.umask(0o077)
    try:
        with ZipFile(sys.argv[0]) as tool:
            listing = tool.read(repo.LIST)
        path = run(args.bundle.absolute(), listing, args.update.absolute(),
                   args.build_tools.absolute(), args.output.absolute())
    except (OSError, ValueError, KeyError, RuntimeError, BadZipFile, tarfile.TarError,
            subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        cli.exit(1, f"검사 중단 · {reason} · 생성된 시험 폴더를 보존합니다.\n")
    print(path)


if __name__ == "__main__":
    main()
