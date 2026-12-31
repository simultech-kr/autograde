"""Prepare a fresh offline cache or check an installed .51 profile without running it."""
from argparse import ArgumentParser
from hashlib import sha256, sha512
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import shlex
import sys
import tarfile
from zipfile import BadZipFile, ZipFile

if __package__:
    from scripts.delivery_signature import verify as verifier
    from scripts.institution_receiving import receive
    from scripts.installed_portal import scan
else:
    import receive
    import scan
    import verifier

ROOT = "Autograde-Institution-Python"
RELEASE = "R10.49.51"


def read(path, limit, expected=None):
    with verifier._regular(path) as (f, size):
        if not 0 < size <= limit:
            raise ValueError(f"{path.name} 크기가 올바르지 않습니다.")
        data = f.read(size + 1)
        if len(data) != size or (expected and sha256(data).hexdigest() != expected):
            raise ValueError(f"{path.name}이 원본과 다릅니다. 해당 판의 압축 파일을 확인하세요.")
        return data


def inputs(root, pin):
    raw = read(root / "manifest.json", 1 << 20, pin)
    data = json.loads(raw)
    if data["release"] != RELEASE or data["target"] != scan.host():
        raise ValueError("운영체제와 CPU가 일치하는 설치본을 선택하세요.")
    listing = data["files"]
    names = {"prepare.py", "tool.pyz", "SHA256SUMS", "manifest.json", *listing}
    before = receive._directory(root, names)
    blobs = {name: read(root / name, spec["size"], spec["sha256"]) for name, spec in listing.items()}
    hashes = {k: v["sha256"] for k, v in listing.items()}
    hashes["manifest.json"] = pin
    hashes["prepare.py"] = sha256(read(root / "prepare.py", 32 << 10)).hexdigest()
    hashes["tool.pyz"] = sha256(read(root / "tool.pyz", 2 << 20)).hexdigest()
    sums = "".join(f"{hashes[k]}  {k}\n" for k in sorted(hashes)).encode()
    if read(root / "SHA256SUMS", 4096) != sums or before != receive._directory(root, names):
        raise ValueError("파일 목록이 다르거나 확인 중 변경되었습니다.")
    return data, blobs


def _relative(name):
    p = PurePosixPath(name)
    if p.is_absolute() or not p.parts or str(p) != name or ".." in p.parts or "\\" in name:
        raise ValueError("허용되지 않는 내부 경로입니다.")
    return p


def unpack_server(raw, stage, manifest):
    files = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        for item in archive:
            path = _relative(item.name)
            if not item.isfile() or len(path.parts) < 2 or path.parts[0] != ROOT:
                raise ValueError("서버 파일 형식이 잘못되었습니다.")
            dest = stage / path
            dest.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
            body = archive.extractfile(item).read()
            receive._write(dest, body)
            if item.name.endswith(".sh"):
                dest.chmod(0o700)
            key = str(path.relative_to(ROOT))
            files[key] = sha256(body).hexdigest()
    base = stage / ROOT
    sums = "".join(f"{files[k]}  {k}\n" for k in sorted(files) if k != "SHA256SUMS").encode()
    release = json.loads((base / "RELEASE.json").read_bytes())
    if (sums != (base / "SHA256SUMS").read_bytes() or not (base / "START-HERE.md").is_file()
            or release["production_approved"] is not False or release["trial"] is not True
            or release.get("google_client_available", False) is not (manifest["edition"] == "google")
            or release["wheel_sha256"] != manifest["wheel_sha256"]):
        raise ValueError("서버 종류와 내부 파일을 점검하세요.")


def unpack_cache(raw, stage, rows):
    members = {r["member"]: r for r in rows}
    with ZipFile(BytesIO(raw)) as z:
        if len(members) != len(rows) or sorted(z.namelist()) != sorted(members):
            raise ValueError("설치 패키지 목록이 다릅니다.")
        for name, item in members.items():
            rel = _relative(name)
            body = z.read(name)
            if sha256(body).hexdigest() != item["sha256"]:
                raise ValueError("설치 패키지의 지문이 다릅니다.")
            if item["kind"] == "npm":
                key = sha512(body).hexdigest()
                if key != item["sha512"]:
                    raise ValueError("웹 패키지가 잠금 목록과 다릅니다.")
                rel = Path("npm/_cacache/content-v2/sha512") / key[:2] / key[2:4] / key[4:]
            elif item["kind"] != "wheel" or len(rel.parts) != 2 or rel.parts[0] != "wheels":
                raise ValueError("Python 패키지 경로가 잘못되었습니다.")
            dest = stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            receive._write(dest, body)


def environment(output):
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in str(output)):
        raise ValueError("줄바꿈이나 제어 문자가 없는 경로를 선택하세요.")
    options = dict(PIP_CONFIG_FILE=os.devnull, PIP_FIND_LINKS=(output / "wheels").as_uri(),
                   PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1",
                   npm_config_cache=str(output / "npm"), npm_config_offline="true",
                   npm_config_audit="false", npm_config_fund="false", npm_config_prefer_online="false",
                   npm_config_update_notifier="false", npm_config_userconfig=os.devnull,
                   NEXT_TELEMETRY_DISABLED="1")
    lines = ["# Autograde · 이 설치 세션에서만 사용합니다.", "unset PIP_TARGET PIP_PREFIX PIP_USER",
             "unset npm_config_omit NPM_CONFIG_OMIT NPM_CONFIG_OFFLINE NPM_CONFIG_CACHE"]
    lines.extend(f"export {key}={shlex.quote(value)}" for key, value in options.items())
    return ("\n".join(lines) + "\n").encode("utf-8")


def prepare(root, output, data, blobs):
    # Allow ../class-kit without resolving a symlink through '..'.
    if any(p.is_symlink() for p in (output, *output.absolute().parents)):
        raise ValueError("연결 경로가 없는 새 폴더를 선택하세요.")
    output = Path(os.path.abspath(output))
    script = environment(output)
    with receive.destination(output, root) as stage:
        unpack_server(blobs["server.tar.gz"], stage, data)
        unpack_cache(blobs["packages.zip"], stage, data["packages"])
        receive._write(stage / "offline.sh", script)
        receive._write(stage / "review.json", blobs["review.json"])
        receive._write(stage / "NOTICES.txt", blobs["NOTICES.txt"])


def inspect(path, reference, data):
    rows = json.loads(reference)
    results, extra, absent = scan.compare(path, rows)
    failures = [row for row in results if row["failed"]]
    ok = bool(rows) and not failures and not any(extra.values()) and not absent
    return dict(ok=ok, release=RELEASE, edition=data["edition"], target=data["target"],
                checked_components=len(results), checked_files=sum(c["files"] for c in results),
                unexpected=extra, differences=failures, server_sha256=data["files"]["server.tar.gz"]["sha256"],
                generated_next_assets_checked=False, production_approved=False, redistribution_approved=False)


def main():
    parser = ArgumentParser(allow_abbrev=False, description="기관 평가판 · 오프라인 설치 준비와 설치 후 대조")
    parser.add_argument("root", type=Path)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--output", action="append", type=Path)
    modes.add_argument("--inspect", action="append", type=Path)
    args = parser.parse_args()
    if len(args.output or args.inspect) != 1:
        parser.error("경로는 한 번만 지정하세요.")
    if (sys.version_info[:2] != (3, 12) or os.geteuid() == 0 or not
            (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)):
        parser.error("일반 계정으로 python3.12 -ISB prepare.py 명령을 실행하세요.")
    os.umask(0o077)
    with ZipFile(sys.argv[0]) as z:
        data, blobs = inputs(args.root, z.read("pin.txt").decode("ascii"))
        if args.inspect:
            report = inspect(args.inspect[0], z.read("reference.json"), data)
            print(json.dumps(report, ensure_ascii=False, sort_keys=True))
            return 0 if report["ok"] else 1
    prepare(args.root, args.output[0], data, blobs)
    print("준비 완료 · 새 폴더의 offline.sh를 적용하고 Autograde-Institution-Python/START-HERE.md를 확인하세요.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValueError as error:
        print(f"준비 중단 · {error}", file=sys.stderr)
        sys.exit(2)
    except (OSError, RuntimeError, tarfile.TarError, BadZipFile, KeyError, EOFError):
        print("준비 중단 · 압축 파일, 디스크 공간, 읽기·쓰기 권한을 확인하세요.", file=sys.stderr)
        sys.exit(2)
