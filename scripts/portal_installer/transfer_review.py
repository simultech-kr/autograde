"""Ubuntu 24.04 수업 이전 점검 2판. 원본·백업·교체 서버의 공개 및 회수 이력까지 비교합니다."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

if __package__:
    from . import transfer_check as check, transfer_publications
else:
    import transfer_check as check
    import transfer_publications

base, boot, reports = check.base, check.boot, check.reports
require = base.require
GROUPS = {
    "grades": "성적표의 초안·공개·숨김과 학생별 점수",
    "materials": "개인 자료의 수신자·파일 교체·요청 기록",
    "exams": "시험지의 배포 기간·회수·요청 기록",
    "results": "과제의 공개 정책·마감과 접수·채점·공개 기록",
    "content": "수업 콘텐츠와 배포 이력",
}
ERRORS = {
    **check.ERRORS,
    **{name: description + "이 다릅니다. 공개를 보류하고 원본의 마지막 변경 이후에 생성한 백업을 확인하세요."
       for name, description in GROUPS.items()},
    "publication": "배포 기록을 읽지 못했습니다. 원본 상태 DB와 설치판, 남은 공간을 확인하세요.",
    "edition": "이전 점검기를 두 장비에서 모두 2판으로 맞추고 source 단계부터 같은 백업으로 다시 점검하세요.",
}


def audit(root):
    try:
        return transfer_publications.audit(root)
    except ValueError:
        raise base.Stop("publication") from None


def baseline(archive, expected):
    """Read only the verified state DB. Never extract a supplied filename or run an archive."""
    try:
        with tempfile.TemporaryDirectory(dir=archive.parent, prefix=".transfer-check-") as temp:
            root = Path(temp)
            path = root / "state.sqlite3"
            with os.fdopen(os.open(archive, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
                meta = os.fstat(stream.fileno())
                require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and meta.st_uid == os.getuid()
                        and base.stamp(meta) == expected, "changed")
                with tarfile.open(fileobj=stream, mode="r|gz") as bundle:
                    for member in bundle:
                        if member.name != "data/state.sqlite3":
                            continue
                        require(member.isreg() and not member.issparse() and 0 < member.size <= 128 << 30, "backup")
                        with bundle.extractfile(member) as source, path.open("xb") as out:
                            shutil.copyfileobj(source, out, length=1 << 20)
                        require(path.stat().st_size == member.size, "backup")
                        break
                    else:
                        raise base.Stop("backup")
                require(base.stamp(os.fstat(stream.fileno())) == expected, "changed")
            return audit(root)
    except (tarfile.TarError, OSError, EOFError):
        raise base.Stop("publication") from None


def compare(expected, observed):
    for values in (expected, observed):
        require(type(values) is dict and set(values) == set(GROUPS)
                and all(type(v) is str and check.HEX.fullmatch(v) for v in values.values()), "edition")
    for key in GROUPS:
        require(expected[key] == observed[key], key)


def read_previous(args):
    if args.previous is None:
        return None, None
    try:
        with reports.directory(args.previous) as handle:
            raw = reports.read_private(handle)
        require(sha256(raw).hexdigest() == args.previous_sha256, "report")
        previous = json.loads(raw)
        require(type(previous) is dict and set(previous) == {"version", "transfer", "publications"}
                and type(previous["version"]) is int and previous["version"] == 2, "edition")
        compare(previous["publications"], previous["publications"])
        return previous["transfer"], previous["publications"]
    except (reports.Problem, ValueError, OSError):
        raise base.Stop("report") from None


def review(args, unit, prior, expected):
    # The existing procedure validates the installer, SHA, snapshot ID and host,
    # performs a real rehearsal, and compares the frozen source tree on B.
    ref = args.reference if args.phase == "target" else args.root / "data"
    state = base.stamp(args.archive.lstat())
    files = base.index(ref)
    result = check.inspect(args, prior, unit)
    if args.phase == "source":
        expected = baseline(args.archive, state)
    observed = audit(ref)
    compare(expected, observed)
    check.stopped(unit)
    require(files == base.index(ref) and state == base.stamp(args.archive.lstat()), "changed")
    return dict(version=2, transfer=result, publications=observed)


def run(args):
    try:
        _, unit = boot.owner()
    except boot.Problem:
        raise base.Stop("owner") from None
    require((args.reference is not None) == (args.phase == "target") and
            (args.previous is not None) == (args.previous_sha256 is not None) == (args.phase != "source"), "report")
    prior, expected = read_previous(args)
    try:
        with reports.directory(args.report) as handle:
            reports.unused(handle)
            try:
                record = review(args, unit, prior, expected)
            except OSError:
                raise base.Stop("layout") from None
            raw = reports.encode(record)
            reports.write_new(handle, raw)
    except (reports.Problem, OSError):
        raise base.Stop("report") from None
    transfer = record["transfer"]
    return dict(ok=True, version=2, phase=args.phase, next=check.STEPS[args.phase],
                counts=transfer["counts"], release=transfer["installation"]["release"],
                edition=transfer["installation"]["edition"], publication_checks=dict.fromkeys(GROUPS, True),
                report_sha256=sha256(raw).hexdigest(), running=False, production_approved=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("phase", choices=tuple(check.STEPS), help="source 원본, target 빈 교체 서버, restored 복원 직후")
    for name, label in (("root", "설치 폴더"), ("archive", "백업"), ("report", "새 2판 점검 기록")):
        parser.add_argument("--" + name, type=Path, required=True, help=label + " 절대 경로")
    parser.add_argument("--sha256", required=True, help="백업 시 따로 보관한 SHA-256")
    parser.add_argument("--reference", type=Path, help="target에만 지정하는 원본의 최신 data 사본")
    parser.add_argument("--previous", type=Path, help="직전 단계의 2판 점검 기록")
    parser.add_argument("--previous-sha256", help="직전 단계에서 따로 보관한 report_sha256")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(run(args), sort_keys=True))
        return 0
    except base.Stop as exc:
        code = exc.args[0]
    except boot.Problem:
        code = "layout"
    except (OSError, ValueError, TypeError, KeyError, RecursionError, RuntimeError, AttributeError, subprocess.SubprocessError):
        code = "unavailable"
    print(json.dumps(dict(ok=False, error=code, message=ERRORS[code]), ensure_ascii=False))
    return 1


if __name__ == "__main__":
    sys.exit(main())
