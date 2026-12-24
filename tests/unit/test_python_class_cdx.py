"""Offline projection of authenticated classroom artifacts into a partial CycloneDX 1.6 BOM."""
import json
from pathlib import Path
import runpy

import pytest


ROOT = Path(__file__).resolve().parents[2]
cyclonedx = runpy.run_path(str(ROOT / "scripts/python_class_cdx.py"))["cyclonedx"]


@pytest.fixture
def sample():
    grader = dict(arch="arm64", os="linux", manifest_sha256="3" * 64,
                  archive_sha256="4" * 64, python_version="3.12.14", pip_version="25.0.1",
                  debian_package_count=1, pip_vendored_count=1, inventory_path="inventory.json")
    inventory = dict(grader, production_approved=False, license_review_complete=False,
                     debian_packages=[dict(name="zlib1g", version="1:1.2+deb", arch="arm64")],
                     pip_vendored=[dict(name="demo_name", version="1.2")])
    report = dict(
        production_approved=False, license_review_complete=False, release="R10.2",
        artifacts=[dict(sha256="1" * 64, name="/Users/runner/private.zip")],
        grader=grader,
        wheels=dict(components=[
            dict(name="school-autograde", first_party=True, version="1.0.0", declared="", sha256="2" * 64),
            dict(name="demo_name", first_party=False, version="1.2", declared="MIT", sha256="b" * 64),
        ]),
        native=[
            dict(name="openssl", version="0.1", declared="MIT", ecosystem="cargo", scope="excluded",
                 source_sha256="5" * 64, author="Author <someone@example.com>", purl="file:///Users/runner/a"),
            dict(name="openssl", version="4.0.3", declared="", ecosystem="generic", scope="unspecified",
                 source_sha256="6" * 64, source_url="file:///Users/runner/b"),
            dict(name="cryptography-cffi", version="0.50.2", declared="MIT",
                 ecosystem="cargo", scope="required"),
        ],
        browser=dict(pyodide="0.27.7", python="3.12.7", platform="emscripten_3_1_58", arch="wasm32",
                     archive=dict(sha256="7" * 64, declared="MPL-2.0"),
                     lock_records=351, packages={"not-included": {}},
                     assets=[dict(name="pyodide-lock.json", kind="lock", sha256="8" * 64)]),
    )
    return report, {"inventory.json": json.dumps(inventory).encode()}


def test_supplier_and_shipping_digests_do_not_conflict(sample):
    report, evidence = sample
    bom = cyclonedx(report, evidence)
    assert bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.6"
    assert bom["compositions"] == [{"aggregate": "incomplete"}]
    assert "dependencies" not in bom
    assert json.loads(json.dumps(bom)) == cyclonedx(report, evidence)
    encoded = json.dumps(bom)
    for marker in ("not-included", "/Users/", "file:///", "someone@", "351"):
        assert marker not in encoded
    metadata = bom["metadata"]
    flags = {p["name"]: p["value"] for p in metadata["properties"]}
    assert flags["autograde:production-approved"] == flags["autograde:license-review-complete"] == "false"
    assert metadata["component"]["hashes"] == [{"alg": "SHA-256", "content": "1" * 64}]
    components = {c["bom-ref"]: c for c in bom["components"]}
    assert len(components) == len(bom["components"]) == 13
    assert {c["version"] for c in components.values() if c["name"] == "CPython"} == {"3.12.7", "3.12.14"}
    assert {c["purl"] for c in components.values() if c["name"] == "openssl"} == {
        "pkg:cargo/openssl@0.1", "pkg:generic/openssl@4.0.3",
    }
    assert components["cryptography-cargo:openssl:0.1"]["scope"] == "excluded"
    assert "scope" not in components["cryptography-generic:openssl:4.0.3"]
    assert "purl" not in components["cryptography-cargo:cryptography-cffi:0.50.2"]
    assert components["grader-debian:zlib1g:1:1.2+deb"]["purl"] == "pkg:deb/debian/zlib1g@1%3A1.2%2Bdeb"
    assert components["grader-pip-vendored:demo_name:1.2"]["purl"] == "pkg:pypi/demo-name@1.2"
    assert {h["content"] for c in components.values() for h in c.get("hashes", [])} == {
        "2" * 64, "b" * 64, "8" * 64,
    }
    assert {p["value"] for c in components.values() for p in c["properties"]
            if p["name"] == "autograde:source-sha256"} == {"5" * 64, "6" * 64, "7" * 64}


@pytest.mark.parametrize("change", [
    lambda r, e: r.update(production_approved=True),
    lambda r, e: r.pop("license_review_complete"),
    lambda r, e: r["native"].append(r["native"][0]),
    lambda r, e: r["native"][0].update(ecosystem="pypi"),
    lambda r, e: r["native"][0].update(scope="unrecognized"),
    lambda r, e: r["native"][0].update(name="file:///Users/runner"),
    lambda r, e: r["native"][0].update(declared="private@example.com"),
    lambda r, e: r["native"][0].update(source_sha256="bad"),
    lambda r, e: r["browser"]["assets"][0].update(sha256=None),
    lambda r, e: r["wheels"]["components"][0].update(sha256="bad"),
    lambda r, e: r["grader"].update(archive_sha256="0" * 64),
    lambda r, e: r["grader"].update(pip_vendored_count=99),
    lambda r, e: e.clear(),
])
def test_rejects_inconsistent_review(sample, change):
    report, evidence = sample
    change(report, evidence)
    with pytest.raises(ValueError):
        cyclonedx(report, evidence)
