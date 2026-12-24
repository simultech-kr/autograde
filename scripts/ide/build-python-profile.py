"""Cross-check the local Python classroom trial. Never sign, deploy or approve a release."""
from __future__ import annotations

import argparse
from datetime import date
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import stat
import sys
import tarfile
import tempfile
import zipfile
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from autograde.institution_product import (  # noqa: E402
    ProductValidationError, _read_profile, _reference_file, _unique_pairs, validate_definition, validate_profile,
)

# Use the build's exact normalization of the portable extension, including package.json.
RECIPE = runpy.run_path(str(HERE / "package-linux-python-demo.py"))
VERSION = "0.5.34"
BUILD = VERSION.split(".")[-1]
ARCHIVE_LOG = f"verify-mac-archive{BUILD}.log"
SEAT_LOG = f"live-seat{BUILD}.log"
PROFILE = f"institution.python-{VERSION}.evaluation.json"
EVIDENCE = f"institution.python-{VERSION}.evidence.json"
TEMPLATE = ROOT / "config/products/institution.python.example.json"
RUNTIME = ROOT / "extensions/vscode/resources/local-python/runtime.json"
RECEIPT = "Python-Class-Verification.json"
LINUX = f"linux-{VERSION}"
MAC_ZIP = f"{VERSION}/Autograde-IDE-{VERSION}-macOS-arm64.zip"
VSIX = f"{VERSION}/autograde-vscode-{VERSION}.vsix"
TAR = f"{LINUX}/Autograde-IDE-{VERSION}-linux-x64.tar.gz"
KIT = "Autograde-Python-Instructor-Kit.zip"
KIT_FILES = {"school_autograde-0.1.0-py3-none-any.whl", "runtime/fixed-stdio/Dockerfile",
             "scripts/author-python.command", "scripts/demo-python.command", "scripts/demo_python_class.py",
             "scripts/ide/demo-macos-seat.mjs", "scripts/prepare-python-demo.command", "scripts/teach-python.command",
             "scripts/python_demo_console.html", "scripts/python_demo_console.py"}
PACKAGES = {MAC_ZIP, VSIX, TAR, f"{LINUX}/SHA256SUMS", KIT,
            "class-preview.html", "materials/starter.zip", "materials/grading-private.zip"}
COMPANIONS = {"START-HERE.md", "check-linux-workbench.mjs", "check-ubuntu-classroom.mjs",
              "install-python-demo.sh", "trial.json"}
MAC_ROOT = "Autograde IDE.app/Contents/Resources/"
MAC_META = "autograde/bundle.json"
LINUX_META = "linux-package.json"
MAX_TEXT = 256 * 1024


class InvalidTrial(ValueError):
    """Only fixed messages and allowlisted names may be included in the CLI output."""


def require(condition, check):
    if not condition:
        raise InvalidTrial(check)


def parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs,
                      parse_constant=lambda _: require(False, "nonfinite number"))


def matches(actual, expected, check):
    # JSON true is not the numeric value 1. Only report known fields, never raw logs.
    require(isinstance(actual, dict) and all(
        key in actual and json.dumps(actual[key], sort_keys=True) == json.dumps(value, sort_keys=True)
        for key, value in expected.items()
    ), check)


def instructor(kit, receipt, packages):
    """Bind the separately staged student materials to the tested instructor kit."""
    with zipfile.ZipFile(kit) as archive:
        require(len(set(archive.namelist())) == len(archive.infolist())
                and sum(item.file_size for item in archive.infolist()) <= 64 << 20, "kit layout")
        checks = parse(archive.read("server/KIT-SHA256.json"))
        require(checks.keys() == KIT_FILES and receipt["kit_members_verified"] == len(checks), "kit members")
        inputs = {"server/" + name: digest for name, digest in checks.items()}
        inputs.update({"student/starter.zip": packages["materials/starter.zip"],
                       "instructor/grading-private.zip": packages["materials/grading-private.zip"],
                       "class-preview.html": packages["class-preview.html"]})
        for name, digest in inputs.items():
            require(hashlib.sha256(archive.read(name)).hexdigest() == digest, "kit contents")
    workflow = {"fresh_install": True, "empty_authoring_login": True, "guided_browser_grading": [60, 100],
                "previous_best": 60, "instructor_semester_export": True, "backup_and_restore": True,
                "archive_revival_denied": True}
    matches(receipt["kit"], workflow, "kit workflow")
    return workflow


def extension(vsix):
    with zipfile.ZipFile(vsix) as archive:
        require(archive.getinfo("extension/package.json").file_size <= MAX_TEXT, "VSIX metadata size")
        matches(parse(archive.read("extension/package.json")),
                {"version": VERSION, "publisher": "autograde", "name": "autograde-vscode",
                 "main": "./out/extension.js"}, "VSIX identity")
    files = RECIPE["portable_extension"](vsix)
    prefix = "resources/local-python/"
    runtime = parse(RUNTIME.read_bytes())
    require(files["out/extension.js"] and parse(files[prefix + "runtime.json"]) == runtime
            and runtime["version"].startswith("3.12.") and runtime["wasi"] == "preview1"
            and {"python.wasm", "python312.zip"} <= runtime["files"].keys(), "bundled Python runtime")
    for name, sha in runtime["files"].items():
        require(hashlib.sha256(files[prefix + name]).hexdigest() == sha, "bundled Python payload")
    return files, runtime["version"]


def check_inventory(raw, notices, files, mac):
    """Bind shipped notices and runtime hashes to this archive, without approving a license."""
    inventory = parse(raw)
    prefix = "Contents/Resources/" if mac else ""
    required = {prefix + name for name in RECIPE["required_notices"](mac)}
    require(required <= notices.keys(), "missing vendor notices")
    try:
        records = RECIPE["notice_records"](inventory)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise InvalidTrial("unreviewed SBOM notice inventory") from exc
    require(records == notices, "SBOM notice digest or inventory mismatch")
    components = inventory["components"]
    index = {item["bom-ref"]: item for item in components}
    require(len(index) == len(components), "duplicate SBOM component")
    extension = prefix + RECIPE["PREFIX"]
    matches(index.get("autograde-extension"), {"version": VERSION}, "SBOM extension version")
    for ref, name, version in (
            ("package:" + extension + "package.json", "package.json", VERSION),
            ("runtime:" + extension + "resources/local-python/runtime.json",
             "resources/local-python/python.wasm", parse(files["resources/local-python/runtime.json"])["version"])):
        digest = hashlib.sha256(files[name]).hexdigest()
        matches(index.get(ref), {"version": version, "hashes": [{"alg": "SHA-256", "content": digest}]},
                "SBOM component version or hash")
    counts = {key: sum(any(entry.get("license", {}).get("name") == key
                           for entry in component.get("licenses", [])) for component in components)
              for key in ("NOASSERTION", "UNLICENSED")}
    return {"sbom_sha256": hashlib.sha256(raw).hexdigest(), "components": len(components),
            "notice_files_verified": len(notices), "license_review_complete": False,
            "declarations_needing_review": counts}


def check_archive(path, files, *, mac):
    """Read the manifest, notices, SBOM and extension. Never unpack or execute a candidate."""
    root = MAC_ROOT if mac else RECIPE["NAME"] + "/"
    distribution = "Autograde IDE.app/" if mac else root
    metadata = root + (MAC_META if mac else LINUX_META)
    prefix = root + RECIPE["PREFIX"]
    expected = {prefix + name: data for name, data in files.items()}
    if mac:  # VSIX packaging rewrites links relative to the source repository.
        expected[prefix + "README.md"] = files["README.md"].replace(
            b"https://github.com/simultech-kr/autograde/blob/main/extensions/vscode/", b"")
    manifest = inventory = None
    notices, total = {}, 0

    def check(name, size, regular, read):
        nonlocal manifest, inventory, total
        if not name.startswith(distribution):
            return
        relative = name[len(distribution):]
        content = None
        if RECIPE["is_notice"](relative):
            total += size
            require(regular and relative not in notices and 0 < size <= RECIPE["MAX_NOTICE"] and
                    total <= 256 << 20, "notice layout")
            content = read()
            notices[relative] = hashlib.sha256(content).hexdigest()
        if name == metadata:
            require(regular and manifest is None and 0 < size <= MAX_TEXT, "IDE manifest")
            manifest = parse(read())
            matches(manifest, {"extensionVersion": VERSION, "arch": "arm64", "distribution": "macos-shared-lab-pilot"}
                    if mac else {"extensionVersion": VERSION, "arch": "x64", "platform": "linux",
                                 "lifecycle": "shared"}, "IDE version or platform")
        elif name == root + RECIPE["SBOM"]:
            require(regular and inventory is None and 0 < size <= 8 << 20, "SBOM layout")
            inventory = read()
        elif name.startswith(prefix):
            require(regular and name in expected and size == len(expected[name]) and
                    (content if content is not None else read()) == expected.pop(name),
                    "IDE extension differs from VSIX")

    if mac:
        with zipfile.ZipFile(path) as archive:
            for item in archive.infolist():
                if not item.is_dir():
                    check(item.filename, item.file_size, stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG),
                          lambda: archive.read(item))
    else:
        with gzip.open(path, "rb") as raw, tarfile.open(fileobj=raw, mode="r|", bufsize=1024 * 1024) as archive:
            for count, item in enumerate(archive):
                require(count < 150_000 and item.offset_data + item.size < 5 << 30, "Linux archive size")
                if not item.isdir():
                    check(item.name, item.size, item.isfile(), lambda: archive.extractfile(item).read())
    require(manifest and inventory and not expected, "incomplete IDE package")
    return check_inventory(inventory, notices, files, mac)


def inspect_trial(root, expected_sha):
    hashes = {}

    def source(name):
        try:
            return _reference_file(root, name, name)
        except ProductValidationError as error:
            # Only fixed allowlisted input names reach this point.
            raise InvalidTrial(f"missing or unsafe input {name}") from error

    def text(name):
        with source(name).open("rb") as stream:
            raw = stream.read(MAX_TEXT + 1)
        require(0 < len(raw) <= MAX_TEXT, name)
        sha = hashlib.sha256(raw).hexdigest()
        require(hashes.setdefault(name, sha) == sha, name)
        return raw

    def checksums(name, allowed):
        values = {}
        for line in text(name).decode("ascii").splitlines():
            sha, _, file = line.partition("  ")
            require(file in allowed and file not in values and re.fullmatch("[a-f0-9]{64}", sha), name)
            values[file] = sha
        require(allowed == values.keys(), name)
        return values

    receipt = parse(text(RECEIPT))
    require(expected_sha is None or hashes[RECEIPT] == expected_sha, "receipt SHA-256")
    require(receipt["scope"] == "Local synthetic classes only, uncommitted rehearsal builds. No institutional approval."
            and re.fullmatch("[a-f0-9]{40}", receipt["base_commit"]), "rehearsal scope")
    tested = date.fromisoformat(receipt["tested_on"]).isoformat()
    packages = checksums("Python-Class-SHA256SUMS", PACKAGES)
    require(packages == receipt["packages"], "receipt package hashes")
    companions = checksums(f"{LINUX}/SHA256SUMS", COMPANIONS | {Path(TAR).name, Path(TAR).name + ".sha256"})
    require(companions[Path(TAR).name] == packages[TAR] and checksums(TAR + ".sha256", {Path(TAR).name})
            == {Path(TAR).name: packages[TAR]}, "Linux checksum mismatch")
    mac_files = {Path(name).name: packages[name] for name in (MAC_ZIP, VSIX)}
    require(checksums(f"{VERSION}/SHA256SUMS", mac_files.keys()) == mac_files, "macOS checksum mismatch")
    for name, sha in {**packages, **{f"{LINUX}/{n}": companions[n] for n in COMPANIONS}}.items():
        require(RECIPE["digest"](source(name)) == sha and hashes.setdefault(name, sha) == sha, name)
    pair = {"status": "unsigned-trial", "archiveSha256": packages[TAR], "vsixSha256": packages[VSIX]}
    matches(parse(text(f"{LINUX}/trial.json")),
            dict(pair, platform="linux-x64", extensionVersion=VERSION, baseArchiveSha256=RECIPE["BASE_SHA"],
                 portableDelta=sorted(RECIPE["DELTA"]), licenseReviewComplete=False), "Linux trial identity")
    ubuntu = parse(text(f"{LINUX}-acceptance.json"))
    matches(receipt, {"ubuntu_container": ubuntu}, "Ubuntu receipt mismatch")
    matches(ubuntu, pair, "Ubuntu trial package hashes")
    require(ubuntu["client"].startswith("Ubuntu 24.04.") and "Docker amd64" in ubuntu["client"], "Ubuntu client")
    workflow = {"version": VERSION, "scores": [60, 100], "previousBest": 60, "localRequests": 0,
                "material": {"downloaded": 1, "reused": 1}, "syntheticSemesterExport": True}
    matches(ubuntu["result"], workflow, "Ubuntu container workflow")
    launch = {"version": VERSION, "arch": "arm64", "signature": "ad-hoc", "loopback_launch": True,
              "workspace_trust_control": True, "normal_exit_cleanup": True, "concurrent_launch_blocked": True,
              "early_finish_blocked": True}
    matches(receipt["mac_graphical"], launch, "macOS launch")
    require(text(ARCHIVE_LOG).strip() == b"Extracted Mac ZIP codesign and manifest match"
            and text(SEAT_LOG).decode().splitlines()[-3:] == [
                f"{VERSION} app opened on fresh temporary classroom; matching local origins, concurrent launch and early finish blocked.",
                "Launcher exit status cleaned 0", "Temporary workspace and classroom removed"], "macOS launch logs")
    rotation = parse(text(f"{VERSION}/seat-rotation.json"))
    matches(receipt, {"mac_seat_rotation": rotation}, "macOS seat receipt mismatch")
    seat = {"extension": VERSION, "platform": "macOS", "synthetic": True, "graphical": False, "client": "bundled-node",
            "students": 2, "clean_exits": 2, "restored_latest_each": True, "same_session_account_switch_blocked": True,
            "interrupted_launcher_recovered": True, "killed_client_cleaned": True}
    matches(rotation, seat, "macOS synthetic seat rotation")
    kit = instructor(source(KIT), receipt, packages)
    files, python = extension(source(VSIX))
    inventories = {"macos-native": check_archive(source(MAC_ZIP), files, mac=True),
                   "linux-native": check_archive(source(TAR), files, mac=False)}
    return {"schema": "autograde.python-trial-evidence.v1", "deployment_ready": False, "evidence_verified": False,
            "scope": receipt["scope"], "tested_on": tested, "base_commit": receipt["base_commit"],
            "inputs_sha256": hashes, "python": python, "mac_graphical_launch": launch,
            "distribution_inventory": inventories,
            "mac_bundled_node": seat, "ubuntu_24_04_container": workflow, "local_instructor_trial": kit,
            "excluded": ["GUI submission", "Ubuntu desktop", "Windows and WSL", "HTTPS capacity",
                         "institutional signing, licensing and release acceptance"]}


def evaluate(source, *, write=False, verify=False, receipt_sha256=None):
    require(source.is_dir() and not source.is_symlink() and not (write and verify), "source or mode")
    root = source.resolve(strict=True)
    if write:
        require(not any(os.path.lexists(root / name) for name in (PROFILE, EVIDENCE)), "output already exists")
    evidence = inspect_trial(root, receipt_sha256)
    profile = _read_profile(TEMPLATE)
    require(profile["release"]["status"] == "draft" and profile["runtime"]["mode"] == "isolated-staging"
            and profile["teaching_scope"] == {"languages": ["python"], "python_package": "python-3.12"}
            and all(gate["status"] == "pending" for gate in profile["release_gates"].values()), "staging policy")
    for client in profile["clients"]:
        require(client["artifact"]["build_status"] == "not-built" and client["compatibility"]["extension_version"]
                == VERSION, "template client")
        if client["target"] in {"linux-native", "macos-native"}:
            mac = client["target"] == "macos-native"
            require(client["architecture"] == ("arm64" if mac else "x64"), "target architecture")
            name = MAC_ZIP if mac else TAR
            client["artifact"] = {"build_status": "built", "path": name, "sha256": evidence["inputs_sha256"][name]}
            client["support_status"] = "evaluation-only"
            if mac:
                client.update(test_status="launch-tested", test_evidence_ref=EVIDENCE)
    validate_definition(profile)
    files = {name: (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
             for name, value in [(EVIDENCE, evidence), (PROFILE, profile)]}
    result = {"valid": True, "deployment_ready": False, "evidence_verified": False, "mode": "inspect",
              "receipt_sha256": evidence["inputs_sha256"][RECEIPT], "python": evidence["python"],
              "distribution_inventory": evidence["distribution_inventory"],
              "test_status": {c["target"]: c["test_status"] for c in profile["clients"]}}
    if write or verify:
        def check_pair():
            for name, data in files.items():
                with _reference_file(root, name, name).open("rb") as stream:
                    require(stream.read(len(data) + 1) == data, "profile or evidence changed")
            report = validate_profile(root / PROFILE, check_artifacts=True)
            require(report["valid"] and not report["recorded_gates"] and not report["deployment_ready"],
                    "institution validation")
            result.update(mode="write" if write else "verify", profile=PROFILE, evidence=EVIDENCE,
                          checked_files=report["checked_files"], blocking_gates=report["blocking_gates"])

        if verify:
            check_pair()
        else:
            # Publish complete JSON files without replacing any prior files. Do not copy the archives.
            with tempfile.TemporaryDirectory(dir=root) as scratch:
                created = []
                try:
                    for name, data in files.items():
                        staging = Path(scratch) / name
                        staging.write_bytes(data)
                        os.link(staging, root / name)
                        created.append(staging)
                    check_pair()
                except BaseException:
                    for staging in reversed(created):
                        dest = root / staging.name
                        if not dest.is_symlink() and dest.exists() and dest.samefile(staging):
                            dest.unlink()
                    raise
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Directory with the original trial receipts and packages")
    parser.add_argument("--receipt-sha256", help="Expected digest of the verification receipt from a trusted channel")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="Create a new evaluation profile and evidence next to the packages")
    mode.add_argument("--verify", action="store_true", help="Verify existing evaluation files against the original inputs")
    try:
        result = evaluate(**vars(parser.parse_args(argv)))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, EOFError, tarfile.TarError,
            zipfile.BadZipFile, zlib.error) as error:
        print(json.dumps({"valid": False, "deployment_ready": False,
                          "check": str(error) if isinstance(error, InvalidTrial) else "invalid or missing trial input"}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
