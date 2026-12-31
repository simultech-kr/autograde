"""Classroom pins, two distinct OCI passes and exact source-to-notice links."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.classroom55 import vendor_evidence as desk


def _zip(files):
    out = BytesIO()
    with ZipFile(out, "w") as stream:
        for name, data in files.items():
            stream.writestr(name, data)
    return out.getvalue()


def _pin(data):
    return sha256(data).hexdigest()


@pytest.fixture
def sample(tmp_path, monkeypatch):
    # Only the OCI walk is simulated. Exercise the real source file checks,
    # checksums, inventory comparison and exact notice links with tiny inputs.
    vendor = desk.vendor
    files = {"README.md": b"source supplement"}
    declared, rows = [], []
    for label, names in vendor.NOTICES.items():
        name, version = label.split("==")
        declared.append(dict(name=name, version=version))
        notices = []
        for relative in names:
            path = "notices/" + relative + ("" if relative.endswith(".txt") else ".txt")
            files[path] = ("test notice " + relative + "\n").encode()
            notices.append(dict(path=path, source=vendor.PREFIX + relative, sha256=_pin(files[path])))
        rows.append(dict(**declared[-1], notices=notices))

    graders, images = {}, []
    matches = {f"component-{i}.py": _pin(str(i).encode()) for i in range(280)}
    for arch in ("arm64", "amd64"):
        manifest, archive = vendor.IMAGES[arch]
        name = f"Autograde-Python-Grader-linux-{arch}.pyz"
        inventory = dict(arch=arch, manifest_sha256=manifest, archive_sha256=archive,
                         pip_vendored=declared, pip_version="25.0.1")
        graders[arch] = _zip({"inventory.json": json.dumps(inventory).encode()})
        monkeypatch.setitem(vendor.GRADERS, name, _pin(graders[arch]))
        monkeypatch.setitem(desk.GRADERS, arch, _pin(graders[arch]))
        images.append(dict(arch=arch, grader=name, grader_sha256=_pin(graders[arch]),
                           manifest_sha256=manifest, archive_sha256=archive, matched_files=len(matches)))

    review = dict(schema="autograde.pip-vendor-evidence.v1", source_url="https://" + vendor.HOST + vendor.URL_PATH,
                  source_sha256=vendor.PIN, source_prefix=vendor.PREFIX, installed_prefix=vendor.VENDOR,
                  matched_sha256=matches, vendors=rows, notice_count=21, images=images,
                  production_approved=False, license_review_complete=False)
    files["review.json"] = json.dumps(review).encode()
    path = tmp_path.resolve() / "source.zip"
    path.write_bytes(vendor._zip(files))
    monkeypatch.setattr(desk.pip, "PIN", _pin(path.read_bytes()))
    passes = {}

    def inspect(work, arch, expected):
        image, = [record for record in images if record["arch"] == arch]
        assert (work / image["grader"]).read_bytes() == graders[arch]
        assert expected == matches
        passes[arch] = work
        return image

    monkeypatch.setattr(vendor, "_image", inspect)
    return graders, path, files, passes


def _check(result, texts):
    assert result["vendor_count"] == len(result["vendors"]) == 18
    assert result["notice_count"] == len(texts) == 21
    assert result["matched_per_image"] == 280
    assert result["shipped_in_grader"] is result["production_approved"] is False
    assert result["redistribution_approved"] is result["license_review_complete"] is False
    assert {image["arch"] for image in result["images"]} == {"amd64", "arm64"}
    links = [item for row in result["vendors"] for item in row["notices"]]
    assert {item["path"] for item in links} == texts.keys()
    for item in links:
        assert item["path"].startswith("notices/pip-source/")
        assert item["source"].startswith(desk.vendor.PREFIX)
        assert item["sha256"] == _pin(texts[item["path"]])


def test_both_images_checked_no_staged_packages_left(sample):
    graders, path, files, passes = sample
    result, texts = desk.collect(graders, path)
    _check(result, texts)
    assert set(passes) == {"arm64", "amd64"} and all(not work.exists() for work in passes.values())
    assert result["supplement_sha256"] == _pin(path.read_bytes())
    for name, data in texts.items():
        assert data == files[name.replace("notices/pip-source/", "notices/")]


@pytest.mark.parametrize("bad", [
    "missing-cpu", "swapped", "changed", "supplement", "notice", "arch", "approval", "unknown-library", "missing-text",
])
def test_wrong_grader_or_source_cannot_supply_notice_evidence(sample, monkeypatch, bad):
    graders, path, files, passes = sample
    if bad == "missing-cpu":
        graders.pop("arm64")
    elif bad == "swapped":
        graders["amd64"] = graders["arm64"]
    elif bad == "changed":
        graders["amd64"] += b"!"
    elif bad == "supplement":
        path.write_bytes(path.read_bytes() + b"!")
    else:
        # Recompute outer checksums to exercise the inner evidence checks.
        review = json.loads(files["review.json"])
        if bad == "notice":
            files[review["vendors"][0]["notices"][0]["path"]] += b"changed"
        elif bad == "arch":
            review["images"][1] = review["images"][0]
        elif bad == "approval":
            review["production_approved"] = True
        elif bad == "unknown-library":
            review["vendors"][0]["name"] = "unknown"
        elif bad == "missing-text":
            del files[review["vendors"][0]["notices"][0]["path"]]
        files["review.json"] = json.dumps(review).encode()
        path.write_bytes(desk.vendor._zip(files))
        monkeypatch.setattr(desk.pip, "PIN", _pin(path.read_bytes()))
    with pytest.raises(ValueError):
        desk.collect(graders, path)
    assert not passes


@pytest.mark.skipif(os.name != "posix", reason="POSIX release host")
def test_source_alias_not_accepted_even_for_exact_bytes(sample):
    graders, path, _, passes = sample
    alias = path.with_name("alias.zip")
    alias.symlink_to(path)
    with pytest.raises(ValueError):
        desk.collect(graders, alias)
    assert not passes


def test_failed_second_layer_comparison_returns_no_partial_result(sample, monkeypatch):
    graders, path, _, passes = sample
    inspect = desk.vendor._image

    def mismatched(work, arch, expected):
        image = inspect(work, arch, expected)
        return dict(image, matched_files=279) if arch == "amd64" else image

    monkeypatch.setattr(desk.vendor, "_image", mismatched)
    with pytest.raises(ValueError, match="pip"):
        desk.collect(graders, path)
    assert set(passes) == {"arm64", "amd64"} and all(not work.exists() for work in passes.values())


def test_actual_classroom_images_match_the_source_files():
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to check Classroom .59 and its pinned pip supplement")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    source = media / "Autograde-Python-R10.49.17-components/sources/Autograde-Pip-Vendor-Review.zip"
    graders = {}
    for arch in ("arm64", "amd64"):
        name = f"Autograde-Classroom-R10.49.59-standard-ubuntu-{arch}.zip"
        with ZipFile(media / "Autograde-Classroom-R10.49.59" / name) as carrier:
            graders[arch] = carrier.read(f"grader/Autograde-Python-Grader-linux-{arch}.pyz")
    result, texts = desk.collect(graders, source)
    _check(result, texts)
    assert sum(map(len, texts.values())) == 75076
    assert result["source_sha256"] == desk.vendor.PIN
