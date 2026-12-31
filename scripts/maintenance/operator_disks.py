"""Resume only the two recorded, superseded 58b007f9d7f6 operator VM copies.

Never boot a machine, select a path from a receipt, or infer approval from age.
The ordinary stable-run cleanup protocol applies to newer trials.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.maintenance import qa_run, verified_builds as guard
from scripts.qa_files import _read, _require

TICKET = "ce15e98ea44d4b6082dc1f1e0dbb7c8a31b2095cbb779ad016f7fa6148c36d0e"
EVIDENCE = "38bf045639ace7d5acdcacdd6869f0371f95eeb2dba89b83934cd0c8b0efa8d8"
NAMES = ("guest1", "guest3")
FILES = {"Image", "boot", "guest.log", "initrd", "input.tar", "report.raw",
         "root.img", "staged.json", "staged.sha256"}
ERROR = "기존 합성 시험의 원본·통과 기록 또는 대기 중인 파일이 변경되어 정리를 중단합니다."


def authorize(root, cutoff):
    """Replay both completed trials and the operator checks with original media, offline."""
    evidence = root / "docs/testing/assets/seat107"
    manifest = evidence / "SHA256SUMS"
    markers = {manifest: guard.regular(manifest, 16384, cutoff)}
    lines = _read(manifest, 16384)
    _require(sha256(lines).hexdigest() == EVIDENCE, ERROR)
    # Only use names from the pinned inventory, never from a local waiting ticket.
    for line in lines.decode().splitlines():
        digest, item = line.split("  ")
        file = evidence / item
        markers[file] = guard.regular(file, 8 << 20, cutoff)
        _require(sha256(_read(file, 8 << 20)).hexdigest() == digest, ERROR)

    media = root.parent / "output"
    portal = media / "Autograde-Portal-Python-58b007f9d7f6"
    kit = media / "Autograde-Ubuntu-Check-58b007f9d7f6"
    for args in (
        ["scripts/build_operator_rehearsal.py", "--media", media, "--verify", kit],
        ["tests/isolated/check_worker_commit_operator.py", "--media", portal, "--verify-records", evidence],
        *[["tests/isolated/classroom_vm/check_operator.py", "--media", portal, "--kit",
           kit / "Autograde-Check.pyz", "--verify", evidence / pair] for pair in ("ubuntu", "repeat")],
    ):
        run = subprocess.run([sys.executable, "-ISB", *args], cwd=root, stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=240)
        _require(run.returncode == 0 and not run.stderr, ERROR)
    return markers


def snapshot(root, fd, name, cutoff):
    home = root / "build/seat107"
    _require(name in NAMES and os.path.samestat(home.lstat(), os.fstat(fd))
             and home.resolve(strict=True) == home and not any(n.startswith(".retiring-") for n in os.listdir(fd)), ERROR)
    ticket = home / "waiting.json"
    marker = guard.regular(ticket, 16384, cutoff)
    raw = _read(ticket, 16384)
    _require(sha256(raw).hexdigest() == TICKET, ERROR)
    pairs = {key: tuple(value) for key, value in json.loads(raw)[name].items()}
    _require(set(pairs) == {name, *(name + "/" + child for child in FILES)}, ERROR)
    path = home / name
    guard.protected_check(root, path)
    guard.check_metadata(path)
    guard.inspect_tree(path, cutoff, previous=pairs, kit=name)
    _require(all(stat.S_ISREG(s[2]) and s[4] == 1 for key, s in pairs.items() if key != name), ERROR)
    return pairs, {ticket: marker}


def sweep(root, *, apply=False, wait=0):
    import fcntl
    _require(root.is_absolute() and root.resolve(strict=True) == root and 0 <= wait <= 86400 and (apply or not wait), ERROR)
    home = root / "build/seat107"
    guard.folder(root, home)
    fd = os.open(home, guard.DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _require(stat.S_IMODE(os.fstat(fd).st_mode) == 0o700 and os.fstat(fd).st_uid == os.getuid(), ERROR)
        cutoff = time.time() - guard.AGE
        deadline = time.monotonic() + wait
        pending = {n: snapshot(root, fd, n, cutoff) for n in NAMES if os.path.lexists(home / n)}
        results = {n: "absent" for n in NAMES}
        evidence = authorize(root, cutoff) if pending else {}
        while pending:
            for name, original in list(pending.items()):
                target = home / name
                _require(snapshot(root, fd, name, cutoff) == original, ERROR)
                try:
                    guard.idle(target)
                except guard.StillOpen:
                    if results[name] != "busy":
                        print(name, "사용 중 · 시험 사본 보존", flush=True)
                    results[name] = "busy"
                    continue
                if apply:
                    _require(authorize(root, cutoff) == evidence, ERROR)
                    pairs, marker = snapshot(root, fd, name, cutoff)
                    _require((pairs, marker) == original, ERROR)
                    report = "retired-" + name + ".json"
                    _require(not any(os.path.lexists(home / n) for n in (report, "." + report + ".part")), ERROR)
                    size = sum(v[3] for key, v in pairs.items() if key != name)
                    guard.idle(target)
                    guard.retire(target, pairs, {**marker, **evidence}, cutoff, kit=name)
                    qa_run._record(fd, report, {"ticket": TICKET, "proof": EVIDENCE, "guest": name,
                                               "logical_bytes": size, "physical_reclaimed_bytes": None})
                results[name] = "removed" if apply else "ready"
                pending.pop(name)
            left = deadline - time.monotonic()
            if not pending or left <= 0:
                break
            time.sleep(min(left, 300))
        return results
    finally:
        os.close(fd)


if __name__ == "__main__":
    parser = ArgumentParser(description="이전 모의 수업의 대기 디스크 두 개만 확인합니다.", allow_abbrev=False)
    parser.add_argument("--apply", action="store_true", help="검증과 점유 확인 후 일치한 사본만 정리")
    parser.add_argument("--wait", type=int, default=0, help="최대 대기 시간(초). --apply와 함께 사용")
    opts = parser.parse_args()
    if not (__debug__ and sys.platform == "darwin" and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        raise SystemExit("시험을 진행한 Mac에서 일반 계정으로 python3.12 -ISB를 사용하세요.")
    os.umask(0o077)
    try:
        result = sweep(ROOT, **vars(opts))
    except guard.ReviewRequired as exc:
        raise SystemExit("분리된 사본을 보존했습니다. 직접 확인하세요. " + str(exc)) from None
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        raise SystemExit("다른 작업이나 원본과 기록, 경로, 파일 점유 상태를 확인하세요. 자동 정리를 중단했습니다.") from None
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(2 if "busy" in result.values() else 0)
