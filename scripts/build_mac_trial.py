"""Build the private R10.48 Mac classroom from verified inputs, never an installed class."""
from __future__ import annotations

import argparse
from hashlib import file_digest, sha256
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

if __package__:
    from . import mac_trial_compat as compat
    from . import mac_trial_notices as notices
    from . import mac_trial_runtime as runtime
    from . import prepare_portal_trial as prepare
    from .portal_trial import install
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import mac_trial_compat as compat
        import mac_trial_notices as notices
        import mac_trial_runtime as runtime
        import prepare_portal_trial as prepare
        from portal_trial import install
    finally:
        sys.path.pop(0)


# This older archive supplies the immutable arm64 grading image and matched
# third-party notices only. The actual server and Next.js sources come from
# prepare.extract() and are checked against the R10.48 release digests.
PORTAL = "Autograde-Portal-R10.41-macos-arm64"
PORTAL_PIN = "4d2a8add9272d49600da90908850fa94e1b7e0d648c6de60b2267d7fe0309186"
BOTTLES = {
    "nginx/1.31.10": ("57afd4d995643cdf08896a7201fed89805f2b1be0e9610e5afabb7bd4ea358d9",
                       ["bin/nginx", "LICENSE"]),
    "pcre2/10.49": ("0ec47d18c50f5770db2b3f07b5b85644284cc6ee8e07e23b11d2727e95932b77",
                     ["lib/libpcre2-8.0.dylib", "LICENCE.md", "COPYING", "AUTHORS.md"]),
    "openssl@4/4.1.0": ("6fcbad388ef13f6f9481e91676e2ec1b49f0a3dbd473e838297a3c8850283978",
                         ["lib/libcrypto.4.dylib", "lib/libssl.4.dylib", "LICENSE.txt", "AUTHORS.md"]),
}
BROWSER = {
    "greenlet-3.5.6-cp312-cp312-macosx_11_0_universal2.whl":
        "a5876d0a60355af98d535c47f6cd6eb0f8a432396dab26845d380b92f8412422",
    "playwright-1.66.0-py3-none-macosx_11_0_arm64.whl":
        "b54c2f7908be95aa443ff74fd1c0f842ca87b0bef008652c339e5ae27e48bf9d",
}
SERVER_WHEELS = ("cffi", "click", "cryptography", "defusedxml", "dill", "et_xmlfile", "h11", "openpyxl",
                 "pycparser", "pyjevsim", "python_multipart", "uvicorn")
NGINX = b"""#!/bin/sh
set -eu
dir=$(cd "$(dirname "$0")/.." && pwd)
exec "$dir/bin/nginx" -e stderr "$@"
"""


def unique(folder, pattern):
    files = list(folder.glob(pattern))
    if len(files) != 1 or files[0].is_symlink() or not files[0].is_file():
        raise ValueError(f"정확히 한 개의 원본이 필요합니다. {pattern}")
    return files[0]


def private_links(path):
    """Relocate the reviewed bottles within the app, without any Homebrew prefix."""
    libs = {"libpcre2-8.0.dylib": "pcre2", "libssl.4.dylib": "openssl@4", "libcrypto.4.dylib": "openssl@4"}
    args = []
    if path.name == "nginx":
        for lib, project in libs.items():
            args.extend(["-change", f"@@HOMEBREW_PREFIX@@/opt/{project}/lib/{lib}", f"@loader_path/../lib/{lib}"])
    else:
        if path.name not in libs:
            raise ValueError(path.name)
        args.extend(["-id", "@rpath/" + path.name])
        if path.name == "libssl.4.dylib":
            args.extend(["-change", "@@HOMEBREW_CELLAR@@/openssl@4/4.1.0/lib/libcrypto.4.dylib",
                         "@loader_path/libcrypto.4.dylib"])
    subprocess.run(["/usr/bin/install_name_tool", *args, path], check=True, timeout=30)
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", path], check=True, timeout=30)
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", path], check=True, timeout=30)
    links = subprocess.check_output(["/usr/bin/otool", "-L", path], text=True, timeout=30)
    for line in links.splitlines()[1:]:
        dependency = line.strip().split(" (compatibility version", 1)[0]
        if not dependency.startswith(("/usr/lib/", "/System/Library/", "@loader_path/", "@rpath/")):
            raise ValueError(f"{path.name}의 외부 라이브러리 경로를 확인하세요.")


def libraries(folder, add):
    native = {}
    for prefix, (pin, members) in BOTTLES.items():
        archive = unique(folder, "*--" + prefix.replace("/", "--") + ".arm64_sequoia.bottle.tar.gz")
        with tarfile.open(fileobj=io.BytesIO(prepare.read_at(archive, pin)), mode="r:gz") as bottle:
            for name in members:
                item = bottle.getmember(f"{prefix}/{name}")
                if not item.isfile():
                    raise ValueError(name)
                data = bottle.extractfile(item).read()
                if name.startswith(("bin/", "lib/")):
                    native[name] = data
                else:
                    add(f"notices/private-nginx/{prefix}/{name}", data)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, data in native.items():
            path = root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
            path.chmod(0o700)
            private_links(path)
        env = {"PATH": "/usr/bin:/bin", "LANG": "C"}
        subprocess.run([root / "bin/nginx", "-v"], env=env, cwd=root, check=True, timeout=20)
        for name in native:
            add(".local/nginx/" + name, (root / name).read_bytes(), name.startswith("bin/"))
    add("notices/private-nginx/SOURCES.json", json.dumps(
        {"target": "arm64_sequoia", "bottles": {name: rec[0] for name, rec in BOTTLES.items()},
         "changes": "Relative dynamic library paths and ad hoc signatures."}, indent=2).encode())
    add(".local/nginx/commands/nginx", NGINX, True)


def dependencies(folder, requirements, add):
    for name, digest in BROWSER.items():
        add("wheels/" + name, prepare.read_at(folder / name, digest))
    for project in SERVER_WHEELS:
        wheel = unique(folder, f"{project}-*.whl")
        version = wheel.name.split("-")[1]
        line = f"{project.replace('_', '-')}=={version} "
        blocks = [s for s in requirements.replace('\\\n', '').splitlines() if s.startswith(line)]
        if len(blocks) != 1 or wheel.stat().st_size > 64 << 20:
            raise ValueError(wheel.name)
        raw = wheel.read_bytes()
        if "--hash=sha256:" + sha256(raw).hexdigest() not in blocks[0].split():
            raise ValueError(wheel.name)
        add("wheels/" + wheel.name, raw)


def web_build(source, npm_cache):
    env = dict(PATH=os.environ["PATH"], HOME=str(source.parent.parent.parent), NEXT_TELEMETRY_DISABLED="1",
               npm_config_cache=str(npm_cache.resolve()), npm_config_offline="true", npm_config_audit="false",
               npm_config_fund="false", npm_config_userconfig=os.devnull)
    for command in (["ci", "--include=dev", "--ignore-scripts"], ["run", "build"]):
        subprocess.run(["npm", *command], check=True, cwd=source / "web", env=env, timeout=600)
    # Omit build traces, caches, local command links and source maps. Keep
    # Next's TypeScript loader because the pinned configuration uses .ts.
    web = source / "web"
    for name in ("node_modules/.bin", ".next/cache", ".next/types", ".next/diagnostics"):
        p = web / name
        if p.exists():
            shutil.rmtree(p)
    for name in ("node_modules/.package-lock.json", ".next/trace", ".next/trace-build"):
        (web / name).unlink(missing_ok=True)
    for path in (web / "node_modules").rglob("*.map"):
        path.unlink()


def write_payload(target, root, args):
    release = args.release
    portal = prepare.read_at(args.carrier or release / (PORTAL + ".zip"), PORTAL_PIN)
    supplement = notices.supplement
    notice_files = supplement.sources.inputs(args.notice_inputs)
    source = prepare.extract(release, root / ".runtime")
    web_build(source, args.npm_cache)
    inventory = {}
    private = [str(p).encode() for p in (Path.home(), Path(__file__).resolve().parents[1], release.resolve())]
    with ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=3) as out:
        def add(name, data, executable=False):
            if name in inventory or any(value in data for value in private):
                raise ValueError(f"중복 파일 또는 개발 경로가 포함된 항목입니다. {name}")
            inventory[name] = [sha256(data).hexdigest(), executable]
            out.writestr(name, data)

        for entry in runtime.files(args.python_runtime):
            add(*entry)
        runtime.verify(inventory)
        libraries(args.bottles, add)
        dependencies(args.wheels, (source / "release/server-requirements.txt").read_text(), add)
        with ZipFile(io.BytesIO(portal)) as original:
            add(".local/" + install.GRADER, original.read(PORTAL + "/" + install.GRADER))
            add(notices.REFERENCE, notices.inherited(original.read(PORTAL + "/review.json")))
            for name in original.namelist():
                if name.startswith(PORTAL + "/notices/") and name.removeprefix(PORTAL + "/") not in notices.OBSOLETE:
                    add(name.removeprefix(PORTAL + "/"), original.read(name))

        def add_tree(tree):
            for path in sorted(tree.rglob("*")):
                if path.is_symlink():
                    raise ValueError(path.name)
                if not path.is_dir():
                    add(path.relative_to(root).as_posix(), path.read_bytes(), bool(path.stat().st_mode & 0o111))
        add_tree(root / ".runtime")
        for name, raw in notice_files.items():
            add(supplement.PREFIX + name, raw)
        documents = notices.generate(out, inventory)
        for name, data in documents.items():
            if not name.startswith(supplement.PREFIX):
                add(name, data)
        add_tree(prepare.bundle(root, notice_digest=notices.digest(documents[notices.PAGE])))
        index = json.dumps(inventory, sort_keys=True, separators=(",", ":")).encode()
        program = (prepare.HERE / "install.py").read_bytes()
        out.writestr("index.json", index)
        out.writestr("__main__.py", program.replace(install.INDEX.encode(), sha256(index).hexdigest().encode()))
    with ZipFile(target) as archive:
        verified = install.inventory(archive, sha256(index).hexdigest())
        install.transfer(archive, verified)
        notices.verify(archive, verified)
        images = compat.audit_payload(archive, verified, install.MINIMUM)
        print(f"Apple Silicon · macOS {install.MINIMUM} · 실행 파일 및 라이브러리 {len(images)}개 확인")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for group in ("release", "wheels", "output"):
        parser.add_argument("--" + group, type=Path, required=True)
    parser.add_argument("--python-runtime", type=Path, required=True, help=runtime.ARTIFACT)
    parser.add_argument("--carrier", type=Path,
                        help="Pinned R10.41 Mac ZIP for grader and notices only (defaults to the release folder)")
    parser.add_argument("--notice-inputs", type=Path, required=True,
                        help="Verified offline folder from scripts/mac_trial_sources.py")
    parser.add_argument("--bottles", type=Path, default=Path.home() / "Library/Caches/Homebrew/downloads")
    parser.add_argument("--npm-cache", type=Path, default=Path.home() / ".npm")
    args = parser.parse_args()
    os.umask(0o077)
    if platform.system() != "Darwin" or platform.machine() != "arm64" or sys.version_info[:2] != (3, 12):
        parser.error("Apple Silicon Mac과 Python 3.12가 필요합니다.")
    if os.path.lexists(args.output) or args.output.suffix != ".pyz":
        parser.error("새 .pyz 파일을 지정하세요.")
    # Next embeds its working directory in server chunks. Never build in a user profile.
    with tempfile.TemporaryDirectory(dir="/private/tmp") as tmp, \
            tempfile.TemporaryDirectory(dir=args.output.parent) as scratch:
        target = Path(scratch) / "trial.pyz"
        write_payload(target, Path(tmp), args)
        os.link(target, args.output)
    with args.output.open("rb") as stream:
        print(file_digest(stream, "sha256").hexdigest(), args.output.name)


if __name__ == "__main__":
    main()
