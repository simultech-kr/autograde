"""Assemble a separate, offline web compiler or a content-pinned Ubuntu review tool."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_first_class_recovery as recovery, build_publication_operations as portal
from scripts import build_publication_install as installer, first_class_receiving
from scripts.institution_receiving.receive import _write
from scripts.portal_installer import prebuilt_files, prepare
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import FIRST_CLASS, resolve

BASE = "scripts/portal_installer/"
ERROR = "검토판, 서버 ZIP, 사전 빌드의 판과 독립 지문을 확인하세요."
DEPLOY = "53baed9ffe9c4edbf036e10bd96ab4ccb96ff16ea44200f0942e2fc2e53d3ff1"
NODE = "v26.15.1"
NPM = "11.21.3"
CPU = "amd64"


def digest(data):
    return sha256(data).hexdigest()


def runtime_method(source):
    """Keep the reviewed installation function, replacing only its compilation step.

    The method runs in the isolated installer process. No site file is patched.
    The original retry guards, offline dependency installation, vendor component
    checks, Python wheel checks and installation journal all remain mandatory.
    """
    _require(digest(source) == DEPLOY, ERROR)
    start = source.index(b"def build_runtime(")
    function = source[start:source.index(b"def release_id(", start)]
    step = (b"    execute([binaries['npm'], 'run', 'build'], cwd=root / 'source/web',\n"
            b"            env=web_environment(binaries['node'], stage='build'))")
    _require(function.count(step) == 1, ERROR)
    imports = b"""import json, os, shutil, sys
import deploy
from deploy import (execute, SERVER_REQUIREMENTS, check_python_runtime, _vendor_expected,
                    _check_install_root, _install_file, _manifest_object, source_files,
                    _check_retry_paths, web_environment, _web_component)
from scripts.portal_installer.prebuilt_runtime import place, check_http
"""
    code = imports + function.replace(step, b"    place(web)").rstrip() + b"\n    check_http(deploy, root)\n"
    _require(b"'run', 'build'" not in code and code.count(b"    place(web)") == 1, ERROR)
    return code


def target_hook(source):
    """Only the embedded setup and recovery entry points can select this method."""
    lines = source.splitlines(keepends=True)
    position, = [i for i, line in enumerate(lines) if line.strip() == b"import deploy"]
    spaces = lines[position].split(b"import")[0]
    lines.insert(position + 1, spaces + b"from scripts.portal_installer.prebuilt_runtime import bind\n"
                 + spaces + b"bind(deploy, inputs, src)\n")
    return b"".join(lines)


def inputs(media, edition):
    profile = resolve(FIRST_CLASS)
    _require(edition in ("standard", "google"), ERROR)
    archive = portal.reviewed(media, release=FIRST_CLASS)[edition]
    _require(digest(archive) == profile.archives[edition], ERROR)
    files = prepare.verified_server(BytesIO(archive), edition, profile.servers[edition])
    deploy = files["source/scripts/deploy/deploy.py"]
    _require(digest(deploy) == DEPLOY, ERROR)
    meta = dict(release=FIRST_CLASS, edition=edition, arch=CPU, ubuntu="24.04", node=NODE, npm=NPM,
                archive=digest(archive), server=profile.servers[edition], runtime=installer.PINS[CPU],
                deploy=DEPLOY, lock=digest(files["source/web/package-lock.json"]))
    return meta, deploy


def assemble(media, edition, *, payload=None, approved=None):
    meta, deploy = inputs(media, edition)
    pins = first_class_receiving.profiles()[edition + "-" + CPU]["members"]
    manifests = dict(sorted(resolve(FIRST_CLASS).manifests.items()))
    _require((approved is None) == (payload is None), ERROR)
    if payload is None:
        parts = recovery._modules(installer.build(release=FIRST_CLASS))
    else:
        _require(isinstance(approved, str) and re.fullmatch("[0-9a-f]{64}", approved)
                 and digest(payload) == approved, ERROR)
        prebuilt_files.inspect(payload, meta)
        parts = recovery._modules(recovery.tools()[recovery.SETUP])
        for part in ("offline_install.py", "restore_setup.py"):
            parts[BASE + part] = target_hook(parts[BASE + part])
        parts[BASE + "web_install.py"] = runtime_method(deploy)
    for name in ("first_class_doctor", "install_diagnosis", "prebuilt_runtime",
                 "prebuilt_files", "prebuilt_web_http"):
        path = BASE + name + ".py"
        parts[path] = _read(ROOT / path, 65536)
    parts["__main__.py"] = (
        "from scripts.portal_installer.prebuilt_runtime import main\n"
        f"raise SystemExit(main({meta!r}, {dict(sorted(pins.items()))!r}, {approved!r}, {manifests!r}))\n"
    ).encode()
    for name, code in parts.items():
        compile(code, name, "exec", dont_inherit=True)
    if payload is not None:
        parts["portal.bin"] = payload
    return installer._bundle(parts)


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("tool", choices=("supplier", "target"))
    cli.add_argument("--edition", choices=("standard", "google"), required=True)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--payload", type=_cli_path)
    cli.add_argument("--approved-sha256")
    destination = cli.add_mutually_exclusive_group(required=True)
    destination.add_argument("--output", type=_cli_path)
    destination.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.name == "posix" and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as an ordinary user.")
    if any(bool(v) != (args.tool == "target") for v in (args.payload, args.approved_sha256)):
        cli.error("대상용 도구에는 --payload와 검토한 --approved-sha256이 모두 필요합니다.")
    os.umask(0o077)
    out = args.output or args.verify
    _require(out.suffix == ".pyz" and out.parent.resolve(strict=True) == out.parent
             and args.media.resolve(strict=True) == args.media and not out.is_relative_to(args.media), ERROR)
    payload = _read(args.payload, 64 << 20) if args.payload else None
    app = assemble(args.media, args.edition, payload=payload, approved=args.approved_sha256)
    if args.output:
        _write(out, app)
    _require(_read(out, len(app)) == app, ERROR)
    print(digest(app), out.name)


if __name__ == "__main__":
    main()
