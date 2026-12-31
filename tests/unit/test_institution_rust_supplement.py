"""The supplemental audit is reproducible without registry access or a build toolchain."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_rust_supplement as supplement
finally:
    sys.path.pop(0)


def fixture(tmp_path, monkeypatch, *, inherit=True, symlink=False):
    """Use the same parser, checksums, Git object names and output writer as real replay."""
    name = "sample" if inherit else "swc_sourcemap"
    version = "10.0.2"
    key = f"{name}-{version}"
    repo = "facebook/react" if inherit else "swc-project/swc"
    root = ("compiler/" if inherit else "") + f"crates/{name}"
    recorded, compared = "1" * 40, "2" * 40
    license_id = "MIT" if inherit else "BSD-3-Clause"
    package = f'[package]\nname="{name}"\nrepository="https://github.com/{repo}"\n'
    manifest = (package + f'version="{version}"\nlicense="{license_id}"').encode()
    original = (package + "version.workspace=true\nlicense.workspace=true").encode() if inherit else manifest
    source = b"one source file"
    metadata = json.dumps(dict(git={"sha1": recorded}, path_in_vcs=root)).encode()
    files = {"Cargo.toml": manifest, "Cargo.toml.orig": original, "Cargo.lock": b"generated",
             ".cargo_vcs_info.json": metadata, "src/code.rs": source}
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path, data in files.items():
            entry = tarfile.TarInfo(f"{key}/{path}")
            if symlink and path.endswith(".rs"):
                entry.type = tarfile.SYMTYPE
                entry.linkname = "../link"
                data = b""
            entry.size = len(data)
            tar.addfile(entry, BytesIO(data))
    raw = buffer.getvalue()
    pin = dict(name=name, version=version, checksum=supplement.base._digest(raw))
    row, _ = supplement.base._parse(pin, raw)
    row["vcs"].update(manifest_url="https://example.org/test", manifest_matches=False, reference_origins={})
    cache = tmp_path.resolve()
    (cache / "crates").mkdir()
    (cache / "crates" / f"{key}.crate").write_bytes(raw)
    text = b"fixture only"
    workspace = b'[workspace]\nmembers=["crates/*"]\n[workspace.package]\nversion="1.0.0"\nlicense="MIT"'
    workspace_path = "compiler/Cargo.toml"
    (cache / "workspaces").mkdir()
    (cache / "workspaces" / f"{compared}-LICENSE").write_bytes(text)
    (cache / "workspaces" / f"{compared}-compiler-Cargo.toml").write_bytes(workspace)
    blob = supplement._blob
    tree = {root + "/Cargo.toml": blob(original), root + "/src/code.rs": blob(source),
            "LICENSE": blob(text), workspace_path: blob(workspace)}
    trees = {recorded: {**tree, root + "/Cargo.toml": blob(manifest)}, compared: tree}
    monkeypatch.setattr(supplement, "_tree", lambda _repo, commit, *_paths: trees[commit])
    monkeypatch.setattr(supplement, "COMMITS", {recorded: compared})
    monkeypatch.setattr(supplement, "REPOS", {repo: ("local", workspace_path, supplement.base._digest(text))})
    return cache, {key: row}, trees


def test_separates_source_match_and_version_mismatch(tmp_path, monkeypatch):
    cache, rows, _ = fixture(tmp_path, monkeypatch)
    raw, texts = supplement.audit(rows, cache)
    row = next(iter(json.loads(raw)["rows"].values()))
    assert row["kind"] == "workspace-version-differs"
    assert row["comparison_version"] == "1.0.0" and row["recorded_rust_and_license_match"]
    assert row["recorded_commit"] != row["comparison_commit"]
    assert set(row["compared_blobs"]) == {"Cargo.toml", "src/code.rs"}
    assert row["rust_files"] == 1 and len(texts) == 1
    assert next(iter(rows.values()))["references"] == []
    assert b"one source file" not in raw
    assert len(supplement.inputs(rows)["git"]["local"]["commits"]) == 2


@pytest.mark.parametrize("which", ["recorded", "comparison", "workspace", "license"])
def test_different_git_blob_blocks_report(tmp_path, monkeypatch, which):
    cache, rows, trees = fixture(tmp_path, monkeypatch)
    commit = ("1" if which == "recorded" else "2") * 40
    path = {"workspace": "compiler/Cargo.toml", "license": "LICENSE"}.get(which, "compiler/crates/sample/src/code.rs")
    trees[commit][path] = "3" * 40
    with pytest.raises(ValueError, match="mismatch"):
        supplement.audit(rows, cache)


def test_explicit_license_does_not_inherit_unrelated_root(tmp_path, monkeypatch):
    cache, rows, _ = fixture(tmp_path, monkeypatch, inherit=False)
    raw, texts = supplement.audit(rows, cache)
    row = next(iter(json.loads(raw)["rows"].values()))
    assert row["kind"] == "unresolved" and row["reason"] == "explicit-other-license"
    assert not texts and not row["references"]


def test_rejects_link_and_changed_crate(tmp_path, monkeypatch):
    cache, rows, _ = fixture(tmp_path, monkeypatch, symlink=True)
    with pytest.raises(ValueError, match="non-regular source"):
        supplement.audit(rows, cache)
    next((cache / "crates").iterdir()).write_bytes(b"wrong package")
    with pytest.raises(ValueError, match="해시"):
        supplement.audit(rows, cache)


def test_publish_verify_and_tamper_protection(tmp_path, monkeypatch):
    cache, rows, _ = fixture(tmp_path, monkeypatch)
    raw, texts = supplement.audit(rows, cache)
    with pytest.raises(ValueError, match="pinned"):
        supplement._bundle(raw, texts)
    monkeypatch.setattr(supplement, "REPORT", supplement.base._digest(raw))
    archive = supplement._bundle(raw, texts)
    assert archive == supplement._bundle(raw, texts)
    with ZipFile(BytesIO(archive)) as z:
        assert z.testzip() is None and z.read("review.json") == raw
        for line in z.read("SHA256SUMS").decode().splitlines():
            pin, key = line.split("  ")
            assert supplement.base._digest(z.read(key)) == pin
    target = cache / "new.zip"
    supplement._publish(target, archive)
    with pytest.raises(FileExistsError):
        supplement._publish(target, b"do not replace")
    monkeypatch.setattr(supplement, "ZIP_SHA256", supplement.base._digest(archive))
    monkeypatch.setattr(supplement, "read_review", lambda _review: rows)
    assert supplement.verify(cache, target) == json.loads(raw)
    target.write_bytes(archive + b"tamper")
    with pytest.raises(ValueError, match="해시"):
        supplement.verify(cache, target)
