"""Exercise the real libvips and Cargo validators on four tiny offline transfers."""
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import readiness_node_evidence as node
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Offline intake requires POSIX regular files")
TARGETS = sorted(f"{edition}/{system}" for edition in node.EDITIONS for system in node.SYSTEMS)
LIBS = "archive exif ffi heif imagequant png rsvg tiff vips webp xml2".split()
VERSIONS = {name: "8.18.7" for name in [*LIBS, "uhdr", *(f"dep{i}" for i in range(16))]}


def _tar(files):
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for key, value in files.items():
            entry = tarfile.TarInfo("package/" + key)
            entry.size = len(value)
            archive.addfile(entry, BytesIO(value))
    return stream.getvalue()


def _fixtures(root, monkeypatch, fault=None):
    folder, offline = root / "evidence/node", root / "offline"
    folder.mkdir(parents=True)
    cargo = "".join(
        f'[[package]]\nname="crate{i}"\nversion="1"\nchecksum="{i:064x}"\n'
        'source="registry+https://github.com/rust-lang/crates.io-index"\n' for i in range(265))
    versions = "".join(f"VERSION_{k.upper()}={v}\n" for k, v in VERSIONS.items())
    for name, value in (("Cargo.lock.txt", cargo), ("versions.properties.txt", versions)):
        (folder / name).write_bytes(value.encode())
        monkeypatch.setitem(node.lineage.LOCKS, name, ("https://example.invalid/" + name, node.digest(value.encode())))
    (folder / "ignore.txt").write_bytes(b"private-note")
    transfers, components = {}, []
    for system, (swc, sharp, count) in node.lineage.PLATFORMS.items():
        targets = [target for target in TARGETS if target.endswith("/" + system)]
        platform, cpu = sharp.split("-")
        packages = {}
        for kind in ("libvips", "swc"):
            if kind == "libvips":
                name = "@img/sharp-libvips-" + sharp
                libraries = [*("lib" + n for n in LIBS), "libultrahdr", "libnsgif", *(f"dep{i}" for i in range(16))]
                data = {
                    "versions.json": node.encode(dict(VERSIONS, png="2") if fault == "vips" else VERSIONS),
                    "README.md": "".join(f"| {n} | Example |\n" for n in libraries).encode(),
                    "lib/libvips-cpp.8.18.7": b"synthetic-binary",
                }
                main = None
            else:
                name = "@next/swc-" + swc
                main = "next-swc." + swc + ".node"
                start = 0 if system == "macos-arm64" or fault == "coverage" else 265 - count
                markers = "".join(f"registry/src/index.crates.io-123/crate{i}-1/" for i in range(start, start + count))
                data = {main: markers.encode()}
                if fault == "swc":
                    data[main] += b"registry/src/index.crates.io-123/unknown-1/"
            data["package.json"] = node.encode(dict(name=name, version="1", license="MIT", main=main,
                                                     os=[platform], cpu=["wrong" if fault == "cpu" else cpu]))
            raw = _tar(data)
            packages[f"npm/{name}/{name.split('/')[-1]}-1.tgz"] = raw
            components.append(dict(group="npm", name=name, version="1", declared="MIT", evidence=node.digest(raw),
                                   targets=targets.copy(), integrity="sha512-" + b64encode(sha512(raw).digest()).decode()))
        for target in targets:
            archive = offline / (target + ".zip")
            archive.parent.mkdir(parents=True, exist_ok=True)
            with ZipFile(archive, "w") as transfer:
                transfer.writestr("ignored.txt", target)
                for key, payload in packages.items():
                    transfer.writestr(key, payload + b"changed" if fault == target else payload)
                    if fault == "additional":
                        transfer.writestr(key + ".second", payload)
            pin = node.digest(archive.read_bytes())
            baseline = "R10.49.18-" + target.split("/")[0]
            monkeypatch.setitem(node.PACKS, f"{baseline}/{system}", pin)
            transfers[target] = dict(target=system, dependency_baseline=baseline, sha256=pin)
    report = dict(release="R10.49.22", transfers=transfers, components=components)
    monkeypatch.setattr(node, "REPORT_SHA256", node.digest(node.encode(report)))
    return root, offline, report


def test_both_editions_and_native_source_attachments(tmp_path, monkeypatch):
    root, offline, report = _fixtures(tmp_path.resolve(), monkeypatch)
    before = node.encode(report)
    entries, files = node.collect(root, offline, report)
    assert len(entries) == 4 and len(files) == 6 and before == node.encode(report)
    assert (entries, files) == node.collect(root, offline, report)
    assert {p for row in entries for p in row["files"]} == files.keys()
    assert all(key.isascii() and key.startswith("node/") and ".." not in key for key in files)
    assert all(b"private-note" not in raw and b"synthetic-binary" not in raw for raw in files.values())
    crates = set()
    for row in entries:
        assert row["review_required"] and row["summary"] and row["remaining"]
        path, source = row["files"]
        detail = json.loads(files[path])
        assert detail["review_required"] and detail["files"] == [source]
        assert detail["name"] == row["name"] and detail["evidence"] == row["evidence"]
        assert detail["source_sha256"] == node.digest(files[source])
        assert len(detail["bundles"]) == 2
        assert detail["bundles"] == {t + ".zip": report["transfers"][t]["sha256"] for t in detail["targets"]}
        if row["name"].startswith("@img/"):
            assert len(detail["libraries"]) == 29 and detail["libraries"][-1]["version"] == ""
        else:
            assert len(detail["crates"]) == node.lineage.PLATFORMS[detail["platform"]][2]
            assert set(detail["crates"]) == detail["crate_records"].keys()
            crates.update(detail["crates"])
    assert len(crates) == 265


@pytest.mark.parametrize("fault", [*TARGETS, "additional", "cpu", "vips", "swc", "coverage"])
def test_reject_even_repinned_bad_payload(tmp_path, monkeypatch, fault):
    inputs = _fixtures(tmp_path.resolve(), monkeypatch, fault)
    with pytest.raises(ValueError):
        node.collect(*inputs)


@pytest.mark.parametrize("change", ["report", "scope", "integrity", "duplicate", "pin", "zip", *node.lineage.LOCKS])
def test_reject_changed_scope_hash_or_lock(tmp_path, monkeypatch, change):
    root, offline, report = _fixtures(tmp_path.resolve(), monkeypatch)
    first = report["components"][0]
    if change == "report":
        report["release"] = "R10.49.21"
    elif change == "scope":
        first["targets"].pop()
    elif change == "integrity":
        first["integrity"] = "other"
    elif change == "duplicate":
        report["components"][1] = first.copy()
    elif change == "pin":
        report["transfers"][TARGETS[-1]]["sha256"] = "0" * 64
    elif change == "zip":
        (offline / (TARGETS[0] + ".zip")).write_bytes(b"other transfer")
    else:
        (root / "evidence/node" / change).write_bytes(b"other lock")
    if change != "report":
        monkeypatch.setattr(node, "REPORT_SHA256", node.digest(node.encode(report)))
    with pytest.raises(ValueError):
        node.collect(root, offline, report)
