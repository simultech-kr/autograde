"""Small independent package, packaging and offline-report invariants."""
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_institution_review as release
    from scripts import institution_inventory as review
    from scripts import institution_packages as pk
finally:
    sys.path.pop(0)


def component(**values):
    return dict(dict(group="npm", name="@school/demo", version="1.0", declared="MIT",
                     evidence="1"*64, integrity="sha512-placeholder", notices=[]), **values)


def data(index):
    return dict(release="trial", sha256sums="2"*64, components=index.components(), browser=[],
                production_approved=False, license_review_complete=False)


def test_scopes_require_the_same_identity_and_same_proof():
    index = review.Index()
    for target in ["linux", "mac"]:
        index.add(target, [component()], {})
    index.add("windows", [component(evidence="2"*64)], {})
    assert [row["targets"] for row in index.components()] == [["linux", "mac"], ["windows"]]
    with pytest.raises(ValueError, match="중복"):
        index.add("mac", [component()], {})
    with pytest.raises(ValueError, match="동일 근거"):
        index.add("ubuntu", [component(declared="ISC")], {})


def test_source_key_is_not_a_filesystem_destination_and_duplicate_bytes_share_one_reference():
    index = review.Index()
    original = b"Copyright A\r\n"
    texts = {"../../dummy": original, "LICENSE": original}
    index.add("mac", [component(notices=list(texts))], texts)
    row, = index.components()
    assert row["notices"] == ["notices/" + sha256(original).hexdigest() + ".txt"]
    assert [r["origin"] for r in row["notice_sources"]] == sorted(texts)
    assert index.texts[row["notices"][0]] == original


@pytest.mark.parametrize("value", [b"", b"  ", b"\0fake"])
def test_invalid_text_cannot_be_published(value):
    with pytest.raises(ValueError, match="형식"):
        review.Index().add("a", [component(notices=["COPYING"])], {"COPYING": value})


def test_missing_proof_cannot_be_hidden_or_applied_to_a_different_tarball():
    key = ("@school/demo", "1.0", "sha512-placeholder")
    index = review.Index(npm={key: {"repository": b"original"}})
    index.add("linux", [component(integrity="sha512-other")], {})
    with pytest.raises(ValueError, match="보충"):
        index.components()
    index = review.Index(npm={key: {"repository": b"original"}})
    index.add("linux", [component()], {})
    item, = index.components()
    assert item["notice_sources"][0]["kind"] == "supplement"
    assert item["issues"] and item["notices"]
    with pytest.raises(ValueError, match="연결"):
        review.Index().add("mac", [component()], {"extra": b"unused"})


def test_versions_and_claims_are_not_inferred_from_a_parent_or_reference():
    index = review.Index()
    index.add("mac", [component(group="npm-nested", name="x", version="", declared="", parent_sha256="2"*64)], {})
    row, = index.components()
    assert len(row["issues"]) == 2
    bom = review.sbom(data(index))
    assert bom["compositions"] == [dict(aggregate="incomplete")]
    unit, = bom["components"]
    assert not {"version", "hashes", "purl", "licenses"}.intersection(unit)
    assert any(p["name"] == "autograde:evidence-sha256" for p in unit["properties"])


def test_different_archives_retain_one_accurate_integrity_per_row():
    index = review.Index()
    for i, cpu in enumerate(("amd64", "arm64")):
        index.add(cpu, [component(group="grader-os", name="base", evidence=str(i)*64,
                                  version="2.1+deb1", notices=["copy"])], {"copy": b"one"})
    items = review.sbom(data(index))["components"]
    assert len({row["bom-ref"] for row in items}) == 2
    assert {item["purl"] for item in items} == {"pkg:deb/debian/base@2.1%2Bdeb1"}
    assert len(index.texts) == 1


def test_csv_quoting_and_no_script_injection(tmp_path):
    index = review.Index()
    label = "demo </script><script>unexpected()</script>"
    index.add("Mac", [component(note=label, declared="=99")], {})
    artifacts = review.files(data(index), index.texts)
    rows = list(csv.reader(StringIO(artifacts["issues.csv"].decode("utf-8-sig"))))
    assert rows[1][1] == "'@school/demo" and rows[1][5] == "'=99"
    assert label.encode() not in artifacts["START.html"]
    assert json.loads(artifacts["report.json"])["components"][0]["note"] == label
    with ZipFile(BytesIO(artifacts["notices.zip"])) as archive:
        names = set(archive.namelist())
        assert names == {"report.json", "issues.csv", "software.cdx.json", "SHA256SUMS"}
        assert all(archive.read(path) == artifacts[path] for path in names - {"SHA256SUMS"})
    output = tmp_path / "review"
    first = release.publish(artifacts, output=output)
    assert first == release.publish(review.files(data(index), index.texts), check=output)
    with pytest.raises(ValueError):
        release.publish(artifacts, output=output)
    (output / "issues.csv").write_text("changed")
    with pytest.raises(ValueError):
        release.publish(artifacts, check=output)


def test_server_wheel_metadata_and_requirement_must_agree():
    name = "demo-1.0-py3-none-any.whl"
    raw = BytesIO()
    with ZipFile(raw, "w") as z:
        z.writestr("demo-1.0.dist-info/METADATA", "Name: demo\nVersion: 1.0\nLicense-File: LICENSE\n")
        z.writestr("demo-1.0.dist-info/licenses/LICENSE", "sample")
    result, texts = pk._inspect_wheel(name, raw.getvalue())
    assert result[0]["name"] == "demo" and len(texts) == 1
    package = pk.offline.Package("wheels/" + name, "", pk.digest(raw.getvalue()), "sha256")
    versions = {"demo": ("1.0", {package.digest})}
    assert pk._check_wheel(package, {}, versions) == ("demo", "설치 시험 전용")
    with pytest.raises(ValueError):
        pk._check_wheel(package, {"other": ("1.0", {package.digest})}, {})
    with pytest.raises(ValueError):
        pk._inspect_wheel(name.replace("1.0", "1.1"), raw.getvalue())


def test_npm_nested_text_is_not_a_top_level_license():
    raw = BytesIO()
    spec = dict(name="demo", version="1.0", license="MIT", path="node_modules/demo",
                integrity="fake", dev=False, optional=False)
    with tarfile.open(fileobj=raw, mode="w:gz") as archive:
        for name, payload in [("package/package.json", json.dumps(spec).encode()),
                              ("package/lib/sub/LICENSE", b"sub only")]:
            entry = tarfile.TarInfo(name)
            entry.size = len(payload)
            archive.addfile(entry, BytesIO(payload))
    (top, nested), texts = pk._inspect_npm(raw.getvalue(), spec)
    assert top["notices"] == [] and nested["version"] == ""
    assert nested["notices"] == list(texts)
    with pytest.raises(ValueError, match="잠금"):
        pk._inspect_npm(raw.getvalue(), dict(spec, version="2.0"))


def test_server_and_google_scopes_reject_mixed_wheels(tmp_path):
    class Kit:
        def read(self, name):
            return b"wrong edition"
    with pytest.raises(pk.offline.Stop):
        pk._locks(Kit(), "google", release.RELEASE)


def test_review_zip_contains_only_named_pinned_inputs_and_detects_edits(tmp_path):
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "private.csv").write_bytes(b"not for release")
    pins = {}
    for name in release.SUPPORT.values():
        (sources / name).write_bytes(name.encode())
        pins[name] = sha256(name.encode()).hexdigest()
    minimal = {"SHA256SUMS": b"prior", "START.html": b"offline"}
    payload = release.bundle_files({"supplements": pins}, minimal, sources)
    assert set(payload) == {*minimal, "README.md", *("sources/" + key for key in pins)}
    assert payload["SHA256SUMS"] == review.checksums({k: v for k, v in payload.items() if k != "SHA256SUMS"})
    assert minimal["SHA256SUMS"] == b"prior"
    path = tmp_path / "kit.zip"
    fingerprint = release.bundle_archive(payload, output=path)
    assert fingerprint == release.bundle_archive(payload, check=path)
    with ZipFile(path) as package:
        assert {k: package.read(k) for k in package.namelist()} == payload
    with pytest.raises(ValueError, match="새 ZIP"):
        release.bundle_archive(payload, output=path)
    path.write_bytes(b"other")
    with pytest.raises(ValueError, match="검토 ZIP"):
        release.bundle_archive(payload, check=path)
    with pytest.raises(ValueError, match="세 가지"):
        release.bundle_files({"supplements": {}}, minimal, sources)
    (sources / release.SUPPORT["npm"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="변경"):
        release.bundle_files({"supplements": pins}, minimal, sources)
