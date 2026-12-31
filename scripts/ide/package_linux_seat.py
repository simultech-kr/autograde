"""Assemble an offline Ubuntu x64 evaluation from pinned, local release inputs.

The native editor, runtime, dependencies and legal notices stay byte identical.
Only the reviewed portable extension and the local Linux launcher may change.
Output is a new private build directory, never the public release channel.
"""
from __future__ import annotations

import argparse
import gzip
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import uuid
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _regular, _require
from scripts.qa_files import _cli_path, _read

recipe = runpy.run_path(str(HERE / "package-linux-python-demo.py"))
VERSION = "0.5.41"
BASE = "Autograde-IDE-0.5.34-linux-x64"
TOP = f"Autograde-IDE-{VERSION}-linux-x64"
BASE_PIN = "2925a9f34b694569d91d830ca6c6a6bb418f3c86aa375586ec93df586ad2258a"
# Digest of the complete portable payload after normalizing VSCE metadata.
# Rebuilding a VSIX changes its ZIP timestamps, not this inventory.
PAYLOAD = "027a7a231b4fa7389fb1ce71c46cbdccdcd989148f44a4d5c6a731ae7b4bbf77"
PREFIX = recipe["PREFIX"]
SBOM = recipe["SBOM"]
CODE = ROOT / "ide/code-oss"
ADDED = {f"out/{name}.js" for name in (
    "pythonImport", "pythonImportMarkup", "pythonImportView", "pythonSubmission",
    "receiptCheck", "submissionHistoryPicker")}
CHANGED = {"README.md", "package.json"} | {f"out/{name}.js" for name in (
    "api", "auth", "bundle", "bundleWorkspace", "classroomCommands", "extension", "helpers", "learningCheckpoint",
    "learningCheckpointView", "learningExport", "learningExportView", "learningHome",
    "learningHomeView", "resultPanel", "resultSummary", "screenShareView", "studentSessionState",
    "submissionHistory", "submissionPreflight", "tree")}
MODULES = ("linux-launcher.mjs", "linux-endpoints.mjs", "shared-session.mjs",
           "learning-profile.mjs", "seat-reporter.mjs", "linux-install-desktop.mjs", "runtime-settings.json")
ENDPOINTS = "autograde/linux-endpoints.mjs"
INVALID = "승인한 Ubuntu 시험판의 구성과 다릅니다."


def index(files):
    return {name: sha256(raw).hexdigest() for name, raw in sorted(files.items())}


def fingerprint(files):
    return sha256(json.dumps(index(files), separators=(",", ":")).encode()).hexdigest()


def extension(vsix, pin):
    with _regular(vsix) as (stream, size):
        _require(0 < size < 32 << 20 and file_digest(stream, "sha256").hexdigest() == pin, INVALID)
        stream.seek(0)
        try:
            files = recipe["portable_extension"](stream, version=VERSION)
        except (KeyError, AttributeError, TypeError, BadZipFile) as error:
            raise ValueError(INVALID) from error
    _require(fingerprint(files) == PAYLOAD, INVALID)
    recipe["verify_practice_files"](files, version=VERSION)
    return files


def launcher():
    files = {"autograde/" + name: _read(CODE / name, 512 << 10) for name in MODULES}
    files["INSTALL-LINUX.md"] = _read(CODE / "linux/INSTALL-LINUX.md", 128 << 10)
    code = ("const {linuxEntryScript} = await import(process.argv[1]);"
            "process.stdout.write(JSON.stringify([linuxEntryScript(),linuxEntryScript('linux-install-desktop.mjs')]));")
    scripts = subprocess.check_output(["node", "--input-type=module", "-e", code,
                                       (CODE / "package-linux.mjs").as_uri()], timeout=20)
    for key, text in zip(("bin/autograde-ide", "bin/install-autograde-desktop"), json.loads(scripts), strict=True):
        files[key] = text.encode()
    return files


def installation(raw):
    value = json.loads(raw)
    upstream = json.loads(_read(CODE / "upstream.json", 4096))
    expected = dict(extensionVersion="0.5.34", platform="linux", arch="x64", lifecycle="shared",
                    upstreamCommit=upstream["commit"], nodeVersion=upstream["node"], version=upstream["tag"])
    _require(isinstance(value, dict) and all(value.get(key) == item for key, item in expected.items()), INVALID)
    return recipe["encode"](dict(value, extensionVersion=VERSION))


def inventory(raw, files, notices, launch):
    doc = json.loads(raw)
    _require(recipe["notice_records"](doc) == notices and
             recipe["required_notices"](False) <= notices.keys(), INVALID)
    refs = {"autograde-extension", "package:" + PREFIX + "package.json"}
    _require(sum(c["bom-ref"] in refs for c in doc["components"]) == len(refs), INVALID)
    for item in doc["components"]:
        key = item["bom-ref"]
        if key in refs:
            _require(item["version"] == "0.5.34", INVALID)
            item["version"] = VERSION
            if key.startswith("package:"):
                item["hashes"] = [{"alg": "SHA-256", "content": sha256(files["package.json"]).hexdigest()}]
            refs.remove(key)
    _require(not refs, INVALID)
    # Deterministic serial for identical evaluated inputs. Do not copy a prior creation date.
    doc["serialNumber"] = "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, BASE_PIN + PAYLOAD + fingerprint(launch)))
    doc["metadata"].pop("timestamp", None)
    return recipe["encode"](doc)


def write_file(dest, name, raw, mode=0o644):
    entry = tarfile.TarInfo(TOP + "/" + name)
    entry.size, entry.mode = len(raw), mode
    dest.addfile(entry, BytesIO(raw))


def rebuild(source, dest, files, launch):
    seen, changed, notices = set(), set(), {}
    sbom = None
    for entry in source:
        top, _, name = entry.name.partition("/")
        special = (entry.issym() and name == "editor/app/extensions/microsoft-authentication/node_modules/keytar"
                   and entry.linkname == "../packageMocks/keytar")
        _require(top == BASE and name not in seen and (not name or all(
            p not in ("", ".", "..") for p in name.split("/"))) and
            (entry.isdir() or entry.isfile() or special), INVALID)
        seen.add(name)
        entry.name = TOP + ("/" + name if name else "")
        entry.pax_headers.pop("path", None)
        if not entry.isfile():
            dest.addfile(entry)
            continue
        stream = source.extractfile(entry)
        if name == SBOM:
            sbom = stream.read()
            continue
        if recipe["is_notice"](name):
            content = stream.read()
            notices[name] = sha256(content).hexdigest()
            stream = BytesIO(content)
        if name.startswith(PREFIX):
            key = name[len(PREFIX):]
            _require(key in files and key not in ADDED, INVALID)
            if stream.read() != files[key]:
                _require(key in CHANGED, INVALID)
                changed.add(key)
            write_file(dest, name, files[key], entry.mode)
        elif name in launch:
            write_file(dest, name, launch[name], 0o755 if name.startswith("bin/") else 0o644)
        elif name == "linux-package.json":
            write_file(dest, name, installation(stream.read()))
        else:
            dest.addfile(entry, stream)
    _require(sbom and "linux-package.json" in seen and changed == CHANGED and
             set(launch) - seen == {ENDPOINTS} and
             {PREFIX + key for key in files} - seen == {PREFIX + key for key in ADDED}, INVALID)
    for key in sorted(ADDED):
        write_file(dest, PREFIX + key, files[key])
    write_file(dest, ENDPOINTS, launch[ENDPOINTS])
    write_file(dest, SBOM, inventory(sbom, files, notices, launch))
    return len(seen) + len(ADDED) + 1


def build(base, vsix, pin, output):
    files = extension(vsix, pin)
    launch = launcher()
    with _regular(base) as (src, size):
        _require(0 < size < 1 << 30 and file_digest(src, "sha256").hexdigest() == BASE_PIN, INVALID)
        src.seek(0)
        _require(output.parent.resolve(strict=True) == output.parent and ".." not in output.parts, INVALID)
        output.mkdir(mode=0o700)
        archive = output / (TOP + ".tar.gz")
        with gzip.GzipFile(fileobj=src, mode="rb") as reader, \
                tarfile.open(fileobj=reader, mode="r|", bufsize=256 << 10) as source, \
                archive.open("xb") as binary, \
                gzip.GzipFile(fileobj=binary, mode="wb", filename="", mtime=0, compresslevel=4) as writer, \
                tarfile.open(fileobj=writer, mode="w|", bufsize=256 << 10) as dest:
            count = rebuild(source, dest, files, launch)
    _require(recipe["digest"](vsix) == pin and launch == launcher(), INVALID)
    recipe["write_installation_tools"](output, archive, VERSION, HERE / "linux-seat-0541.md", {
        "baseArchiveSha256": BASE_PIN, "vsixSha256": pin, "payloadSha256": PAYLOAD,
        "archiveEntries": count, "launcher": index(launch), "portableDelta": sorted(CHANGED | ADDED)
    })
    return recipe["digest"](output / "SHA256SUMS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "vsix", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    parser.add_argument("--vsix-sha256", required=True)
    opts = parser.parse_args()
    os.umask(0o077)
    try:
        print("SHA256SUMS", build(opts.base, opts.vsix, opts.vsix_sha256, opts.output))
    except (ValueError, OSError, subprocess.SubprocessError, tarfile.TarError) as error:
        parser.error(f"Ubuntu 설치본, 확장, 실행기와 새 출력 경로를 확인하세요. {error}")


if __name__ == "__main__":
    main()
