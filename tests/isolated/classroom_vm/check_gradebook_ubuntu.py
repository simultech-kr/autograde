"""Rehearse the gradebook update or verify its records on Ubuntu 24.04 ARM64 or emulated AMD64."""
from argparse import ArgumentParser
from functools import partial
import json
import os
from pathlib import Path
import sys
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gradebook_ubuntu_inputs as inputs
from check_field_trial import _private_module
from scripts.qa_files import _cli_path, _require


def _preflight_boot(parent):
    """Exercise the actual compiler and ad-hoc signature before allocating a 16 GiB image."""
    with TemporaryDirectory(prefix=".gradebook-boot-", dir=parent) as scratch:
        executable = Path(scratch) / "boot"
        for command in [
            ["/usr/bin/xcrun", "swiftc", "-swift-version", "5", "-warnings-as-errors",
             "-target", "arm64-apple-macosx15.0", "-O", HERE / "boot.swift", "-o", executable],
            ["/usr/bin/codesign", "-f", "-s", "-", "--entitlements",
             HERE.parent / "bicycle_vm/boot.entitlements", executable],
            ["/usr/bin/codesign", "--verify", "--strict", executable],
        ]:
            subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=180)


def _prepare_once(prepare, media, root, node):
    # host.run calls prepare only on a fresh ARM64 trial. Reuse, verification
    # and deferred retirement must still work when Xcode is no longer present.
    _preflight_boot(root.parent)
    return prepare(media, root, node)


def _limited_trial(start, media, edition, folder, work, node, pins, files):
    # Called under the pair lock. Do not block a verified trial's cleanup.
    if os.path.lexists(folder):
        _require(folder.resolve(strict=True) == folder and folder.is_dir(), inputs.ERROR)
        entries = set(os.listdir(folder))
        if "verified.json" not in entries:
            _require(sum(name.startswith("failed-") for name in entries) < 2,
                     "두 차례 실패했습니다. 새 사본을 만들기 전에 기존 시험 기록과 여유 공간을 확인하세요.")
    return start(media, edition, folder, work, node, pins, files)


def arm64():
    host = _private_module("check_ubuntu_connection_update")
    host.prepare = partial(_prepare_once, host.prepare)
    host.COMMITS = inputs.COMMITS
    host.RELEASE = inputs.kit.LABEL
    host.vm = inputs.base.vm
    host.trial = inputs.base.trial
    host.vm.manifest = host.manifest = inputs.manifest
    host.vm._check_report = host.validate = inputs.validate
    return host


def amd64():
    host = _private_module("check_connection_x86")
    host.seat = host.host.seat = SimpleNamespace(
        MAC=inputs.MAC, EDITIONS=inputs.EDITIONS, CHECKER=inputs.CHECKER, IMAGE=inputs.IMAGE,
        validate=partial(inputs.validate, cpu="amd64"))
    host.inputs = partial(inputs.manifest, cpu="amd64")
    host.run_one = partial(_limited_trial, host.run_one)
    host.SCHEMA = "ubuntu-gradebook-x86-v1"
    # The host receipt contains Korean diagnostics. Use exactly the bytes
    # stable_run records. Leave the guest's own report encoder untouched.
    host.encode = host.stable_run._encoded
    return host


def main(args):
    if args.cpu == "arm64":
        _require(args.work is None, "ARM64 uses --node or --resume.")
        return arm64().run(args.media, args.output, node=args.node, resume=args.resume, check=args.verify)
    _require(not args.resume and (args.verify == (args.work is None)), "AMD64 needs --work and --node or --verify.")
    host = amd64()
    host.pair(args.media, args.output, args.work, args.node, verify=args.verify)
    return dict(passed=True, architecture="x86_64", emulated=True, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--cpu", required=True, choices=("arm64", "amd64"))
    for key in ("media", "output", "work"):
        cli.add_argument("--" + key, type=_cli_path, required=key != "work")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--resume", metavar="BLANK_SHA256")
    mode.add_argument("--verify", action="store_true")
    options = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    print(json.dumps(main(options), sort_keys=True))
