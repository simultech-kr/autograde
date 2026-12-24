"""Verify the review CLI with two tiny, independently hashed distribution archives."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import zipfile

import pytest

import test_python_evaluation_profile as fixtures
from test_python_evaluation_profile import encode, sha, source, trial  # noqa: F401 (source fixture)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ide/python-license-review.py"
spec = importlib.util.spec_from_file_location("python_review", SCRIPT)
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


@pytest.fixture
def candidate(request, monkeypatch):
    # The evaluation fixture pins its tiny runtime using a separate copy of the profile module.
    monkeypatch.setattr(review, "trial", trial)
    original = fixtures.licensed_files

    def packages(contents, *, mac):
        prefix = "Contents/Resources/" if mac else ""
        recipe = trial.RECIPE
        for vendor, body in (("one", b"license A"), ("two", b"license B")):
            root = f"editor/app/{vendor}/node_modules/shared/"
            info = {"name": "shared", "version": "1.2.3"}
            if vendor == "one":
                info["licenses"] = [{"type": "MIT", "url": "https://private.invalid"}, {"type": "ISC"}]
            contents[root + "package.json"] = encode(info)
            contents[root + "LICENSE"] = body
        external = "editor/app/node_modules/service/"
        contents[external + "LICENSE"] = b"terms of service"
        contents[external + "EXTENSION_LICENSE.md"] = b"other terms"
        contents[external + "FAKE_LICENSE.js"] = b"not a notice"
        service = {"service": ("", "SEE LICENSE"), "scripts": ("scripts/", "../LICENSE")}
        for name, (subpath, declaration) in service.items():
            contents[external + subpath + "package.json"] = encode(
                {"name": name, "version": "1.0.0", "license": declaration})
        contents["editor/app/subpath/package.json"] = encode({"type": "module"})
        contents["editor/app/one/node_modules/shared/vendor/LICENSE"] = b"notice without its own package"
        archive = original(contents, mac=mac)
        bom = json.loads(archive[recipe["SBOM"]])
        extension, manifest, runtime = bom["components"]
        extension["name"] = "Autograde extension"
        manifest["name"] = "autograde-vscode"
        manifest["properties"] = [{"name": "autograde:manifest", "value": manifest["bom-ref"][8:]}]
        manifest["licenses"] = [{"license": {"name": "NOASSERTION"}}]
        runtime.update(name="CPython (WASI)", licenses=[{"license": {"id": "PSF-2.0"}}])
        for name in ("code-oss", "node-runtime", "electron-runtime"):
            bom["components"].append({"bom-ref": name, "name": name, "version": "1.0.0"})
        for name, (subpath, declaration) in service.items():
            path = external + subpath + "package.json"
            bom["components"].append({
                "bom-ref": "package:" + prefix + path, "name": name, "version": "1.0.0",
                "properties": [{"name": "autograde:manifest", "value": prefix + path}],
                "licenses": [{"license": {"name": declaration}}],
                "hashes": [{"alg": "SHA-256", "content": sha(contents[path])}],
            })
        for vendor in ("one", "two"):
            path = f"editor/app/{vendor}/node_modules/shared/package.json"
            bom["components"].append({
                "bom-ref": "package:" + prefix + path, "name": "shared", "version": "1.2.3",
                "properties": [{"name": "autograde:manifest", "value": prefix + path}],
                "licenses": [{"license": {"name": "NOASSERTION"}}],
                "hashes": [{"alg": "SHA-256", "content": sha(contents[path])}],
            })
        archive[recipe["SBOM"]] = encode(bom)
        return archive

    monkeypatch.setattr(fixtures, "licensed_files", packages)
    return request.getfixturevalue("source")


def arguments(candidate, output):
    return ["--source", str(candidate), "--output", str(output),
            "--receipt-sha256", sha((candidate / trial.RECEIPT).read_bytes())]


def test_report_is_reproducible_read_only_and_per_install_path(candidate, tmp_path, capsys):
    original = {p: p.read_bytes() for p in candidate.rglob("*") if p.is_file()}
    out = tmp_path / "report.json"
    assert review.main(arguments(candidate, out)) == 0
    payload = out.read_bytes()
    reply = json.loads(capsys.readouterr().out)
    data = json.loads(payload)
    assert reply["report_sha256"] == sha(payload)
    assert not data["license_review_complete"] and not data["deployment_ready"]
    assert data["receipt_sha256"] == sha(original[candidate / trial.RECEIPT])
    assert data["extension_version"] == trial.VERSION
    assert b"sensitive input omitted" not in payload and b"license A" not in payload
    for platform, archive in (("linux-native", trial.TAR), ("macos-native", trial.MAC_ZIP)):
        obj = data["platforms"][platform]
        assert obj["archive_sha256"] == sha(original[candidate / archive])
        assert obj["priority"]["UNLICENSED"] == ["autograde-extension"]
        assert reply["counts"][platform] == {"NOASSERTION": 3, "UNLICENSED": 1}
        assert len(obj["manifest_files_without_name_or_version"]) == 1
        assert len(obj["unmatched_notice_paths"]) == 1
        assert obj["unmatched_notice_paths"][0].endswith("/shared/vendor/LICENSE")
        rows = [r for r in obj["components"] if r["name"] == "shared"]
        assert len(rows) == 2 and rows[0]["ref"] != rows[1]["ref"]
        for row, body in zip(rows, (b"license A", b"license B")):
            assert row["ref"] in obj["priority"]["NOASSERTION"]
            assert row["notice_paths"] == [row["manifest"].removesuffix("package.json") + "LICENSE"]
            assert obj["notice_sha256"][row["notice_paths"][0]] == sha(body)
        interpreter = next(r for r in obj["components"] if r["name"] == "CPython (WASI)")
        assert len(interpreter["notice_paths"]) == len(trial.RECIPE["PYTHON_NOTICES"])
        assert interpreter["declarations"] == ["PSF-2.0"]
        electron = next(r for r in obj["components"] if r["ref"] == "electron-runtime")
        assert len(electron["notice_paths"]) == 2
    other = tmp_path / "repeat.json"
    assert review.main(arguments(candidate, other)) == 0 and other.read_bytes() == payload
    assert {p: p.read_bytes() for p in candidate.rglob("*") if p.is_file()} == original


def test_supplemental_evidence_is_separate_per_path_and_never_overrides_declarations(candidate, tmp_path):
    out = tmp_path / "report.json"
    assert review.main(arguments(candidate, out)) == 0
    payload = out.read_bytes()
    assert all(secret not in payload for secret in (b"private.invalid", b"terms of service", b"other terms"))
    data = json.loads(payload)
    assert data["license_review_complete"] is data["deployment_ready"] is False
    for platform, obj in data["platforms"].items():
        groups = obj["manual_review"]
        assert groups["missing_declarations"] == ["code-oss", "electron-runtime", "node-runtime"]
        rows = [r for r in obj["components"] if r["name"] == "shared"]
        assert [r["legacy_license_types"] for r in rows] == [["MIT", "ISC"], []]
        assert groups["legacy_license_types"] == [rows[0]["ref"]]
        assert all(r["declarations"] == ["NOASSERTION"] and r["ref"] in obj["priority"]["NOASSERTION"]
                   for r in rows)
        prefix = "Contents/Resources/" if platform == "macos-native" else ""
        folder = prefix + "editor/app/node_modules/service/"
        assert obj["supplemental_notice_sha256"] == {folder + "EXTENSION_LICENSE.md": sha(b"other terms")}
        assert folder + "EXTENSION_LICENSE.md" not in obj["notice_sha256"]
        assert obj["notice_sha256"][folder + "LICENSE"] == sha(b"terms of service")
        service, scripts = [r for r in obj["components"] if r["name"] in ("service", "scripts")]
        assert groups["nonstandard_or_deferred"] == [service["ref"], scripts["ref"]]
        assert service["referenced_notice_paths"] == scripts["referenced_notice_paths"] == [folder + "LICENSE"]
        assert not scripts["notice_paths"] and scripts["ref"] in groups["without_notice_paths"]
        assert "../LICENSE" in groups["declaration_values"]


@pytest.mark.parametrize("formats,values,valid", [
    ([], [], True),
    (["npm-types-v1"], ["MIT", "ISC"], True),
    (["npm-types-v1"], [], False),
    (["npm-types-v1"], ["ISC", "MIT"], False),
    (["npm-types-v1"], ["MIT", "MIT"], False),
    (["npm-types-v2"], ["MIT", "ISC"], False),
    ([], ["MIT", "ISC"], False),
])
def test_versioned_legacy_properties_must_match_the_source(formats, values, valid):
    item = {"properties": [{"name": "autograde:legacy-license", "value": value} for value in values]}
    if valid:
        review.check_legacy_properties(item, ["MIT", "ISC"], formats)
    else:
        with pytest.raises(review.trial.InvalidTrial, match="legacy license evidence mismatch"):
            review.check_legacy_properties(item, ["MIT", "ISC"], formats)


def test_only_an_in_archive_notice_can_be_linked():
    known = {"service/NOTICE.txt", "service/scripts/LICENSE"}
    manifest = "service/scripts/package.json"
    assert review.referenced_paths(manifest, ["SEE LICENSE IN ../NOTICE.txt", "./LICENSE"], known) == sorted(known)
    assert not review.referenced_paths(manifest, [
        "/service/NOTICE.txt", "../../../service/NOTICE.txt", "../MISSING.txt", "file://service/NOTICE.txt",
        "..\\NOTICE.txt", "C:/service/NOTICE.txt", "https://service/NOTICE.txt",
    ], known)


@pytest.mark.parametrize("malformed", ["private\ntext", "x" * 1025, 13, None, {"type": "MIT"}])
def test_legacy_declaration_types_must_be_short_printable_labels(malformed):
    with pytest.raises(review.trial.InvalidTrial, match="invalid SBOM text"):
        review.legacy_types({"licenses": [{"type": malformed}]})


@pytest.mark.parametrize("issue", ["pin", "zip", "tar", "receipt"])
def test_refuses_unverified_inputs_without_leaking_details(candidate, tmp_path, capsys, issue):
    out = tmp_path / "review.json"
    args = arguments(candidate, out)
    if issue == "pin":
        args[-1] = "0" * 64
    else:
        name = {"zip": trial.MAC_ZIP, "tar": trial.TAR, "receipt": trial.RECEIPT}[issue]
        (candidate / name).write_bytes(b"synthetic-private-text")
    assert review.main(args) == 1 and not out.exists()
    assert "synthetic-private-text" not in capsys.readouterr().out


@pytest.mark.parametrize("issue", ["version", "digest", "declaration", "traversal", "missing", "extra", "manifest"])
def test_even_resealed_packages_must_match_their_declared_inventory(candidate, tmp_path, issue):
    path = candidate / trial.MAC_ZIP
    with zipfile.ZipFile(path) as z:
        records = {name: z.read(name) for name in z.namelist()}
    sbom = trial.MAC_ROOT + trial.RECIPE["SBOM"]
    inventory = json.loads(records[sbom])
    component = inventory["components"][-1]
    if issue == "version":
        component["version"] = "2.0.0"
    elif issue == "digest":
        component["hashes"][0]["content"] = "a" * 64
    elif issue == "declaration":
        component["licenses"] = [{"license": {"name": "MIT"}}]
    elif issue == "traversal":
        component["bom-ref"] = "package:../outside/package.json"
        component["properties"][0]["value"] = "../outside/package.json"
    elif issue == "missing":
        del records["Autograde IDE.app/" + component["properties"][0]["value"]]
    elif issue == "extra":
        records[trial.MAC_ROOT + "extra/package.json"] = encode({"name": "absent", "version": "3"})
    else:
        component["properties"][0]["value"] = "wrong/package.json"
    records[sbom] = encode(inventory)
    with zipfile.ZipFile(path, "w") as z:
        for name, content in records.items():
            z.writestr(name, content)
    fixtures.seal(candidate, json.loads((candidate / trial.RECEIPT).read_bytes()))
    out = tmp_path / "review.json"
    assert review.main(arguments(candidate, out)) == 1 and not out.exists()


def test_protects_input_tree_and_existing_output(candidate, tmp_path):
    existing = tmp_path / "existing.json"
    existing.write_bytes(b"keep")
    for target in (existing, candidate / "receipt.json", candidate / trial.VERSION / "output.json",
                   tmp_path / "invalid.txt", candidate / ".." / "path.json"):
        assert review.main(arguments(candidate, target)) == 1
    assert existing.read_bytes() == b"keep"
    assert not (tmp_path / "path.json").exists()


def test_refuses_symlinked_inputs_outputs_and_parents(candidate, tmp_path):
    link = tmp_path / "link"
    try:
        link.symlink_to(candidate, target_is_directory=True)
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows user lacks symbolic link privileges")
        raise
    dangling = tmp_path / "other.json"
    dangling.symlink_to(tmp_path / "unused.json")
    assert review.main(arguments(link, tmp_path / "external.json")) == 1
    assert review.main(arguments(candidate, link / "new.json")) == 1
    assert review.main(arguments(candidate, dangling)) == 1
    assert not (candidate / "new.json").exists() and dangling.is_symlink()


def test_atomic_publish_does_not_replace_a_racing_writer(candidate, tmp_path, monkeypatch):
    link = os.link
    out = tmp_path / "review.json"

    def raced(src, dst):
        out.write_bytes(b"keep racing output")
        link(src, dst)

    monkeypatch.setattr(os, "link", raced)
    assert review.main(arguments(candidate, out)) == 1
    assert out.read_bytes() == b"keep racing output"
    assert sorted(tmp_path.iterdir()) == sorted((candidate, out, tmp_path / "runtime.json"))
