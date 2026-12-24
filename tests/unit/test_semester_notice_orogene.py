"""Rehearse Orogene provenance checks without a network, source repository or installation."""
from copy import deepcopy
from hashlib import sha1, sha256
from io import BytesIO
import json
from pathlib import Path
import tarfile

import pytest


def _json(data):
    return json.dumps(data).encode()


def _archive(v, public, issue):
    members = {
        ".cargo_vcs_info.json": _json(dict(git=dict(sha1="bad" if issue == "vcs" else v.COMMIT), path_in_vcs=v.SUBDIR)),
        "Cargo.toml.orig": public["Cargo.toml"],
        "Cargo.toml": public["Cargo.toml"].replace(b"Apache-2.0", b"MIT") if issue == "declaration"
                      else public["Cargo.toml"],
        "README.md": b"altered" if issue == "readme" else public["README.md"],
        "src/example.rs": b"synthetic private source",
    }
    if issue == "path":
        members["../other"] = b"unrelated"
    output = BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as bundle:
        for name, raw in members.items():
            info = tarfile.TarInfo(v.CRATE.removesuffix(".crate") + "/" + name)
            if issue == "link" and name == "README.md":
                info.type, info.linkname = tarfile.SYMTYPE, "other"
                bundle.addfile(info)
            else:
                info.size = len(raw)
                bundle.addfile(info, BytesIO(raw))
    return output.getvalue()


def _fixture(v, monkeypatch, issue=""):
    public = {
        "Cargo.toml": b'[package]\nname = "node-maintainer"\nversion = "0.3.23"\nlicense = "Apache-2.0"\n',
        "README.md": b"matching readme",
        "LICENSE": b"Apache License, Version 2.0; The ISC License; npm, Inc.",
        "Apache-2.0.txt": b"Version 2.0, January 2004",
        v.TAG: _json(dict(ref="refs/tags/" + v.TAG, object=dict(type="tag", sha=v.TAG_ID))),
        "tag.json": _json(dict(sha=v.TAG_ID, tag=v.TAG, tagger=dict(email="example@example.invalid"),
                               object=dict(sha="other" if issue == "tag" else v.COMMIT, type="commit"))),
    }
    entries = []
    for name in ("Cargo.toml", "README.md", "LICENSE"):
        raw = public[name]
        path = name if name == "LICENSE" else v.SUBDIR + "/" + name
        digest = sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        entries.append(dict(type="blob", path=path, sha="wrong" if issue == "blob" else digest, size=len(raw)))
    if issue == "notice":
        entries.append(dict(type="blob", path="other/NOTICE.md"))
    public["tree.json"] = _json(dict(sha=v.COMMIT, truncated=issue == "partial", tree=entries))
    public[v.CRATE] = _archive(v, public, issue)
    assert public.keys() == v.PINS.keys() == v.SOURCES.keys() - {"index"}
    for key, raw in public.items():
        monkeypatch.setitem(v.PINS, key, sha256(raw).hexdigest())
    public["index"] = _json(dict(name="node-maintainer", vers=v.VERSION, yanked=issue == "yanked",
                                 cksum="other" if issue == "checksum" else v.PINS[v.CRATE]))
    ide = {
        v.IDE + "README.md": b"wrong" if issue == "ide_readme" else public["README.md"],
        v.IDE + "node_maintainer_bg.wasm": b"\0asm\1\0\0\0data",
        v.IDE + "package.json": _json(dict(name="node-maintainer", version=v.VERSION, license="Apache-2.0")),
    }
    row = dict(name="node-maintainer@" + v.VERSION, location=v.IDE + "package.json",
               evidence=[dict(path=key, source="ide", sha256=sha256(raw).hexdigest()) for key, raw in ide.items()])
    return row, ide, public


@pytest.fixture
def module(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import semester_notice_orogene
    return semester_notice_orogene


def test_compact_witness_excludes_personal_data_and_unrelated_registry_versions(module, monkeypatch):
    v = module
    row, ide, public = _fixture(v, monkeypatch)
    before, files = deepcopy(row), {}
    result = v.enrich(row, ide.__getitem__, public.__getitem__, files)
    assert row == before and result is not row
    assert set(files) == {"evidence/orogene.json", "evidence/orogene-LICENSE.txt", "evidence/Apache-2.0.txt"}
    assert files["evidence/orogene-LICENSE.txt"] == public["LICENSE"]
    assert files["evidence/Apache-2.0.txt"] == public["Apache-2.0.txt"]
    meta = json.loads(files["evidence/orogene.json"])
    assert meta["readme_matches"] and meta["cargo_toml_orig_matches"] and meta["notice_paths"] == []
    assert not meta["wasm_origin_verified"] and not meta["redistribution_review_complete"]
    assert "npm ISC" in result["finding"] and "NOTICE" in result["finding"] and "WASM" in result["action"]
    assert b"example.invalid" not in b"".join(files.values()) and b"private source" not in b"".join(files.values())
    assert result["evidence"] == row["evidence"] + [
        dict(path=k, source="supplement", sha256=sha256(raw).hexdigest()) for k, raw in files.items()]
    public["index"] += b'\n{"name":"node-maintainer","vers":"1.0.0","other":"future entry"}\n'
    repeated = {}
    assert result == v.enrich(row, ide.__getitem__, public.__getitem__, repeated)
    assert files == repeated


@pytest.mark.parametrize("issue", ["vcs", "tag", "blob", "partial", "notice", "readme", "declaration", "link",
                                   "path", "checksum", "yanked", "duplicate", "wrong_manifest", "wasm",
                                   "ide_readme", "row", "collision"])
def test_inconsistent_artifacts_cannot_publish_partial_evidence(module, monkeypatch, issue):
    v = module
    row, ide, public = _fixture(v, monkeypatch, issue)
    files = {"existing": b"keep"}
    if issue == "duplicate":
        public["index"] += b"\n" + public["index"]
    if issue == "row":
        row["location"] = "../private"
    if issue == "wasm":
        ide[v.IDE + "node_maintainer_bg.wasm"] += b"changed"
    if issue == "wrong_manifest":
        del ide[v.IDE + "package.json"]
    if issue == "collision":
        files["evidence/orogene-LICENSE.txt"] = b"keep"
    before = deepcopy(files)
    with pytest.raises(ValueError):
        v.enrich(row, ide.__getitem__, public.__getitem__, files)
    assert files == before


def test_every_immutable_input_pinned_before_parsing(module, monkeypatch):
    row, ide, public = _fixture(module, monkeypatch)
    for name in module.PINS:
        changed = {**public, name: public[name] + b" "}
        with pytest.raises(ValueError, match="SHA-256"):
            module.enrich(row, ide.__getitem__, changed.__getitem__, {})
