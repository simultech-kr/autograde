"""Rust evidence must match bytes and paths, independently of a manifest's license field."""
from hashlib import sha256
from io import BytesIO
import json
import sys
import tarfile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School delivery uses POSIX publication helpers.", allow_module_level=True)

from scripts.school_review import swc


REGISTRY = b"registry/src/index.crates.io-1949cf8c6b5b557f/"
CHECKOUT = b"\0".join(swc.GIT_PREFIX + name.encode() for name in swc.GIT_FILES)
CRATE = REGISTRY + b"example-lib-1.0.0-rc.1/src/lib.rs\0"
STUB = CRATE * 2 + CHECKOUT


def test_distinguish_embedded_source_counts_and_versions():
    refs = swc._references(STUB + b"\0" + REGISTRY + b"example-lib-1.0.0/src/lib.rs")
    assert refs["ids"] == ["example-lib-1.0.0", "example-lib-1.0.0-rc.1"]
    assert refs["occurrences"] == 3
    assert refs["git_files"] == sorted(swc.GIT_FILES)


@pytest.mark.parametrize("sample", [
    CHECKOUT, CRATE, STUB.replace(b"07688e8", b"1234567", 1), STUB + b"git/checkouts/other",
    STUB.replace(b"src/swc.rs", b"src/lib.rs"), STUB + b"registry/src/custom/third-party",
])
def test_unreviewed_git_or_registry_paths_fail(sample):
    with pytest.raises(ValueError):
        swc._references(sample)


def _tgz(files):
    output = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=output) as tar:
        for name, data in files:
            member = tarfile.TarInfo("package/" + name)
            if data is None:
                member.type = tarfile.SYMTYPE
                member.linkname = "other"
            else:
                member.size = len(data)
            tar.addfile(member, BytesIO(data or b""))
    return output.getvalue()


@pytest.mark.parametrize("mutation", ["valid", "new-notice", "repeated", "link", "binary", "manifest", "missing"])
def test_recheck_native_archive_structure_and_pins(monkeypatch, mutation):
    key = "ubuntu-arm64"
    suffix = swc.BUILDS[key][0]
    package = dict(name="@next/swc-" + suffix, version="16.4.6", sha256="a"*64)
    node = "next-swc." + suffix + ".node"
    manifest = dict(package, main=node, license="MIT")
    monkeypatch.setitem(swc.BUILDS, key, (suffix, sha256(STUB).hexdigest()))
    if mutation == "manifest":
        manifest["version"] = "16.4.7"
    files = [("package.json", json.dumps(manifest).encode()), ("README.md", b"title"), (node, STUB)]
    if mutation == "repeated":
        files.append(files[-1])
    elif mutation == "new-notice":
        files.append(("LICENSE", b"new upstream text"))
    elif mutation == "link":
        files[-1] = (node, None)
    elif mutation == "binary":
        files[-1] = (node, STUB + b"!")
    elif mutation == "missing":
        files.pop()
    if mutation == "valid":
        record = swc._inspect(key, _tgz(files), package)
        assert record["binary_sha256"] == sha256(STUB).hexdigest()
        assert record["occurrences"] == 2
    else:
        with pytest.raises(ValueError):
            swc._inspect(key, _tgz(files), package)


@pytest.fixture
def inputs(tmp_path):
    key = "library-1.2.3"
    data = "Original notice\r\n원본\r\n".encode()
    pin = sha256(data).hexdigest()
    doc = "notices/" + pin + ".txt"
    path = tmp_path.resolve() / doc
    path.parent.mkdir()
    path.write_bytes(data)
    row = dict(name="library", version="1.2.3", license="MIT", status="verified",
               url=f"https://static.crates.io/crates/library/{key}.crate",
               checksum="b" * 64, files=[doc], origins={"LICENSE": doc})
    lock = dict(source="registry+https://github.com/rust-lang/crates.io-index", checksum=row["checksum"])
    return path, data, pin, dict(folder=tmp_path.resolve(), key=key, row=row, lock=lock, supplement=None, texts={})


@pytest.mark.parametrize("mutation", ["valid", "changed", "lock", "origin", "version", "foreign", "wrong-source"])
def test_license_files_bound_to_crate_and_cargo_lock(inputs, mutation):
    path, data, pin, params = inputs
    if mutation == "valid":
        item = swc._record(**params)
        assert item["notices"] == {"LICENSE": pin}
        assert item["status"] == "crate" and params["texts"] == {pin: data}
        return
    if mutation == "changed":
        path.write_bytes(data.rstrip())
    elif mutation == "lock":
        params["lock"]["checksum"] = "c"*64
    elif mutation == "origin":
        params["row"]["url"] = "https://example.invalid/fake"
    elif mutation == "version":
        params["row"]["version"] = "1.2.4"
    elif mutation == "foreign":
        params["row"]["files"] = ["../other.txt"]
        params["row"]["origins"]["LICENSE"] = "../other.txt"
    else:
        params["lock"]["source"] = "git+https://example.invalid/repo"
    with pytest.raises(ValueError):
        swc._record(**params)


def test_keep_repository_and_missing_notices_separate(inputs):
    path, data, pin, params = inputs
    row = params["row"]
    row.update(status="missing-text", files=[], origins={})
    ref = "https://raw.githubusercontent.com/test/project/version/LICENSE"
    params["supplement"] = dict(crate_sha256=row["checksum"], crate_url=row["url"], license=row["license"],
                                kind="unresolved", references={})
    missing = swc._record(**params)
    assert missing["status"] == "unresolved" and missing["notices"] == {}
    params["supplement"].update(kind="workspace-version-differs", references={ref: "references/" + path.name})
    destination = params["folder"] / "references" / path.name
    destination.parent.mkdir()
    destination.write_bytes(data)
    evidence = swc._record(**params)
    assert evidence["status"] == "repository" and evidence["notices"] == {ref: pin}
    assert evidence["source_kind"] == "workspace-version-differs"


def test_git_revision_and_exact_notice():
    texts = {}
    result = swc._git({"mdxjs-1.0.4": {"source": swc.GIT_SOURCE}}, texts)
    assert result["status"] == "git" and result["commit"] == swc.GIT_COMMIT
    assert set(result["notices"].values()) == {swc.GIT_NOTICE}
    assert sha256(texts[swc.GIT_NOTICE]).hexdigest() == swc.GIT_NOTICE
    with pytest.raises(ValueError):
        swc._git({"mdxjs-1.0.4": {"source": swc.GIT_SOURCE[:-1] + "0"}}, texts)
    with pytest.raises(ValueError):
        swc.verify_git_source(b"different-commit")


def test_reject_other_inventory_before_reading_media(tmp_path):
    with pytest.raises(ValueError):
        swc.collect(tmp_path.resolve(), {"release": swc.school.VERSION, "profiles": {}})
