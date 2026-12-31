"""Recover and compare the reviewed R10.49.30, .32, .40 or .41 classroom sources offline.

No archive code runs during inspection. --rebuild explicitly opts into running
the reviewed build inputs and the host's Python 3.12 / uv / Node / npm tools.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from typing import NamedTuple

VERSION = "R10.49.30"
PREFIX = "Autograde-Institution-Python/"
BASE = "2eae2a11538e3b52bb27effd920afe9a73af01c3"
BASE_HASH = "ea94e158e6088fc3bbb835a586d7d01295ab0c9fce345113727caf55a71b5e9a"
APPROVED = {
    "standard": (9918794, "b5e593c91d5c6841294f98f8623cdc800d91b03b9deb4845ee97246ed63e124a"),
    "google": (9932331, "fc0d82aa61c91c53bd19684c5607975667d5ba76c040ef118b2a7dc105d911ae"),
}
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
LOCK = "release/server-requirements.txt"
LAB = "release/Autograde-Python-Lab.zip"
SETUP = "setuptools-84.2.1-py3-none-any.whl"
SETUP_HASH = "ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2"


class Edition(NamedTuple):
    version: str
    archives: dict
    manifest_size: int
    baseline: str
    baseline_sha256: str
    counts: dict


ORIGINAL = Edition(VERSION, APPROVED, 414, "python_source_base_4930.json", BASE_HASH,
                   dict(matched=237, missing=36, modified=138))
COACHING = Edition("R10.49.32", {
    "standard": (9932127, "40285f928d02b6c24572b6e6d729290734903171d36cf5c8759a3e4a9326a2ab"),
    "google": (9944556, "563e7ab99547f68d9a57d9320a06da6ade25074a849f60af1298ac585d29d5da"),
}, 416, "python_source_base_4932.json", "085eed96430299531e999429d0bf8cf51ad12ff43957aec6061f580f9ead2e92",
    dict(matched=237, missing=38, modified=138))
# Recovery must work on a machine without the source tree. The delivery tests
# check these standalone pins against the institutional release policy.
TRANSFER = Edition("R10.49.40", {
    "standard": (10037149, "8efc0e02fbcc7f8d2e6ec9d1af6ab379ec689264e88e726f82e41d36be6ff8a8"),
    "google": (10052034, "4ad6b8227f8d76885852866edc0f2bdce85e190f781d2b0e92c8ce8c0b1e636b"),
}, 425, "python_source_base_4940.json", "40759895c83846e342ff85181dbbc8d5796b606841160c6c65fd1e531e0171ce",
    dict(matched=224, missing=47, modified=151))
# All .41 changes were already missing from, or different in, the same Git
# baseline. Only the Git comparison list is reused. Each installer must
# match its own edition and patch before any archive content can be read.
PRACTICE = Edition("R10.49.41", {
    "standard": (10043463, "a0891d7c70b3b85a37158f2669fb0ec3394767e60473f670b08ffc9e6f8dc741"),
    "google": (10057835, "2305542b007fe8364c4b3e7f84928964204ac44833d0916096bd7c5b32f11e68"),
}, 425, TRANSFER.baseline, TRANSFER.baseline_sha256, dict(matched=224, missing=47, modified=151))
RELEASES = {30: ORIGINAL, 32: COACHING, 40: TRANSFER, 41: PRACTICE}


class Stop(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Stop(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    # Git object IDs are used solely to compare against the historical Git tree.
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest()


def encoded(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def read(path, limit):
    path = path.absolute()
    require(path.resolve(strict=True) == path and path.is_file(), "링크가 아닌 일반 파일이 필요합니다.")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        before = os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit,
                "파일 종류, 연결 수 또는 크기가 다릅니다.")
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        require(len(data) == before.st_size == after.st_size and before.st_mtime_ns == after.st_mtime_ns,
                "검사 중에 파일이 바뀌었습니다.")
        return data


def archive(path, edition, release=ORIGINAL):
    size, pin = release.archives[edition]
    raw = read(path, size)
    require(len(raw) == size and sha(raw) == pin,
            f"{edition}.tar.gz는 검토한 {release.version} 설치 파일과 다릅니다.")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as package:
        for item in package:
            name = item.name.removeprefix(PREFIX)
            require(item.isfile() and name != item.name and name and name not in files
                    and not name.startswith("/") and "\\" not in name and ".." not in name.split("/")
                    and PurePosixPath(name).as_posix() == name, "잘못된 설치 파일 항목입니다.")
            files[name] = package.extractfile(item).read()
    sums = "".join(sha(files[k]) + "  " + k + "\n" for k in sorted(files) if k != "SHA256SUMS")
    metadata = json.loads(files["RELEASE.json"])
    index = files["source/.autograde-source-manifest.json"]
    require(files["SHA256SUMS"] == sums.encode() and metadata["source_commit"] == BASE
            and metadata["trial"] is metadata["modified"] is True and metadata["production_approved"] is False
            and metadata["manifest_sha256"] == sha(index)
            and metadata.get("google_client_available", False) is (edition == "google"),
            "설치본의 판 또는 배포 근거가 다릅니다.")
    manifest = json.loads(index)
    require(len(manifest) == metadata["source_files"] == release.manifest_size and
            {k for k in manifest if k.startswith("release/")} == {WHEEL, LOCK, LAB}
            and all(sha(files["source/" + k]) == pin for k, pin in manifest.items()),
            "소스와 설치 목록이 일치하지 않습니다.")
    return files, {k: files["source/" + k] for k in manifest if not k.startswith("release/")}


def reviewed_sources(folder, release=ORIGINAL):
    kits = {}
    source = None
    for edition in release.archives:
        kit, files = archive(folder / (edition + ".tar.gz"), edition, release)
        require(source is None or source == files, "두 판의 공통 원본이 일치하지 않습니다.")
        source, kits[edition] = files, kit
    for key in (WHEEL, LAB):
        require(kits["standard"]["source/" + key] == kits["google"]["source/" + key],
                "두 판의 서버 wheel 또는 실습 원본이 다릅니다.")
    return source, kits


def baseline(files, release=ORIGINAL):
    raw = read(Path(__file__).resolve().with_name(release.baseline), 32 << 10)
    require(sha(raw) == release.baseline_sha256, "기준 커밋 목록의 지문이 다릅니다.")
    data = json.loads(raw)
    changed = data["different_git_blobs"]
    require(data["source_commit"] == BASE and changed.keys() <= files.keys(), "기준 커밋을 확인하세요.")
    return {name: changed.get(name, git_blob(raw)) for name, raw in files.items()}


def git_tree(repo, files, release=ORIGINAL):
    """Read only committed Git object IDs, never the index, local files or remote."""
    repo = repo.absolute()
    require(repo.resolve(strict=True) == repo and (repo / ".git").exists(), "Git 저장소 루트를 지정하세요.")
    env = dict(PATH=os.environ.get("PATH", os.defpath), GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_ALLOW_PROTOCOL="")

    def git(*args):
        return execute(["git", *args], repo, env, "Git HEAD 조회", timeout=20)

    commit = git("rev-parse", "--verify", "HEAD^{commit}").strip().decode("ascii")
    require(re.fullmatch("[0-9a-f]{40}", commit), "기준 저장소와 같은 Git 개체 형식이 필요합니다.")
    tree = {}
    for line in git("ls-tree", "-rz", commit, "--", *sorted(files)).rstrip(b"\0").split(b"\0"):
        if not line:
            continue
        info, name = line.split(b"\t", 1)
        mode, kind, oid = info.split()
        if mode in (b"100644", b"100755") and kind == b"blob":
            tree[os.fsdecode(name)] = oid.decode("ascii")
    require(git("rev-parse", "HEAD").strip() == commit.encode(), "검사 중에 HEAD가 바뀌었습니다.")
    scoped = {name: tree.get(name) for name in files}
    if commit == BASE:
        require(scoped == baseline(files, release), "기준 커밋의 실제 Git 파일 목록과 다릅니다.")
    return commit, scoped


def compare(source, tree, commit):
    delta = {}
    counts = dict(missing=0, modified=0, matched=0)
    for name, data in sorted(source.items()):
        before = tree.get(name)
        expected = git_blob(data)
        state = "missing" if before is None else "matched" if before == expected else "modified"
        counts[state] += 1
        if state != "matched":
            delta[name] = dict(state=state, git_blob=before, released_git_blob=expected, sha256=sha(data))
    return dict(commit=commit, counts=counts, all_release_inputs_match=not delta, differences=delta)


def restored_files(source, kits, release=ORIGINAL):
    comparison = compare(source, baseline(source, release), BASE)
    require(comparison["counts"] == release.counts,
            "기준 커밋과 설치본 사이의 예상 차이가 바뀌었습니다.")
    files = {"source/" + k: raw for k, raw in source.items()}
    reference = {e: {k: sha(kit["source/" + k]) for k in (WHEEL, LOCK, LAB)} for e, kit in kits.items()}
    files["inventory.json"] = encoded(dict(release=release.version, source_files=len(source), production_approved=False,
                                           trial=True, original_archives={k: v[1] for k, v in release.archives.items()},
                                           release_assets=reference, base=comparison))
    files["SHA256SUMS"] = "".join(sha(files[k]) + "  " + k + "\n" for k in sorted(files)).encode()
    return files


def write_new(dest, files):
    dest = dest.absolute()
    require(dest.resolve() == dest and not os.path.lexists(dest), "원본을 덮어쓰지 않습니다. 새 폴더를 지정하세요.")
    dest.mkdir(mode=0o700)
    for name, content in sorted(files.items()):
        require(not PurePosixPath(name).is_absolute() and ".." not in name.split("/")
                and PurePosixPath(name).as_posix() == name, "잘못된 복원 항목입니다.")
        target = dest / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(target.parent.resolve(strict=True) == target.parent, "복원 경로가 변경되었습니다.")
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
        with os.fdopen(os.open(target, flags, 0o600), "wb") as stream:
            stream.write(content)


def check_directory(dest, files):
    dest = dest.absolute()
    require(dest.resolve(strict=True) == dest and dest.is_dir(), "복원한 폴더를 지정하세요.")
    pending = set(files)
    directories = {p.as_posix() for k in files for p in PurePosixPath(k).parents}
    todo = [dest]
    while todo:
        directory = todo.pop()
        require(directory.resolve(strict=True) == directory, "복원 경로가 변경되었습니다.")
        for path in directory.iterdir():
            name = path.relative_to(dest).as_posix()
            mode = path.lstat().st_mode
            if stat.S_ISDIR(mode):
                require(name in directories, "알 수 없는 폴더가 있습니다.")
                todo.append(path)
            else:
                require(stat.S_ISREG(mode) and name in pending, "추가 파일이나 링크가 있습니다.")
                require(read(path, len(files[name])) == files[name], f"원본과 다릅니다. {name}")
                pending.remove(name)
    require(not pending, "복원 파일이 누락됐습니다.")


def execute(cmd, cwd, env, label, timeout=300):
    try:
        proc = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=timeout, check=True)
    except (OSError, subprocess.SubprocessError):
        raise Stop(f"{label} 실패. 도구 버전과 오프라인 준비 파일을 확인하세요.") from None
    return proc.stdout


def rebuilt_hash(kit, source, wheel, requirements):
    """Repeat the release packaging order without carrying a customer tree into the payload."""
    files = dict(kit)
    for name, data in source.items():
        files["source/" + name] = data
    files["source/" + WHEEL] = wheel
    files["source/" + LOCK] = requirements
    blob = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=blob, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for name, payload in sorted(files.items()):
                item = tarfile.TarInfo(PREFIX + name)
                item.size = len(payload)
                item.mode = 0o700 if name.endswith(".sh") else 0o600
                tar.addfile(item, io.BytesIO(payload))
    return sha(blob.getvalue())


def rebuild_python(source, kits, stage, setup, env, release=ORIGINAL):
    uv = shutil.which("uv")
    require(uv, "uv 0.10.9가 필요합니다.")
    version = execute([uv, "--version"], stage, env, "uv 버전 확인")
    require(version.split()[:2] == [b"uv", b"0.10.9"], "uv 0.10.9가 필요합니다.")
    data = read(setup, 1 << 20)
    require(sha(data) == SETUP_HASH, "검토한 setuptools 84.2.1 wheel을 지정하세요.")
    write_new(stage / "tools", {SETUP: data})
    (stage / "constraints.txt").write_text(f"setuptools==84.2.1 --hash=sha256:{SETUP_HASH}\n", encoding="ascii")
    src = stage / "server"
    write_new(src, source)
    flags = ["--offline", "--no-cache", "--no-config", "--no-python-downloads", "--python", sys.executable]
    execute([uv, "build", *flags, "--wheel", "--out-dir", "../wheels", "--no-index",
             "--find-links", "../tools", "--build-constraints", "../constraints.txt", "--require-hashes"],
            src, env, "Python 서버 wheel 빌드")
    wheel = read(stage / "wheels" / Path(WHEEL).name, 8 << 20)
    results = {}
    for edition, kit in kits.items():
        lock = execute([uv, "export", *flags, "--locked", "--extra", "server",
                        *(["--extra", "google"] if edition == "google" else []),
                        "--no-dev", "--no-emit-project", "--no-header"], src, env, "설치 의존성 재생성")
        require(wheel == kit["source/" + WHEEL] and lock == kit["source/" + LOCK],
                f"{edition} 서버 wheel 또는 설치 의존성이 다릅니다.")
        digest = rebuilt_hash(kit, source, wheel, lock)
        require(digest == release.archives[edition][1], f"{edition} 설치본 재조립 결과가 다릅니다.")
        results[edition] = digest
    return dict(wheel_sha256=sha(wheel), rebuilt_archives=results)


def prepare_npm(cache, work, package_lock):
    """Copy only the exact tarballs referenced by the web lock, without cache metadata."""
    cache = cache.absolute()
    dest = work / "npm"
    count = 0
    for entry in json.loads(package_lock)["packages"].values():
        integrity = entry.get("integrity", "")
        if not integrity.startswith("sha512-"):
            continue
        pin = base64.b64decode(integrity[7:], validate=True).hex()
        key = Path("_cacache/content-v2/sha512") / pin[:2] / pin[2:4] / pin[4:]
        original = cache / key
        if not os.path.lexists(original) or (dest / key).exists():
            continue  # Optional per-platform dependencies may be absent.
        raw = read(original, 80 << 20)
        require(hashlib.sha512(raw).hexdigest() == pin, "npm 오프라인 캐시 파일의 지문이 다릅니다.")
        (dest / key).parent.mkdir(parents=True, exist_ok=True)
        with (dest / key).open("xb") as out:
            out.write(raw)
        count += 1
    require(count > 0, "설치 대상 장비용으로 준비한 npm 캐시가 필요합니다.")
    return dest


def rebuild_web(source, stage, cache, env):
    node, npm = shutil.which("node"), shutil.which("npm")
    require(node and npm, "Node.js와 npm이 필요합니다.")
    sandbox = stage / "portal"
    write_new(sandbox, source)
    web = sandbox / "web"
    tool = sandbox / "scripts/next_semver_rebuild.py"
    candidate = sandbox / "scripts/deploy/web_vendor"
    npm_cache = prepare_npm(cache, stage, source["web/package-lock.json"])
    env = dict(env, PATH=str(Path(node).absolute().parent) + os.pathsep + os.defpath,
               NODE_ENV="production", NEXT_TELEMETRY_DISABLED="1", npm_config_cache=str(npm_cache),
               npm_config_offline="true", npm_config_fund="false", npm_config_audit="false",
               npm_config_update_notifier="false", npm_config_userconfig=os.devnull)
    version = execute([node, "--version"], web, env, "Node.js 버전 확인").decode("ascii").strip()
    match = re.fullmatch(r"v(24|26)\.(\d+)\.\d+", version)
    require(match and (match[1] == "26" or int(match[2]) >= 15), "Node.js 24.15 이상 24.x 또는 26.x가 필요합니다.")
    execute([npm, "ci", "--offline", "--include=dev", "--ignore-scripts"], web, env, "npm 의존성 설치")
    execute([node, "-e", "require('@next/swc-'+process.platform+'-'+process.arch+(process.platform==='linux'?'-gnu':''));require('sharp')"],
            web, env, "네이티브 SWC 및 Sharp 로드")
    for mode in ("apply", "verify"):
        execute([sys.executable, "-IB", tool, mode, "--web", web, "--candidate", candidate],
                sandbox, env, "Next.js 내장 semver " + mode)
        if mode == "apply":
            execute([npm, "run", "build"], web, env, "Next.js 오프라인 빌드", 600)
    manifest = json.loads(read(web / ".next/server/app-paths-manifest.json", 1 << 20))
    require("/page" in manifest and "/student/page" in manifest, "필수 교수자·학생 경로가 누락됐습니다.")
    return dict(node=version, next_built=True, semver_verified=True, app_paths=len(manifest),
                generated_assets_byte_compared=False)


def rebuild(source, kits, setup, cache, release=ORIGINAL):
    require(sys.version_info[:2] == (3, 12), "Python 3.12가 필요합니다.")
    with TemporaryDirectory(prefix="ag-source-") as temp:
        stage = Path(temp).resolve()
        home, tmp = stage / "home", stage / "tmp"
        home.mkdir()
        tmp.mkdir()
        env = dict(PATH=os.defpath, HOME=str(home), XDG_CACHE_HOME=str(home), XDG_CONFIG_HOME=str(home),
                   TMPDIR=str(tmp), TEMP=str(tmp), TMP=str(tmp), PYTHONNOUSERSITE="1", PYTHONUTF8="1",
                   SOURCE_DATE_EPOCH="946684800")
        python = rebuild_python(source, kits, stage, setup, env, release)
        return dict(python=python, web=rebuild_web(source, stage, cache, env))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    version = parser.add_mutually_exclusive_group()
    version.add_argument("--target", type=int, choices=sorted(RELEASES),
                         help="검사할 버전의 끝 번호. R10.49.41은 --target 41을 지정하세요. 기본값은 30입니다.")
    version.add_argument("--coaching", action="store_true", help="--target 32와 같습니다.")
    parser.add_argument("--server", required=True, type=Path, help="standard.tar.gz와 google.tar.gz가 있는 폴더")
    parser.add_argument("--repository", type=Path, help="Git HEAD의 추적 파일과 추가 대조")
    parser.add_argument("--require-head", action="store_true", help="HEAD의 대상 입력이 모두 일치해야 진행")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, help="원본만 복원할 새 폴더")
    mode.add_argument("--check", type=Path, help="기존 복원 폴더의 모든 파일 검사")
    parser.add_argument("--rebuild", action="store_true", help="격리된 임시 폴더에서 Python·웹 오프라인 빌드")
    parser.add_argument("--setuptools", type=Path, help="검증한 setuptools wheel")
    parser.add_argument("--npm-cache", type=Path, help="오프라인 설치용 npm 캐시")
    args = parser.parse_args(argv)
    if args.require_head and args.repository is None:
        parser.error("--require-head에는 --repository가 필요합니다.")
    if args.rebuild != bool(args.setuptools) or args.rebuild != bool(args.npm_cache):
        parser.error("--rebuild, --setuptools, --npm-cache를 함께 지정하세요.")
    try:
        require(sys.platform in ("linux", "darwin"), "Ubuntu 또는 macOS를 사용하세요.")
        release = COACHING if args.coaching else RELEASES[args.target or 30]
        source, kits = reviewed_sources(args.server, release)
        files = restored_files(source, kits, release)
        result = dict(ok=True, version=release.version, production_approved=False, trial=True,
                      source_files=len(source), base_commit=BASE,
                      base_comparison=json.loads(files["inventory.json"])["base"]["counts"],
                      inventory_sha256=sha(files["inventory.json"]), restored_files_checked=False,
                      build=None)
        if args.repository is not None:
            commit, tree = git_tree(args.repository, source, release)
            data = compare(source, tree, commit)
            result["head_comparison"] = {k: v for k, v in data.items() if k != "differences"}
            if args.require_head and not data["all_release_inputs_match"]:
                result.update(ok=False, error="Git HEAD의 입력이 설치본과 다릅니다. 복원·빌드를 실행하지 않았습니다.")
                print(json.dumps(result, sort_keys=True, ensure_ascii=False), file=sys.stderr)
                return 1
        if args.check:
            check_directory(args.check, files)
            result["restored_files_checked"] = True
        if args.rebuild:
            result["build"] = rebuild(source, kits, args.setuptools, args.npm_cache, release)
        if args.output:
            write_new(args.output, files)
            check_directory(args.output, files)
            result["restored_files_checked"] = True
        print(json.dumps(result, sort_keys=True, ensure_ascii=False))
        return 0
    except (OSError, UnicodeError, ValueError, KeyError, tarfile.TarError, RuntimeError) as exc:
        message = str(exc) if isinstance(exc, Stop) else "복원 경로, 파일과 도구 버전을 확인하세요."
        print(json.dumps(dict(ok=False, production_approved=False, error=message), ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
