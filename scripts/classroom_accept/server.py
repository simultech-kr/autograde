"""Issue a seat request only after a complete, stable Inspect.pyz live check."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import re
import sys

RELEASE = "3405e7cc80d5"
TARGETS = ("ubuntu-amd64", "ubuntu-arm64", "macos-arm64")
EDITIONS = ("standard", "google")
SCHEMA = "autograde.seat-request.v1"


def adapt(name, body):
    """Adapt the reviewed inspector for the lab folder and its single new output.

    This keeps both of its installation checks, all route probes, TLS checks,
    the installed-asset comparisons, and its no-replacement publisher intact.
    The observer receives the same in-memory assets compared across all three
    rounds. It does not re-read URLs or fetch another page after unlocking.
    """
    if name == "scripts/portal_health/engine.py":
        expected = "a2ad99d72daba6ea486ccda9e5c2d51022500cca6b7232509edc4bf70e8727a3"
        changes = (
            (b"*, tls_context=None, installed_digest=None):",
             b"*, tls_context=None, installed_digest=None, matched=None):"),
            (b'    return dict(ok=code == "ok",',
             b'    if code == "ok" and matched is not None:\n'
             b'        matched(reference)\n'
             b'    return dict(ok=code == "ok",'),
        )
    elif name == "scripts/inspection/cli.py":
        expected = "9d3301a4864ca1120dc57d4d0db5163d8cbd8c57c3bdc964da9a990708eff62f"
        changes = (
            (b'profile["web_url"], installed_digest=installed)',
             b'profile["web_url"], installed_digest=installed,\n'
             b'                                 matched=lambda pages: site.record(profile, pages))'),
            (b'if base.name == "site" and (base.parent / "SHA256SUMS").is_file():',
             b'if base.name in ("site", "lab") and (base.parent / "SHA256SUMS").is_file():'),
            (b'{"report.json", "review.json", "installed.cdx.json"}:',
             b'{"report.json", "review.json", "installed.cdx.json", "room.json"}:'),
        )
    else:
        raise ValueError("검사기 모듈 이름을 확인하세요.")
    if sha256(body).hexdigest() != expected:
        raise ValueError("기존 검사기의 버전과 파일을 대조하세요.")
    for before, after in changes:
        if body.count(before) != 1:
            raise ValueError("검사기의 연결 지점을 확인하세요.")
        body = body.replace(before, after)
    compile(body, name, "exec")
    return body


class _Observation:
    """Per-run view of current_site. Keep the request separate from the public report."""

    def __init__(self, site):
        self._site = site
        self.request = None

    def __getattr__(self, key):
        return getattr(self._site, key)

    def record(self, profile, pages):
        from scripts.inspection import cli
        if self.request is not None or set(pages) != set(cli.engine.SHELLS):
            raise ValueError
        assets = {}
        for role, items in pages.items():
            if not isinstance(items, dict) or not 2 <= len(items) <= cli.engine.LIMIT:
                raise ValueError
            kinds = set()
            for path, digest in items.items():
                match = cli.engine.ASSET.fullmatch(path)
                if not match or len(path) > 512 or not re.fullmatch("[0-9a-f]{64}", digest):
                    raise ValueError
                kinds.add(match[1])
            if kinds != {"js", "css"}:
                raise ValueError
            assets[role] = sha256(cli.encode(items)).hexdigest()
        self.request = dict(web_url=profile["web_url"], api_url=profile["api_url"], assets=assets)


class _WrongTarget(ValueError):
    pass


def _paths(cli, output, root, tool):
    if not root.is_absolute() or ".." in root.parts or root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError
    cli.validate_destination(output, root, tool)
    return tuple((s.st_dev, s.st_ino) for s in (root.lstat(), output.parent.lstat()))


def publish(site, profiles, root, output, tool, edition, target, ticket):
    """Do not publish a seat request on a partial, offline or changed observation."""
    from scripts.inspection import cli
    if (site.RELEASE != RELEASE or target not in TARGETS or edition not in EDITIONS
            or not re.fullmatch("[0-9a-f]{32}", ticket)):
        raise ValueError
    try:
        if cli.packages.target(target.split("-")[0]) != target:
            raise _WrongTarget
    except cli.packages.Stopped:
        raise _WrongTarget from None
    parents = _paths(cli, output, root, tool)
    capture = _Observation(site)
    row, files = cli.check(root, capture, profiles, edition, True, ticket)
    if row["packages"] == "target" or row["target"] not in (target, None):
        raise _WrongTarget
    if (files["report.json"] != cli.encode(row) or row["release"] != RELEASE or row["edition"] != edition
            or row["scope"] != "live" or row["ticket"] != ticket or row["production_approved"] is not False
            or "room" in row or "room.json" in files):
        raise ValueError
    digest = None
    if row["ok"]:
        if (capture.request is None or row["target"] != target or row["installation"] != "verified"
                or row["packages"] != "verified" or row["portal"] != "ok" or row["routes"] != "passed"
                or row["internal"] != [] or row["https"] != []
                or set(files) != {"report.json", "review.json", "installed.cdx.json"}):
            raise ValueError
        data = cli.encode(dict(schema=SCHEMA, release=RELEASE, edition=edition, target=target,
                               ticket=ticket, checked_at=row["checked_at"], **capture.request))
        files["room.json"] = data
        digest = sha256(data).hexdigest()
    row["room"] = digest
    files["report.json"] = cli.encode(row)
    if _paths(cli, output, root, tool) != parents:
        raise ValueError
    cli.save(output, root, tool, files)
    return row["ok"], files["report.json"]


class _Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "사용법  python3.12 -ISB Lab.pyz --expect standard|google "
                     "--target ubuntu-amd64|ubuntu-arm64|macos-arm64 --ticket 32자리 "
                     "[--root 설치경로] --save [새폴더]\n")


def _path(value, prompt):
    if value is None:
        print(prompt + " > ", end="", file=sys.stderr, flush=True)
        value = sys.stdin.readline(2050).rstrip("\r\n")
    if (not value.startswith("/") or len(value) > 2048 or ".." in Path(value).parts
            or any(ord(c) < 32 for c in value)):
        raise ValueError
    return Path(value)


def main():
    from scripts.inspection import cli
    import current_site
    import selections

    parser = _Parser(allow_abbrev=False, description="수업 서버와 연결을 점검하고 학생 좌석용 확인 파일을 만듭니다.")
    parser.add_argument("--expect", action="append", required=True, choices=EDITIONS)
    parser.add_argument("--target", action="append", required=True, choices=TARGETS)
    parser.add_argument("--ticket", action="append", required=True)
    parser.add_argument("--root", action="append", help="설치 폴더의 절대 경로. 생략하면 직접 입력")
    parser.add_argument("--save", action="append", required=True, nargs="?", help="결과를 저장할 새 폴더. 경로 생략 시 직접 입력")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform in ("linux", "darwin")
            and os.getuid() == os.geteuid() != 0):
        parser.exit(2, "설치 전용 일반 계정과 Python 3.12 -ISB로 실행하세요.\n")
    if (any(len(v or []) > 1 for v in vars(args).values())
            or not re.fullmatch("[0-9a-f]{32}", args.ticket[0])):
        parser.error("")
    os.umask(0o077)
    try:
        root = _path(args.root[0] if args.root else None, "서버 설치 폴더의 절대 경로")
        output = _path(args.save[0], "점검 결과를 저장할 새 폴더의 절대 경로")
        ok, raw = publish(current_site, selections.PROFILES, root, output, Path(sys.argv[0]),
                          args.expect[0], args.target[0], args.ticket[0])
    except _WrongTarget:
        parser.exit(2, "선택한 기종과 서버의 운영체제·CPU가 다릅니다. 접속 점검 대상과 설치판을 확인하세요.\n")
    except (KeyboardInterrupt, *cli.KNOWN):
        parser.exit(2, "점검을 마치지 못했습니다. 설치 경로와 저장 권한을 확인하고 설치 폴더와 도구 밖의 새 폴더를 지정하세요.\n")
    sys.stdout.buffer.write(raw)
    if ok:
        print("접속 주소가 담긴 room.json만 시험 좌석으로 옮기세요. 나머지 파일은 담당자가 보관하세요.", file=sys.stderr)
    else:
        print("점검에 실패했습니다. report.json에서 조치할 항목을 확인하세요. 좌석용 파일은 만들지 않았습니다.", file=sys.stderr)
    return 0 if ok else 1
