"""Produce the x64 WSL2 evaluation from the tested Ubuntu desktop ZIP.

This path deliberately has no arbitrary input archive switch or release signing.
The Linux binaries, editor, notices and Python stay unchanged. Windows builds the
matching shortcut locally, using only the explicit launcher sources in its ZIP.
"""
from __future__ import annotations

import argparse
import gzip
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import uuid
from zipfile import BadZipFile, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _regular, _require
from scripts.ide import package_linux_seat as base
from scripts.maintenance.qa_run import attempt
from scripts.qa_files import _cli_path, _read

# The tested Windows pair must not inherit a future Ubuntu version.
VERSION = "0.5.41"
UBUNTU_TOP = f"Autograde-IDE-{VERSION}-linux-x64"
ZIP_PIN = "f6c08be37df4d4718a76c831bdd73ffb55c42102ad430e8068f1fde6c322ac6e"
TAR_PIN = "663f9fe8586b60b1d89c472fc5cb8f84dd2297e33205396996d7d1ea6578acd2"
MEMBER = f"Autograde-Ubuntu-{VERSION}-{TAR_PIN[:8]}/{UBUNTU_TOP}.tar.gz"
NAME = f"autograde-wsl-{VERSION}"
LINUX = f"Autograde-WSL2-{VERSION}-x64.tar.gz"
WINDOWS = f"Autograde-WSL2-Launcher-{VERSION}.zip"
INVALID = "검증한 Ubuntu 0.5.41 설치본과 구성 파일을 확인하세요."
TOOLS = "Windows 실행기와 WSL2 실행 파일의 구성·버전을 확인하세요."
ENCODE = base.recipe["encode"]


def verified_archive(stream):
    # The final recheck reuses the open descriptor after reading the TAR member.
    stream.seek(0)
    _require(file_digest(stream, "sha256").hexdigest() == ZIP_PIN, INVALID)
    stream.seek(0)
    with ZipFile(stream) as z:
        _require(z.namelist().count(MEMBER) == 1, INVALID)
        with z.open(MEMBER) as f:
            _require(file_digest(f, "sha256").hexdigest() == TAR_PIN, INVALID)


def local_inputs(directory, manifest, profile):
    argv = ["node", HERE / "wsl-seat-tools.mjs", directory]
    if profile is not None:
        argv.append(profile)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
        ("NODE_", "ELECTRON_", "VSCODE_", "AUTOGRADE_", "LD_", "DYLD_"))}
    info = json.loads(subprocess.check_output(argv, input=manifest, env=env, timeout=90))
    _require(info["kit"]["extension"] == VERSION and
             info["kit"]["production_approved"] is False and
             info["version"]["assemblyVersion"] == VERSION + ".0", TOOLS)
    files = {p.relative_to(directory).as_posix(): _read(p, 1 << 20)
             for p in directory.rglob("*") if not p.is_dir()}
    _require(json.loads(files["wsl-package.json"]).get("institutionProfileSha256")
             == info["version"].get("institutionProfileSha256"), TOOLS)
    _require((profile is not None) == ("institutionProfileSha256" in info["version"]), TOOLS)
    return info, files


def launcher_files(info):
    names = info["launcher"]
    _require(len(set(names)) == len(names) and {"Install-Shortcut.ps1", "Build-Launcher.ps1",
             "LauncherCore.cs", "LauncherChecks.cs", "AutogradeWslLauncher.cs",
             "launcher.example.json", "LauncherVersionChecks.ps1", "Resolve-LauncherVersion.ps1"}
             == set(names), TOOLS)
    entries = {name: _read(base.CODE / "windows" / name, 512 << 10) for name in names}
    return {**entries, "launcher-version.json": ENCODE(info["version"])}


def write_launcher(path, files):
    with ZipFile(path, "x") as z:
        for name, raw in sorted(files.items()):
            item = ZipInfo("wsl/" + name)
            item.create_system, item.external_attr = 3, 0o100644 << 16
            z.writestr(item, raw)
    with ZipFile(path) as z:
        _require(len(z.namelist()) == len(files) and
                 all(z.read("wsl/" + name) == raw for name, raw in files.items()), TOOLS)


def carry_files(src, dst):
    names, notices = set(), {}
    linux = inventory = None
    kept = 0
    for item in src:
        top, _, name = item.name.partition("/")
        link = (item.issym() and name == "editor/app/extensions/microsoft-authentication/node_modules/keytar"
                and item.linkname == "../packageMocks/keytar")
        _require(top == UBUNTU_TOP and name not in names and (not name or
                 all(piece not in ("", ".", "..") for piece in name.split("/"))) and
                 (item.isfile() or item.isdir() or link), INVALID)
        names.add(name)
        if name in ("linux-package.json", base.SBOM):
            raw = src.extractfile(item).read()
            if name == "linux-package.json":
                linux = raw
            else:
                inventory = json.loads(raw)
            continue
        if name and name.split("/")[0] not in ("editor", "runtime"):
            continue
        item.name = NAME + ("/" + name if name else "")
        item.pax_headers.pop("path", None)
        reader = src.extractfile(item) if item.isfile() else None
        if reader and base.recipe["is_notice"](name):
            raw = reader.read()
            notices[name] = sha256(raw).hexdigest()
            reader = BytesIO(raw)
        dst.addfile(item, reader)
        kept += 1
    _require(len(names) == 69051 and linux and inventory and
             base.recipe["notice_records"](inventory) == notices and
             base.recipe["required_notices"](False) <= notices.keys(), INVALID)
    return linux, inventory, kept, len(notices)


def write_runtime(dst, files, inventory):
    # The original component and license records all belong to the unchanged
    # editor and runtimes. Give this packaging configuration its own identity.
    inventory["serialNumber"] = "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, TAR_PIN + base.fingerprint(files)))
    for name, raw in sorted({**files, base.SBOM: ENCODE(inventory)}.items()):
        entry = tarfile.TarInfo(NAME + "/" + name)
        entry.size = len(raw)
        entry.mode = 0o755 if name in ("bin/autograde-ide", "windows-check/Start-WSL.sh") else 0o644
        dst.addfile(entry, BytesIO(raw))


# Stream the produced archive to a new networkless, non-root Linux container.
# Do not mount the checkout, a user's HOME, the Docker socket or school data.
PROBE = r"""
set -eu
cd "$(mktemp -d)"
cat > wsl.tar.gz
printf '%s  wsl.tar.gz\n' "$1" | sha256sum -c - >/dev/null
tar xzf wsl.tar.gz
cd "$2"
test ! -e linux-package.json
test ! -e bin/install-autograde-desktop
test -x bin/autograde-ide && test -x windows-check/Start-WSL.sh
./runtime/bin/node --input-type=module -e '
  import {loadWslBundle, parseWslInvocation, verifyWslInvocation} from "./autograde/wsl-launcher.mjs";
  import assert from "node:assert/strict";
  const {manifest: m} = loadWslBundle(process.cwd());
  const args = ["--expect-extension", process.argv[1]];
  if (process.argv[2]) args.push("--expect-institution", process.argv[2]);
  verifyWslInvocation(parseWslInvocation(args), m);
  assert.throws(() => verifyWslInvocation(parseWslInvocation(["--expect-extension","0.5.12"]), m));
  assert.throws(() => verifyWslInvocation(parseWslInvocation(["--expect-extension",m.extensionVersion,"--expect-institution",m.institutionProfileSha256 === "a".repeat(64) ? "b".repeat(64) : "a".repeat(64)]), m));
  console.log(JSON.stringify({extension:m.extensionVersion, institution:m.institutionProfileSha256 ?? null, pairing:true}));
' "$3" "$4"
./runtime/bin/node --use-system-ca windows-check/Check.mjs --verify-only --json
./runtime/bin/node autograde/check-python.mjs
if ./bin/autograde-ide --check; then exit 2; fi
"""


def linux_probe(path, digest, image, pin):
    command = ["docker", "run", "--rm", "--pull=never", "-i", "--platform=linux/amd64",
               "--network=none", "--user=1000:1000", "--security-opt=no-new-privileges",
               "--cap-drop=ALL", "--memory=4g", "--pids-limit=256", "--entrypoint=/bin/sh",
               image, "-c", PROBE, "test", digest, NAME, VERSION, pin or ""]
    with _regular(path) as (stream, _):
        raw = subprocess.check_output(command, stdin=stream, timeout=360)
    pairing, kit, python, non_wsl = [json.loads(line) for line in raw.splitlines()]
    _require(pairing == dict(extension=VERSION, institution=pin, pairing=True)
             and kit["code"] == "kit_verified" and kit["ok"] is True and kit["extension"] == VERSION
             and all(python.get(name) is True for name in
                     ("ok", "stdin", "siblingImport", "unicode", "freshRun", "practiceExamples"))
             and python.get("extension") == VERSION and python.get("package") == "wsl"
             and python.get("arch") == "x64" and python.get("check") == "local-python"
             and re.fullmatch(r"3\.12\.[0-9]+", python["python"])
             and non_wsl.get("event") == "error" and non_wsl.get("code") == "wsl_missing", TOOLS)
    return dict(pairing=pairing, python=python, checker=kit["code"], non_wsl=non_wsl["code"], image=image)


def build(ubuntu, output, image, profile=None):
    _require(re.fullmatch("sha256:[0-9a-f]{64}", image), "로컬 시험 이미지 ID를 확인하세요.")
    with _regular(ubuntu) as (stream, _):
        verified_archive(stream)
        with attempt(output, ubuntu.parent) as (work, result):
            with ZipFile(stream) as z, z.open(MEMBER) as src, \
                    gzip.GzipFile(fileobj=src, mode="rb") as reader, \
                    tarfile.open(fileobj=reader, mode="r|", bufsize=256 << 10) as linux, \
                    (output / LINUX).open("xb") as dest, \
                    gzip.GzipFile(fileobj=dest, mode="wb", filename="", mtime=0, compresslevel=4) as writer, \
                    tarfile.open(fileobj=writer, mode="w|", bufsize=256 << 10) as wsl:
                manifest, inventory, carried, notices = carry_files(linux, wsl)
                info, tools = local_inputs(work / "tools", manifest, profile)
                write_runtime(wsl, tools, inventory)
            launcher = launcher_files(info)
            write_launcher(output / WINDOWS, launcher)
            hashes = {name: base.recipe["digest"](output / name) for name in (LINUX, WINDOWS)}
            pin = info["version"].get("institutionProfileSha256")
            probe = linux_probe(output / LINUX, hashes[LINUX], image, pin)
            _require((info, tools) == local_inputs(work / "again", manifest, profile)
                     and launcher == launcher_files(info), TOOLS)
            verified_archive(stream)
            _require(hashes == {name: base.recipe["digest"](output / name) for name in hashes}, TOOLS)
            result.update(passed=True, production_approved=False, ubuntu_zip_sha256=ZIP_PIN,
                          ubuntu_tar_sha256=TAR_PIN, extension=VERSION, files=hashes,
                          installed_files=base.index(tools), windows_sources=base.index(launcher),
                          carried_entries=carried, notices=notices, probe=probe,
                          windows_tested=False, wslg_tested=False,
                          temporary_file_bytes=sum(p.stat().st_size for p in work.rglob("*") if p.is_file()))
    return hashes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ubuntu-zip", type=_cli_path, required=True)
    parser.add_argument("--ubuntu-image", required=True)
    parser.add_argument("--institution-profile", type=_cli_path)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.ubuntu_zip, args.output, args.ubuntu_image, args.institution_profile)))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, BadZipFile, tarfile.TarError) as error:
        reason = str(error) if str(error) in (INVALID, TOOLS) else "입력 원본, 로컬 시험 이미지와 새 출력 경로를 확인하세요."
        parser.error(f"제작을 중단했습니다. {reason} ({type(error).__name__})")
