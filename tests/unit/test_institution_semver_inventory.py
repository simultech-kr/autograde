"""An isolated installation can be verified from a pair of reproducible partial inventories."""
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_semver_inventory as inv
finally:
    sys.path.pop(0)


def archive(entries):
    out = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=out) as bundle:
        for name, value in entries:
            row = tarfile.TarInfo(name)
            row.size = len(value)
            bundle.addfile(row, BytesIO(value))
    return out.getvalue()


def tarball(entries):
    return archive(("package/" + name, data) for name, data in entries.items())


def sri(raw):
    return "sha512-" + b64encode(sha512(raw).digest()).decode()


def pin(name, raw, monkeypatch):
    path, _, _, ver, license = inv.SOURCES[name]
    monkeypatch.setitem(inv.SOURCES, name, (path, inv.digest(raw), sri(raw), ver, license))


def write(root, tree):
    for name, value in tree.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)


@pytest.fixture
def material(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    candidate, web, bundle = root / "candidate", root / "web", root / "transfer.zip"
    raw = {"index.js": b"upstream", "package.json": b'{"name":"semver","license":"ISC"}', "LICENSE": b"ISC\r\n"}
    new = dict(raw, **{"index.js": b"derived", "package.json": b'{"name":"semver","license":"ISC"}\n'})
    monkeypatch.setattr(inv.rebuild, "ORIGINAL", inv.rebuild.hashes(raw))
    monkeypatch.setattr(inv.rebuild, "UPDATED", inv.rebuild.hashes(new))
    write(candidate / "semver", new)
    lock = b"test-lock"
    monkeypatch.setattr(inv, "LOCK", inv.digest(lock))
    write(web, {"package-lock.json": lock})
    next_files = {
        "package.json": b'{"name":"next","version":"16.4.6","license":"MIT"}',
        "license.md": b"MIT\n",
        "dist/bin/next": b"never executed",
        **{"dist/compiled/semver/" + key: value for key, value in raw.items()},
    }
    monkeypatch.setattr(inv.rebuild, "NEXT_MANIFEST", inv.digest(next_files["package.json"]))
    (candidate / "provenance.json").write_bytes(inv.rebuild.receipt())
    independent = {"index.js": b"standalone", "LICENSE": b"ISC\r\n",
                   "package.json": b'{"name":"semver","version":"7.8.6","license":"ISC"}'}
    write(web / "node_modules/next", next_files)
    write(web / "node_modules" / inv.EMBEDDED, new)
    write(web / "node_modules/semver", independent)
    packages = {}
    for name, tree in [("next", next_files), ("semver", independent)]:
        blob = tarball(tree)
        pin(name, blob, monkeypatch)
        packages[inv.SOURCES[name][0]] = blob
    manifest = dict(release="R10.49.18-standard", target="macos-arm64", production_approved=False,
                    schema="autograde.python.offline-dependencies.v1",
                    files={path: "sha512:" + sha512(blob).hexdigest() for path, blob in packages.items()})
    with ZipFile(bundle, "w") as z:
        for name, blob in packages.items():
            inv.offline.write_member(z, name, blob)
        inv.offline.write_member(z, "dependencies.json", inv.encode(manifest))
    monkeypatch.setitem(inv.PACKS, "R10.49.18-standard/macos-arm64", inv.digest(bundle.read_bytes()))
    vendor = "Autograde-Institution-Python/source/"
    req = b"synthetic"
    monkeypatch.setitem(inv.offline.LOCK_PINS, "server-requirements.txt", inv.digest(req))
    kit = root / "kit.tar.gz"
    kit_files = {
        vendor + "release/server-requirements.txt": req,
        vendor + "web/package-lock.json": lock,
        vendor + "scripts/next_semver_rebuild.py": Path(inv.rebuild.__file__).read_bytes(),
        vendor + "scripts/deploy/web_vendor/provenance.json": inv.rebuild.receipt(),
        **{vendor + "scripts/deploy/web_vendor/semver/" + k: v for k, v in new.items()},
    }
    kit.write_bytes(archive(kit_files.items()))
    monkeypatch.setitem(inv.offline.WEB_RELEASES, "R10.49.19-standard",
                        SimpleNamespace(kit=inv.digest(kit.read_bytes())))
    return SimpleNamespace(root=root, bundle=bundle, candidate=candidate, web=web, kit=kit, kit_files=kit_files,
                           args=["--candidate", str(candidate), "--kit", str(kit), "--offline", str(bundle)])


def test_same_receipt_before_and_after_installation_distinguishes_input_and_derivative(material):
    m = material
    data = inv.build(m.bundle, m.candidate, kit=m.kit)
    assert inv.build(m.bundle, m.candidate, web=m.web, kit=m.kit) == data
    with ZipFile(BytesIO(data)) as z:
        files = {name: z.read(name) for name in z.namelist()}
    sums = files.pop("SHA256SUMS")
    assert sums == inv.checksums(files)
    assert len([k for k in files if k.startswith("notices/")]) == 2
    assert files["provenance.json"] == inv.rebuild.receipt()
    changes = json.loads(files["changes.json"])
    assert set(changes["files"]) == {inv.EMBEDDED + "/" + name for name in ("index.js", "package.json")}
    assert files[changes["notices"][inv.EMBEDDED + "/LICENSE"]] == b"ISC\r\n"
    assert files[changes["notices"]["next/license.md"]] == b"MIT\n"
    assert str(m.root).encode() not in data
    previous_refs = set()
    for source, key, nested in [(True, "upstream", "7.3.2"), (False, "software", "7.8.6")]:
        report_raw = files["upstream.json" if source else "report.json"]
        report = json.loads(report_raw)
        assert report["release"] == "R10.49.19-standard"
        assert report["dependency_baseline"] == "R10.49.18-standard"
        assert not any(report[k] for k in ("signed", "production_approved", "license_review_complete", "full_sbom"))
        cdx = json.loads(files[key + ".cdx.json"])
        assert cdx["bomFormat"] == "CycloneDX" and cdx["specVersion"] == "1.6"
        assert cdx["compositions"] == [{"aggregate": "incomplete"}]
        assert {p["name"]: p["value"] for p in cdx["metadata"]["properties"]}[
            "autograde:report-sha256"] == inv.digest(report_raw)
        nxt, separate, embedded = cdx["components"]
        refs = {c["bom-ref"] for c in cdx["components"]}
        assert len(refs) == 3 and not refs.intersection(previous_refs)
        previous_refs = refs
        assert separate["purl"] == "pkg:npm/semver@7.8.6"
        assert embedded["version"] == nested and "purl" not in embedded
        assert all("hashes" not in part for part in cdx["components"])
        if source:
            assert nxt["purl"] == "pkg:npm/next@16.4.6"
        else:
            assert "purl" not in nxt and nxt["modified"] is True
            assert nxt["pedigree"]["ancestors"][0]["purl"] == "pkg:npm/next@16.4.6"


@pytest.mark.parametrize("file", ["semver/LICENSE", "semver/index.js", "semver/package.json", "provenance.json"])
def test_bad_candidate_fails_without_writing_a_supplement(material, file):
    m = material
    (m.candidate / file).write_bytes(b"replacement")
    with pytest.raises(SystemExit):
        inv.main(m.args + ["--output", str(m.root / "new.zip")])
    assert not (m.root / "new.zip").exists()


@pytest.mark.parametrize("file", ["package-lock.json", "node_modules/next/dist/bin/next",
                                  "node_modules/next/dist/compiled/semver/index.js",
                                  "node_modules/semver/index.js", "node_modules/next/new.js"])
def test_detects_stale_or_additional_installed_code(material, file):
    m = material
    (m.web / file).write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        inv.build(m.bundle, m.candidate, web=m.web)


@pytest.mark.parametrize("change", ["missing", "softlink", "hardlink", "linked_folder"])
def test_does_not_follow_package_links(material, change):
    m = material
    path = m.web / "node_modules/semver/index.js"
    if change == "linked_folder":
        path = path.parent
    dest = path.rename(m.root / "outside")
    if change in ("softlink", "linked_folder"):
        path.symlink_to(dest)
    elif change == "hardlink":
        os.link(dest, path)
    with pytest.raises(ValueError):
        inv.build(m.bundle, m.candidate, web=m.web)


@pytest.mark.parametrize("mutation", ["web/package-lock.json", "scripts/deploy/web_vendor/semver/index.js",
                                      "scripts/next_semver_rebuild.py", "release/server-requirements.txt",
                                      "scripts/deploy/web_vendor/extra"])
def test_kit_sha_alone_cannot_approve_other_content(material, mutation):
    m = material
    m.kit_files["Autograde-Institution-Python/source/" + mutation] = b"different"
    data = archive(m.kit_files.items())
    m.kit.write_bytes(data)
    with pytest.raises(ValueError):
        inv.build(m.bundle, m.candidate, kit=m.kit, kit_pin=inv.digest(data))


@pytest.mark.parametrize("name", ["../escape", "dir//file", "/abs", "dir\\file", "package.json"])
def test_invalid_tar_entry_names_rejected(name, monkeypatch):
    if name == "package.json":
        data = archive([("package/package.json", b"{}"), ("package/package.json", b"{}")])
    else:
        data = tarball({name: b"x"})
    pin("next", data, monkeypatch)
    with pytest.raises(ValueError, match="npm"):
        inv._inspect("next", data, {}, {})


def test_rejects_untrusted_pins_or_mismatched_edition(material, monkeypatch):
    m = material
    with pytest.raises(ValueError, match="지문"):
        inv.build(m.bundle, m.candidate, pin="0" * 64)
    with pytest.raises(ValueError, match="지문"):
        inv.build(m.bundle, m.candidate, kit=m.kit, kit_pin="0" * 64)
    monkeypatch.delitem(inv.offline.WEB_RELEASES, "R10.49.19-standard")
    monkeypatch.setitem(inv.offline.WEB_RELEASES, "R10.49.19-google",
                        SimpleNamespace(kit=inv.digest(m.kit.read_bytes())))
    with pytest.raises(ValueError, match="판"):
        inv.build(m.bundle, m.candidate, kit=m.kit)


def test_check_recomputes_from_inputs_no_overwrite_no_target_under_inputs(material, capsys):
    m = material
    path = m.root / "new.zip"
    inv.main(m.args + ["--output", str(path)])
    assert json.loads(capsys.readouterr().out)["installed_tree_checked"] is False
    inv.main(m.args + ["--web", str(m.web), "--check", str(path)])
    assert json.loads(capsys.readouterr().out)["installed_tree_checked"] is True
    original = path.read_bytes()
    for target in [m.web / "oops", m.candidate / "oops", path]:
        with pytest.raises(SystemExit):
            inv.main(m.args + ["--web", str(m.web), "--output", str(target)])
    assert path.read_bytes() == original
    path.write_bytes(b"changed")
    with pytest.raises(SystemExit):
        inv.main(m.args + ["--check", str(path)])
    assert path.read_bytes() == b"changed"
