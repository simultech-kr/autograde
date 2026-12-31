"""Read one institution installation under a shared lock, optionally compare its live responses."""
from argparse import ArgumentParser
import ctypes
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from scripts.deploy.installation_profile import validate_profile
from scripts.inspection.routes import probe
from scripts.installed_pack import cli as packages
from scripts.installation_review import report
from scripts.portal_health import engine

SCHEMA = "autograde.inspection.v1"
SKIP = "not_checked"
PORTALS = {"next": "health", "student_portal": "student", "instructor_portal": "instructor"}
KNOWN = (OSError, TypeError, ValueError, KeyError, BadZipFile, RuntimeError, OverflowError)


def encode(value):
    return (json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode()


def initial(site, edition, online, ticket):
    return dict(schema=SCHEMA, release=site.RELEASE, edition=edition, scope="live" if online else "local",
                ticket=ticket, installation="path", packages=SKIP, target=None, present=None,
                tools=None, optional=None, notices=None, portal=SKIP, rounds={}, routes=SKIP,
                internal=None, https=None, ok=False, production_approved=False)


def _network(profile, site, fd):
    def installed(path):
        if not engine.ASSET.fullmatch(path):
            raise ValueError
        name = "source/web/.next/static/" + path.removeprefix(engine.STATIC)
        try:
            return sha256(site._read(fd, name, 2 << 20)).hexdigest()
        except FileNotFoundError:
            return None

    # Never run code from the installation, submit an account, or follow links to other sites.
    flags = probe(profile)
    live = engine.inspect_portal("http://127.0.0.1:18082", profile["web_url"], installed_digest=installed)
    return merge_routes(site, flags, live)


REASON = re.compile(
    r"ok|http_[1-5][0-9]{2}|timeout|connection|tls|size|content_type|health_response|title|malformed_html|"
    r"unexpected_base|too_many_assets|assets_mismatch|"
    r"(?:js|css)_(?:invalid_path|missing|http_[1-5][0-9]{2}|timeout|connection|tls|size|content_type|html|empty|mismatch)"
)


def merge_routes(site, flags, live):
    if set(live) != {"rounds", "code", "ok"} or set(flags) != {"internal", "https"}:
        raise ValueError
    rounds = live["rounds"]
    if set(rounds) != {"before", "https", "after"}:
        raise ValueError
    for values in rounds.values():
        if set(values) != set(PORTALS.values()) or not all(REASON.fullmatch(value) for value in values.values()):
            raise ValueError
    expected = ("unstable" if rounds["before"] != rounds["after"] else
                "internal" if set(rounds["before"].values()) != {"ok"} else
                "https" if set(rounds["https"].values()) != {"ok"} else "ok")
    if live["code"] != expected or live["ok"] is not (expected == "ok"):
        raise ValueError
    failed = {}
    for side, stages in (("internal", ("before", "after")), ("https", ("https",))):
        values = dict(flags[side])
        if set(values) != set(site.ROUTES) - PORTALS.keys():
            raise ValueError
        for route, key in PORTALS.items():
            values[route] = all(rounds[stage][key] == "ok" for stage in stages)
        if set(values) != set(site.ROUTES) or not all(type(v) is bool for v in values.values()):
            raise ValueError
        failed[side] = sorted(key for key, ok in values.items() if not ok)
    passed = not any(failed.values()) and live["code"] == "ok"
    return dict(**failed, routes="passed" if passed else "failed", rounds=rounds, portal=live["code"], ok=passed)


class Deadline(Exception):
    pass


def _alarm(*_):
    raise Deadline


def _observe(root, site, profiles, edition, online, ticket, fd):
    row = initial(site, edition, online, ticket)
    info = os.fstat(fd)
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        return row, {}
    phase = "installation"
    row["installation"] = "state"
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        original = site._metadata(fd)

        def unchanged():
            return (root.resolve(strict=True) == root and os.path.samestat(root.lstat(), info)
                    and site._metadata(fd) == original)

        row["installation"] = site._inspect(root, edition)
        if row["installation"] != "verified":
            return row, {}
        if not unchanged():
            raise ValueError
        phase = "packages"
        records, spec = packages.inspect(root, site, profiles)
        if not unchanged() or spec["edition"] != edition:
            return dict(initial(site, edition, online, ticket), installation="changed"), {}
        summary = packages.summary(records, spec, site.RELEASE)
        if summary["code"] != "ok":
            return dict(row, packages="difference", target=spec["target"]), {"review.json": encode(summary)}
        counts = summary["components"]
        row.update(packages="verified", target=spec["target"],
                   present=sum(r["status"] == "present" for r in counts),
                   tools=sum(r["status"] == "tool" for r in counts),
                   notices=sum(r["status"] == "present" and r["direct_notice"] is False for r in counts),
                   optional=sum(r["status"] == "optional_absent" for r in counts))
        files = {"review.json": encode(summary),
                 "installed.cdx.json": report.encode(packages.inventory(records, spec, site.RELEASE))}
        if not online:
            return dict(row, ok=True), files

        phase = "address"
        profile = validate_profile(site._object(original[1]))
        if profile["install_dir"] != str(root) or profile["deployment"] != "institution":
            raise ValueError
        phase = "network"
        signal.alarm(90)
        try:
            outcome = _network(profile, site, fd)
        except Deadline:
            outcome = dict(portal="timeout")
        except KNOWN:
            outcome = dict(portal="error")
        # Keep even the failure report bound to this same, stable installation.
        phase = "recheck"
        signal.alarm(180)
        if not unchanged() or packages.inspect(root, site, profiles) != (records, spec) or not unchanged():
            raise ValueError
        return dict(row, **outcome), files
    except packages.Stopped as exc:
        code = str(exc)
        if phase == "packages" and code in {"target", "python", "web", "size"}:
            return dict(row, packages=code), {}
        return dict(initial(site, edition, online, ticket), installation="changed"), {}
    except Deadline:
        return dict(initial(site, edition, online, ticket), installation="timeout"), {}
    except KNOWN:
        if phase == "address":
            return dict(row, portal="address"), files
        status = "state" if phase == "installation" and row["installation"] == "state" else "changed"
        return dict(initial(site, edition, online, ticket), installation=status), {}


def check(root, site, profiles, edition, online, ticket):
    """No path, hostname, error text, OS user or server response is part of the receipt."""
    previous = signal.signal(signal.SIGALRM, _alarm)
    try:
        signal.alarm(180)
        if not root.is_absolute() or ".." in root.parts or root.resolve(strict=True) != root:
            raise ValueError
        fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        try:
            row, files = _observe(root, site, profiles, edition, online, ticket, fd)
        finally:
            os.close(fd)
    except Deadline:
        row, files = dict(initial(site, edition, online, ticket), installation="timeout"), {}
    except KNOWN:
        row, files = initial(site, edition, online, ticket), {}
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    row["checked_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return row, dict(files, **{"report.json": encode(row)})


def validate_destination(output, root, tool):
    base = tool.resolve().parent
    # The site command ships inside an integrity-checked desk. Keep every part pristine.
    if base.name == "site" and (base.parent / "SHA256SUMS").is_file():
        base = base.parent
    if (not output.is_absolute() or ".." in output.parts or output.parent.resolve(strict=True) != output.parent
            or not output.parent.is_dir() or os.path.lexists(output)
            or any(output.is_relative_to(p) for p in (root.resolve(), base))):
        raise ValueError


def save(output, root, tool, files):
    validate_destination(output, root, tool)
    # Publish the complete directory in one operation and never replace even an empty folder.
    libc = ctypes.CDLL(None, use_errno=True)
    with TemporaryDirectory(prefix=".inspection-", dir=output.parent) as stage:
        folder = Path(stage) / "report"
        folder.mkdir(mode=0o700)
        for name, data in files.items():
            if name not in {"report.json", "review.json", "installed.cdx.json"}:
                raise ValueError
            with (folder / name).open("xb") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        validate_destination(output, root, tool)
        src, dst = os.fsencode(folder), os.fsencode(output)
        if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
            code = libc.renamex_np(src, dst, 4)
        elif sys.platform == "linux" and hasattr(libc, "renameat2"):
            code = libc.renameat2(-100, src, -100, dst, 1)
        else:
            raise ValueError
        if code:
            raise OSError


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "사용법  python3.12 -ISB Inspect.pyz --expect standard|google [--online] "
                     "[--ticket 32자리] [--root 설치경로] [--save 새폴더]\n")


def main(site, profiles):
    cli = Parser(allow_abbrev=False, description="설치 파일과 패키지를 대조하고 선택 시 접속 경로도 점검합니다.")
    cli.add_argument("--expect", action="append", required=True, choices=site.MANIFESTS, help="처음 설치한 판")
    cli.add_argument("--root", action="append", help="설치 경로를 생략하면 직접 입력합니다.")
    cli.add_argument("--save", action="append", nargs="?", const="-", help="새 폴더에 결과 저장. 경로 생략 시 직접 입력")
    cli.add_argument("--ticket", action="append", help="현장 점검 화면에서 생성한 확인 번호")
    cli.add_argument("--online", action="count", default=0, help="내부 서비스와 설치 설정의 HTTPS 주소에 연결")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform in ("linux", "darwin")
            and os.getuid() == os.geteuid() != 0):
        cli.exit(2, "설치 전용 일반 계정과 Python 3.12 -ISB로 실행하세요.\n")
    os.umask(0o077)
    if any(len(v or []) > 1 for v in (args.expect, args.root, args.save, args.ticket)) or args.online > 1:
        cli.error("")
    ticket = args.ticket[0] if args.ticket else None
    if ticket is not None and not re.fullmatch("[0-9a-f]{32}", ticket):
        cli.error("")

    def path(value, prompt):
        if value is None:
            print(prompt + " > ", end="", file=sys.stderr, flush=True)
            value = sys.stdin.readline(2050).rstrip("\r\n")
        if not value or not value.startswith("/") or len(value) > 2048 or "\x00" in value or ".." in Path(value).parts:
            raise ValueError
        return Path(value)

    try:
        root = path(args.root[0] if args.root else None, "서버 설치 폴더의 절대 경로")
        tool = Path(sys.argv[0])
        if args.save:
            dest = path(None if args.save[0] == "-" else args.save[0], "점검 결과를 저장할 새 폴더의 절대 경로")
            validate_destination(dest, root, tool)
        row, files = check(root, site, profiles, args.expect[0], bool(args.online), ticket)
        if args.save:
            save(dest, root, tool, files)
    except (KeyboardInterrupt, *KNOWN):
        cli.exit(2, "점검을 마치지 못했습니다. 설치 경로와 저장 권한을 확인하고 설치 폴더와 도구 밖의 새 폴더를 지정하세요.\n")
    sys.stdout.buffer.write(files["report.json"])
    return 0 if row["ok"] else 1
