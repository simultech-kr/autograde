"""A source match must be exact, bounded, and kept separate from release approval."""
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
import ssl
import tarfile

import pytest

from scripts import portal_review_evidence_4929 as app


def _tar(names):
    out = BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for name, data in names:
            entry = tarfile.TarInfo(name)
            if data is None:
                entry.type = tarfile.SYMTYPE
                entry.linkname = "other"
            else:
                entry.size = len(data)
            archive.addfile(entry, BytesIO(data or b""))
    return out.getvalue()


@pytest.fixture
def copies(monkeypatch):
    donor = {path: path.encode() for path in app.PAIRS.values()}
    donor["Makefile"] = b"COMPONENT_VERSION := 1.0.0"
    embedded = {app.PREFIX + target: donor[name] for target, name in app.PAIRS.items()}
    monkeypatch.setattr(app, "COPYING", app.digest(donor["COPYING"]))
    return embedded, donor


def test_all_copied_files_but_only_four_build_inputs(copies):
    rows = app._compare(*copies)
    assert len(rows) == 9
    assert {row["upstream"] for row in rows if row["build_input"]} == {
        "include/nsgif.h", "src/gif.c", "src/lzw.c", "src/lzw.h"}
    assert all(row["sha256"] == app.digest(row["upstream"].encode()) for row in rows)


@pytest.mark.parametrize("name", [*app.PAIRS.values(), "Makefile"])
def test_byte_change_anywhere_blocks_comparison(copies, name):
    embedded, donor = copies
    donor[name] += b" "
    with pytest.raises(ValueError):
        app._compare(embedded, donor)


@pytest.mark.parametrize("rows", [
    [("doc", b"copy")],
    [("src/doc", b"copy"), ("src/doc", b"copy")],
    [("src/doc", None)],
    [("src/doc", b"")],
    [("src/doc", b"x" * (app.MIB + 1))],
])
def test_archive_refuses_missing_duplicate_link_empty_or_large_source(rows):
    with pytest.raises(ValueError):
        app._read_files(_tar(rows), "src/", {"doc"})


def test_native_marker_is_not_a_version(monkeypatch):
    payload = b"npm"
    meta = dict(name="example", version="1.3.4")
    files = {"package.json": json.dumps(meta).encode(),
             "binary": b"Unexpected end of GIF source data VipsForeignLoadNsgif"}
    lock = dict(version=meta["version"], integrity="sha512-" + b64encode(sha512(payload).digest()).decode())
    monkeypatch.setattr(app.node, "_tar", lambda data: files)
    monkeypatch.setattr(app.node, "_vips", lambda *args: dict(
        native="binary", native_sha256="test", evidence="test", readme_sha256="test", versions_sha256="test"))

    def check(raw):
        return app._package(raw, meta["name"], lock, b"props", "ubuntu-amd64")

    result = check(payload)
    assert result["nsgif_version_in_package"] is None and result["gif_marker_count"] == 2
    with pytest.raises(ValueError, match="npm"):
        check(b"mismatch")
    files["binary"] = b""
    with pytest.raises(ValueError, match="GIF"):
        check(payload)


def test_each_fixed_download_is_pinned_and_verified_before_publish(monkeypatch):
    class Reply(BytesIO):
        def geturl(self):
            return "https://example.org/source"

    def fake(url, *, context, timeout):
        assert url.startswith("https://") and context.check_hostname
        assert context.verify_mode == ssl.CERT_REQUIRED
        return Reply(b"mismatched")

    monkeypatch.setattr(app, "urlopen", fake)
    with pytest.raises(ValueError, match="원본"):
        app.fetch()


def test_edition_mismatch_stops_before_opening_dependency(tmp_path):
    servers = tmp_path.resolve()
    (servers / "standard.tar.gz").write_bytes(b"wrong edition")
    with pytest.raises(ValueError, match="동일판"):
        app._installations(servers, servers, b"props")


def test_inspection_is_offline_reproducible_and_not_an_approval(tmp_path, monkeypatch):
    def network(*args, **kwargs):
        pytest.fail("inspection must never fetch sources")

    monkeypatch.setattr(app, "urlopen", network)
    monkeypatch.setattr(app, "_inspect_sources", lambda inputs: {"comparison_release": "1.0.0"})
    monkeypatch.setattr(app, "_installations", lambda *args: {})
    folder = tmp_path.resolve()
    monkeypatch.setattr(app, "SOURCES", {app.PROPS: ("https://example.org", app.digest(b"spec"), 12)})
    (folder / app.PROPS).write_bytes(b"spec")
    files = app.collect(folder, folder, folder)
    data = json.loads(files["libnsgif.json"])
    assert data["review_required"]
    assert not any(data[k] for k in ("license_review_complete", "build_reproduced",
                                     "production_approved", "binary_version_confirmed", "live_host_inspected"))
    dest = folder / "result"
    app.publish(files, dest)
    app.publish(files, dest, check=True)
    with pytest.raises(app.offline.Stop):
        app.publish(files, dest)
    (dest / "libnsgif.md").write_bytes(b"changed")
    with pytest.raises(ValueError):
        app.publish(files, dest, check=True)
    (folder / app.PROPS).write_bytes(b"fake")
    with pytest.raises(ValueError, match="원본"):
        app.collect(folder, folder, folder)
