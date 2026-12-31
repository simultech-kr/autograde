"""Recreate only the original .53 inspection ZIP, offline. Never run an input."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from zipfile import BadZipFile, ZipFile


@contextmanager
def checked(file, pin, limit, label):
    if not file.is_absolute() or file.resolve() != file or not file.is_file() or file.is_symlink():
        raise ValueError(f"{label}의 실제 절대 경로를 입력하세요.")
    with os.fdopen(os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as data:
        attrs = os.fstat(data.fileno())
        if not stat.S_ISREG(attrs.st_mode) or not 0 < attrs.st_size <= limit:
            raise ValueError(f"{label}의 크기나 형식이 다릅니다.")
        if hashlib.file_digest(data, "sha256").hexdigest() != pin:
            raise ValueError(f"{label} 지문이 다릅니다. 설치판과 원본 파일을 확인하세요.")
        data.seek(0)
        with ZipFile(data) as z:
            yield z


def combine(helper, previous, patch, name, row, directory):
    # Directory is created exclusively. Only publish the checked file. Never
    # follow output aliases or replace an earlier receipt on a second run.
    directory.mkdir(mode=0o700)
    temp = directory / ".building"
    result = directory / name
    try:
        with temp.open("xb") as out:
            digest = hashlib.sha256()

            def write(chunk):
                digest.update(chunk)
                out.write(chunk)

            write(helper.read(name + ".0"))
            for pos, (source, member) in enumerate([
                (previous, "packages.zip"), (patch, "server/" + row["edition"] + ".tar.gz")
            ], 1):
                with source.open(member) as incoming:
                    while chunk := incoming.read(1 << 20):
                        write(chunk)
                write(helper.read(f"{name}.{pos}"))
            out.flush()
            os.fsync(out.fileno())
        with temp.open("rb") as stored:
            if (digest.hexdigest() != row["output"]
                    or hashlib.file_digest(stored, "sha256").hexdigest() != row["output"]):
                raise ValueError("만든 파일의 지문이 다릅니다. 운영 점검에 사용하지 마세요.")
        os.link(temp, result)
    finally:
        temp.unlink(missing_ok=True)
        try:
            directory.rmdir()
        except OSError:
            pass


def run(helper, opts):
    index = json.loads(helper.read("index.json"))
    name, folder = opts.previous.name, opts.output
    if name not in index["kits"]:
        raise ValueError("이전 설치본의 안쪽 Autograde-Compact-… ZIP을 원래 이름으로 지정하세요.")
    if opts.update.name != "Autograde-Portal-Update-R10.49.53.zip":
        raise ValueError("R10.49.53 갱신 ZIP의 원래 이름을 확인하세요.")
    if not folder.is_absolute() or folder.parent.resolve(strict=True) != folder.parent or folder.name in ("", ".."):
        raise ValueError("출력은 실제 상위 폴더 아래의 새 절대 경로로 지정하세요.")
    if os.path.lexists(folder):
        raise ValueError("이미 있는 폴더를 변경하지 않습니다. 새 출력 경로를 입력하세요.")
    row = index["kits"][name]
    with (checked(opts.previous, row["input"], 160 << 20, "기존 R10.49.52 설치 ZIP") as previous,
          checked(opts.update, index["update"], 32 << 20, "R10.49.53 갱신 ZIP") as patch):
        combine(helper, previous, patch, name, row, folder)
    return {"ok": True, "release": "R10.49.53", "file": name, "sha256": row["output"],
            "installation_changed": False, "production_approved": False}


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="R10.49.53 운영 점검용 설치 ZIP 만들기")
    for opt in ("previous", "update", "output"):
        parser.add_argument("--" + opt, type=Path, required=True)
    args = parser.parse_args()
    if (not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 12) or os.name != "posix" or os.geteuid() == 0):
        parser.error("일반 설치 계정으로 python3.12 -ISB Autograde-Rebuild.pyz 명령을 실행하세요.")
    os.umask(0o077)
    try:
        with ZipFile(sys.argv[0]) as helper:
            print(json.dumps(run(helper, args), sort_keys=True))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (KeyError, OSError, RuntimeError, BadZipFile):
        print("원본 ZIP, 점검 도구 지문, 출력 권한과 남은 디스크 공간을 확인하세요.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
