"""Exercise the offline kit from synthetic local files, without Docker or package downloads."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "examples/python-workshop/offline_kit.py"
spec = importlib.util.spec_from_file_location("offline_kit", SCRIPT)
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value).encode()


def symlink(path):
    real = path.rename(path.with_suffix(".original"))
    try:
        path.symlink_to(real)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable on this test host: {exc}")


def write_tar(path, entries, timestamp=123):
    with tarfile.open(path, mode="w") as archive:
        for name, data in entries:
            item = tarfile.TarInfo(name)
            item.mtime = timestamp
            item.mode = 0o700
            if data is None:
                item.type = tarfile.SYMTYPE
                item.linkname = "unrelated"
                archive.addfile(item)
            else:
                item.size = len(data)
                archive.addfile(item, io.BytesIO(data))


@pytest.fixture
def image(tmp_path, monkeypatch):
    monkeypatch.setattr(kit, "ROOT", tmp_path)
    dockerfile = tmp_path / "runtime/fixed-stdio/Dockerfile"
    dockerfile.parent.mkdir(parents=True)
    dockerfile.write_text(f"FROM python:3.12-slim-bookworm@sha256:{kit.BASE}\n")
    config = encode({"architecture": "arm64", "os": "linux"})
    layers = [b"lower layer", b"upper layer"]

    def descriptor(data):
        return {"digest": "sha256:" + digest(data), "size": len(data)}

    manifest = encode({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
                       "config": descriptor(config), "layers": [descriptor(data) for data in layers]})
    monkeypatch.setattr(kit, "MANIFEST", digest(manifest))
    monkeypatch.setattr(kit, "PIN", kit.REPO + "@sha256:" + digest(manifest))
    blobs = {"blobs/sha256/" + digest(data): data for data in [manifest, config, *layers]}
    path = tmp_path / "image-arm64.tar"
    write_tar(path, blobs.items())
    return path, blobs


def test_archive_is_deterministic_single_image_stripped_of_source_tags_and_unrelated_files(image):
    path, blobs = image
    expected = kit.runtime_archive(path)
    unrelated = {"manifest.json": encode([{"RepoTags": ["foreign:latest"]}]),
                 "index.json": encode({"manifests": ["foreign:latest"]}),
                 "repositories": b"foreign:latest", "local-notes.txt": b"unrelated metadata",
                 "blobs/sha256/" + digest(b"other"): b"other"}
    write_tar(path, reversed(list({**blobs, **unrelated}.items())), timestamp=9999)
    result = kit.runtime_archive(path)
    assert result == expected
    assert b"foreign:latest" not in result and b"unrelated metadata" not in result
    with tarfile.open(fileobj=io.BytesIO(result), mode="r:") as archive:
        assert archive.getnames() == sorted([*blobs, "oci-layout", "index.json", "manifest.json"])
        assert all(m.isreg() and m.mode == 0o644 and m.mtime == 0 for m in archive)
        output = {m.name: archive.extractfile(m).read() for m in archive}
    assert all(output[name] == data for name, data in blobs.items())
    assert json.loads(output["oci-layout"]) == {"imageLayoutVersion": "1.0.0"}
    descriptor, = json.loads(output["index.json"])["manifests"]
    manifest, config, first, second = blobs
    assert descriptor["digest"] == "sha256:" + kit.MANIFEST
    assert descriptor["size"] == len(blobs[manifest])
    assert descriptor["platform"] == {"os": "linux", "architecture": "arm64", "variant": "v8"}
    assert descriptor["annotations"]["io.containerd.image.name"] == kit.TAG
    assert json.loads(output["manifest.json"]) == [
        {"RepoTags": [kit.TAG], "Config": config, "Layers": [first, second]}]


@pytest.mark.parametrize("change", ["wrong-image", "manifest", "oversized", "layer", "size", "missing", "linked-blob",
                                    "linked-archive", "base"])
def test_archive_rejects_unpinned_content_or_links(image, change, monkeypatch):
    path, blobs = image
    manifest, config, layer, _ = blobs
    if change == "wrong-image":
        blobs["blobs/sha256/" + "0" * 64] = blobs.pop(manifest)
    elif change == "manifest":
        blobs[manifest] = blobs[manifest].replace(b"schemaVersion", b"schemaVersioN")
    elif change == "oversized":
        oversized = blobs.pop(manifest).ljust(16385, b" ")
        monkeypatch.setattr(kit, "MANIFEST", digest(oversized))
        blobs["blobs/sha256/" + kit.MANIFEST] = oversized
    elif change == "layer":
        blobs[layer] = b"X" + blobs[layer][1:]  # Same length, different hash.
    elif change == "size":
        blobs[layer] += b"."
    elif change == "missing":
        del blobs[config]
    elif change == "linked-blob":
        blobs["unrelated"] = blobs[layer]
        blobs[layer] = None
    elif change == "base":
        (kit.ROOT / "runtime/fixed-stdio/Dockerfile").write_text("FROM python:latest\n")
    write_tar(path, blobs.items())
    if change == "linked-archive":
        symlink(path)
    with pytest.raises(ValueError):
        kit.runtime_archive(path)


@pytest.fixture
def wheels(tmp_path, monkeypatch):
    pytest.importorskip("tomllib")
    monkeypatch.setattr(kit, "ROOT", tmp_path)
    root = tmp_path / "wheels"
    root.mkdir()
    lock = tmp_path / "uv.lock"
    expected = {}
    records = []

    def record(name, version, marker=None):
        filename = f"{name.replace('-', '_')}-{version}-{kit.WHEELS[name]}.whl"
        data = filename.encode()
        (root / filename).write_bytes(data)
        markers = f'resolution-markers = ["{marker}"]\n' if marker else ""
        records.append(f'[[package]]\nname = "{name}"\nversion = "{version}"\n{markers}'
                       f'[[package.wheels]]\nurl = "https://example.invalid/{filename}"\n'
                       f'hash = "sha256:{digest(data)}"\nsize = {len(data)}\n')
        return filename, data

    record("pycparser", "3.11", "python_full_version < '3.11'")
    for name in kit.WHEELS:
        if name == "pycparser":
            filename, data = record(name, "3.12", "python_full_version >= '3.11'")
        else:
            filename, data = record(name, "1.2.3")
        expected["offline/" + filename] = data
    lock.write_text("".join(records))
    (root / "unlisted.whl").write_bytes(b"unlisted")
    return root, expected, lock


def test_payload_only_includes_locked_wheels_and_rebuilt_pinned_runtime(wheels, image):
    root, expected, _ = wheels
    path, _ = image
    data, manifest = kit.payload(root.parent)
    assert len(expected) == 9
    assert data == {**expected, kit.IMAGE: kit.runtime_archive(path)}
    assert json.loads(manifest) == {
        "wheels": sorted(expected), "image": kit.IMAGE, "tag": kit.TAG,
        "pin": kit.REPO + "@sha256:" + kit.MANIFEST, "hashes": {k: digest(v) for k, v in data.items()}}
    assert kit.payload(root.parent) == (data, manifest)


@pytest.mark.parametrize("change", ["tampered", "size", "symlink", "missing", "wrong-target", "ambiguous-lock"])
def test_wheel_requires_one_locked_platform_match_and_exact_bytes(wheels, change):
    root, _, lock = wheels
    target = next(root.glob("cffi-*.whl"))
    if change == "tampered":
        target.write_bytes(b"X" + target.read_bytes()[1:])
    elif change == "size":
        target.write_bytes(b"x")
    elif change == "symlink":
        symlink(target)
    elif change == "missing":
        target.unlink()
    elif change == "wrong-target":
        lock.write_text(lock.read_text().replace("macosx_11_0_arm64", "macosx_11_0_x86_64"))
    elif change == "ambiguous-lock":
        lock.write_text(lock.read_text() * 2)
    with pytest.raises(ValueError, match="SHA-256" if change == "tampered" else "cffi"):
        kit.wheel_files(root)


def test_build_without_tomllib_requests_supported_python(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "tomllib", None)
    with pytest.raises(ValueError, match="Python 3.12"):
        kit.wheel_files(tmp_path)


def test_unreviewed_lock_split_fails_closed(wheels):
    root, _, lock = wheels
    lock.write_text(lock.read_text().replace(">= '3.11'", ">= '3.13'"))
    with pytest.raises(ValueError, match="pycparser"):
        kit.wheel_files(root)
