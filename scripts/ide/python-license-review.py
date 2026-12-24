"""Create a new JSON worksheet for manual review of the two Python trial IDEs."""
from __future__ import annotations

import argparse
from collections import defaultdict
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import tarfile
import tempfile
import zipfile
import zlib

spec = importlib.util.spec_from_file_location("python_trial", Path(__file__).with_name("build-python-profile.py"))
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)
PRIORITY = ("NOASSERTION", "UNLICENSED")
# Older inventories did not include files such as PRODUCT_EXTENSION_LICENSE.md.
# Look for additional text candidates without changing any SBOM entry or hash.
EXTRA_NOTICE = re.compile(
    r"[a-z0-9_.+-]+_(?:licen[cs]es?|copying|copyright|notice|thirdpartynotices)(?:\.(?:md|txt|html?))?",
    re.I | re.ASCII,
)


def label(value):
    trial.require(isinstance(value, str) and 0 < len(value) <= 1024 and value.isprintable(), "invalid SBOM text")
    return value


def relative(name):
    label(name)
    trial.require(not name.startswith("/") and not {".", "..", ""}.intersection(name.split("/"))
                  and "\\" not in name and ":" not in name, "invalid SBOM path")
    return name


def legacy_types(pkg):
    # The plural field is supplementary and never replaces the main declaration.
    # copy URLs, author data, or the rest of the manifest into the review report.
    entries = pkg.get("licenses")
    if not isinstance(entries, list):
        return []
    return [label(item["type"]) for item in entries if isinstance(item, dict) and "type" in item]


def check_legacy_properties(item, actual, formats):
    fields = [p["value"] for p in item["properties"] if p["name"] == "autograde:legacy-license"]
    trial.require((not formats and not fields) or
                  (formats == ["npm-types-v1"] and fields == actual), "legacy license evidence mismatch")


def referenced_paths(manifest, declarations, known):
    """Resolve explicit references against an in-memory list, never the filesystem."""
    result = set()
    for value in declarations:
        target = re.sub(r"^see\s+(?:licen[cs]e\s+in\s+)?", "", value.strip(), flags=re.I)
        if target.startswith("/") or ":" in target or "\\" in target:
            continue
        path = posixpath.normpath(posixpath.join(posixpath.dirname(manifest), target))
        if path in known:
            result.add(path)
    return sorted(result)


def review_groups(records):
    """Index evidence, not an SPDX validator or a list of permitted licenses."""
    groups = {key: [] for key in ("missing_declarations", "nonstandard_or_deferred",
                                  "legacy_license_types", "without_notice_paths")}
    values = set()
    for row in records:
        ref = row["ref"]
        if not row["declarations"]:
            groups["missing_declarations"].append(ref)
        if row.get("legacy_license_types"):
            groups["legacy_license_types"].append(ref)
        if not row["notice_paths"]:
            groups["without_notice_paths"].append(ref)
        values.update(row["declarations"])
        # Include compound expressions in this reading list. Single-token
        # declarations of unknown provenance remain in the complete index.
        if row.get("referenced_notice_paths") or any(
            not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+-]*", value)
            or value.lower().startswith(("licenseref-", "documentref-"))
            or value.upper() in {"NONE", "PROPRIETARY", "COMMERCIAL", "UNKNOWN"}
            for value in row["declarations"]
        ):
            groups["nonstandard_or_deferred"].append(ref)
    return {**groups, "declaration_values": sorted(values)}


def archive_inputs(path, expected, mac):
    """Read directly from the verified package. No archive paths become host filenames."""
    top = "Autograde IDE.app/" if mac else trial.RECIPE["NAME"] + "/"
    inventory_name = ("Contents/Resources/" if mac else "") + trial.RECIPE["SBOM"]
    inventory = None
    packages, extra, total = {}, {}, 0

    def visit(name, size, regular, read):
        nonlocal inventory, total
        if not name.startswith(top):
            return
        key = name[len(top):]
        if key == inventory_name:
            trial.require(regular and inventory is None and 0 < size <= 8 << 20, "invalid SBOM entry")
            inventory = read()
        elif key == "package.json" or key.endswith("/package.json"):
            relative(key)
            total += size
            trial.require(regular and key not in packages and 0 < size <= 2 << 20
                          and total <= 96 << 20, "invalid package manifest")
            raw = read()
            pkg = trial.parse(raw)
            # Use the same selection and license fields as distribution-inventory.mjs.
            trial.require(isinstance(pkg, dict), "invalid package manifest")
            if isinstance(pkg.get("name"), str) and isinstance(pkg.get("version"), str):
                declared = pkg.get("license")
                if isinstance(declared, dict):
                    declared = declared.get("type")
                packages[key] = (pkg["name"], pkg["version"], hashlib.sha256(raw).hexdigest(),
                                 declared if isinstance(declared, str) else "NOASSERTION", legacy_types(pkg))
            else:
                packages[key] = None
        elif EXTRA_NOTICE.fullmatch(key.rsplit("/", 1)[-1]) and not trial.RECIPE["is_notice"](key):
            relative(key)
            total += size
            trial.require(regular and key not in extra and 0 < size <= 2 << 20
                          and total <= 96 << 20, "invalid supplemental notice")
            extra[key] = hashlib.sha256(read()).hexdigest()

    with path.open("rb") as stream:
        if mac:
            with zipfile.ZipFile(stream) as archive:
                for item in archive.infolist():
                    if not item.is_dir():
                        visit(item.filename, item.file_size, stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG),
                              lambda: archive.read(item))
        else:
            with gzip.GzipFile(fileobj=stream) as raw, tarfile.open(fileobj=raw, mode="r|", bufsize=1 << 20) as archive:
                for count, item in enumerate(archive):
                    trial.require(count < 150_000 and item.offset_data + item.size < 5 << 30, "Linux archive size")
                    if not item.isdir():
                        visit(item.name, item.size, item.isfile(), lambda: archive.extractfile(item).read())
        stream.seek(0)
        trial.require(hashlib.file_digest(stream, "sha256").hexdigest() == expected, "archive SHA-256")
    trial.require(inventory is not None, "missing SBOM")
    return inventory, packages, extra


def worksheet(path, expected, summary, *, mac):
    raw, packages, extra = archive_inputs(path, expected, mac)
    trial.require(hashlib.sha256(raw).hexdigest() == summary["sbom_sha256"], "SBOM SHA-256")
    inventory = trial.parse(raw)
    legacy_formats = [p["value"] for p in inventory.get("metadata", {}).get("properties", [])
                      if p["name"] == "autograde:legacy-license-format"]
    notices = trial.RECIPE["notice_records"](inventory)
    known = notices.keys() | extra.keys()
    folders = defaultdict(list)
    for name in sorted(notices):
        folders[str(PurePosixPath(relative(name)).parent)].append(name)
    prefix = "Contents/Resources/" if mac else ""
    runtime = prefix + trial.RECIPE["PREFIX"] + trial.RECIPE["LOCAL_PYTHON"] + "runtime.json"
    bundled = {
        "node-runtime": ["runtime/LICENSE"],
        "code-oss": ["editor/app/LICENSE.txt", "editor/app/ThirdPartyNotices.txt"],
        "electron-runtime": (["licenses/Electron-LICENSE",
                              "editor/Autograde IDE.app/Contents/Resources/LICENSES.chromium.html"] if mac else
                             ["editor/electron/LICENSE", "editor/electron/LICENSES.chromium.html"]),
        "runtime:" + runtime: [trial.RECIPE["PREFIX"] + n for n in sorted(trial.RECIPE["PYTHON_NOTICES"])],
    }
    records = []
    for item in inventory["components"]:
        ref = label(item["bom-ref"])
        name, version = label(item["name"]), label(item["version"])
        declarations = []
        for entry in item.get("licenses", []):
            license_ = entry["license"]
            declarations.append(label(license_.get("id", license_.get("name"))))
        row = {"ref": ref, "name": name, "version": version, "declarations": declarations}
        if ref.startswith("package:"):
            key = relative(ref[len("package:"):])
            trial.require([p["value"] for p in item["properties"] if p["name"] == "autograde:manifest"]
                          == [key], "manifest path mismatch")
            actual = packages.pop(key, None)
            trial.require(actual and (name, version) == actual[:2]
                          and item["hashes"] == [{"alg": "SHA-256", "content": actual[2]}]
                          and item["licenses"] == [{"license": {"name": actual[3]}}],
                          "manifest name, version, hash or declaration mismatch")
            check_legacy_properties(item, actual[4], legacy_formats)
            row.update(manifest=key, manifest_sha256=actual[2],
                       legacy_license_types=actual[4],
                       referenced_notice_paths=referenced_paths(key, declarations, known),
                       notice_paths=folders[str(PurePosixPath(key).parent)])
        else:
            trial.require(ref in bundled or ref in ("autograde-ide", "autograde-extension"),
                          "unexpected component reference")
            row["notice_paths"] = [prefix + n for n in bundled.get(ref, ()) if prefix + n in notices]
        records.append(row)
    trial.require(not any(packages.values()), "package missing from SBOM")
    priority = {key: sorted(row["ref"] for row in records if key in row["declarations"]) for key in PRIORITY}
    trial.require({key: len(refs) for key, refs in priority.items()} == summary["declarations_needing_review"],
                  "priority count mismatch")
    attributed = {path for row in records for path in row["notice_paths"]}
    records.sort(key=lambda r: r["ref"])
    return {"archive_sha256": expected, "sbom_sha256": summary["sbom_sha256"], "priority": priority,
            "manual_review": review_groups(records), "supplemental_notice_sha256": extra,
            "unmatched_notice_paths": sorted(notices.keys() - attributed),
            "manifest_files_without_name_or_version": sorted(packages),
            "components": records, "notice_sha256": notices}


def directory(path):
    trial.require(".." not in path.parts and path.is_dir(), "directory required")
    path = path.absolute()
    trial.require(not any(p.is_symlink() or getattr(p, "is_junction", lambda: False)()
                          for p in (path, *path.parents)), "linked directory")
    return path.resolve(strict=True)


def generate(source, receipt_sha256, output):
    trial.require(re.fullmatch("[a-f0-9]{64}", receipt_sha256), "expected SHA-256 required")
    root, destination = directory(source), directory(output.parent)
    trial.require(not destination.is_relative_to(root) and output.suffix == ".json" and
                  ":" not in output.name and not os.path.lexists(output), "new external JSON file required")
    # The existing inspection verifies the pinned receipt, archives, VSIX, notices and trial results.
    checked = trial.evaluate(root, receipt_sha256=receipt_sha256)
    with trial._reference_file(root, trial.RECEIPT, "receipt").open("rb") as stream:
        raw = stream.read(trial.MAX_TEXT + 1)
    trial.require(hashlib.sha256(raw).hexdigest() == receipt_sha256, "receipt SHA-256")
    hashes = trial.parse(raw)["packages"]
    platforms = {}
    for platform, package in (("macos-native", trial.MAC_ZIP), ("linux-native", trial.TAR)):
        platforms[platform] = worksheet(trial._reference_file(root, package, "archive"), hashes[package],
                                       checked["distribution_inventory"][platform], mac=package == trial.MAC_ZIP)
    report = {"schema": "autograde.python-notice-review.v1", "extension_version": trial.VERSION,
              "receipt_sha256": receipt_sha256, "scope": "Reference material for manual review only",
              "license_review_complete": False, "deployment_ready": False, "platforms": platforms}
    encoded = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    trial.require(directory(output.parent) == destination, "destination changed")
    # Atomically publish only a complete file. An existing file or dangling link always wins the race.
    with tempfile.TemporaryDirectory(dir=destination) as temp:
        staged = Path(temp) / "report"
        staged.write_bytes(encoded)
        staged.chmod(0o600)
        os.link(staged, destination / output.name)
    counts = {os_name: {key: len(values) for key, values in data["priority"].items()}
              for os_name, data in platforms.items()}
    return {"report_sha256": hashlib.sha256(encoded).hexdigest(), "license_review_complete": False,
            "deployment_ready": False, "counts": counts}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Trial directory used by build-python-profile.py")
    parser.add_argument("--receipt-sha256", required=True, help="Independently supplied receipt SHA-256")
    parser.add_argument("--output", type=Path, required=True, help="New JSON path outside the trial directory")
    try:
        result = generate(**vars(parser.parse_args(argv)))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, EOFError, tarfile.TarError,
            zipfile.BadZipFile, zlib.error) as error:
        print(json.dumps({"check": str(error) if isinstance(error, trial.InvalidTrial) else "invalid input or output",
                          "license_review_complete": False, "deployment_ready": False}))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
