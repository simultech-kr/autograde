"""A reproducible, partial CycloneDX inventory for the inspected Mac classroom.

A notice is not necessarily a package. Do not fabricate missing versions, a
transitive graph or binary identities from notice or supplier archive hashes.
"""
from __future__ import annotations

from hashlib import sha256
import re
from urllib.parse import quote


# Only unambiguous identifiers and expressions present in the reviewed release.
# In particular, keep the original 'PSFL' declaration in the notice index.
_DECLARED = {
    "0BSD", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "BlueOak-1.0.0", "CC-BY-4.0",
    "CC0-1.0", "ISC", "LGPL-3.0-or-later", "MIT", "MIT-0", "MPL-2.0",
    "MIT AND PSF-2.0", "Apache-2.0 OR BSD-3-Clause", "Apache-2.0 OR GPL-2.0-only",
    "Apache-2.0 OR MIT", "MIT OR Apache-2.0", "Apache-2.0 WITH LLVM-exception",
    "(MIT OR Apache-2.0) AND Unicode-3.0",
}


def _properties(**items):
    return [{"name": "autograde:" + key.replace("_", "-"), "value": str(value)}
            for key, value in items.items() if value is not None]


def _purl(group, name, version, evidence, declaration):
    if not version:
        return None
    encoded = quote(version, safe="")
    if group in ("python", "pip", "grader-pip") or (
            group == "browser" and name in {"greenlet", "playwright"}) or (
            group == "grader" and name == "pip" and declaration == "실행 환경"):
        return "pkg:pypi/" + quote(re.sub("[-_.]+", "-", name).lower(), safe="") + "@" + encoded
    if group in ("npm", "next") or (group == "browser" and name == "playwright-core"):
        return "pkg:npm/" + quote(name, safe="/") + "@" + encoded
    if group == "grader" and declaration == "Debian 패키지":
        return "pkg:deb/debian/" + quote(name, safe="") + "@" + encoded
    if group == "native" and evidence["ecosystem"] == "cargo" and evidence["scope"] == "direct":
        return "pkg:cargo/" + quote(name, safe="") + "@" + encoded
    return None


def _component(row, number):
    name, group, version, declaration = (row[x] for x in ("name", "group", "version", "license"))
    if (group == "grader" and declaration == "Debian 공통 원문" or
            group == "lab" and name == "CPython에 포함된 소프트웨어의 고지"):
        return None
    if group == "lab" and not version:
        match = re.fullmatch(r"(Pyodide|CPython|Emscripten|zlib|Expat) (\d+\.\d+\.\d+)", name)
        if match:
            name, version = match.groups()
    if (not re.fullmatch(r"(?:@[A-Za-z0-9._-]+/)?[A-Za-z0-9_][A-Za-z0-9_.+ -]*|@vercel/og/satori", name)
            or not re.fullmatch(r"[A-Za-z0-9_.+~:!-]*", version)):
        raise ValueError("Mac SBOM에 사용할 구성요소의 이름과 버전을 확인하세요.")
    evidence = row.get("evidence", {})
    props = _properties(catalog_row=number, group=group, notice_count=len(row["notices"]),
                        evidence=evidence.get("scope"))
    kind = "library"
    if group == "browser" and name == "Codicon":
        kind = "file"
    elif group == "node" or group in ("runtime", "lab", "grader") and name in ("CPython", "NGINX", "pip"):
        kind = "application"
    # Stable across signing, unique even when several copies have the same npm identity.
    item = {"type": kind, "bom-ref": f"mac-{group}-{number}", "name": name, "properties": props}
    if version:
        item["version"] = version
    if group == "native":
        declaration = evidence["declared"]
        scope = evidence["supplier_scope"]
        if scope not in ("required", "excluded", "unspecified"):
            raise ValueError("공급자 명세의 포함 범위를 확인하세요.")
        props.extend(_properties(supplier_scope=scope))
        if scope != "unspecified":
            item["scope"] = scope
    elif group not in {"python", "next", "npm", "browser", "lab"}:
        declaration = ""
    proof = row.get("version_proof")
    if proof:
        kind_of_proof = proof["kind"]
        confirmed = kind_of_proof in {"reproduced", "runtime"}
        if (group not in {"next", "lab"} or kind_of_proof not in {
                "reproduced", "runtime", "reference", "discrepancy", "unresolved"}
                or bool(version) != confirmed or (confirmed and version != proof.get("input_version"))
                or (kind_of_proof == "runtime" and version != proof.get("runtime"))
                or not re.fullmatch(r"[0-9a-f]{64}", proof["tree_sha256"])):
            raise ValueError("버전과 출처의 확인 범위가 일치하지 않습니다.")
        if any(k in proof for k in ("patch_commit", "patch_sha256", "upstream_version")):
            commit, upstream = proof.get("patch_commit"), proof.get("upstream_version")
            if (group != "next" or kind_of_proof != "reproduced" or
                    not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit) or
                    not isinstance(upstream, str) or not upstream or
                    not re.fullmatch(r"[0-9a-f]{64}", str(proof.get("patch_sha256"))) or
                    version != upstream + "+next." + commit[:12]):
                raise ValueError("패치 전 원본과 수정 버전의 연결을 확인하세요.")
        # These are modified bundles, not the original npm tarballs. Do not
        # generate registry URLs for aliases, runtime labels or build pins.
        props.extend(_properties(version_basis=kind_of_proof, input_name=proof.get("input_name"),
                                 input_version=proof.get("input_version"), input_revision=proof.get("input_revision"),
                                 runtime_label=proof.get("runtime"), files=proof["files"],
                                 file_tree_sha256=proof["tree_sha256"], upstream_version=proof.get("upstream_version"),
                                 patch_commit=proof.get("patch_commit"), patch_sha256=proof.get("patch_sha256")))
    elif group == "browser" and name == "Codicon" and version:
        props.extend(_properties(version_basis="font-name-id-5"))
    purl = None if proof else _purl(group, name, version, evidence, row["license"])
    if purl:
        item["purl"] = purl
    if declaration in _DECLARED:
        item["licenses"] = [{"expression": declaration, "acknowledgement": "declared"}]
    return item


def create(report, catalog):
    components = []
    rows = report["components"]
    for n, row in enumerate(rows, 1):
        item = _component(row, n)
        if item:
            components.append(item)
    root = {"type": "application", "name": "Autograde Python", "version": report["release"],
            "bom-ref": "autograde-python-mac"}
    properties = _properties(platform="macos-arm64", catalog_sha256=sha256(catalog).hexdigest(),
                             catalog_rows=len(rows), documents_excluded=len(rows) - len(components),
                             unknown_versions=sum("version" not in c for c in components),
                             scope="partial notice inventory including supplier-declared build inputs",
                             license_review_complete="false", production_approved="false")
    return {"$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
            "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": root, "properties": properties},
            "components": components, "compositions": [{"aggregate": "incomplete"}]}
