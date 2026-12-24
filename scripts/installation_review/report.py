"""Compare a stable installation and describe only observed installed components."""
from __future__ import annotations

import json
from pathlib import Path
import re
from urllib.parse import quote

from . import kit, python_env, web


def _directories(root):
    directories = (root, root / "source", root / "source/web", root / ".venv")
    if any(not kit.regular_path(p).is_dir() for p in directories):
        raise ValueError("unavailable installation directory")
    return [kit._stamp(p.lstat()) for p in directories]


def inspect(root: Path, reference: kit.Kit) -> dict:
    """Do not read pilot.csv, deployment.json, logs, home directories or student data."""
    before = _directories(root)
    sources = kit.changes(root / "source", reference)
    py = python_env.inspect(root / ".venv", reference.pins, reference.wheel)
    node = web.inspect(root / "source/web", reference.lockfile, reference.project)
    if before != _directories(root) or sources != kit.changes(root / "source", reference):
        raise ValueError("installation changed during inspection")
    rows = [dict(row, ecosystem="python", dev=False, optional=False) for row in py]
    rows.extend(dict(row, ecosystem="npm", first_party=False) for row in node)
    rows.sort(key=lambda row: (row["ecosystem"], row["name"], row["path"]))
    if not py or not node or sum(r["first_party"] for r in rows) != 1:
        raise ValueError("missing inventory")
    passed = not sources and all(
        row["status"] == "present"
        or (row["status"] == "tool" and row["ecosystem"] == "python" and not row["first_party"])
        or (row["status"] == "optional_absent" and row["ecosystem"] == "npm" and row["optional"])
        for row in rows)
    result = dict(schema="autograde.installation-review.v1", release=reference.release, kit_sha256=reference.digest,
                  source_commit=reference.commit, trial=reference.trial, production_approved=False,
                  passed=passed, source_count=len(reference.manifest), changed_sources=sources, components=rows)
    if reference.release != kit.LEGACY_RELEASE:
        result["practice_lab"] = dict(path="source/" + kit.LAB, matched=kit.LAB not in sources,
                                      expected_sha256=kit.LAB_SHA256, page=kit.PAGE,
                                      expected_page_sha256=kit.PAGE_SHA256)
    return result


def _property(name: str, value: str) -> dict:
    return {"name": "autograde:" + name, "value": value}


def _component(row, number):
    if row["status"] not in ("present", "tool") or not re.fullmatch(r"[0-9a-f]{64}", row["manifest_sha256"] or ""):
        raise ValueError("incomplete installed component")
    ecosystem = {"npm": "npm", "python": "pypi"}[row["ecosystem"]]
    version = row["version"]
    name = row["name"]
    app = row["first_party"]
    # Metadata digests and registry tarball pins are NOT hashes of installed
    # binaries. Keep them explicitly scoped, separate from CycloneDX hashes.
    props = [_property("manifest-sha256", row["manifest_sha256"]),
             _property("installation-path", row["path"]),
             _property("role", "installer" if row["status"] == "tool" else
                       "development" if row["dev"] else "optional" if row["optional"] else "application")]
    if row.get("integrity"):
        props.append(_property("registry-integrity", row["integrity"]))
    if row["license"]:
        props.append(_property("declared-license", row["license"]))
    group, _, short = name.rpartition("/")
    entry = {"type": "application" if app or row["status"] == "tool" else "library",
             "bom-ref": "autograde-server" if app else f"component-{number}",
             "name": short, "version": version, "properties": props}
    if not app:
        entry["purl"] = f"pkg:{ecosystem}/{quote(name, safe='/')}@{quote(version, safe='')}"
    if group:
        entry["group"] = group
    return entry


def cyclonedx(report: dict) -> dict:
    """Partial, flat inventory. Do not claim dependency edges or licensing conclusions."""
    if report["passed"] is not True or report["changed_sources"]:
        raise ValueError("unresolved differences")
    packages = []
    for n, row in enumerate(report["components"], 1):
        if row["status"] == "optional_absent" and row["optional"] and row["ecosystem"] == "npm":
            continue
        packages.append(_component(row, n))
    app, = (entry for entry in packages if entry["bom-ref"] == "autograde-server")
    packages.remove(app)
    metadata = {"component": app,
                "properties": [_property("kit-sha256", report["kit_sha256"]),
                               _property("release", report["release"]),
                               _property("coverage", "Python distributions and npm installation paths. "
                                         "Excludes OS, grader images, IDE, bundled subcomponents and generated assets."),
                               _property("production-approved", "false")]}
    # Describe the reviewed teaching asset separately from installed packages.
    if lab := report.get("practice_lab"):
        if lab["matched"] is not True:
            raise ValueError("unresolved practice lab difference")
        metadata["properties"].extend([
            _property("python-lab-path", lab["path"]),
            _property("python-lab-zip-sha256", lab["expected_sha256"]),
            _property("python-lab-html-sha256", lab["expected_page_sha256"]),
        ])
    return {"$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
            "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": metadata, "components": packages, "compositions": [{"aggregate": "incomplete"}]}


def encode(data) -> bytes:
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
