"""Inspect the actual classroom ZIP. No kit code, wheel or image is executed.

The caller authenticates the complete teacher ZIP. The inner checks bind all
server files to its manifest, third-party wheels to the local classroom lock,
and Python to the reviewed Linux arm64 image. Optional pip notices come from
separate source evidence, never from a second grader or an online lookup.
"""
from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import tempfile
import zipfile
import zlib

import delivery_graders as graders
import delivery_pip as pip
from delivery_wheels import MANIFEST, MIB, WHEEL, _members, _read, _require, _unique, inspect_wheels


ROOT = Path(__file__).resolve().parents[1]
TEACHER = "Autograde-Python-Class/teacher/"
SERVER = TEACHER + "server/"
IMAGE = TEACHER + graders.PRESENTER_IMAGE
KIT = TEACHER + MANIFEST
ARCH = "arm64"


def _wheel_lock():
    """Read the exact macOS wheel targets from the checked-out kit builder and lock."""
    try:
        import tomllib
    except ImportError as exc:
        raise ValueError("Run the classroom inventory with Python 3.12") from exc

    targets = runpy.run_path(str(ROOT / "examples/python-workshop/offline_kit.py"))["WHEELS"]
    packages = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    lock = {}
    for name, tag in targets.items():
        candidates = [p for p in packages if p["name"] == name and
                      p.get("resolution-markers", []) in ([], ["python_full_version >= '3.11'"])]
        _require(len(candidates) == 1, "Check the Python 3.12 wheel selection in uv.lock")
        package, = candidates
        filename = f"{name.replace('-', '_')}-{package['version']}-{tag}.whl"
        matches = [w for w in package["wheels"] if w["url"].endswith("/" + filename)]
        _require(len(matches) == 1, "Missing or ambiguous classroom wheel in uv.lock")
        lock[SERVER + "offline/" + filename] = (matches[0]["size"], matches[0]["hash"])
    return lock


def _read_kit(teacher, image):
    files = _members(teacher)
    manifest_bytes = _read(teacher, files.get(KIT), MIB)
    manifest = json.loads(manifest_bytes.decode(), object_pairs_hook=_unique)
    server = {name for name in files if name.startswith(SERVER) and name != KIT}
    _require(isinstance(manifest, dict) and len(manifest) <= 128 and IMAGE in server
             and server == {SERVER + key for key in manifest}
             and sum(files[name].file_size for name in server) <= 120 * MIB,
             "Classroom kit does not match its server manifest")
    wheels = {name for name in files if name.lower().endswith(".whl")}
    _require(wheels <= server and all(WHEEL.fullmatch(name[len(TEACHER):]) for name in wheels),
             "Unexpected wheel outside the classroom server")
    lock = _wheel_lock()
    _require({name for name in wheels if name.startswith(SERVER + "offline/")} == set(lock)
             and {name for name in server if name.startswith(SERVER + "offline/")} == set(lock) | {IMAGE},
             "Unexpected classroom dependency set")
    # Rebase only verified wheel bytes for the existing server/ reader. No
    # member of the teacher ZIP is extracted under a caller-controlled name.
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as subset:
        subset.writestr(MANIFEST, manifest_bytes)
        for name in sorted(server):
            data = _read(teacher, files[name], graders.MAX_GRADER if name == IMAGE else 32 * MIB)
            digest = sha256(data).hexdigest()
            _require(manifest[name[len(SERVER):]] == digest, "Classroom kit SHA-256 mismatch")
            if name == IMAGE:
                image.write_bytes(data)
            elif name in wheels:
                if name in lock:
                    _require(lock[name] == (len(data), "sha256:" + digest), "Wheel differs from uv.lock")
                subset.writestr(name[len(TEACHER):], data)
    with zipfile.ZipFile(stream) as subset:
        report, evidence = inspect_wheels(subset)
    for item in report["components"]:
        item["path"] = TEACHER + item["path"]
        _require(item["first_party"] or item["notices"], "Missing third-party wheel notice")
    return report, evidence


def _grader(image):
    manifest_hash, image_hash = graders.BUILDER["PINS"][ARCH]
    report, notices = graders.inventory(
        image, archive_sha256=image_hash, manifest_sha256=manifest_hash, arch=ARCH)
    _require(not report["missing_notices"], "Incomplete Debian notice set in classroom grader")
    report["upstream"] = "docker.io/library/python:3.12-slim-bookworm@sha256:" + graders.BUILDER["INDEX"]
    prefix = f"notices/graders/{ARCH}/"
    files = {prefix + key: raw for key, raw in notices.items()}
    summary = {key: report[key] for key in (
        "arch", "os", "python_version", "pip_version", "archive_sha256", "manifest_sha256",
        "debian_package_count", "notice_count", "missing_notices",
    )}
    summary.update(path=IMAGE, sha256=image_hash, pip_vendored_count=len(report["pip_vendored"]),
                   inventory_path=prefix + "inventory.json", notices=sorted(files))
    files[summary["inventory_path"]] = graders.BUILDER["encode"](report) + b"\n"
    return summary, files


def _pip_source(path, image):
    # Existing evidence compares the source to two pinned images. Join it by
    # the exact archive AND manifest digests of the one delivered here.
    files = pip._contents(path)
    document = json.loads(files["review.json"].decode(), object_pairs_hook=_unique)
    candidates = [record for record in document["images"] if record["arch"] == ARCH]
    matching = document["matched_sha256"]
    _require(len(candidates) == 1 and candidates[0]["archive_sha256"] == image["archive_sha256"]
             and candidates[0]["manifest_sha256"] == image["manifest_sha256"]
             and candidates[0]["matched_files"] == len(matching) == 280
             and image["pip_version"] == "25.0.1" and document["license_review_complete"] is False
             and document["production_approved"] is False, "Different grader in pip source review")
    declared = [{"name": vendor["name"], "version": vendor["version"]} for vendor in document["vendors"]]
    _require(declared == image["pip_vendored"], "Different packages in pip source review")
    seen = set()
    for vendor in document["vendors"]:
        _require(vendor["notices"], "Missing pip source notice")
        for entry in vendor["notices"]:
            name = entry["path"]
            data = files[name]
            _require(name.startswith("notices/") and name.endswith(".txt") and name not in seen
                     and sha256(data).hexdigest() == entry["sha256"] and data.decode().strip()
                     and b"\0" not in data, "Invalid pip source notice")
            seen.add(name)
    _require(seen == set(files) - {"review.json"} and len(seen) == document["notice_count"],
             "Incomplete pip source notices")
    summary = dict(path=pip.NAME, sha256=pip.PIN, review_path=pip.PREFIX + "review.json",
                   vendor_count=len(declared), notice_count=len(seen),
                   matched_per_image=len(matching), shipped_in_grader=False)
    return summary, {pip.PREFIX + name: data for name, data in files.items()}


def inspect_dependencies(teacher: zipfile.ZipFile, pip_source: Path | None = None) -> tuple[dict, dict[str, bytes]]:
    """Return the wheel, arm64 grader and optional pip source records and their evidence."""
    try:
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "arm64.tar"
            wheels, evidence = _read_kit(teacher, image)
            grader, originals = _grader(image)
        evidence.update(originals)
        supplement = None
        if pip_source is not None:
            supplement, notices = _pip_source(pip_source, json.loads(evidence[grader["inventory_path"]]))
            evidence.update(notices)
    except (OSError, EOFError, KeyError, TypeError, AttributeError, IndexError, RecursionError,
            zipfile.BadZipFile, RuntimeError, zlib.error) as exc:
        raise ValueError("Invalid Python classroom dependency evidence") from exc
    return {"wheels": wheels, "grader": grader, "pip_source": supplement}, evidence
