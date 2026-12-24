"""Build and exercise tiny synthetic Python handoffs. No images, registry or Docker required."""
from __future__ import annotations

import gzip
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import tarfile
import zipfile

import pytest


BUILDER = Path(__file__).resolve().parents[2] / "scripts/grading/build_python_runtime.py"
OCI = "application/vnd.oci.image."
PREFIX = "usr/local/lib/python3.12/"
PIP = PREFIX + "site-packages/pip-25.0.dist-info/"
SUPPLIER = b"private-registry.invalid/supplier:latest"


def encoded(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def tar(rows):
    stream = io.BytesIO()
    with tarfile.open(mode="w", fileobj=stream, format=tarfile.USTAR_FORMAT) as image:
        for name, data in rows:
            item = tarfile.TarInfo(name)
            item.size = len(data)
            image.addfile(item, io.BytesIO(data))
    return stream.getvalue()


def fixture_image(arch, *, missing_notice=False, version="3.12.14"):
    """Independently pin a complete one-layer reference, including both tag formats."""
    files = {
        "var/lib/dpkg/status": b"Package: tiny\nStatus: install ok installed\nVersion: 1\nArchitecture: all\n",
        PREFIX + "LICENSE.txt": b"CPython notice",
        PIP + "METADATA": b"Name: pip\nVersion: 25.0\n",
        PIP + "LICENSE.txt": b"pip notice",
        PREFIX + "site-packages/pip/_vendor/vendor.txt": b"demo==1.0",
    }
    if not missing_notice:
        files["usr/share/doc/tiny/copyright"] = b"tiny notice"
    layer = tar(files.items())
    blobs = {}

    def add(media, body):
        digest = sha256(body).hexdigest()
        blobs["blobs/sha256/" + digest] = body
        return dict(digest="sha256:" + digest, size=len(body), mediaType=OCI + media)

    config = add("config.v1+json", encoded({
        "architecture": arch, "os": "linux", "config": {"Env": ["PYTHON_VERSION=" + version]},
        "rootfs": {"type": "layers", "diff_ids": ["sha256:" + sha256(layer).hexdigest()]},
    }))
    compressed = add("layer.v1.tar+gzip", gzip.compress(layer, mtime=0))
    child = add("manifest.v1+json", encoded(dict(schemaVersion=2, mediaType=OCI + "manifest.v1+json",
                                                 config=config, layers=[compressed])))
    pin = child["digest"][7:]
    tag = f"docker.io/library/autograde-kit-python-312-{pin[:16]}:offline"
    child["platform"] = {"os": "linux", "architecture": arch}
    if arch == "arm64":
        child["platform"]["variant"] = "v8"
    child["annotations"] = {"io.containerd.image.name": tag, "org.opencontainers.image.ref.name": "offline"}
    config_name, layer_name, _ = blobs
    reference = tar(sorted({
        **blobs,
        "oci-layout": b'{"imageLayoutVersion":"1.0.0"}',
        "index.json": encoded(dict(schemaVersion=2, mediaType=OCI + "index.v1+json", manifests=[child])),
        "manifest.json": encoded([dict(Config=config_name, RepoTags=[tag], Layers=[layer_name])]),
    }.items()))
    return blobs, pin, reference


def synthetic_builder(arch="amd64", **kwargs):
    build = runpy.run_path(str(BUILDER))["build"]
    blobs, pin, reference = fixture_image(arch, **kwargs)
    # Test-local pins only. No changes to the builder source or actual release pins.
    build.__globals__["PINS"] = {arch: (pin, sha256(reference).hexdigest())}
    return build, blobs, reference


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_handoff_reproducible_across_supplier_tags_and_isolated_verification(tmp_path, arch):
    build, blobs, reference = synthetic_builder(arch)
    source = tmp_path / "supplier.tar"
    other_arch = "amd64" if arch == "arm64" else "arm64"
    unrelated, _, _ = fixture_image(other_arch)
    # Multiple architectures, supplier tags and extraneous data must disappear.
    source.write_bytes(tar({
        **unrelated, **blobs, "manifest.json": encoded([{"RepoTags": [SUPPLIER.decode()]}]),
        "index.json": encoded({"manifests": [{"annotations": {"io.containerd.image.name": SUPPLIER.decode()}}]}),
        "unrelated": b"unrelated material",
    }.items()))
    first = tmp_path / "채점 패키지" / "one.pyz"
    second = tmp_path / "two.pyz"
    result = build(source, arch, first)
    source.write_bytes(tar(reversed(list(blobs.items()))))
    assert build(source, arch, second) == result
    assert first.read_bytes() == second.read_bytes()
    assert result["sha256"] == sha256(first.read_bytes()).hexdigest()
    assert SUPPLIER not in first.read_bytes() and result["production_approved"] is False
    assert result["packages"] == 1 and result["notices"] == 3
    with zipfile.ZipFile(first) as handoff:
        assert handoff.read("python.tar") == reference
        inventory = json.loads(handoff.read("inventory.json"))
        assert inventory["arch"] == arch and inventory["manifest_sha256"] == result["image_sha256"]
        assert inventory["archive_sha256"] == sha256(reference).hexdigest()
        assert inventory["missing_notices"] == [] and inventory["license_review_complete"] is False
        for name, digest in inventory["notices"].items():
            assert sha256(handoff.read(name)).hexdigest() == digest
        assert handoff.namelist() == sorted(["inventory.json", "python.tar", "__main__.py", "README.md",
                                             *inventory["notices"]])
        for item in handoff.infolist():
            assert item.date_time == (1980, 1, 1, 0, 0, 0)
            assert item.compress_type == zipfile.ZIP_STORED
            assert item.external_attr >> 16 == stat.S_IFREG | 0o600
    completed = subprocess.run([sys.executable, "-ISB", first, "--verify-only", "--json"],
                               env=dict(os.environ, PATH=""), cwd=tmp_path, check=True,
                               capture_output=True, timeout=10)
    assert not completed.stderr
    assert json.loads(completed.stdout) == dict(ok=True, arch=arch, production_approved=False, status="verified")


@pytest.mark.parametrize("defect", ["blank", "malformed", "missing", "wrong-arch", "duplicate", "digest",
                                     "truncated", "normalized-digest", "notice", "version", "unreviewed-base"])
def test_failed_build_leaves_no_handoff_or_staging_files(tmp_path, defect):
    build, blobs, _ = synthetic_builder(missing_notice=defect == "notice",
                                        version="3.12.13" if defect == "version" else "3.12.14")
    source = tmp_path / "input.tar"
    output = tmp_path / "runtime.pyz"
    rows = list(blobs.items())
    if defect == "missing":
        rows.pop(0)
    elif defect == "wrong-arch":
        rows = list(fixture_image("arm64")[0].items())
    elif defect == "duplicate":
        rows.append(rows[0])
    elif defect in ("digest", "truncated"):
        name, data = rows[1]
        rows[1] = (name, data[1:] if defect == "truncated" else b"x" * len(data))
    elif defect == "normalized-digest":
        pins = build.__globals__["PINS"]
        pins["amd64"] = (pins["amd64"][0], "0" * 64)
    elif defect == "unreviewed-base":
        build.__globals__["INDEX"] = "0" * 64
    source.write_bytes({"blank": b"", "malformed": b"invalid"}.get(defect, tar(rows)))
    with pytest.raises((ValueError, tarfile.TarError)):
        build(source, "amd64", output)
    assert list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize("concurrent", [False, True])
def test_existing_output_is_never_replaced_even_if_created_after_preflight(tmp_path, monkeypatch, concurrent):
    build, blobs, _ = synthetic_builder()
    source = tmp_path / "input.tar"
    source.write_bytes(tar(blobs.items()))
    output = tmp_path / "runtime.pyz"
    original = b"previous handoff"
    if concurrent:
        link = os.link

        def publish(staged, destination):
            assert destination == output
            output.write_bytes(original)
            return link(staged, destination)

        monkeypatch.setattr(os, "link", publish)
    else:
        output.write_bytes(original)
    with pytest.raises((ValueError, FileExistsError)):
        build(source, "amd64", output)
    assert output.read_bytes() == original
    assert set(tmp_path.iterdir()) == {source, output}
