"""Compare saved R10.49.38 → .39 operator responses locally without opening a backup or server."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory


# release_id() uses the first 16 digits of the sorted source manifest hash,
# prefixed with the installation ID. Derive these from the four reviewed kits,
# never from the installation the operator is asking us to check.
EDITIONS = {
    "standard": ("표준판", "0361eaf4a58f7cb8", "f08d7963d6203400"),
    "google": ("Google 연동판", "3316fd407cf28f38", "93de7bfa778756a6"),
}
TEMPLATE_SHA256 = "646ee5a516fb263e2b506a7520c8413a3139c55122602abe1709366fbf2e6c72"
SOURCES = ("before.json", "upgrade.json", "after.json")
COUNTERS = ("assignments", "submission_receipts", "material_objects", "reference_closures")
LIMIT = 64 * 1024


class Mismatch(ValueError):
    """A fixed diagnostic. Never reflect pasted JSON, names, notes or file paths."""


def require(condition, message):
    if not condition:
        raise Mismatch(message)


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "결과에 중복된 항목이 있습니다.")
    return result


def _reject(value):
    raise Mismatch("접수 건수와 과제 수 등은 정수로 기록해야 합니다.")


def parse(raw, stage):
    try:
        reply = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                           parse_constant=_reject, parse_float=_reject)
    except (ValueError, RecursionError):
        raise Mismatch(f"{stage} 파일에 성공한 명령의 JSON 결과 하나만 저장하세요.") from None
    require(isinstance(reply, dict) and reply.get("ok") is True and "error" not in reply
            and isinstance(reply.get("result"), dict), f"{stage} 명령이 성공했는지 확인하세요.")
    result = reply["result"]
    key = result.get("snapshot_id")
    require(isinstance(key, str) and re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", key),
            f"{stage} 결과의 백업 번호를 확인하세요.")
    return result


def rehearsal(reply, stage):
    require(reply.get("offline_checks_passed") is True and reply.get("restored") is False
            and reply.get("services_started") is False and reply.get("access_review_required") is False
            and reply.get("access_review_confirmed") is False,
            f"{stage} 결과가 올바른 복원 연습인지 확인하세요. 실제 복원 결과는 사용할 수 없습니다.")
    checks = reply.get("checks")
    require(isinstance(checks, dict) and checks.get("closure_history_source") == "installation"
            and all(checks.get(key) is True for key in (
                "submission_history_compared", "seat_history_compared", "closure_history_compared",
                "identity_history_compared", "external_digest_checked")),
            f"{stage} 결과에서 설치 데이터와 백업의 이력 대조를 확인할 수 없습니다.")
    counts = tuple(checks.get(k) for k in COUNTERS)
    require(all(type(value) is int and 0 <= value < 2**63 for value in counts),
            f"{stage}의 과제·접수·자료 또는 수업 보관 건수를 확인하세요.")
    return counts


def switch(result):
    edition = result.get("edition")
    require(isinstance(edition, str) and edition in EDITIONS, "설치판을 확인하세요.")
    label, old, new = EDITIONS[edition]
    current = result.get("current_release")
    require(isinstance(current, str) and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?-" + old, current)
            and result.get("target_release") == current[:-16] + new,
            "두 버전의 설치 기관 또는 서버 원본이 일치하지 않습니다.")
    require(result.get("status") == "upgraded"
            and result.get("inspected_version") == "R10.49.38"
            and result.get("installed_version") == result.get("requested_version") == "R10.49.39"
            and result.get("reviewed_transition") == "performance-r10.49.38-r10.49.39",
            "실제로 .38에서 .39로 전환한 결과가 필요합니다. 점검을 위해 갱신을 반복하지 마세요.")
    schema = result.get("schema_verification")
    require(result.get("started") is False and result.get("data_restored") is False
            and result.get("portal_assets_verified") is True and result.get("migration_required") is False
            and result.get("rollback_supported") is False and isinstance(schema, dict)
            and schema.get("verified") is True and schema.get("data_changed") is False
            and schema.get("from_schema") == schema.get("to_schema") == 28,
            "서비스 시작 전 상태, 웹 파일 및 수업 데이터 구조의 검증 결과를 확인하세요.")
    return label


def report(inputs):
    before, upgrade, after = (parse(raw, key) for raw, key in zip(inputs, SOURCES, strict=True))
    label = switch(upgrade)
    require(before["snapshot_id"] == upgrade["snapshot_id"] == after["snapshot_id"],
            "세 결과의 백업 번호가 다릅니다. 같은 작업에서 얻은 파일을 확인하세요.")
    counts = rehearsal(before, "전환 전")
    require(counts == rehearsal(after, "전환 후"), "전환 전후의 건수가 다릅니다. 접수를 열기 전에 대조하세요.")
    raw = Path(__file__).with_name("performance_receipt.html").read_bytes()
    require(sha256(raw).hexdigest() == TEMPLATE_SHA256, "원본 보고서 서식을 확인하세요.")
    # Only display constant labels, bounded integers and our own timestamp.
    text = raw.decode("utf-8")
    for key, value in (("EDITION", label), ("DATE", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")),
                       ("ASSIGNMENTS", f"{counts[0]:,}"), ("RECEIPTS", f"{counts[1]:,}"),
                       ("MATERIALS", f"{counts[2]:,}")):
        text = text.replace("%%" + key + "%%", value)
    return text.encode("utf-8")


def _stamp(info):
    # Access time can change on read. Require the same private regular file,
    # size and write/metadata timestamps before and after the read.
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _read(root, name):
    path = root / name
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid()
            and 0 < info.st_size <= LIMIT, f"{name}의 종류·소유자·크기를 확인하세요.")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())), "검사 중 결과 파일이 변경됐습니다.")
        body = stream.read(LIMIT + 1)
    require(len(body) == info.st_size and _stamp(info) == _stamp(path.lstat()), "검사 중 결과 파일이 변경됐습니다.")
    return body, _stamp(info)


def create(root):
    directory = root.lstat()
    require(root.resolve(strict=True) == root and stat.S_ISDIR(directory.st_mode)
            and directory.st_uid == os.geteuid() and not directory.st_mode & 0o077,
            "설치 소유자만 접근할 수 있는 점검 폴더의 실제 절대 경로를 입력하세요.")
    dest = root / "REPORT.html"
    require(not os.path.lexists(dest), "이미 REPORT.html이 있습니다. 기존 보고서를 보존하세요.")
    require({p.name for p in root.iterdir()} == set(SOURCES),
            "전용 폴더에 before.json, upgrade.json, after.json만 있어야 합니다.")
    rows = [_read(root, name) for name in SOURCES]
    # File ordering catches common copy errors, not fabricated or replayed logs.
    first, change, last = (stamp[3] for _, stamp in rows)
    require(first < change < last,
            "점검 결과의 저장 순서를 확인할 수 없습니다. 원본 기록을 직접 대조하세요.")
    page = report([row[0] for row in rows])
    with TemporaryDirectory(dir=root) as tmp:
        staged = Path(tmp) / "report"
        staged.write_bytes(page)
        staged.chmod(0o600)
        require(rows == [_read(root, name) for name in SOURCES], "검사 중 결과 파일이 변경됐습니다.")
        os.link(staged, dest)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="수업 서버 갱신 전후의 명령 결과 세 개를 대조합니다.")
    parser.add_argument("--receipts", type=Path, required=True)
    args = parser.parse_args()
    try:
        if sys.platform not in ("linux", "darwin"):
            raise Mismatch("Ubuntu 또는 macOS에서 실행하세요.")
        create(args.receipts)
    except Mismatch as exc:
        print(f"대조 보류 · {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError):
        print("대조 보류 · 원본 파일과 전용 폴더의 경로·권한을 확인하세요.", file=sys.stderr)
        return 1
    print("저장된 세 결과가 일치합니다. REPORT.html을 열고 기동 후 확인을 진행하세요.")
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
