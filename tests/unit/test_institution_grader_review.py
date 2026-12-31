"""Reconstruct the review from synthetic OCI layers. Never run an image or PYZ."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import runpy
import sys
from zipfile import ZipFile

import pytest


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
try:
    from scripts import institution_grader_review as review
finally:
    sys.path.pop(0)


@pytest.fixture
def example(tmp_path, monkeypatch):
    vendor = review.vendor
    source = runpy.run_path(str(HERE / "test_pip_vendor_notices.py"))["source"]
    sdist, installed = source(monkeypatch)
    monkeypatch.setattr(vendor, "PIN", sha256(sdist).hexdigest())
    monkeypatch.setattr(vendor, "_download", lambda: pytest.fail("network access"))
    (tmp_path / vendor.SOURCE).write_bytes(sdist)

    builder = runpy.run_path(str(HERE / "test_build_python_runtime.py"))["synthetic_builder"]
    fixture = builder.__globals__["fixture_image"].__globals__
    original = fixture["tar"]

    def tar(entries):
        # Keep the synthetic image and its hash chain. Supply the same vendor
        # declaration, bundled files and pip version as the test sdist.
        items = dict(entries)
        if "var/lib/dpkg/status" in items:
            for name in ("METADATA", "LICENSE.txt"):
                data = items.pop(fixture["PIP"] + name)
                items[vendor.OCI["SITE"] + "pip-25.0.1.dist-info/" + name] = data.replace(b"25.0\n", b"25.0.1\n")
            items.update({vendor.VENDOR + key: data for key, data in installed.items()})
            items["usr/share/common-licenses/TEST"] = b"common\r\n"
        return original(items.items())

    monkeypatch.setitem(fixture, "tar", tar)
    folder = tmp_path / "images"
    images = {}
    for arch in ("amd64", "arm64"):
        build, _, raw = builder(arch)
        name = f"Autograde-Python-Grader-linux-{arch}.pyz"
        image = tmp_path / "python.tar"
        image.write_bytes(raw)
        artifact = build(image, arch, folder / name)
        images[arch] = (folder / name).read_bytes()
        pins = build.__globals__["PINS"][arch]
        monkeypatch.setitem(review.graders.BUILDER["PINS"], arch, pins)
        monkeypatch.setitem(vendor.IMAGES, arch, pins)
        monkeypatch.setitem(vendor.GRADERS, name, artifact["sha256"])

    extra = tmp_path / "supplement.zip"
    result = vendor.build(folder, tmp_path, extra)
    monkeypatch.setattr(review.pip, "PIN", result["sha256"])
    return images, extra


@pytest.mark.parametrize("arch", ("amd64", "arm64"))
def test_supplement_matches_exact_installed_files_and_preserves_original_text(example, arch):
    images, extra = example
    basic, bundled = review.collect(images[arch], arch)
    rows, texts = review.collect(images[arch], arch, vendor_archive=extra)
    assert len(basic) == len(rows) == 22
    assert len(bundled) == 4 and len(texts) == 25
    assert {ref for row in rows for ref in row["notices"]} == set(texts)
    assert all(path.endswith(".txt") for path in texts)
    assert {row["name"] for row in basic if not row["notices"]} == {
        key.split("==")[0] for key in review.vendor.NOTICES}
    assert all(row["notices"] for row in rows)
    assert all("별도" in row["note"] for row in rows if row["group"] == "grader-vendor")
    assert next(row for row in rows if row["name"] == "pip")["version"] == "25.0.1"
    assert next(row for row in rows if row["name"] == "tiny")["version"] == "1"
    assert b"common\r\n" in bundled.values()
    assert b"notice packaging/LICENSE.APACHE\r\n" in texts.values()


def test_no_substitution_or_fallback_to_incomplete_evidence(example, tmp_path):
    images, extra = example
    for arch in ("amd64", "arm64"):
        other = "amd64" if arch == "arm64" else "arm64"
        with pytest.raises(ValueError):
            review.collect(images[arch], other)
    extra.write_bytes(extra.read_bytes()[:-1])
    for path in (extra, tmp_path / "missing"):
        with pytest.raises(ValueError):
            review.collect(images["arm64"], "arm64", vendor_archive=path)


@pytest.mark.parametrize("member", ("inventory.json", "notices/pip.txt", "python.tar"))
def test_outer_pin_alone_cannot_approve_a_forged_inventory(example, monkeypatch, member):
    images, _ = example
    output = BytesIO()
    with ZipFile(BytesIO(images["amd64"])) as original, ZipFile(output, "w") as forged:
        for name in original.namelist():
            forged.writestr(name, original.read(name) + (b"!" if name == member else b""))
    raw = output.getvalue()
    monkeypatch.setitem(review.vendor.GRADERS, "Autograde-Python-Grader-linux-amd64.pyz", sha256(raw).hexdigest())
    with pytest.raises(ValueError):
        review.collect(raw, "amd64")


@pytest.mark.parametrize("defect", ("wrong-source", "wrong-image", "wrong-notice"))
def test_pinned_supplement_must_still_match_oci_vendor_files(example, monkeypatch, defect):
    images, extra = example
    with ZipFile(extra) as source:
        files = {name: source.read(name) for name in source.namelist() if name != "SHA256SUMS"}
    report = json.loads(files["review.json"])
    if defect == "wrong-source":
        report["matched_sha256"]["typing_extensions.py"] = "0" * 64
    elif defect == "wrong-image":
        report["images"][0]["manifest_sha256"] = "0" * 64
    else:
        files[report["vendors"][0]["notices"][0]["path"]] = b"replaced"
    files["review.json"] = json.dumps(report).encode()
    payload = review.vendor._zip(files)
    extra.write_bytes(payload)
    monkeypatch.setattr(review.pip, "PIN", sha256(payload).hexdigest())
    with pytest.raises(ValueError):
        review.collect(images["arm64"], "arm64", vendor_archive=extra)
