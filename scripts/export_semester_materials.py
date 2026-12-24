"""전체 학기 평가본을 검증하고 선택한 회차의 학생용 ZIP만 새 폴더에 복사합니다."""
from __future__ import annotations

import argparse
import ctypes
from hashlib import sha256
import os
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import check_semester_handoff as preflight
from build_delivery_signature import CLI
from semester_delivery import NEXT, RELEASES, STUDENTS, regular

LESSONS = {name.removeprefix("Autograde-Python-").removesuffix(".zip"): name for name in STUDENTS}


def _selected(folder, release, names):
    # Reauthenticate the actual manifest handle even if preflight has just succeeded.
    pins = preflight.pins_for(release)
    with regular(folder / "verification" / "delivery.json") as (stream, size):
        raw = stream.read((1 << 20) + 1)
    if not 0 < size == len(raw) <= 1 << 20 or sha256(raw).hexdigest() != pins["delivery.json"]:
        raise ValueError("검증 중 배포 목록이 바뀌었습니다.")
    rows = [CLI["_select"](raw, name, "student") for name in names]
    if any(row["release"] != release for row in rows):
        raise ValueError("학생용 파일의 배포 버전이 다릅니다.")
    return rows


def _copy(source, target, size):
    with regular(source) as (stream, actual):
        if actual != size:
            raise ValueError("학생용 ZIP 크기가 바뀌었습니다.")
        with os.fdopen(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
            for offset in range(0, size, 1 << 20):
                part = stream.read(min(1 << 20, size - offset))
                if not part:
                    raise ValueError("학생용 ZIP을 끝까지 읽을 수 없습니다.")
                out.write(part)
            if stream.read(1):
                raise ValueError("학생용 ZIP 크기가 바뀌었습니다.")


def _publish(stage, output):
    """Rename atomically on macOS or Linux. Ordinary POSIX rename replaces an empty folder."""
    libc = ctypes.CDLL(None, use_errno=True)
    src, dst = os.fsencode(stage), os.fsencode(output)
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        status = libc.renamex_np(src, dst, 4)  # RENAME_EXCL
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        status = libc.renameat2(-100, src, -100, dst, 1)  # AT_FDCWD, RENAME_NOREPLACE
    else:
        raise ValueError("새 폴더로 안전하게 내보낼 수 있는 macOS 또는 Ubuntu에서 실행하세요.")
    if status:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def export(folder: Path, lessons, out: Path, *, release=NEXT) -> dict[str, str]:
    """Return the selected filename → SHA-256 pairs. No delivery files are executed or unpacked."""
    if release not in RELEASES:
        raise ValueError("검토한 배포 버전을 선택하세요.")
    lessons = tuple(lessons)
    if not lessons or any(key not in LESSONS for key in lessons) or len(set(lessons)) != len(lessons):
        raise ValueError("학생용 회차를 하나 이상 중복 없이 선택하세요.")
    folder, out = folder.absolute(), out.absolute()
    if (not folder.is_dir() or folder.resolve(strict=True) != folder
            or out.parent.resolve(strict=True) != out.parent or not out.parent.is_dir()
            or os.path.lexists(out) or any(folder.samefile(p) for p in out.parents)):
        raise ValueError("배포 폴더 밖에 링크가 없는 새 출력 폴더를 지정하세요.")
    preflight.check(folder, release=release)
    rows = _selected(folder, release, [LESSONS[key] for key in lessons])
    expected = {row["name"]: row["sha256"] for row in rows}
    stage = Path(tempfile.mkdtemp(prefix=".autograde-student-", dir=out.parent))
    try:
        for row in rows:
            name = row["name"]
            _copy(folder / "student" / name, stage / name, row["size"])
        # Verify the bytes being released, not just the original files.
        for row in rows:
            CLI["_check_content"](stage / row["name"], row)
        if {p.name for p in stage.iterdir()} != expected.keys():
            raise ValueError("출력 폴더에 선택하지 않은 파일이 있습니다.")
        _publish(stage, out)
    except BaseException:
        shutil.rmtree(stage)
        raise
    return expected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("delivery", type=Path, help="전체 전달 폴더")
    parser.add_argument("--release", choices=RELEASES, default=NEXT, help=f"평가본 버전 (기본 {NEXT})")
    parser.add_argument("--lesson", action="append", choices=LESSONS, required=True,
                        help="학생용 회차. 여러 회차는 --lesson을 반복하세요.")
    parser.add_argument("--out", required=True, type=Path, help="배포 폴더 밖의 새 폴더")
    args = parser.parse_args(argv)
    try:
        result = export(args.delivery, args.lesson, args.out, release=args.release)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"학생 자료 내보내기 보류 · {exc}\n")
    print(f"{args.release} 평가본 · 학생용 ZIP {len(result)}개 대조 완료 · {args.out}")
    for name, digest in result.items():
        print(digest, name)
    print("학생에게는 내보낸 ZIP만 전달하세요. 발급자 서명은 별도 확인이 필요합니다.")


if __name__ == "__main__":
    main()
