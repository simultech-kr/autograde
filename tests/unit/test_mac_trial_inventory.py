"""The partial inventory is an offline export of the same reviewed package rows."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_mac_trial_sbom as checker, mac_trial_notices as notices
finally:
    sys.path.pop(0)


def row(group, name, version="", declaration="", **extra):
    return dict(name=name, version=version, license=declaration, group=group,
                source="wheels/not-a-path-to-publish.whl", notices=["test/LICENSE"], **extra)


def documents(*rows):
    docs = notices.publication(list(rows), {"test/LICENSE": b"text"})
    sbom = json.loads(docs[notices.SBOM])
    page = docs[notices.PAGE].decode()
    payload = json.loads(page.split('id="data">', 1)[1].split("</script>", 1)[0])
    assert payload["sbom"] == sbom
    assert sbom["metadata"]["component"]["version"] == notices.VERSION
    assert sbom["specVersion"] == "1.6" and sbom["compositions"] == [{"aggregate": "incomplete"}]
    props = properties(sbom["metadata"])
    assert props["catalog-sha256"] == sha256(docs[notices.CATALOG]).hexdigest()
    assert props["license-review-complete"] == props["production-approved"] == "false"
    assert "not-a-path-to-publish" not in json.dumps(sbom)
    assert "dependencies" not in sbom
    items = sbom["components"]
    assert len({item["bom-ref"] for item in items}) == len(items)
    for item in items:
        assert "hashes" not in item
    return items, props


def properties(item):
    return {prop["name"].removeprefix("autograde:"): prop["value"] for prop in item["properties"]}


def test_reference_files_are_not_packages_and_numbers_preserve_catalog_positions():
    items, props = documents(row("grader", "Apache-2.0", declaration="Debian 공통 원문"),
                             row("lab", "CPython에 포함된 소프트웨어의 고지"),
                             row("lab", "CPython 3.12.7"), row("lab", "LLVM compiler-rt"),
                             row("lab", "Pyodide 0.27.7"), row("browser", "Codicon"))
    assert props["documents-excluded"] == props["unknown-versions"] == "2"
    assert props["catalog-rows"] == "6"
    assert [properties(x)["catalog-row"] for x in items] == ["3", "4", "5", "6"]
    assert [x["name"] for x in items] == ["CPython", "LLVM compiler-rt", "Pyodide", "Codicon"]
    assert [x.get("version") for x in items] == ["3.12.7", None, "0.27.7", None]
    assert items[-1]["type"] == "file"


def test_purls_only_for_known_versions_and_declared_licenses_only():
    items, _ = documents(row("npm", "@demo/one", "1.0.0", "MIT"),
                         row("python", "Mixed.name_part", "1.2", "PSFL"),
                         row("grader", "libc6", "2:3.4+1", "Debian 패키지"),
                         row("next", "loader-utils"), row("next", "loader-utils"),
                         row("browser", "playwright-core", "1.66.0", "Apache-2.0"))
    assert [x.get("purl") for x in items] == ["pkg:npm/%40demo/one@1.0.0", "pkg:pypi/mixed-name-part@1.2",
        "pkg:deb/debian/libc6@2%3A3.4%2B1", None, None, "pkg:npm/playwright-core@1.66.0"]
    assert items[0]["licenses"] == [{"expression": "MIT", "acknowledgement": "declared"}]
    assert all("licenses" not in x for x in items[1:5])


def native(name, scope, proof="direct", ecosystem="cargo", declared="MIT"):
    return row("native", name, "1.0", evidence=dict(scope=proof, supplier_scope=scope,
                ecosystem=ecosystem, declared=declared, note="omit from SBOM", sources=[]))


def test_neither_workspace_crates_nor_openssl_tarballs_use_registry_ids():
    items, _ = documents(native("libc", "required"), native("cc", "excluded"),
                         native("cryptography-rust", "required", "bundle"),
                         native("openssl", "unspecified", ecosystem="generic", declared=""))
    assert [i.get("scope") for i in items] == ["required", "excluded", "required", None]
    assert items[0]["purl"] == "pkg:cargo/libc@1.0"
    assert all("purl" not in i for i in items[2:])
    assert "licenses" not in items[-1]
    assert "omit from SBOM" not in json.dumps(items)


@pytest.mark.parametrize("bad", [
    native("err", "unknown"), row("python", "private@example.org"),
    row("next", "../path"), row("python", "pkg", "file:///Users/dev"),
    row("npm", "name", "1.0?x=1"), row("npm", "@demo/one/two", "1.0"),
])
def test_do_not_export_supplier_paths_or_unreviewed_fields(bad):
    with pytest.raises(ValueError):
        documents(bad)


def export_pair(tmp_path, monkeypatch):
    result = notices.publication([native("libc", "required"), row("lab", "Pyodide 0.27.7")],
                                 {"test/LICENSE": b"text"})
    catalog = tmp_path.resolve() / "components.json"
    sbom = catalog.with_name("export.cdx.json")
    catalog.write_bytes(result[notices.CATALOG])
    sbom.write_bytes(result[notices.SBOM])
    monkeypatch.setattr(notices, "CATALOG_PIN", sha256(catalog.read_bytes()).hexdigest())
    monkeypatch.setattr(notices, "SBOM_PIN", sha256(sbom.read_bytes()).hexdigest())
    return catalog, sbom


@pytest.mark.parametrize("index", [0, 1])
def test_exported_pair_must_match_both_release_pins(tmp_path, monkeypatch, index):
    pair = export_pair(tmp_path, monkeypatch)
    summary = checker.verify(*pair)
    assert summary["matched"] and summary["coverage"] == "incomplete"
    assert not summary["schema_validated"] and not summary["production_approved"]
    assert summary["supplier_scopes"] == {"required": 1} and summary["components"] == 2
    pair[index].write_bytes(pair[index].read_bytes() + b" ")
    with pytest.raises(ValueError):
        checker.verify(*pair)


def test_fail_closed_if_both_pins_updated_without_regenerating_export(tmp_path, monkeypatch):
    catalog, sbom = export_pair(tmp_path, monkeypatch)
    data = json.loads(sbom.read_bytes())
    data["components"][0]["name"] = "different"
    sbom.write_bytes(notices.encode(data))
    monkeypatch.setattr(notices, "SBOM_PIN", sha256(sbom.read_bytes()).hexdigest())
    with pytest.raises(ValueError):
        checker.verify(catalog, sbom)


def test_optional_validator_is_never_claimed_on_missing_or_failed_checks(tmp_path, monkeypatch):
    catalog, sbom = export_pair(tmp_path, monkeypatch)
    def reject(folder, document):
        assert folder == tmp_path and document["bomFormat"] == "CycloneDX"
        raise ValueError("schema mismatch")
    monkeypatch.setattr(checker, "validate_schema", reject)
    with pytest.raises(ValueError, match="schema mismatch"):
        checker.verify(catalog, sbom, tmp_path)
    with pytest.raises(ValueError):
        checker.pinned(sbom, checker.SCHEMAS["bom-1.6.schema.json"], "wrong")


def test_review_derives_only_outstanding_component_rows_and_deduplicates():
    rows = [row("grader", "BSD", declaration="Debian 공통 원문"), row("lab", "Pyodide 0.27.7"),
            row("next", "punycode"), row("npm", "missing", "1.0"), row("next", "unchecked")]
    rows[2]["version_proof"] = dict(kind="discrepancy", input_version="2.1.1", runtime="2.1.0",
                                    tree_sha256="a" * 64, files=1)
    rows[3]["notices"] = []
    rows[4]["evidence"] = {"scope": "declaration"}
    docs = notices.publication(rows, {"test/LICENSE": b"text"})
    data = checker.review_list(json.loads(docs[notices.CATALOG]), json.loads(docs[notices.SBOM]), "tag")
    assert [item["catalog_row"] for item in data["items"]] == [3, 4, 5]
    assert [item["reasons"] for item in data["items"]] == [
        ["version_discrepancy"], ["notice_missing"], ["declaration_only", "version_unknown"]]
    assert data["production_approved"] is False


@pytest.mark.parametrize("change", ["release", "catalog_sha256", "items", "production_approved"])
def test_review_file_is_checked_against_the_complete_catalog(tmp_path, monkeypatch, change):
    pair = export_pair(tmp_path, monkeypatch)
    review = tmp_path / "review.json"
    raw = pair[0].read_bytes()
    data = checker.review_list(json.loads(raw), json.loads(pair[1].read_bytes()), sha256(raw).hexdigest())
    review.write_bytes(json.dumps(data, ensure_ascii=False, indent=2).encode())
    assert checker.verify(*pair, review_path=review)["review_verified"]
    data[change] = "tampered"
    review.write_bytes(json.dumps(data, ensure_ascii=False, indent=2).encode())
    with pytest.raises(ValueError, match="검토 목록"):
        checker.verify(*pair, review_path=review)


@pytest.mark.parametrize("tag,release", [
    ("V13_", "10.41.13"), ("V13_SUPPLEMENT_", "10.41.13"),
    ("V1046_1_", "10.46.1"), ("V1046_1_SUPPLEMENT_", "10.46.1"),
    ("V1049_", "10.49.0"), ("V1049_SUPPLEMENT_", "10.49.0"),
])
def test_historical_versions_match_by_catalog_and_never_mix_sboms(tmp_path, monkeypatch, tag, release):
    current, current_sbom = export_pair(tmp_path, monkeypatch)
    directory = current.parent
    report = json.loads(current.read_bytes())
    report["release"] = release
    historical = directory / "older.json"
    historical.write_bytes(notices.encode(report))
    other = directory / "older.cdx.json"
    other.write_bytes(notices.encode(notices.inventory.create(report, historical.read_bytes())))
    monkeypatch.setattr(checker, tag + "CATALOG", notices.digest(historical.read_bytes()))
    monkeypatch.setattr(checker, tag + "SBOM", notices.digest(other.read_bytes()))
    assert checker.verify(historical, other)["release"] == release
    assert checker.verify(current, current_sbom)["release"] == notices.VERSION
    for catalog, sbom in [(current, other), (historical, current_sbom)]:
        with pytest.raises(ValueError):
            checker.verify(catalog, sbom)
