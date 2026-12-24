"""Partial CycloneDX 1.6 inventory of the inspected Python teaching kit.

Only emit component facts. Supplier paths, authors, URLs and raw BOM
references can contain build machine details and must stay out of this file.
"""
from __future__ import annotations

import json
import re
from urllib.parse import quote


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
        raise ValueError("Invalid classroom SHA-256")
    return value


def _properties(**values):
    if any(not isinstance(val, str) or not val.isprintable() or
           any(symbol in val for symbol in ("/", "\\", "@", "file:"))
           for val in values.values() if val is not None):
        raise ValueError("Unexpected component property")
    return [{"name": "autograde:" + key.replace("_", "-"), "value": val}
            for key, val in values.items() if val]


def _component(role, name, version="", *, kind="library", package="", digest=None, **fields):
    if (not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]*", name)
            or (kind != "file" and (not isinstance(version, str) or
                not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+!:~-]*", version)))):
        raise ValueError("Invalid classroom component identity")
    item = {"type": kind, "bom-ref": f"{role}:{name}:{version}", "name": name,
            "properties": _properties(role=role, **fields)}
    if version:
        item["version"] = version
    if package:
        normalized = re.sub("[-_.]+", "-", name).lower() if package == "pypi" else name
        item["purl"] = f"pkg:{package}/{quote(normalized, safe='')}@{quote(version, safe='')}"
    if digest is not None or "hash_target" in fields:
        item["hashes"] = [{"alg": "SHA-256", "content": _digest(digest)}]
    return item


def _grader(summary, evidence):
    inv = json.loads(evidence[summary["inventory_path"]])
    if (inv["production_approved"] is not False or inv["license_review_complete"] is not False or
            any(summary[k] != inv[k] for k in ("manifest_sha256", "archive_sha256", "python_version",
                                          "pip_version", "arch", "os")) or
            summary["debian_package_count"] != len(inv["debian_packages"]) or
            summary["pip_vendored_count"] != len(inv["pip_vendored"]) or
            inv["arch"] != "arm64" or inv["os"] != "linux"):
        raise ValueError("Different classroom grader inventory")
    yield _component("grader", "python", inv["python_version"], kind="container",
                     architecture=inv["arch"], os=inv["os"],
                     archive_sha256=_digest(inv["archive_sha256"]),
                     oci_manifest_sha256=_digest(inv["manifest_sha256"]))
    for entry in inv["debian_packages"]:
        yield _component("grader-debian", entry["name"], entry["version"],
                         package="deb/debian", architecture=entry["arch"])
    yield _component("grader-runtime", "CPython", inv["python_version"], kind="application")
    yield _component("grader-runtime", "pip", inv["pip_version"], package="pypi", kind="application")
    for entry in inv["pip_vendored"]:
        yield _component("grader-pip-vendored", entry["name"], entry["version"], package="pypi")


def _browser(browser):
    source = browser["archive"]
    yield _component("student-runtime", "pyodide", browser["pyodide"], package="npm",
                     source_sha256=_digest(source["sha256"]), declared_license=source["declared"])
    yield _component("student-runtime", "CPython", browser["python"], kind="application",
                     platform=browser["platform"], architecture=browser["arch"])
    # The lock file is present. Entries in that index may not be installed.
    for asset in browser["assets"]:
        yield _component("student-asset", asset["name"], kind="file", asset_kind=asset["kind"],
                         digest=asset["sha256"], hash_target="original runtime asset bytes")


def _native(rows):
    for row in rows:
        ecosystem, scope = row["ecosystem"], row["scope"]
        if ecosystem not in ("cargo", "generic") or scope not in ("required", "excluded", "unspecified"):
            raise ValueError("Unexpected native dependency classification")
        # The supplier records source digests, not the hashes of installed binaries.
        # In-tree Rust workspaces do not identify a registry distribution.
        digest = _digest(row["source_sha256"]) if "source_sha256" in row else None
        item = _component("cryptography-" + ecosystem, row["name"], row["version"],
                          package=ecosystem if digest else "", source_sha256=digest,
                          declared_license=row["declared"], evidence="cryptography supplier SBOM",
                          supplier_scope=scope)
        if scope != "unspecified":
            item["scope"] = scope
        yield item


def cyclonedx(report: dict, evidence: dict[str, bytes]) -> dict:
    """Project the validated report. No dependency edges or license conclusions are inferred."""
    if report.get("production_approved") is not False or report.get("license_review_complete") is not False:
        raise ValueError("Expected an evaluation report")
    try:
        root = _component("instructor", "Autograde-Python-Class", report["release"], kind="application",
                          digest=report["artifacts"][0]["sha256"], hash_target="instructor ZIP")
        items = [_component("server-wheel", row["name"], row["version"],
                            package="" if row["first_party"] else "pypi",
                            kind="application" if row["first_party"] else "library",
                            digest=row["sha256"], hash_target="wheel", declared_license=row["declared"])
                 for row in report["wheels"]["components"]]
        items.extend(_grader(report["grader"], evidence))
        items.extend(_browser(report["browser"]))
        items.extend(_native(report["native"]))
    except (KeyError, TypeError, IndexError, AttributeError, RecursionError) as error:
        raise ValueError("Incomplete classroom inventory") from error
    if len({entry["bom-ref"] for entry in items}) != len(items):
        raise ValueError("Duplicate classroom component")
    props = _properties(production_approved="false", license_review_complete="false",
                        coverage="Inspected teacher wheels, cryptography supplier records, Linux arm64 "
                                 "grader inventory and student browser runtime. Host tools and other "
                                 "nested dependencies are outside the scope of this partial inventory.")
    return {"$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
            "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": root, "properties": props},
            "components": items, "compositions": [{"aggregate": "incomplete"}]}
