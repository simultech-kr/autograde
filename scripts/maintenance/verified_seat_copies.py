"""Retry only previously reviewed Ubuntu staging copies on the Mac build host."""
import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import zipfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.maintenance import verified_builds as builds

# This reviewed proof pins the two successful installation runs, the final ZIP,
# guide, checksum list and the inventory. Never search build/ by file name.
PROOF = "ff07c582d14f73091d58d8dc75968db40ab978d1ed0eba2b8f205804d95f3195"
RELEASE = "0.5.40-faa37c8a"
COPIES = ("kit1", "from-zip")


def verified_copy(root, target, cutoff):
    evidence = root / "docs/testing/assets/seat100"
    delivery = root.parent / "output" / f"Autograde-IDE-Ubuntu-{RELEASE}"
    archive = delivery / f"Autograde-Ubuntu-{RELEASE}.zip"
    markers = {}
    builds.folder(root, evidence)
    builds.folder(root.parent, delivery)

    def check(path, pin):
        markers[path] = builds.regular(path, 2 << 30 if path == archive else 1 << 20, cutoff)
        with path.open("rb") as f:
            builds.require(builds.stamp(os.fstat(f.fileno())) == markers[path] and
                           file_digest(f, "sha256").hexdigest() == pin, "전달본 또는 시험 기록 불일치")

    sums = evidence / "SHA256SUMS"
    check(sums, PROOF)
    for line in sums.read_text(encoding="ascii").splitlines():
        pin, name = line.split("  ")
        builds.require(builds.TRIAL.fullmatch(name), "시험 기록 경로 오류")
        check(evidence / name, pin)
    builds.require(all(evidence / name in markers for name in (
        "classroom.json", "portal.json", "delivery.json", "rebuild.json")), "검증 기록 누락")
    record = json.loads((evidence / "delivery.json").read_bytes())
    check(delivery / "SHA256SUMS", record["checksums_sha256"])
    check(delivery / "START.html", record["files"]["START.html"])
    check(archive, record["files"][archive.name])
    builds.check_metadata(target)
    with zipfile.ZipFile(archive) as z:
        snapshot, size = builds.inspect_tree(target, cutoff, z, kit=archive.stem)
    return archive.stem, snapshot, size, markers


def sweep(root, apply=False, wait_minutes=0):
    builds.require(root.resolve(strict=True) == root, "실제 저장소 경로 필요")
    work = root / "build/seat100"
    if not os.path.lexists(work):
        return []
    builds.folder(root, work)
    builds.require(work.stat().st_mode & 0o077 == 0, "전용 작업 폴더 확인 필요")
    pending = {}
    rows = []

    def report(name, status, **details):
        row = dict(copy=name, status=status, **details)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)

    with builds.exclusive(work):
        # Older one-shot checks write this log for their full lifetime.
        if os.path.lexists(work / "idle-recheck.log"):
            builds.idle(work / "idle-recheck.log")
        cutoff = time.time()
        until = time.monotonic() + wait_minutes * 60
        waiting = set()
        for name in COPIES:
            path = work / name
            if os.path.lexists(path):
                builds.folder(root, path)
                pending[path] = builds.stamp(path.lstat())
        while pending:
            for target, initial in list(pending.items()):
                try:
                    builds.protected_check(root, target)
                    builds.require(builds.stamp(target.lstat()) == initial, "대기 중 폴더 변경")
                    try:
                        builds.idle(target)
                    except ValueError as exc:
                        if str(exc) != "사용 중":
                            raise
                        if time.monotonic() < until:
                            if target not in waiting:
                                print(json.dumps(dict(copy=target.name, status="waiting",
                                                      max_minutes=wait_minutes)), flush=True)
                                waiting.add(target)
                            continue
                        report(target.name, "retained", reason="사용 중")
                        del pending[target]
                        continue
                    top, snapshot, size, markers = verified_copy(root, target, cutoff)
                    builds.require(snapshot[top] == initial, "검사 중 폴더 변경")
                    if apply:
                        builds.inspect_tree(target, cutoff, previous=snapshot, kit=top)
                        builds.protected_check(root, target)
                        builds.idle(target)
                        builds.retire(target, snapshot, markers, cutoff, kit=top)
                    report(target.name, "removed" if apply else "verified", bytes=size)
                except builds.ReviewRequired as exc:
                    report(target.name, "review_required", folder=str(exc))
                except (ValueError, OSError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError,
                        zipfile.BadZipFile) as exc:
                    reason = str(exc) if type(exc) is ValueError else type(exc).__name__
                    report(target.name, "retained", reason=reason)
                del pending[target]
            if pending:
                time.sleep(min(300, max(0, until - time.monotonic())))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ubuntu 시험용 중복 사본 두 곳만 검사합니다.")
    parser.add_argument("--apply", action="store_true", help="사용이 끝나고 검증된 사본만 정리합니다.")
    parser.add_argument("--wait-minutes", type=int, default=0, help="사용 중이면 기다릴 최대 시간(0~1440분)")
    args = parser.parse_args()
    if sys.platform != "darwin" or os.getuid() == 0 or not 0 <= args.wait_minutes <= 1440:
        parser.error("Mac 일반 계정과 0~1440분 사이의 대기 시간을 사용하세요.")
    try:
        result = sweep(builds.ROOT, args.apply, args.wait_minutes)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.error(f"다른 작업 또는 경로 상태를 확인하세요. {error}")
    if not result:
        print("검사할 사본이 없습니다.")
    sys.exit(1 if any(r["status"] in ("retained", "review_required") for r in result) else 0)
