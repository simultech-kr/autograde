"""Internal recovery entry point. Authenticate the whole delivery before running it."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory

INDEX_PIN = "@PIN_FROM_VENDOR_BUILD@"
VERSION = "R10.49.44"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def pinned(path, digest, limit=16 << 20):
    path = path.absolute()
    check(path.resolve(strict=True) == path and path.is_file(), f"일반 파일이 필요합니다. {path.name}")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit,
              f"파일의 종류, 크기 또는 링크 수를 확인하세요. {path.name}")
        data = stream.read(limit + 1)
    check(len(data) == info.st_size and hashlib.sha256(data).hexdigest() == digest,
          f"SHA-256이 일치하지 않습니다. {path.name}")
    return data


def stage(root, into):
    raw = pinned(root / "CONTENTS.json", INDEX_PIN, 32 << 10)
    index = json.loads(raw)
    check(index["version"] == VERSION and index["trial"] is True and index["production_approved"] is False,
          "복구할 평가판 정보를 확인하세요.")
    into.mkdir()
    (into / "CONTENTS.json").write_bytes(raw)
    for name, digest in index["files"].items():
        check(not Path(name).is_absolute() and ".." not in Path(name).parts, "제작 원본 경로가 잘못됐습니다.")
        data = pinned(root / name, digest)
        path = into / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    return index


def compare(folder, products):
    for name, digest in products.items():
        pinned(folder / name, digest, 64 << 20)
    return products


def environment(work):
    home, tmp = work / "home", work / "tmp"
    home.mkdir()
    tmp.mkdir()
    return dict(PATH=os.environ.get("PATH", os.defpath), HOME=str(home),
                TMPDIR=str(tmp), TMP=str(tmp), TEMP=str(tmp),
                XDG_CONFIG_HOME=str(home), XDG_CACHE_HOME=str(home),
                GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="",
                GIT_ATTR_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
                PYTHONUTF8="1", PYTHONNOUSERSITE="1", SOURCE_DATE_EPOCH="946684800",
                UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never", PIP_NO_INDEX="1", NEXT_TELEMETRY_DISABLED="1")


def publish(ready, dest):
    moved = []
    dest.mkdir(mode=0o700)
    try:
        for child in sorted(ready.iterdir()):
            moved.append(child.rename(dest / child.name))
    except OSError:
        for child in moved:
            child.rename(ready / child.name)
        dest.rmdir()
        raise


def absolute(path):
    # Preserve ordinary sibling paths such as ../rebuilt without following a
    # directory link, including a link immediately preceding a ".." segment.
    raw = path.absolute()
    for parent in raw.parents:
        check(parent.resolve(strict=True) == Path(os.path.abspath(parent)),
              "링크를 통하지 않는 폴더 경로를 지정하세요.")
    return Path(os.path.abspath(raw))


def run(args, root):
    action = "checkout" if args.checkout else "rebuild" if args.rebuild else "compare" if args.compare else "check"
    check(sys.version_info[:2] == (3, 12), "Python 3.12로 실행하세요.")
    check(args.rebuild or not (args.npm_cache or args.wheelhouse), "설치·웹 검사는 --rebuild와 함께 사용하세요.")
    check(args.version == VERSION or args.checkout or args.check, "설치 자료는 R10.49.44만 재현합니다.")
    dest = args.checkout or args.rebuild
    if dest:
        dest = absolute(dest)
        check(not os.path.lexists(dest) and not dest.is_relative_to(root),
              "복구 도구 밖의 새 폴더 경로를 지정하세요. 상위 폴더는 미리 만드세요.")
    for cache in [args.wheelhouse, args.npm_cache, args.compare]:
        if cache:
            check(cache.is_dir() and cache.resolve(strict=True) == absolute(cache), "실제 폴더를 지정하세요.")
    with TemporaryDirectory(prefix="ag-recover-", dir=dest.parent if dest else None) as temp:
        work = Path(temp).resolve()
        inputs = work / "inputs"
        index = stage(root, inputs)
        check(args.version in index["versions"], "지원하지 않는 평가판입니다.")
        if args.compare:
            return dict(ok=True, action=action, trial=True, production_approved=False,
                        products=compare(absolute(args.compare), index["products"]))
        proc = subprocess.run(
            [sys.executable, "-ISB", inputs / "scripts/quiz_vendor_rebuild.py", work, action, args.version,
             absolute(args.wheelhouse) if args.wheelhouse else "", absolute(args.npm_cache) if args.npm_cache else ""],
            cwd=work, env=environment(work), capture_output=True, timeout=1500)
        if proc.returncode:
            detail = proc.stderr.decode("utf-8", "replace").strip().splitlines()
            raise ValueError("제작 검사를 완료하지 못했습니다. " + (detail[-1][:280] if detail else action))
        result = json.loads(proc.stdout)
        check(result.get("ok") is True, result.get("message", "복구 검사를 완료하지 못했습니다."))
        check(result["repository"] == index["versions"][args.version] and result["action"] == action
              and result["trial"] is True and result["production_approved"] is False, "복원한 버전이 다릅니다.")
        if args.rebuild:
            ready = work / "delivery"
            products = result["products"] = compare(ready, index["products"])
            check(result["server"]["installed_offline"] == bool(args.wheelhouse)
                  and ("web" in result) == bool(args.npm_cache), "요청한 설치 또는 웹 검사가 누락됐습니다.")
            (ready / "PROOF.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="ascii")
            (ready / "SHA256SUMS").write_text("".join(f"{pin}  {name}\n" for name, pin in products.items()),
                                              encoding="ascii")
            publish(ready, dest)
        elif args.checkout:
            publish(work / "repository", dest)
        return result


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="개발사 내부용 Python 수업 평가판 복구")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--check", action="store_true")
    actions.add_argument("--checkout", type=Path, metavar="NEW_DIRECTORY")
    actions.add_argument("--rebuild", type=Path, metavar="NEW_DIRECTORY")
    actions.add_argument("--compare", type=Path, metavar="DELIVERY")
    parser.add_argument("--version", default=VERSION)
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--npm-cache", type=Path)
    try:
        result = run(parser.parse_args(argv), Path(__file__).resolve().parent)
    except (OSError, ValueError, subprocess.SubprocessError, KeyError) as error:
        result = dict(ok=False, message=str(error))
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
