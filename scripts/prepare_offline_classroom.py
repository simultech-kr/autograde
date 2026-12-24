"""Transfer the shared R10.47 through R10.48.1 Python 3.12 and Next dependencies to a teaching host.

Run with python3.12 -ISB. Both computers need a matching pair of originals.
The existing v1 ZIP uses R10.47 as its dependency baseline. Its contents do
not include a server, runner, npm indexes, registry settings or credentials.
Only prepare may download files, unless --local-only is used.
"""
from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.parse
import urllib.request
import zipfile


KIT = "Autograde-Institution-Python.tar.gz"
RUNNER = "check-python-institution.pyz"
PINS = {
    KIT: "40173da9e1d9fa5b4f6327c9431aeb7dff69e3a7f1911bb1321bad63f4b44b9d",
    RUNNER: "8e1eab205075eefe8cea8ab7f3e54f979a6476b45a46c10b69eb0f82e59b8af6",
}
BASELINE = "R10.47"
RELEASE_PAIRS = {
    BASELINE: PINS,
    "R10.48": {
        KIT: "2aaa94aa7a026416c1c536a8cfa6365533830664dbe52ed04eb11571ec7ee895",
        RUNNER: "873a91fec746a917a341ae9ac9f67b8a8057fd9a834ab79dc3182be10a8e6875",
    },
    "R10.48.1": {
        KIT: "e7b921160a03e1a2ced11b39f750ae249bb72a4edf711aed16cf850988775d30",
        RUNNER: "873a91fec746a917a341ae9ac9f67b8a8057fd9a834ab79dc3182be10a8e6875",
    },
}
# Do not admit a new server by matching just the selected wheel/tarball count.
# Every dependency input and both platform manifests must match the baseline.
LOCK_PINS = {
    "qa-requirements.txt": "a9b45fd1379d4d31cd7765c0a8b53b547b42762ba359d6aaaf0af949e726f428",
    "server-requirements.txt": "3f9e5e63df35cf0a22732bf6e1c943e58ca073f444f2ef11efded90bd5f257e4",
    "package.json": "3c4b984eadc04ccb20a2fb3ddcfdcc0d1449a1744d70680f2401d0217323a9fc",
    "package-lock.json": "3918492571672e7b6b8471cb97b9799499680a4cc28f765736ef8f3f6a861554",
    "uv.lock": "b93609241cfcbecff6933138257cbd873d169f639c5b9e59ac8e03671b8390a9",
}
MANIFEST_PINS = {
    "ubuntu-amd64": "49e9ef1e3535e44c24477044470158ef3a7c5da5fb1c1127550d37c12dbc96d8",
    "macos-arm64": "7afa4f3460e62bcff67fb1489fb5a40a33cebd7bd508af659562b9c734f37c1f",
}
TARGETS = {
    "ubuntu-amd64": ("linux", "x64", "glibc", "linux-x64-gnu", "linux-x64",
                     "manylinux2014_x86_64.manylinux_2_17_x86_64", "manylinux_2_34_x86_64"),
    "macos-arm64": ("darwin", "arm64", "", "darwin-arm64", "darwin-arm64",
                    "macosx_11_0_arm64", "macosx_11_0_arm64"),
}
MANIFEST = "dependencies.json"
# R10.47 has two transitive optional dependencies exclusive to the FreeBSD
# and WebContainers Sharp fallbacks. npm may prune both on native hosts.
WASM_ONLY = frozenset(("node_modules/@emnapi/runtime", "node_modules/@img/sharp-wasm32"))
MAX_FILE = 128 << 20
MAX_BUNDLE = 256 << 20


class Stop(Exception):
    pass


def check(condition, message):
    if not condition:
        raise Stop(message)


def _location(path):
    absolute = path.absolute()
    check(absolute.resolve() == absolute and not any(ord(c) < 32 for c in str(absolute)),
          "연결 경로를 제외한 실제 폴더를 지정하세요.")
    return absolute


def _new(path):
    dest = _location(path)
    check(dest.parent.is_dir() and not os.path.lexists(dest),
          "결과 경로가 이미 있거나 상위 폴더가 없습니다. 새 경로를 지정하세요.")
    return dest


def _input(path, limit):
    path = _location(path)
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= limit,
          "파일 크기와 링크 여부를 확인하세요.")
    stream = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
    if not os.path.samestat(info, os.fstat(stream.fileno())):
        stream.close()
        raise Stop("검사 중 파일이 변경되었습니다.")
    return stream


def local(path, limit):
    with _input(path, limit) as stream:
        data = stream.read(limit + 1)
    check(0 < len(data) <= limit, "파일 크기 제한을 확인하세요.")
    return data


def reviewed_release(folder):
    """Return the local release name and the exact dependency inputs it shares."""
    originals = {}
    candidates = RELEASE_PAIRS
    for name in (KIT, RUNNER):
        payload = local(folder / name, 16 << 20)
        digest = hashlib.sha256(payload).hexdigest()
        candidates = {label: pins for label, pins in candidates.items() if pins[name] == digest}
        check(candidates, f"{name}의 SHA-256을 확인하세요. 서버와 점검기는 같은 버전의 원본을 사용하세요.")
        originals[name] = payload
    with zipfile.ZipFile(io.BytesIO(originals[RUNNER])) as qa:
        result = {"qa-requirements.txt": qa.read("qa-requirements.txt")}
    with tarfile.open(fileobj=io.BytesIO(originals[KIT]), mode="r:gz") as kit:
        for name in ("release/server-requirements.txt", "web/package.json", "web/package-lock.json", "uv.lock"):
            member = kit.getmember("Autograde-Institution-Python/source/" + name)
            check(member.isreg() and 0 < member.size < 1 << 20, "설치 명세를 확인하세요.")
            result[Path(name).name] = kit.extractfile(member).read()
    check({name: hashlib.sha256(data).hexdigest() for name, data in result.items()} == LOCK_PINS,
          "설치본의 의존성 파일 5개가 공통 기준과 일치하지 않습니다.")
    check({t: hashlib.sha256(manifest(t, dependencies(result, t)[0])).hexdigest() for t in TARGETS} == MANIFEST_PINS,
          "장비별 패키지 목록이 공통 기준과 일치하지 않습니다.")
    return next(iter(candidates)), result


def release_files(folder):
    """Keep the original dependency mapping for callers preparing local files."""
    return reviewed_release(folder)[1]


@dataclass(frozen=True)
class Package:
    member: str
    url: str
    digest: str
    algorithm: str

    def verify(self, data):
        check(hashlib.new(self.algorithm, data).hexdigest() == self.digest,
              f"지문 불일치 · {self.member} 원본을 다시 준비하세요.")

    def cache_member(self):
        h = self.digest
        return Path("npm/_cacache/content-v2") / self.algorithm / h[:2] / h[2:4] / h[4:]


def dependencies(files, target):
    system, cpu, libc, swc, sharp, cffi, crypto = TARGETS[target]
    native = {f"cffi-2.1.1-cp312-cp312-{cffi}.whl", f"cryptography-50.0.2-cp311-abi3-{crypto}.whl"}
    required = (files["qa-requirements.txt"] + files["server-requirements.txt"]).decode()
    wheels = []
    for package in tomllib.loads(files["uv.lock"].decode())["package"]:
        for wheel in package.get("wheels", []):
            name = wheel["url"].rsplit("/", 1)[1]
            if name.endswith("-none-any.whl"):
                # These two entries are only selected by Python <3.11.
                if name.startswith(("pycparser-3.11-", "typing_extensions-")):
                    continue
            elif name not in native:
                continue
            if "--hash=" + wheel["hash"] in required:
                wheels.append(Package("wheels/" + name, wheel["url"], wheel["hash"].removeprefix("sha256:"), "sha256"))
    modules = {}
    for entry, spec in json.loads(files["package-lock.json"])["packages"].items():
        if not entry or any(key in spec and value not in spec[key] for key, value in
                            (("os", system), ("cpu", cpu), ("libc", libc))):
            continue
        check(entry.startswith("node_modules/") and spec["integrity"].startswith("sha512-"), "npm 명세를 확인하세요.")
        url = spec["resolved"]
        name = entry.removeprefix("node_modules/") + "/" + url.rsplit("/", 1)[1]
        modules[entry] = Package("npm/" + name, url, base64.b64decode(spec["integrity"][7:], validate=True).hex(), "sha512")
    packages = sorted(wheels + list(modules.values()), key=lambda x: x.member)
    check(len(wheels) == 17 and len(modules) == 68 and len(set(p.member for p in packages)) == 85
          and all("node_modules/" + name in modules for name in
                  (f"@next/swc-{swc}", f"@img/sharp-{sharp}", f"@img/sharp-libvips-{sharp}")),
          "대상 장비와 Python·Next.js 의존성 목록을 확인하세요.")
    return packages, modules


def manifest(target, packages):
    # The ZIP describes the canonical package set. Both installations can
    # reuse an already transferred v1 ZIP without repacking its metadata.
    info = dict(schema="autograde.python.offline-dependencies.v1", release=BASELINE, originals=PINS,
                target=target, python="3.12", files={p.member: p.algorithm + ":" + p.digest for p in packages},
                production_approved=False, license_review_complete=False)
    return (json.dumps(info, sort_keys=True, indent=2) + "\n").encode()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise Stop("패키지 주소가 변경되었습니다. 확인한 원본을 로컬에서 제공하세요.")


def fetch(package):
    url = urllib.parse.urlsplit(package.url)
    host = "files.pythonhosted.org" if package.algorithm == "sha256" else "registry.npmjs.org"
    check(url.scheme == "https" and url.netloc == host and not url.query and not url.fragment,
          "승인된 원본 주소만 사용할 수 있습니다.")
    try:
        with urllib.request.build_opener(NoRedirect()).open(package.url, timeout=45) as response:
            data = response.read(MAX_FILE + 1)
    except (OSError, ValueError):
        raise Stop(f"내려받기 실패 · {package.member}의 원본을 제공하거나 연결 상태를 확인하세요.") from None
    check(0 < len(data) <= MAX_FILE, "패키지 크기 제한을 확인하세요.")
    return data


def obtain(package, options):
    choices = []
    name = package.member.partition("/")[2]
    if package.algorithm == "sha256":
        if options.wheelhouse:
            choices.append(options.wheelhouse / name)
    else:
        if options.tarballs:
            choices.extend((options.tarballs / name, options.tarballs / Path(name).name))
        if options.npm_cache:
            choices.append(options.npm_cache / package.cache_member().relative_to("npm"))
    for item in choices:
        if os.path.lexists(item):
            return local(item, MAX_FILE)
    check(not options.local_only, f"로컬 파일 없음 · {package.member}")
    return fetch(package)


def write_member(archive, name, data):
    item = zipfile.ZipInfo(name)
    item.external_attr = 0o100600 << 16
    archive.writestr(item, data)


def prepare(files, options):
    output = _new(options.output)
    for source in (options.tarballs, options.npm_cache, options.wheelhouse):
        if source:
            check(_location(source).is_dir(), "패키지 원본 폴더를 확인하세요.")
    packages, _ = dependencies(files, options.target)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "class.zip"
        with zipfile.ZipFile(stage, "x") as archive:
            write_member(archive, MANIFEST, manifest(options.target, packages))
            for package in packages:
                data = obtain(package, options)
                package.verify(data)
                write_member(archive, package.member, data)
        result = verify(files, stage)
        os.link(stage, output)
    return result


def verify(files, path, cache=None):
    with _input(path, MAX_BUNDLE) as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            names = archive.namelist()
            check(len(names) == len(set(names)) and MANIFEST in names and
                  all(m.orig_filename == m.filename and stat.S_ISREG(m.external_attr >> 16)
                      and m.compress_type == zipfile.ZIP_STORED and 0 < m.file_size <= MAX_FILE
                      and m.file_size == m.compress_size and not m.flag_bits & 1 for m in archive.infolist())
                  and archive.getinfo(MANIFEST).file_size <= 65536, "전달 ZIP의 구성과 중복 파일을 확인하세요.")
            meta = archive.read(MANIFEST)
            target = next((t for t in TARGETS if meta == manifest(t, dependencies(files, t)[0])), None)
            check(target, "장비 종류나 의존성 명세가 공통 기준과 다릅니다.")
            packages, _ = dependencies(files, target)
            check(set(names) == {MANIFEST, *(p.member for p in packages)}, "전달 ZIP의 파일 목록이 다릅니다.")
            if cache:
                check(host() == target, "장비와 맞는 전달 ZIP을 선택하세요.")
            for p in packages:
                data = archive.read(p.member)
                p.verify(data)
                if cache:
                    # Use only names derived from reviewed locks, never member paths.
                    dest = cache / (Path(p.member) if p.algorithm == "sha256" else p.cache_member())
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    with dest.open("xb") as handle:
                        handle.write(data)
    return dict(target=target, sha256=digest, wheels=17, npm_tarballs=68, production_approved=False)


def host():
    machine = platform.machine()
    if sys.platform == "darwin" and machine == "arm64":
        return "macos-arm64"
    if sys.platform == "linux" and machine == "x86_64":
        system = platform.freedesktop_os_release()
        if system.get("ID") == "ubuntu" and system.get("VERSION_ID") == "24.04":
            return "ubuntu-amd64"
    raise Stop("Ubuntu 24.04 x86-64 또는 Apple Silicon Mac에서 활성화하세요.")


def exports(cache):
    return dict(PIP_CONFIG_FILE=os.devnull, PIP_FIND_LINKS=(cache / "wheels").as_uri(), PIP_NO_INDEX="1",
                PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1", npm_config_cache=str(cache / "npm"),
                npm_config_offline="true", npm_config_audit="false", npm_config_fund="false",
                npm_config_prefer_online="false", npm_config_update_notifier="false",
                npm_config_userconfig=os.devnull, NEXT_TELEMETRY_DISABLED="1")


def command(args, env, cwd, name):
    try:
        run = subprocess.run(args, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, timeout=360)
    except (OSError, subprocess.TimeoutExpired):
        raise Stop(f"{name} 실행 실패 · 도구와 여유 공간을 확인하세요.") from None
    check(run.returncode == 0, f"{name} 실패 · 설치 도구 버전, 전달 ZIP과 장비 종류를 확인하세요.")


def probe(files, target, cache, work):
    _, modules = dependencies(files, target)
    env = dict(PATH=os.environ["PATH"], HOME=str(work), **exports(cache))
    for name, data in files.items():
        (work / name).write_bytes(data)
    command([sys.executable, "-IB", "-m", "venv", "env"], env, work, "Python 가상환경")
    py = work / "env/bin/python"
    command([py, "-IB", "-m", "pip", "install", "--require-hashes", "--only-binary=:all:",
             "-r", "server-requirements.txt", "-r", "qa-requirements.txt"], env, work, "Python 패키지 설치")
    command([py, "-IB", "-m", "pip", "check"], env, work, "Python 의존성 점검")
    command([py, "-IB", "-c", "from cryptography.fernet import Fernet; import cffi, pytest, openpyxl, uvicorn"],
            env, work, "Python 모듈 로딩")
    command(["node", "-e", "const [major,minor]=process.versions.node.split('.').map(Number);"
             "if(process.version.includes('-')||!(major===26||(major===24&&minor>=15)))process.exit(1)"],
            env, work, "Node.js 24.15 이상 24.x 또는 26.x 버전 확인")
    command(["npm", "ci", "--offline", "--include=dev", "--include=optional", "--ignore-scripts"],
            env, work, "Next.js 패키지 설치")
    lock = json.loads(files["package-lock.json"])["packages"]
    for entry in modules:
        path = work / entry / "package.json"
        if entry in WASM_ONLY and lock[entry].get("optional") and not path.exists():
            continue
        check(path.is_file() and json.loads(path.read_bytes())["version"] == lock[entry]["version"],
              f"필수 npm 패키지 누락 또는 버전 오류 · {entry}")
    _, _, _, swc, sharp, _, _ = TARGETS[target]
    command(["node", "-e", f"require('@next/swc-{swc}');require('@img/sharp-{sharp}/sharp.node');require('sharp');require('next')"],
            env, work, "Next.js SWC와 Sharp 네이티브 모듈 로딩")


def activate(files, bundle, path):
    check(os.geteuid() != 0, "sudo 없이 설치 전용 일반 사용자로 실행하세요.")
    cache = _new(path)
    cache.mkdir(mode=0o700)
    try:
        result = verify(files, bundle, cache)
        with tempfile.TemporaryDirectory() as tmp:
            probe(files, result["target"], cache, Path(tmp).resolve())
        (cache / "verified.json").write_text(json.dumps(result) + "\n")
    except BaseException:
        shutil.rmtree(cache)
        raise
    print("Python 17개와 npm 68개 오프라인 설치 및 모듈 점검 통과 · 현재 서버에 한정", file=sys.stderr)
    for key, value in exports(cache).items():
        print(f"export {key}={shlex.quote(value)}")


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("prepare", "verify", "activate"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        cmd.add_argument("--release", type=Path, required=True, help="서버 tar.gz와 해당 버전 점검기 pyz 폴더 (" + ", ".join(RELEASE_PAIRS) + ")")
        if name == "prepare":
            cmd.add_argument("--target", choices=TARGETS, required=True)
            cmd.add_argument("--output", type=Path, required=True)
            cmd.add_argument("--wheelhouse", type=Path)
            cmd.add_argument("--npm-cache", type=Path)
            cmd.add_argument("--tarballs", type=Path)
            cmd.add_argument("--local-only", action="store_true", help="내려받지 않고 지정한 폴더에서만 준비")
        else:
            cmd.add_argument("--bundle", type=Path, required=True)
            if name == "activate":
                cmd.add_argument("--cache", type=Path, required=True, help="활성화할 새 캐시 폴더")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        check(sys.version_info[:2] == (3, 12) and sys.implementation.name == "cpython",
              "CPython 3.12에서 실행하세요.")
        release, files = reviewed_release(args.release)
        if args.action == "activate":
            activate(files, args.bundle, args.cache)
        else:
            result = prepare(files, args) if args.action == "prepare" else verify(files, args.bundle)
            print(json.dumps(dict(result, release=release, dependency_baseline=BASELINE), sort_keys=True))
    except Stop as exc:
        print(exc, file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, tarfile.TarError, RuntimeError):
        print("서버와 점검기 원본, 전달 파일과 폴더 권한을 확인하세요. 지원 버전은 " + ", ".join(RELEASE_PAIRS) + "입니다.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
