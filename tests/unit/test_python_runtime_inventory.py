"""Small synthetic image layers, no Docker daemon, live network or installed toolkit."""
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import tarfile

import pytest


MODULE = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/grading/python_runtime_inventory.py"))
inventory = MODULE["inventory"]
PREFIX = "usr/local/lib/python3.12/"
PIP = PREFIX + "site-packages/pip-25.0.1.dist-info/"
OCI = "application/vnd.oci.image."
STATUS = "var/lib/dpkg/status"
DOC = "usr/share/doc/"


def _tar(rows):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name, value in rows:
            entry = tarfile.TarInfo(name)
            if isinstance(value, bytes):
                entry.size = len(value)
                tar.addfile(entry, io.BytesIO(value))
            else:
                entry.type, entry.linkname = value
                tar.addfile(entry)
    return buffer.getvalue()


def _status(*names):
    return b"".join(f"Package: {name}\nStatus: install ok installed\nArchitecture: all\nVersion: 1:1.2+deb12u3\n\n"
                    .encode() for name in names)


def _image(tmp_path, *, extra=None, defect=None, arch="arm64"):
    """Recalculate all outer pins even when an inner descriptor or path is invalid."""
    blobs = []

    def add(media, data):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        digest = sha256(data).hexdigest()
        blobs.append(("blobs/sha256/" + digest, data))
        return dict(mediaType=OCI + media, digest="sha256:" + digest, size=len(data))

    base = _tar([
        (STATUS, _status("obsolete")),
        (DOC + "gcc-12-base", (tarfile.DIRTYPE, "")),
        (DOC + "gcc-12-base/copyright", b"Debian notice\n"),
        (DOC + "libstdc++6", (tarfile.SYMTYPE, "gcc-12-base")),
        ("usr/share/common-licenses/GPL-3", b"Terms\n"),
        ("usr/share/common-licenses/GPL", (tarfile.SYMTYPE, "GPL-3")),
        (PREFIX + "LICENSE.txt", b"CPython notice\n"),
        (PIP + "METADATA", b"Name: pip\nVersion: 25.0.1\n"),
        (PIP + "LICENSE.txt", b"pip notice\n"),
        (PREFIX + "site-packages/pip/_vendor/vendor.txt", b"  typing_extensions==4.12.2\n"),
    ])
    changes = _tar([(STATUS, _status("libstdc++6", "gcc-12-base", "unlisted")), *(extra or [])])
    encoded = gzip.compress(changes)
    if defect == "gzip-size":
        encoded = encoded[:-4] + b"\0" * 4
    if defect == "hidden-gzip":
        encoded += gzip.compress(b"")
    layers = [add("layer.v1.tar+gzip", gzip.compress(base)), add("layer.v1.tar+gzip", encoded)]
    diffs = ["sha256:" + sha256(layer).hexdigest() for layer in (base, changes)]
    if defect == "rootfs":
        diffs.reverse()
    config = add("config.v1+json", {
        "os": "linux", "architecture": "s390x" if defect == "platform" else arch,
        "config": {"Env": ["PYTHON_VERSION=3.12.14"]},
        "rootfs": {"type": "layers", "diff_ids": diffs},
    })
    if defect == "blob-size":
        layers[0]["size"] += 1
    manifest = add("manifest.v1+json", dict(schemaVersion=2, mediaType=OCI + "manifest.v1+json",
                                          config=config, layers=layers))
    manifest["platform"] = dict(os="linux", architecture=arch)
    if defect == "tampered":
        blobs[0] = (blobs[0][0], b"x" + blobs[0][1][1:])
    if defect == "duplicate":
        blobs.append(blobs[0])
    if defect == "outer-link":
        blobs.append(("manifest.json", (tarfile.SYMTYPE, "/outside")))
    archive = _tar([
        ("oci-layout", b'{"imageLayoutVersion":"1.0.0"}'),
        ("index.json", json.dumps(dict(schemaVersion=2, manifests=[manifest])).encode()),
        *blobs,
    ])
    image = tmp_path / "test.tar"
    image.write_bytes(archive)
    return image, dict(archive_sha256=sha256(archive).hexdigest(), manifest_sha256=manifest["digest"][7:], arch=arch)


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_collects_final_package_state_and_copies_only_plain_notices(tmp_path, arch):
    image, pins = _image(tmp_path, arch=arch)
    report, notices = inventory(image, **pins)
    assert report["arch"] == arch and report["layer_count"] == 2
    assert report["debian_package_count"] == 3
    assert [pkg["name"] for pkg in report["debian_packages"]] == ["gcc-12-base", "libstdc++6", "unlisted"]
    assert report["missing_notices"] == ["unlisted"]
    assert report["python_version"] == "3.12.14" and report["pip_version"] == "25.0.1"
    assert report["pip_vendored"] == [{"name": "typing_extensions", "version": "4.12.2"}]
    assert report["notice_count"] == 6 and notices == {
        "notices/CPython.txt": b"CPython notice\n", "notices/pip.txt": b"pip notice\n",
        "notices/debian/gcc-12-base.txt": b"Debian notice\n", "notices/debian/libstdc++6.txt": b"Debian notice\n",
        "notices/common-licenses/GPL.txt": b"Terms\n", "notices/common-licenses/GPL-3.txt": b"Terms\n",
    }
    assert report["notices"] == {k: sha256(v).hexdigest() for k, v in notices.items()}
    assert report["production_approved"] is report["license_review_complete"] is False
    assert list(tmp_path.iterdir()) == [image]


@pytest.mark.parametrize("defect", [
    "tampered", "duplicate", "outer-link", "rootfs", "blob-size", "platform", "gzip-size", "hidden-gzip",
])
def test_rejects_inconsistent_inner_content_even_with_valid_outer_digest(tmp_path, defect):
    image, pins = _image(tmp_path, defect=defect)
    with pytest.raises(ValueError):
        inventory(image, **pins)


@pytest.mark.parametrize("key", ["archive_sha256", "manifest_sha256", "arch"])
def test_rejects_unpinned_image(tmp_path, key):
    image, pins = _image(tmp_path)
    pins[key] = "amd64" if key == "arch" else "0" * 64
    with pytest.raises(ValueError):
        inventory(image, **pins)


@pytest.mark.parametrize("entry", [
    ("usr/share/.wh.doc", b""),
    (DOC + ".wh..wh..opq", b""),
    ("../../other", b"outside"),
    (DOC + "unlisted", (tarfile.SYMTYPE, "gcc-12-base")),
    (DOC + "unlisted/copyright", (tarfile.SYMTYPE, "/outside")),
    (DOC + "unlisted/copyright", (tarfile.LNKTYPE, DOC + "gcc-12-base/copyright")),
    (DOC + "libstdc++6/copyright", b"shadow symlink"),
    (DOC + "unlisted/copyright", b"\0"),
    (DOC + "unlisted/copyright", b"x" * (1024 * 1024 + 1)),
    ("bin/bad", (tarfile.SYMTYPE, "../../outside")),
    ("var/lib/dpkg", (tarfile.SYMTYPE, "/outside")),
    ("other", (tarfile.CHRTYPE, "")),
    ("usr/share/common-licenses/Bad/Path", b"unreviewed"),
    ("usr/share/common-licenses/CON", b"device name"),
    (PREFIX + "site-packages/unexpected.py", (tarfile.SYMTYPE, "/outside")),
], ids=["whiteout", "opaque", "traversal", "alias", "external", "hardlink", "shadow", "binary", "oversized",
        "escape", "unsafe-parent", "device", "nested", "reserved", "linked-python"])
def test_rejects_unexpected_overlay_entries_without_following_links(tmp_path, entry):
    image, pins = _image(tmp_path, extra=[entry])
    with pytest.raises(ValueError):
        inventory(image, **pins)


def test_layer_expansion_budget_is_enforced_during_inflation(tmp_path, monkeypatch):
    image, pins = _image(tmp_path)
    monkeypatch.setitem(inventory.__globals__, "MAX_TOTAL", 2048)
    with pytest.raises(ValueError, match="oversized gzip"):
        inventory(image, **pins)
