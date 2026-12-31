"""Read-only institution inventory, using a release-specific reference packed with this command."""
from argparse import ArgumentParser
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import signal
import sys
from zipfile import BadZipFile

from scripts.installation_review import python_env, report, web
from scripts.installed_pack import npm_tree, wheels

GOOD = {"present", "optional_absent", "tool"}
SCHEMA = "autograde.installed-pack.v1"
MESSAGES = {
    "path": "일반 설치 계정으로 설치 폴더의 실제 전체 경로와 소유자 전용 권한을 확인하세요.",
    "state": "설치 상태와 갱신 중 여부를 확인하세요. 실행 중인 설치·복원 작업은 끝난 뒤 점검하세요.",
    "release": "설치본 지문이 다릅니다. 운영 이력판 3405e7cc80d5 전용 도구입니다.",
    "edition": "설치판 기록을 확인하세요. 표준판과 Google 연동판을 지원합니다.",
    "target": "설치 기종과 실행 환경을 확인하세요. Apple Silicon 또는 Ubuntu 24.04 ARM64·AMD64를 지원합니다.",
    "source": "설치 원본 또는 패키지 목록이 다릅니다. 현장 점검으로 설치 파일을 대조하세요.",
    "python": "서버의 Python 3.12 가상환경, 설치 파일과 패키지 기록을 확인하세요.",
    "web": "Next.js 빌드, 내장 semver 교체 및 웹 설치 파일을 확인하세요.",
    "changed": "검사 중 설치 상태가 바뀌었습니다. 동일한 설치 경로에서 작업이 끝난 뒤 다시 실행하세요.",
    "timeout": "점검 시간이 180초를 넘었습니다. 서버 부하와 저장 장치 상태를 확인하세요.",
    "size": "목록 외 항목이 많습니다. 해당 설치판의 원본으로 설치 경로를 먼저 점검하세요.",
}


class Stopped(Exception):
    pass


def _require(condition, phase):
    if not condition:
        raise Stopped(phase)


def target(system):
    machine = os.uname().machine
    if sys.platform == "darwin" and machine == "arm64" and system == "macos":
        return "macos-arm64"
    if sys.platform == "linux" and system == "ubuntu" and machine in ("x86_64", "aarch64"):
        os_release = platform.freedesktop_os_release()
        if os_release.get("ID") == "ubuntu" and os_release.get("VERSION_ID") == "24.04":
            return "ubuntu-" + ("amd64" if machine == "x86_64" else "arm64")
    raise Stopped("target")


def _read_rows(root, source, site, spec, manifest):
    def pinned(name):
        raw = site._read(source, name, 16 << 20)
        _require(sha256(raw).hexdigest() == manifest[name], "source")
        return raw

    venv, folder = root / ".venv", root / "source/web"
    pins = pinned("release/server-requirements.txt")
    wheel = pinned(site.WHEEL)
    lock, project = pinned("web/package-lock.json"), pinned("web/package.json")
    try:
        py = python_env.inspect(venv, pins, wheel)
        _require(set(python_env._requirements(pins, 12)) == spec["python"].keys(), "source")
        # pip alone is not release-pinned. If it cannot be identified we cannot describe this environment.
        _require(all(r["name"] != "pip" or r["status"] == "tool" for r in py), "python")
        wheels.verify(venv, py, {name: pair[0] for name, pair in spec["python"].items()})
    except (ValueError, OSError):
        raise Stopped("python") from None
    try:
        node = web.inspect(folder, lock, project)
        _require(spec["npm"].keys() <= web._expected(lock, project).keys(), "source")
        npm_tree.verify(folder, node, {name: pair[0] for name, pair in spec["npm"].items()})
    except (ValueError, OSError):
        raise Stopped("web") from None
    rows = [dict(r, ecosystem="python", dev=False, optional=False) for r in py]
    rows.extend(dict(r, ecosystem="npm", first_party=False) for r in node)
    return rows


def inspect(root, site, profiles):
    _require(root.is_absolute() and ".." not in root.parts and root.resolve(strict=True) == root, "path")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        _require(info.st_uid == os.getuid() and not info.st_mode & 0o077, "path")
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            before = site._metadata(fd)
            profile = site._object(before[1])
        except (ValueError, OSError):
            raise Stopped("state") from None
        manifest = site._object(site._read(fd, site.MANIFEST, 128 << 10))
        pin = site._digest(manifest)
        editions = [k for k, v in site.MANIFESTS.items() if v == pin]
        _require(len(editions) == 1, "release")
        edition = editions[0]
        stage = site._inspect(root, edition)
        _require(stage == "verified", stage)
        machine = target(profile.get("platform"))
        spec = profiles[edition + "-" + machine]
        _require((spec["edition"], spec["target"]) == (edition, machine), "target")

        def stable():
            _require(root.resolve(strict=True) == root and os.path.samestat(info, root.lstat())
                     and site._metadata(fd) == before, "changed")

        stable()
        with site._dir(fd, "source") as source:
            rows = _read_rows(root, source, site, spec, manifest)
            stable()
            # Re-observe both trees. Never combine rows from two distinct runs of the installer.
            _require(rows == _read_rows(root, source, site, spec, manifest), "changed")
        _require(site._inspect(root, edition) == "verified", "changed")
        stable()
        return rows, spec
    finally:
        os.close(fd)


def summary(rows, spec, release):
    errors = {"python": 0, "npm": 0}
    components = []
    for row in rows:
        kind, name = row["ecosystem"], row["name"]
        key = name if kind == "python" else row["path"]
        notice = spec[kind].get(key, (None, None))[1]
        if row["status"] == "unexpected":
            errors[kind] += 1
            name = "unexpected-" + kind + "-" + str(errors[kind])
            notice = None
        components.append(dict(ecosystem=kind, name=name, version=row["version"], status=row["status"],
                               direct_notice=notice))
    return dict(schema=SCHEMA, release=release, edition=spec["edition"], target=spec["target"],
                checked_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                code="ok" if all(r["status"] in GOOD for r in rows) else "difference",
                components=components, production_approved=False)


def inventory(rows, spec, release):
    _require(all(r["status"] in GOOD for r in rows), "state")
    bom = report.cyclonedx(dict(components=rows, release=release, kit_sha256=spec["installer"],
                                changed_sources=[], passed=True))
    for key, value in (("target", spec["target"]), ("edition", spec["edition"]),
                       ("input-bom-sha256", spec["reference"]), ("license-review-complete", "false"),
                       ("installed-next-vendor", "semver@7.8.6")):
        bom["metadata"]["properties"].append({"name": "autograde:" + key, "value": value})
    return bom


def _expire(*_):
    raise Stopped("timeout")


class _Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "사용법  python3.12 -ISB Installed-Pack.pyz [--root 전체경로] [--cyclonedx]\n")


def main(site, profiles):
    parser = _Parser(description="Autograde 운영 이력판의 Python·웹 설치 패키지를 대조합니다.", allow_abbrev=False)
    parser.add_argument("--root", action="append", help="서버 설치 폴더 전체 경로")
    parser.add_argument("--cyclonedx", action="count", default=0, help="일치할 때만 CycloneDX 1.6 JSON 출력")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.exit(2, "일반 설치 계정과 Python 3.12 -ISB 옵션이 필요합니다.\n")
    if args.cyclonedx > 1 or args.root and len(args.root) > 1:
        parser.error("")
    if args.root:
        value = args.root[0]
    else:
        print("서버 설치 폴더 전체 경로 > ", file=sys.stderr, end="", flush=True)
        value = sys.stdin.readline(2050).rstrip("\r\n")
    if not value or len(value) > 2048:
        parser.error("")
    previous = signal.signal(signal.SIGALRM, _expire)
    try:
        signal.alarm(180)
        rows, spec = inspect(Path(value), site, profiles)
        result = summary(rows, spec, site.RELEASE)
        line = json.dumps(result, sort_keys=True, separators=(",", ":"))
        _require(len(line) < 128 << 10, "size")
        if result["code"] != "ok":
            if args.cyclonedx:
                print("설치 차이가 있어 구성 명세를 만들지 않았습니다. 기본 점검 결과부터 확인하세요.", file=sys.stderr)
            else:
                print(line)
            return 1
        if args.cyclonedx:
            sys.stdout.buffer.write(report.encode(inventory(rows, spec, site.RELEASE)))
        else:
            print(line)
        return 0
    except Stopped as exc:
        print(MESSAGES.get(str(exc), MESSAGES["state"]), file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, TypeError, RecursionError, RuntimeError, BadZipFile):
        print(MESSAGES["path"], file=sys.stderr)
        return 2
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
