"""Read-only portal diagnosis. Only the pinned site modules in this application execute."""
import argparse
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import sys
from zipfile import BadZipFile

from scripts.deploy.installation_profile import validate_profile
from scripts.portal_health.engine import ASSET, STATIC, inspect_portal


SCHEMA = "autograde.portal-health.v1"
LOCAL = "http://127.0.0.1:18082"
ACTIONS = {
    "installation": "설치 계정과 전체 경로, 설치 완료 여부를 확인하고 해당 판의 현장 점검에서 파일을 대조하세요.",
    "unsupported": "설치본 지문을 확인하세요. 이 도구는 운영 이력판과 직전 수업 준비 점검판을 지원합니다.",
    "changed": "검사 중 설치본이 바뀌었습니다. 버전 전환과 복원이 끝난 후 다시 확인하세요.",
    "address": "설치 당시의 HTTPS 주소와 배포 설정을 확인하세요.",
    "timeout": "검사 시간 90초를 넘었습니다. 서버 부하와 이름 조회, 서비스 응답 시간을 확인하세요.",
    "internal": "내부 Next.js의 실행 상태, 18082 포트와 설치된 웹 파일을 먼저 확인하세요.",
    "unstable": "두 차례의 내부 결과가 다릅니다. 웹 프로세스 재시작과 파일 교체 기록부터 확인하세요.",
    "https": "내부 확인은 통과했습니다. 인증서와 Nginx의 /app 및 정적 파일 전달 설정을 확인하세요.",
    "ok": "포털의 세 경로와 정적 파일을 확인했습니다. 현장 점검에서 로그인과 제출을 이어서 확인하세요.",
}


class _Deadline(Exception):
    pass


def _expire(*_):
    raise _Deadline


def _report(code, release=None, edition=None, rounds=None):
    return dict(schema=SCHEMA, code=code, release=release, edition=edition, ok=code == "ok",
                checked_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                rounds=rounds or {}, production_approved=False)


def _check(root, fd, sites):
    reader = sites[0]
    info = os.fstat(fd)
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        return _report("installation")
    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    original = reader._metadata(fd)
    manifest = reader._object(reader._read(fd, reader.MANIFEST, 128 << 10))
    pin = reader._digest(manifest)
    matches = [(site, edition) for site in sites for edition, checksum in site.MANIFESTS.items() if pin == checksum]
    if len(matches) != 1:
        return _report("unsupported")
    site, edition = matches[0]
    if site._inspect(root, edition) != "verified":
        return _report("installation")
    if not os.path.samestat(info, root.lstat()) or site._metadata(fd) != original:
        return _report("changed")
    try:
        profile = validate_profile(site._object(original[1]))
    except (ValueError, TypeError, KeyError):
        return _report("address")

    def installed_digest(path):
        if not ASSET.fullmatch(path):
            raise ValueError
        name = "source/web/.next/static/" + path.removeprefix(STATIC)
        try:
            return sha256(site._read(fd, name, 2 << 20)).hexdigest()
        except FileNotFoundError:
            return None

    result = inspect_portal(LOCAL, profile["web_url"], installed_digest=installed_digest)
    try:
        if (not os.path.samestat(info, root.lstat()) or site._metadata(fd) != original
                or site._inspect(root, edition) != "verified"):
            return _report("changed")
    except site.KNOWN_ERRORS:
        return _report("changed")
    return _report(result["code"], site.RELEASE, edition, result["rounds"])


def check(root, sites):
    try:
        if not root.is_absolute() or ".." in root.parts or root.resolve(strict=True) != root:
            return _report("installation")
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            return _check(root, fd, sites)
        finally:
            os.close(fd)
    except (OSError, ValueError, TypeError, KeyError, RecursionError, RuntimeError, BadZipFile):
        return _report("installation")


def timed_check(root, sites):
    previous = signal.signal(signal.SIGALRM, _expire)
    try:
        signal.alarm(90)
        return check(root, sites)
    except _Deadline:
        return _report("timeout")
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def describe(row):
    print("포털 연결 진단 ·", row["checked_at"])
    if row["release"]:
        print(row["release"], "·", "표준판" if row["edition"] == "standard" else "Google 연동판")
    for phase, title in (("before", "내부"), ("https", "HTTPS"), ("after", "내부 재확인")):
        if phase in row["rounds"]:
            values = row["rounds"][phase]
            print(title, "· 서비스", values["health"], "· 교수자", values["instructor"], "· 학생", values["student"])
    print(ACTIONS[row["code"]])


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "사용법  python3.12 -ISB Portal-Check.pyz [--root 전체경로] [--json]\n")


def main(sites):
    cli = _Parser(allow_abbrev=False, description="설치한 Autograde 포털의 내부·HTTPS 응답을 비교합니다.")
    cli.add_argument("--root", action="append", help="서버 설치 폴더의 절대 경로")
    cli.add_argument("--json", action="count", default=0, help="오프라인 진단 화면에서 열 수 있는 한 줄 출력")
    args = cli.parse_args()
    if (not __debug__ or not sys.flags.isolated or not sys.flags.no_site or not sys.flags.dont_write_bytecode
            or sys.version_info[:2] != (3, 12) or not os.getuid() or os.getuid() != os.geteuid()):
        cli.exit(2, "일반 설치 계정으로 Python 3.12와 -ISB 옵션을 사용하세요.\n")
    if args.json > 1 or args.root and len(args.root) != 1:
        cli.error("")
    if args.root:
        value = args.root[0]
    else:
        print("서버 설치 폴더 전체 경로 > ", file=sys.stderr, flush=True, end="")
        value = sys.stdin.readline(2050).rstrip("\r\n")
    if not value or len(value) > 2048:
        cli.error("")
    result = timed_check(Path(value), sites)
    if args.json:
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    else:
        describe(result)
    return 0 if result["ok"] else 1
