"""Read-only inventory of local gradebook VM inputs alongside existing seat disk usage."""
import argparse
import os
from pathlib import Path
import re
import stat
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.maintenance import qa_storage as seat


GRADE = re.compile(r"grade[0-9]+")
PREPARATION = re.compile(r"autograde-classroom\.[A-Za-z0-9]{6}")
EDITIONS = {"standard", "google"}
BOOT = {"root.img", "Image", "initrd", "boot"}
TRANSFER = {"node.tgz", "input.tar", "report.raw", "guest.log"}
AMD64 = TRANSFER | {"ag-trial", "assemble", "ag-init"}


def _children(parent, select, counts):
    """Descend only one known component at a time, without trusting links or receipt paths."""
    base = os.fstat(parent)
    for name in sorted(os.listdir(parent)):
        if not select(name):
            continue
        try:
            before = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if (not stat.S_ISDIR(before.st_mode) or before.st_dev != base.st_dev
                    or before.st_uid != os.getuid()):
                raise ValueError
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        except (OSError, ValueError):
            counts["incomplete"] += 1
            continue
        try:
            if os.path.samestat(before, os.fstat(child)):
                yield name, child
            else:
                counts["incomplete"] += 1
        finally:
            os.close(child)


def _files(parent, allowed, counts, group, status):
    """Use only metadata for ordinary, singly linked files. Never open a disk or log."""
    for name in allowed.intersection(os.listdir(parent)):
        try:
            info = seat._regular(parent, name)
        except (OSError, ValueError):
            counts["incomplete"] += 1
            continue
        for key in (group, status, "grade", "total"):
            counts[key] += 1
            counts[key + "_logical"] += info.st_size
            counts[key + "_allocated"] += info.st_blocks * 512


def _trial(parent, platform, counts):
    names = set(os.listdir(parent))
    work = {name for name in names if seat.WORK.fullmatch(name)}
    try:
        folders = {name for name in work
                   if stat.S_ISDIR(os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode)}
        markers = seat._receipts(parent, names, folders, counts)
    except (OSError, ValueError, RecursionError):
        counts["incomplete"] += 1
        markers = {}
    for name, scratch in _children(parent, work.__contains__, counts):
        status = markers.get(name, "other")
        if platform == "x86":
            _files(scratch, AMD64, counts, "amd64", status)
        else:
            for _, guest in _children(scratch, lambda part: part == "guest", counts):
                _files(guest, BOOT | TRANSFER, counts, "arm64", status)


def _grade_runs(build, counts):
    for _, run in _children(build, GRADE.fullmatch, counts):
        for arch, platform in _children(run, {"pair", "x86"}.__contains__, counts):
            for _, trial in _children(platform, EDITIONS.__contains__, counts):
                _trial(trial, arch, counts)
            if arch == "pair":
                for _, prep in _children(platform, lambda part: part == "prep", counts):
                    for _, base in _children(prep, lambda part: part == "base", counts):
                        for _, blank in _children(base, PREPARATION.fullmatch, counts):
                            _files(blank, BOOT, counts, "arm64_prep", "prepared")


def inventory(root=seat.ROOT):
    """Count old root.img files and the known gradebook host artifacts, with no double scan."""
    counts = seat.inventory(root)
    for suffix in ("", "_logical", "_allocated"):
        counts["seat" + suffix] = counts["total" + suffix]
    try:
        build = os.open(root / "build", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(build)
            if info.st_uid == os.getuid() and info.st_dev == root.stat().st_dev:
                _grade_runs(build, counts)
            else:
                counts["incomplete"] += 1
        finally:
            os.close(build)
    except OSError:
        counts["incomplete"] += 1
    return counts


def main(argv=None, *, root=seat.ROOT):
    argparse.ArgumentParser(description="기존 시험 디스크와 성적표 시험의 호스트 파일을 읽기 전용으로 확인합니다.").parse_args(argv)
    if os.name != "posix":
        raise SystemExit("Mac 또는 Linux에서 실행하세요.")
    try:
        counts = inventory(root)
    except OSError:
        raise SystemExit("시험 기록에 접근할 수 없습니다.") from None

    def show(key, label):
        print(f"  {label} {counts[key]}개 · 논리 {counts[key + '_logical'] / 2**30:,.2f} GiB"
              f" · 할당 {counts[key + '_allocated'] / 2**30:,.2f} GiB")

    print("로컬 합성 시험 · 읽기 전용")
    print(f"통과 기록 {counts['passed']}건 · 정리 완료 기록 {counts['removed']}건"
          f" · 점유 기록 {counts['busy']}건 · 빈 폴더 보존 기록 {counts['empty']}건")
    print(f"정리 대기 표식 · 이번 시험 {counts['waiting_tickets']}건 · 이전 사본 {counts['pending_tickets']}건")
    print("현재 파일 · build/seat* 및 build/grade번호")
    show("seat", "기존 시험 root.img")
    show("arm64_prep", "성적표 ARM64 준비 파일")
    show("arm64", "성적표 ARM64 시험 파일")
    show("amd64", "성적표 AMD64 호스트 파일")
    show("total", "합계")
    print("같은 파일을 대기 기록별로 보기")
    for key, label in (("prepared", "ARM64 준비 파일"), *seat.LABELS.items()):
        show(key, label)
    if counts["incomplete"]:
        print("일부 항목 확인 불가 · 확인한 기록과 파일만 집계했습니다.")
    print("AMD64 컨테이너 안의 디스크는 제외합니다. 실행·점유 상태와 실제 회수 가능 용량은 별도로 확인하세요.")


if __name__ == "__main__":
    main()
