"""Offline Next.js runtime for the synthetic Mac bicycle lesson.

Only the build needs SWC and TypeScript.  The staged portal uses the normal
Next CLI on loopback, without npm, native addons, a checkout or build cache.
All files are for internal evaluation, pending redistribution review.
"""
from __future__ import annotations

from base64 import b64encode
from hashlib import file_digest, sha256, sha512
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
OFFLINE = ROOT.parent / "output/Autograde-Python-R10.49.19/operations/offline/standard/macos-arm64.zip"
ARCHIVE = "2583a79d99739eb6b4734ae0a42b1f465174ccda5e3986822ce67eaced1bf792"
LOCK = "599c40078d5f7640daece09de146cc47852475b19b74f1cf66a7d0adead85bf6"
PACKAGE = "3c4b984eadc04ccb20a2fb3ddcfdcc0d1449a1744d70680f2401d0217323a9fc"
CONFIG = "27e11bccdabc9a4ff3b04c1748301101c9541c8839839795805ca67c8346854d"
TOOL = "a0179049aad8ac9f2e77a4ef0f883e83277cd675ac62d65982102e6ad416392d"
NODE_HOME = ROOT / ".cache/node-v26.13.0-darwin-arm64"
NODE = "533bd644c5ae0e0ea3a80e433aad16b817447ccba1e1eea701875eac80cb75d4"
DRIVER = "01664f317e265db40aafb46abcc7c3800fda6f315a07349219d9041da0722e8b"
LICENSE = "8e603aa87c70d36e497004f0dec63111511cb61b7d65ace12e10ea791599286c"
BUILD_ONLY = {"@next/swc-darwin-arm64", "typescript", "undici-types", "csstype"}
GENERATED = ("node_modules", ".next", "next.config.mjs")


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _pinned(path, expected):
    _check(path.is_file() and path.resolve() == path, f"웹 구성 파일 경로를 확인하세요. {path.name}")
    with path.open("rb") as stream:
        _check(file_digest(stream, "sha256").hexdigest() == expected,
               f"웹 구성 파일이 검증본과 다릅니다. {path.name}")


def _node(dest, node):
    if node is not None:
        # The Playwright driver installed by the Python stage already contains
        # this Node executable and its complete upstream license bundle.
        node = Path(node)
        _pinned(node, DRIVER)
        _pinned(node.parent / "LICENSE", LICENSE)
        _check(os.access(node, os.X_OK), "내장 Node 실행 권한을 확인하세요.")
        return node, "26.15.0", DRIVER
    (dest / "bin").mkdir()
    for name, digest in (("bin/node", NODE), ("LICENSE", LICENSE)):
        _pinned(NODE_HOME / name, digest)
        shutil.copyfile(NODE_HOME / name, dest / name, follow_symlinks=False)
        _pinned(dest / name, digest)
    (dest / "bin/node").chmod(0o700)
    return dest / "bin/node", "26.13.0", NODE


def _unpack(directory, row, raw):
    # npm tarballs contain a single packaging prefix. The OS sees only
    # regular files, no package scripts, links, ownership or executable bits.
    _check("sha512-" + b64encode(sha512(raw).digest()).decode() == row["integrity"],
           "웹 패키지가 잠금 파일과 다릅니다.")
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as inputs:
        for item in inputs:
            if item.isdir():
                continue
            prefix, _, name = item.name.partition("/")
            _check(item.isfile() and not item.issparse() and prefix not in ("", ".", "..")
                   and "\\" not in item.name and all(p not in ("", ".", "..") for p in name.split("/")),
                   "웹 패키지 내부 파일 경로가 잘못되었습니다.")
            if name.endswith(".map"):
                continue
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                shutil.copyfileobj(inputs.extractfile(item), output)
    _check(json.loads((directory / "package.json").read_bytes())["version"] == row["version"],
           "웹 패키지 버전이 다릅니다.")


def _modules(web):
    _pinned(web / "package-lock.json", LOCK)
    _pinned(web / "package.json", PACKAGE)
    packages = json.loads((web / "package-lock.json").read_bytes())["packages"]
    build, runtime = [], {}
    with OFFLINE.open("rb") as src:
        _check(file_digest(src, "sha256").hexdigest() == ARCHIVE, "검증한 Mac 표준판 의존성 ZIP을 사용하세요.")
        with ZipFile(src) as z:
            for key, row in packages.items():
                if not key:
                    continue
                name = key.removeprefix("node_modules/")
                if row.get("optional") or row.get("dev"):
                    if name not in BUILD_ONLY and not name.startswith("@types/"):
                        continue
                    build.append(web / key)
                else:
                    runtime[name] = {k: row[k] for k in ("version", "license", "integrity")}
                member = "npm/" + name + "/" + row["resolved"].rsplit("/", 1)[1]
                _unpack(web / key, row, z.read(member))
    return build, runtime


def _vendor(web, action):
    script = ROOT / "scripts/next_semver_rebuild.py"
    _pinned(script, TOOL)
    # Use the exact same semver replacement and post-build check as the
    # institutional server. Both operations use local files only.
    result = subprocess.check_output(
        [sys.executable, "-ISB", script, action, "--web", web,
         "--candidate", ROOT / "scripts/deploy/web_vendor"], timeout=60)
    receipt = json.loads(result)
    _check(receipt["action"] == action and receipt["ok"] is True and receipt["production_approved"] is False,
           "Next.js 내장 구성 요소 검증에 실패했습니다.")
    return receipt


def _clean_output(web):
    build = web / ".next"
    _check((build / "BUILD_ID").is_file(), "Next.js 프로덕션 빌드가 없습니다.")
    for name in ("types", "cache", "diagnostics"):
        if (build / name).is_dir():
            shutil.rmtree(build / name)
    for name in ("trace", "trace-build"):
        (build / name).unlink(missing_ok=True)
    # Webpack uses absolute source keys in both RSC chunks and their client
    # reference manifests. Normalize both together. Never rewrite public assets.
    prefix = os.fsencode(web)
    for path in build.rglob("*"):
        _check(not path.is_symlink(), "Next.js 빌드에 링크가 있습니다.")
        if path.is_dir():
            continue
        _check(path.is_file() and path.stat().st_nlink == 1, "빌드 결과는 일반 파일이어야 합니다.")
        data = path.read_bytes()
        if prefix in data:
            _check(not path.is_relative_to(build / "static") and path.suffix in (".js", ".json"),
                   "공개 웹 파일에 빌드 경로가 포함되어 있습니다.")
            data = data.replace(prefix, b"/autograde/web")
            path.write_bytes(data)
        _check(b"/Users/" not in data and b"/private/var/folders/" not in data,
               "웹 빌드에서 개발 환경 경로를 발견했습니다.")


def _build(web, scratch, node):
    # The reviewed configuration has no runtime TS semantics. Supply its JS
    # equivalent so 'next start' never needs to fetch or execute native SWC.
    _pinned(web / "next.config.ts", CONFIG)
    source = (web / "next.config.ts").read_text(encoding="utf-8")
    source = source.replace('import type { NextConfig } from "next";', "").replace(": NextConfig", "")
    (web / "next.config.mjs").write_text(source, encoding="utf-8")
    build_only, packages = _modules(web)
    _vendor(web, "apply")
    env = dict(PATH=str(node.parent) + ":/usr/bin:/bin", TMPDIR=str(scratch), HOME=str(scratch),
               NEXT_TELEMETRY_DISABLED="1", NEXT_DISABLE_SWC_WASM="1",
               NODE_ENV="production", npm_config_offline="true")
    subprocess.run([node, "node_modules/next/dist/bin/next", "build", "--webpack"], cwd=web, env=env,
                   stdin=subprocess.DEVNULL, check=True, timeout=420)
    vendor = _vendor(web, "verify")
    for path in sorted(build_only, key=lambda p: len(p.parts), reverse=True):
        shutil.rmtree(path)
    modules = web / "node_modules"
    for path in modules.rglob("*"):
        _check(not path.is_symlink() and (path.is_dir() or path.is_file()), "웹 모듈에 링크가 있습니다.")
        if path.name.endswith((".d.ts", ".d.cts", ".d.mts")):
            path.unlink()
    _clean_output(web)
    return packages, vendor


def stage(web: Path, dest: Path, *, node: Path | None = None) -> dict:
    """Stage a fresh source/web and a new Node/notice directory. No npm or network.

    With node=..., use the packaged Playwright driver and put its parent
    directory on PATH at launch. Otherwise use dest/bin. Do not ship the
    external development tree or its environment.
    """
    _check(sys.platform == "darwin" and platform.machine() == "arm64", "Apple Silicon Mac에서 준비하세요.")
    web, dest = Path(web).absolute(), Path(dest).absolute()
    _check(web.is_dir() and web.resolve() == web and web != ROOT / "web" and dest.parent.is_dir()
           and dest.parent.resolve() == dest.parent and not os.path.lexists(dest)
           and not dest.is_relative_to(web) and not any(os.path.lexists(web / name) for name in GENERATED),
           "기존 빌드가 없는 시연용 web 폴더와 새 실행 폴더를 지정하세요.")
    _check(all(not entry.is_symlink() and (entry.is_dir() or entry.is_file())
               and not entry.name.startswith(".") for entry in web.rglob("*")),
           "시연용 웹 소스에는 링크나 숨김 파일을 넣을 수 없습니다.")
    css = web.parent / "src/autograde/web_tokens.css"
    _check(css.is_file() and css.resolve() == css, "공통 포털 스타일을 확인하세요.")
    with TemporaryDirectory(dir=web.parent, prefix=".portal-") as tmp, TemporaryDirectory(dir=dest.parent) as tools:
        scratch = Path(tmp)
        out = Path(tools)
        exe, version, digest = _node(out, node)
        work = scratch / "source/web"
        shutil.copytree(web, work)
        tokens = work.parent / "src/autograde/web_tokens.css"
        tokens.parent.mkdir(parents=True)
        shutil.copyfile(css, tokens)
        seat = css.with_name("instructor_seat.js")
        if seat.exists() or seat.is_symlink() or (web / "src/app/useFacultySession.ts").exists():
            _check(seat.is_file() and seat.resolve() == seat, "공통 교수자 세션 파일을 확인하세요.")
            shutil.copyfile(seat, tokens.with_name(seat.name))
        notice = css.with_name("maintenance_notice.js")
        if notice.exists() or notice.is_symlink() or (web / "src/components/MaintenanceNotice.tsx").exists():
            _check(notice.is_file() and notice.resolve() == notice, "공통 점검 안내 파일을 확인하세요.")
            shutil.copyfile(notice, tokens.with_name(notice.name))
        packages, vendor = _build(work, scratch, exe)
        report = dict(node=version, node_sha256=digest, shared_driver=node is not None,
                      next=packages["next"]["version"], packages=len(packages), lock_sha256=LOCK,
                      offline_sha256=ARCHIVE, production_approved=False, license_review_complete=False)
        (out / "web-runtime.json").write_text(json.dumps(
            dict(report, modules=packages, embedded_semver=vendor), sort_keys=True, indent=2) + "\n", encoding="utf-8")
        # Move only completed outputs into the source copy, not compiler scratch
        # files. The enclosing installer owns the entire private staging tree.
        for name in GENERATED:
            _check(not os.path.lexists(web / name), "웹 설치 경로에 기존 결과가 있습니다.")
            (work / name).rename(web / name)
        _check(not os.path.lexists(dest), "실행 폴더가 이미 있습니다.")
        out.rename(dest)
    return report
