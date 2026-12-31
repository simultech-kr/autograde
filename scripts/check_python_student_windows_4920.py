"""Read-only check for the R10.49.20 student handout, before and after Windows extraction."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
from zipfile import ZipFile


# These pins are from the reviewed teaching packet, never from the input folder.
# This script also runs by itself on Windows, without the POSIX installer or pip.
HANDOUTS = {
    "bicycle": (
        "Autograde-Bicycle.zip",
        "e7c25def5db2c68503856be740dad61a4a68dc124dbd5c6db15d37d06ad01c93",
        "Autograde-Python-Lab.html",
        "186b024f199390c74c89b8c48ae4a6d4dda89f31a255e6420b8def7f67a386b3",
    ),
    "cafe": (
        "Autograde-Cafe.zip",
        "6ab9299ed4e5527676f211c73f3445bcf80559a107a31cbd191b5b3020edc8fa",
        "Autograde-Cafe.html",
        "316d3be06027d5b110940ce57926955c8f72331a3ad5d97f62d73b9b60dabb95",
    ),
}
MESSAGES = {
    "location": "링크나 동기화 폴더를 피하고 실제 로컬 폴더에 원본을 복사하세요.",
    "contents": "선택한 실습 파일만 새 폴더로 복사하세요. 교수자 자료와 학생 답안을 함께 보내지 마세요.",
    "file": "일반 파일만 검사합니다. 링크나 확인할 수 없는 파일을 원본으로 교체하세요.",
    "changed": "검사 중 파일이 변경됐습니다. 복사가 끝난 후 다시 확인하세요.",
    "mismatch": "R10.49.20 교수자 체험판의 학생용 원본과 다릅니다. 원본에서 다시 복사하세요.",
    "access": "파일을 읽을 수 없습니다. 폴더 위치와 읽기 권한을 확인하세요.",
}


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _directory(folder):
    if os.name == "nt" and (folder.drive.startswith("\\\\") or
                            any(":" in part for part in folder.parts if part != folder.anchor)):
        raise ValueError("location")
    path = folder.absolute()
    for parent in (*reversed(path.parents), path):
        info = parent.lstat()
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("location")
    return path


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_nlink, info.st_mtime_ns, info.st_ctime_ns)


def _verified(path, pin, maximum):
    before = path.lstat()
    if (_linked(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or before.st_size > maximum):
        raise ValueError("file")
    # Always use binary mode on Windows. Do not assume O_NOFOLLOW exists there.
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as fp:
        if _stamp(os.fstat(fp.fileno())) != _stamp(before):
            raise ValueError("changed")
        data = fp.read(maximum + 1)
        if len(data) != before.st_size or _stamp(path.lstat()) != _stamp(before):
            raise ValueError("changed")
    if hashlib.sha256(data).hexdigest() != pin:
        raise ValueError("mismatch")
    return data


def check(folder, lesson="both", extracted=False):
    selected = list(HANDOUTS) if lesson == "both" else [lesson]
    expected = [HANDOUTS[key][2 if extracted else 0] for key in selected]
    report = dict(release="R10.49.20", scope="student-html" if extracted else "student-zip",
                  host=sys.platform, expected=expected, passed=False)
    try:
        path = _directory(folder)
        before = path.lstat()
        if sorted(p.name for p in path.iterdir()) != sorted(expected):
            raise ValueError("contents")
        for key in selected:
            archive, pin, page, html_pin = HANDOUTS[key]
            if extracted:
                _verified(path / page, html_pin, 20 << 20)
                continue
            raw = _verified(path / archive, pin, 8 << 20)
            # Decode the pinned archive in memory. No member is extracted to disk.
            with ZipFile(io.BytesIO(raw)) as z:
                if (z.namelist() != [page] or z.getinfo(page).file_size > 20 << 20
                        or hashlib.sha256(z.read(page)).hexdigest() != html_pin):
                    raise ValueError("mismatch")
        if _stamp(before) != _stamp(path.lstat()):
            raise ValueError("changed")
    except ValueError as error:
        return dict(report, code=str(error) if str(error) in MESSAGES else "access")
    except OSError:
        return dict(report, code="access")
    return dict(report, passed=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="R10.49.20 학생용 배포 파일 대조")
    parser.add_argument("folder", type=Path, help="학생에게 전달할 파일만 들어 있는 폴더")
    parser.add_argument("--lesson", choices=("both", *HANDOUTS), default="both")
    parser.add_argument("--extracted", action="store_true", help="ZIP 대신 압축 해제한 HTML만 검사")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = check(args.folder, args.lesson, args.extracted)
    if args.json:
        print(json.dumps(result))
    else:
        print("확인할 파일  " + ", ".join(result["expected"]))
        print("파일 대조 통과. 브라우저 실행과 저장은 좌석에서 따로 확인하세요."
              if result["passed"] else "배포 보류. " + MESSAGES[result["code"]])
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
