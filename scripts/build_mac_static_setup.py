"""Package the reviewed Mac static-portal installer for internal Finder evaluation."""
from __future__ import annotations

import argparse
from functools import partial
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parent
VERSION = "10.49.4"
BUILD = "1049.4"
BUILDS = {VERSION: BUILD, "10.49.7": "1049.7", "10.49.8": "1049.8", "10.49.14": "1049.14"}
TEMPLATES = {
    "Setup.swift": "55dd84a61774e4fdf51a33400c807684dd5d6ed591fa2daca5eb1d135b9650bf",
    "SetupEngine.swift": "f45ae5b61f7e76a77f65ea1fc8a00dbe8648f6c61861f88418ba700ee57de114",
    "install.py": "7844b2e116620ea0ae7602f319593a25e8562554bee84137b5a90a01906c4ba8",
}


def sources(folder, release=VERSION):
    """Stage the identical release sources for packaging and isolated acceptance."""
    if release not in BUILDS:
        raise ValueError("지원하지 않는 Mac 설치판입니다.")
    folder.mkdir(mode=0o700)
    for name, pin in TEMPLATES.items():
        raw = (ROOT / "portal_trial" / name).read_bytes()
        if sha256(raw).hexdigest() != pin:
            raise ValueError(f"기준 설치 프로그램의 원본을 확인하세요. {name}")
        raw = raw.replace(b"10.49.2", release.encode()).replace(b"1049.2", BUILDS[release].encode())
        (folder / name).write_bytes(raw)


def verify(archive, index, *, release=VERSION):
    # Finder's Swift bootstrap invokes unzip before install.py is available.
    # Its Unix regular-file and size constraints apply to the raw ZIP entries.
    bootstrap = [entry for entry in archive.infolist() if entry.filename.startswith(".local/python/")]
    if (not bootstrap or sum(entry.file_size for entry in bootstrap) > 256 << 20
            or any(e.create_system != 3 or e.external_attr >> 16 not in (0o600, 0o100600)
                   or e.flag_bits & 1 for e in bootstrap)):
        raise ValueError("내장 Python의 압축 형식과 권한을 확인하세요.")
    if __package__:
        from . import build_mac_static_trial as trial
    else:
        sys.path.insert(0, str(ROOT))
        try:
            import build_mac_static_trial as trial
        finally:
            sys.path.pop(0)
    if release == VERSION:
        trial.verify(archive, index)
    else:
        trial.verify(archive, index, release=release)


def finder(folder, release=VERSION):
    # The original builder binds the release and verifier at module scope.
    # Use a private instance so parallel or subsequent 10.49.2 builds keep
    # their own original templates, versions and full-edition notice checks.
    spec = spec_from_file_location("_static_finder", ROOT / "build_mac_trial_setup.py")
    setup = module_from_spec(spec)
    spec.loader.exec_module(setup)
    sources(folder, release)
    setup.HERE = folder
    setup.VERSION, setup.BUILD = release, BUILDS[release]
    setup.notices = SimpleNamespace(verify=verify if release == VERSION else partial(verify, release=release))
    return setup


def build(installer, pin, output, *, release=VERSION):
    with tempfile.TemporaryDirectory() as tmp:
        setup = finder(Path(tmp) / "sources", release)
        try:
            return setup.build(installer, pin, output)
        except setup.install.InstallationError as exc:
            raise ValueError(str(exc)) from exc


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--installer", type=Path, required=True)
    cli.add_argument("--sha256", type=str.lower, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--release", choices=BUILDS, default=VERSION)
    args = cli.parse_args()
    os.umask(0o077)
    try:
        pin = build(args.installer, args.sha256, args.output, release=args.release)
    except (OSError, ValueError, KeyError, BadZipFile, plistlib.InvalidFileException,
            subprocess.SubprocessError) as exc:
        cli.error(str(exc))
    print(pin, args.output.name)


if __name__ == "__main__":
    main()
