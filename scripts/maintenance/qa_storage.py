"""Read-only local QA inventory. Receipts are observations, never deletion authority."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import stat

ROOT = Path(__file__).resolve().parents[2]
SEAT = re.compile(r"seat[0-9]+(?:-[A-Za-z0-9_-]+)?")
WORK = re.compile(r"work-([a-f0-9]{16})")
GUEST = re.compile(r"guest[0-9]+")
PENDING = re.compile(r"pending-([a-f0-9]{16})\.json")
LIMIT = 1 << 20
LABELS = {"waiting": "이번 시험 정리 대기", "pending": "이전 사본 정리 대기",
          "legacy": "이전 형식의 대기 기록", "other": "대기 기록 미확인"}


def _stamp(info):
    return [info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_nlink,
            info.st_mtime_ns, info.st_ctime_ns]


def _regular(parent, name):
    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
            or info.st_dev != os.fstat(parent).st_dev):
        raise ValueError
    return info


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _read(parent, name):
    info = _regular(parent, name)
    if info.st_size > LIMIT:
        raise ValueError
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=parent), "rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(info):
            raise ValueError
        raw = stream.read(LIMIT + 1)
        if len(raw) != info.st_size or _stamp(_regular(parent, name)) != _stamp(info):
            raise ValueError
    data = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(data, dict):
        raise ValueError
    return data


def _ticket(data, schema):
    return (data.get("schema") == schema and isinstance(data.get("fingerprint"), str)
            and re.fullmatch("[a-f0-9]{64}", data["fingerprint"]) is not None)


def _receipts(parent, names, folders, stats):
    """Keep passing test records independent of outstanding copies of the same test."""
    jobs = {}
    passed = removed = False
    if "verified.json" in names:
        proof = _read(parent, "verified.json")
        passed = (proof.get("passed") is True and proof.get("production_approved") is False
                  and not {"busy_scratch", "retained_empty_directories", "scratch_removed"} & proof.keys())
        if passed:
            stats["passed"] += 1
            if "summary.json" in names:
                summary = _read(parent, "summary.json")
                removed = summary.get("scratch_removed") is True and summary == dict(proof, scratch_removed=True)
                retained = summary.get("retained_empty_directories")
                if removed:
                    stats["removed"] += 1
                elif (summary.get("scratch_removed") is False and summary.get("busy_scratch") is True
                      and summary == dict(proof, scratch_removed=False, busy_scratch=True)):
                    stats["busy"] += 1
                elif (summary.get("scratch_removed") is False and type(retained) is int and retained > 0
                      and summary == dict(proof, scratch_removed=False, retained_empty_directories=retained)):
                    stats["empty"] += 1
                else:
                    stats["incomplete"] += 1
    if "waiting.json" in names:
        data = _read(parent, "waiting.json")
        scratch = data.get("scratch")
        if (passed and "summary.json" not in names and _ticket(data, "busy-success-v1")
                and isinstance(scratch, str) and WORK.fullmatch(scratch) and scratch in folders):
            jobs[scratch] = "waiting"
            stats["waiting_tickets"] += 1
        else:
            # Legacy receipts contain per-guest file stamps. Never use their paths for IO.
            for guest in folders:
                if GUEST.fullmatch(guest) and isinstance(data.get(guest), dict):
                    stamp = data[guest].get(guest + "/root.img")
                    if isinstance(stamp, list) and len(stamp) == 7 and all(type(x) is int for x in stamp):
                        jobs[guest] = stamp
            if not jobs:
                stats["incomplete"] += 1
    for name in sorted(names):
        if match := PENDING.fullmatch(name):
            key = match[1]
            scratch = "work-" + key
            if removed and scratch in folders and _ticket(_read(parent, name), "busy-retry-v1"):
                failed = _read(parent, "failed-" + key + ".json")
                if (_ticket(failed, "web-retry-v1") and failed.get("scratch") == scratch
                        and isinstance(failed.get("retry_key"), str)
                        and re.fullmatch("[a-f0-9]{64}", failed["retry_key"])):
                    jobs[scratch] = "pending"
                    stats["pending_tickets"] += 1
                    continue
            stats["incomplete"] += 1
    return jobs


def inventory(root=ROOT):
    """Scan only seat runs up to four sublevels, never open the VM images themselves."""
    stats = Counter()
    jobs = {}
    device = root.stat().st_dev

    def skipped(_):
        stats["incomplete"] += 1

    for path, dirs, files, parent in os.fwalk(root / "build", follow_symlinks=False, onerror=skipped):
        parts = Path(path).relative_to(root / "build").parts
        here = os.fstat(parent)
        if here.st_uid != os.getuid() or here.st_dev != device:
            skipped(None)
            dirs.clear()
            continue
        if not parts:
            dirs[:] = [name for name in dirs if SEAT.fullmatch(name)]
            continue
        # Descend only into known disk locations inside scratch. Never read fixture receipts.
        if parts in jobs:
            dirs[:] = [d for d in dirs if d in {"source", "target", "replacement"}]
        elif parts[:-1] in jobs:
            dirs.clear()
        else:
            try:
                folders = {d for d in dirs if (WORK.fullmatch(d) or GUEST.fullmatch(d))
                           and stat.S_ISDIR(os.stat(d, dir_fd=parent, follow_symlinks=False).st_mode)}
                markers = _receipts(parent, set(files), folders, stats)
            except (OSError, ValueError, RecursionError):
                skipped(None)
                markers = {}
            for name in dirs:
                if WORK.fullmatch(name) or GUEST.fullmatch(name):
                    jobs[(*parts, name)] = markers.get(name, "other")
            dirs[:] = [d for d in dirs if (*parts, d) in jobs or
                       (len(parts) < 5 and re.fullmatch("[a-zA-Z0-9_-]+", d)
                        and d not in {"node_modules", "venv", "site-packages"})]
            continue
        if "root.img" not in files:
            continue
        try:
            info = _regular(parent, "root.img")
        except (ValueError, OSError):
            skipped(None)
            continue
        status = jobs.get(parts, jobs.get(parts[:-1]))
        if not isinstance(status, str):
            status = "legacy" if status == _stamp(info) else "other"
        for group in (status, "total"):
            stats[group] += 1
            stats[group + "_logical"] += info.st_size
            stats[group + "_allocated"] += info.st_blocks * 512
    return stats


def main(argv=None):
    argparse.ArgumentParser(description="Mac·Linux 합성 시험의 정리 대기 현황을 읽기 전용으로 표시합니다.").parse_args(argv)
    if os.name != "posix":
        raise SystemExit("Mac 또는 Linux에서 실행하세요.")
    try:
        stats = inventory()
    except OSError:
        raise SystemExit("시험 기록에 접근할 수 없습니다.") from None
    print("로컬 합성 시험 · build/seat* · 읽기 전용")
    print(f"시험 통과 기록 {stats['passed']}건 · 이번 사본 정리 완료 기록 {stats['removed']}건")
    print(f"정리 당시 점유 기록 {stats['busy']}건 · 빈 폴더만 보존한 기록 {stats['empty']}건")
    print(f"정리 대기 표식 · 이번 시험 {stats['waiting_tickets']}건 · 이전 사본 {stats['pending_tickets']}건")
    print("현재 남은 시험용 root.img · 작업 사본과 guest 폴더")
    for key, label in (*LABELS.items(), ("total", "합계")):
        print(f"  {label} {stats[key]}개 · 논리 {stats[key + '_logical'] / 2**30:,.2f} GiB"
              f" · 할당 {stats[key + '_allocated'] / 2**30:,.2f} GiB")
    if stats["incomplete"]:
        print("일부 항목 확인 불가 · 확인한 기록과 파일만 집계했습니다.")
    print("실행 중인 작업과 파일 점유 여부는 검사하지 않습니다. 할당량은 실제 회수 가능 용량과 다를 수 있습니다.")


if __name__ == "__main__":
    main()
