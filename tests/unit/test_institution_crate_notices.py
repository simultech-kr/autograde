"""No registry access or build step is needed to test crate evidence."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_crate_notices as crates
finally:
    sys.path.pop(0)


MANIFEST = b'[package]\nname="fixture"\nversion="1.0.0"\nlicense="MIT"\nrepository="https://github.com/facebook/react"'
VCS = json.dumps({"git": {"sha1": "a" * 40, "dirty": True}, "path_in_vcs": "compiler/crates/example"}).encode()


def package(items, manifest=MANIFEST):
    out = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=out) as archive:
        for name, data in [("Cargo.toml", manifest), *items]:
            member = tarfile.TarInfo("fixture-1.0.0/" + name)
            if data is None:
                member.type = tarfile.SYMTYPE
                member.linkname = "../other"
            else:
                member.size = len(data)
            archive.addfile(member, BytesIO(data) if data is not None else None)
    payload = out.getvalue()
    return dict(name="fixture", version="1.0.0", checksum=crates._digest(payload)), payload


def test_pinned_package_reads_text_only_and_deduplicates_without_merging_origins():
    notice = b"fixture notice\n"
    pin, payload = package([("LICENSE", notice), ("vendor/LICENSE-MIT", notice),
                            ("src/lib.rs", b"never include this"), ("NOTICE.txt", b"different")])
    entry, blobs = crates._parse(pin, payload)
    assert entry["status"] == "verified"
    assert entry["license"] == "MIT" and entry["references"] == []
    assert entry["origins"]["vendor/LICENSE-MIT"] == entry["origins"]["LICENSE"]
    assert len(entry["origins"]) == 3 and sorted(blobs) == entry["files"]
    assert set(blobs.values()) == {notice, b"different"}
    assert "src/lib.rs" not in entry["origins"]


@pytest.mark.parametrize("items", [
    [("LICENSE", b"x"), ("LICENSE", b"x")], [("LICENSE", None)],
    [("../NOTICE", b"unsafe")], [("COPYING", b"bad\0file")], [("license.md", b"a" * (crates.MIB + 1))]
])
def test_malformed_links_binary_text_duplicates_and_size_are_rejected(items):
    with pytest.raises(ValueError):
        crates._parse(*package(items))


def test_rejects_bad_hash_before_decompression_and_bad_manifest():
    pin, _ = package([])
    with pytest.raises(ValueError, match="체크섬"):
        crates._parse(pin, b"not a gzip file")
    with pytest.raises(ValueError, match="Cargo.toml"):
        crates._parse(*package([], MANIFEST.replace(b"fixture", b"any")))


@pytest.mark.parametrize("match", [True, False])
def test_repository_text_is_distinct_and_requires_exact_manifest(match, monkeypatch):
    row, files = crates._parse(*package([(".cargo_vcs_info.json", VCS), ("Cargo.toml.orig", MANIFEST)]))
    urls = []

    def lookup(url, context):
        urls.append(url)
        if url.endswith("Cargo.toml"):
            return MANIFEST if match else b"other"
        return b"root only"

    monkeypatch.setattr(crates, "_public", lookup)
    crates._references(row, files, None)
    assert row["status"] == "missing-text" and not row["files"]
    assert row["vcs"]["dirty"] is True and row["vcs"]["manifest_matches"] is match
    assert "a" * 40 + "/compiler/crates/example/Cargo.toml" in urls[0]
    assert bool(row["references"]) is match
    assert len(urls) == (2 if match else 1)
    if match:
        assert files[row["references"][0]] == b"root only"


def test_only_pinned_offline_inputs_allowed_and_tamper_fails(tmp_path, monkeypatch):
    pin, payload = package([("COPYRIGHT", b"original")])
    pins = {"fixture-1.0.0": pin}
    monkeypatch.setattr(crates, "LOCK", crates._digest(crates._canonical(pins)))
    monkeypatch.setattr(crates, "_fetch", lambda *args: payload)
    dest = tmp_path.resolve() / "inputs"
    result = crates._save(pins, dest)
    assert result["matches_review"] is False and result["counts"] == {"verified": 1}
    monkeypatch.setattr(crates, "RECEIPT", result["receipt_sha256"])
    monkeypatch.setattr(crates, "_fetch", lambda *args: pytest.fail("offline verification fetched data"))
    rows, files = crates.collect(pins, dest)
    assert len(rows) == len(files) == 1
    with pytest.raises(ValueError, match="SWC"):
        crates.collect({}, dest)
    with pytest.raises(ValueError, match="새 폴더"):
        crates._save(pins, dest)
    file = dest / next(iter(files))
    file.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="원본 해시"):
        crates.collect(pins, dest)
    file.write_bytes(b"original")
    (dest / "index.json").write_text("{}")
    with pytest.raises(ValueError, match="원본 해시"):
        crates.collect(pins, dest)


def test_unavailable_upstream_is_a_gap_not_a_success(monkeypatch):
    pin, _ = package([])
    monkeypatch.setattr(crates.time, "sleep", lambda _: None)

    def offline(*args):
        raise OSError

    monkeypatch.setattr(crates, "_fetch", offline)
    entry, files = crates._download(pin, None)
    assert entry["status"] == "unavailable" and entry["license"] == ""
    assert not files and not entry["files"] and not entry["references"]


def test_request_rejects_redirects_and_oversize_responses_before_reading(monkeypatch):
    with pytest.raises(ValueError, match="경로"):
        crates._NoRedirect().redirect_request(None)

    class Big:
        status = 200

        def geturl(self):
            return "https://static.crates.io/crates/fixture/fixture-1.0.0.crate"

        def open(self, url, timeout):
            return self

        def getheader(self, name):
            return str(8 * crates.MIB + 1)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    obj = Big()
    monkeypatch.setattr(crates, "build_opener", lambda *args: obj)
    with pytest.raises(crates._TooLarge):
        crates._fetch(obj.geturl(), None)
