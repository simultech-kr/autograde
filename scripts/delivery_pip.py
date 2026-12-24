"""Attach separately sourced pip notices to their exact two reviewed grader images."""
from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
import re
import runpy
import zipfile

from delivery_wheels import MIB, _members, _read, _require, _unique


NAME = "Autograde-Pip-Vendor-Review.zip"
PIN = "932fde6820648d3f8c866b2c845e19d27bb356ffe15460730a1e8f341eefa684"
PREFIX = "notices/pip-source/"
STATUS = "소스 원문 · 채점기 미동봉"


def _digest(value):
    return sha256(value).hexdigest()


def _contents(path):
    _require(path.resolve(strict=True) == path.absolute() and path.is_file()
             and 0 < path.stat().st_size <= MIB, "Invalid pip review ZIP")
    with path.open("rb") as stream:
        data = stream.read(MIB + 1)
    _require(len(data) <= MIB and _digest(data) == PIN, "pip 고지 검토 ZIP의 SHA-256과 다릅니다.")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = _members(archive)
        _require(len(members) == len(archive.infolist()) == 24 and
                 sum(item.file_size for item in members.values()) <= MIB, "Unexpected pip review size")
        contents = {name: _read(archive, item, MIB) for name, item in members.items()}
    sums = contents.pop("SHA256SUMS")
    _require(sums == "".join(f"{_digest(contents[n])}  {n}\n" for n in sorted(contents)).encode(),
             "Invalid pip review checksums")
    del contents["README.md"]
    return contents


def inspect_pip(path: Path, graders: dict, inventories: dict[str, bytes]) -> tuple[dict, dict[str, bytes]]:
    # Reuse the local source-to-notice mapping. No code from the supplement runs.
    spec = runpy.run_path(str(Path(__file__).parent / "grading/pip_vendor_notices.py"))
    try:
        files = _contents(path)
        report = json.loads(files["review.json"].decode(), object_pairs_hook=_unique)
        declared, vendors = [], []
        for label, names in spec["NOTICES"].items():
            package, version = label.split("==")
            declared.append(dict(name=package, version=version))
            links = []
            for name in names:
                target = "notices/" + name + ("" if name.endswith(".txt") else ".txt")
                raw = files[target]
                _require(b"\0" not in raw and raw.decode().strip(), "Invalid pip notice")
                links.append(dict(path=target, source=spec["PREFIX"] + name, sha256=_digest(raw)))
            vendors.append(dict(name=package, version=version, notices=links))
        matches = report["matched_sha256"]
        _require(len(matches) == 280 and all(
            re.fullmatch("[0-9a-f]{64}", digest) and all(part not in (".", "..") and
                re.fullmatch(r"[A-Za-z0-9_.+-]+", part) for part in name.split("/"))
            for name, digest in matches.items()), "Invalid file comparisons in pip review")
        images = []
        for image in graders["images"]:
            inv = json.loads(inventories[image["inventory_path"]], object_pairs_hook=_unique)
            _require(inv["pip_vendored"] == declared and inv["pip_version"] == image["pip_version"] == "25.0.1"
                     and inv["arch"] == image["arch"] and inv["archive_sha256"] == image["archive_sha256"]
                     and inv["manifest_sha256"] == image["manifest_sha256"], "Different pip inventory")
            images.append(dict(arch=image["arch"], grader=image["path"], grader_sha256=image["sha256"],
                               archive_sha256=image["archive_sha256"], manifest_sha256=image["manifest_sha256"],
                               matched_files=len(matches)))
        _require([item["arch"] for item in images] == ["arm64", "amd64"] and
                 report["production_approved"] is False and report["license_review_complete"] is False
                 and report == dict(schema="autograde.pip-vendor-evidence.v1", production_approved=False,
                     license_review_complete=False, source_url="https://" + spec["HOST"] + spec["URL_PATH"],
                     source_sha256=spec["PIN"], images=images, vendors=vendors, source_prefix=spec["PREFIX"],
                     installed_prefix=spec["VENDOR"], matched_sha256=matches, notice_count=len(files) - 1),
                 "pip review differs from the delivered grader images or source")
    except (KeyError, AttributeError, TypeError, RecursionError, UnicodeError, zipfile.BadZipFile) as exc:
        raise ValueError("Invalid pip notice evidence") from exc
    summary = dict(path=NAME, sha256=PIN, review_path=PREFIX + "review.json", vendor_count=len(vendors),
                   notice_count=len(files) - 1, matched_per_image=len(matches), shipped_in_grader=False)
    return summary, {PREFIX + path: data for path, data in files.items()}
