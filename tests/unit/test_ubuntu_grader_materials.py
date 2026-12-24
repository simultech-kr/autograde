"""Synthetic OCI layer and pip comparison. No network, Docker, or production artifacts."""
from __future__ import annotations

from collections import Counter
import gzip
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import ubuntu_grader_materials as grader
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution packaging host")
tar = runpy.run_path(str(Path(__file__).with_name("test_build_python_runtime.py")))["tar"]
vendor, oci = grader.vendor, grader.vendor.OCI


def _hash(data):
    return sha256(data).hexdigest()


def _json(obj):
    return json.dumps(obj, sort_keys=True).encode()


def _image(installed):
    """Seed a single layer with the approved counts and synthetic package bodies."""
    blobs = {}

    def descriptor(kind, data):
        sha = _hash(data)
        blobs["blobs/sha256/" + sha] = data
        return dict(digest="sha256:" + sha, mediaType=oci["OCI"] + kind, size=len(data))

    packages = [f"pkg{i}" for i in range(105)]
    status = "\n\n".join(f"Package: {n}\nStatus: install ok installed\nArchitecture: amd64\nVersion: 1"
                          for n in packages)
    dist = oci["SITE"] + "pip-25.0.1.dist-info/"
    content = {
        oci["STATUS"]: status.encode(), oci["PYTHON"] + "LICENSE.txt": b"python notice",
        dist + "METADATA": b"Name: pip\nVersion: 25.0.1\n", dist + "LICENSE.txt": b"pip",
        **{f"usr/share/doc/{n}/copyright": n.encode() for n in packages},
        **{f"usr/share/common-licenses/t{i}": b"shared" for i in range(17)},
        **{vendor.VENDOR + key: value for key, value in installed.items()},
    }
    layer = tar(content.items())
    config = descriptor("config.v1+json", _json(dict(
        architecture="amd64", os="linux", config={"Env": ["PYTHON_VERSION=3.12.14"]},
        rootfs=dict(type="layers", diff_ids=["sha256:" + _hash(layer)]))))
    compressed = descriptor("layer.v1.tar+gzip", gzip.compress(layer, mtime=0))
    child = descriptor("manifest.v1+json", _json(dict(
        schemaVersion=2, mediaType=oci["OCI"] + "manifest.v1+json", config=config, layers=[compressed])))
    blobs["oci-layout"] = _json({"imageLayoutVersion": "1.0.0"})
    blobs["index.json"] = _json(dict(schemaVersion=2, manifests=[child]))
    return child["digest"][7:], tar(blobs.items())


def _supplement(matches, image):
    vendors, copies = [], {}
    for key, originals in vendor.NOTICES.items():
        name, version = key.split("==")
        entries = []
        for origin in originals:
            dest = "notices/" + origin + ("" if origin.endswith(".txt") else ".txt")
            copies[dest] = origin.encode() + b"\r\n"
            entries.append(dict(path=dest, source=vendor.PREFIX + origin, sha256=_hash(copies[dest])))
        vendors.append(dict(name=name, version=version, notices=entries))
    review = dict(schema="autograde.pip-vendor-evidence.v1", source_sha256=vendor.PIN,
                  source_url="https://" + vendor.HOST + vendor.URL_PATH, source_prefix=vendor.PREFIX,
                  installed_prefix=vendor.VENDOR, matched_sha256=matches, production_approved=False,
                  license_review_complete=False, vendors=vendors, notice_count=len(copies), images=[image])
    return review, copies


@pytest.fixture
def trial(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    path = root / "grading-r8.4" / grader.GRADER
    supplement = root / "institution-r9.0" / grader.PIP_REVIEW
    path.parent.mkdir()
    supplement.parent.mkdir()
    installed = {f"file-{i}": str(i).encode() for i in range(279)}
    installed["vendor.txt"] = "\n".join(vendor.NOTICES).encode()
    manifest, payload = _image(installed)
    archive = _hash(payload)
    monkeypatch.setattr(grader, "IMAGE", archive)
    monkeypatch.setattr(grader, "MANIFEST", manifest)
    monkeypatch.setitem(vendor.IMAGES, "amd64", (manifest, archive))
    raw = root / "grader.tar"
    raw.write_bytes(payload)
    facts, texts = oci["inventory"](raw, archive_sha256=archive, manifest_sha256=manifest, arch="amd64")
    facts["upstream"] = grader.UPSTREAM
    with zipfile.ZipFile(path, "w") as bundle:
        bundle.writestr("__main__.py", "raise RuntimeError('never execute')")
        bundle.writestr("README.md", b"x86-64 instructions")
        bundle.writestr("inventory.json", _json(facts))
        bundle.writestr("python.tar", payload)
        for name, data in texts.items():
            bundle.writestr(name, data)
    pin = _hash(path.read_bytes())
    monkeypatch.setattr(grader, "PIN", pin)
    monkeypatch.setitem(vendor.GRADERS, grader.GRADER, pin)
    report, notices = _supplement({name: _hash(data) for name, data in installed.items()}, dict(
        arch="amd64", grader=path.name, grader_sha256=pin, manifest_sha256=manifest,
        archive_sha256=archive, matched_files=len(installed)))

    def write():
        supplement.write_bytes(vendor._zip({**notices, "review.json": _json(report), "README.md": b"review"}))
        monkeypatch.setattr(grader, "PIP_PIN", _hash(supplement.read_bytes()))

    write()
    return path, supplement, report, notices, write


def test_amd64_grader_rechecks_oci_and_copies_only_corresponding_text(trial):
    path, review, _, _, _ = trial
    app, rows, texts = grader.reviewed_grader(path)
    assert (app, rows, texts) == grader.reviewed_grader(path, review)
    assert app == {path.name: path.read_bytes(), "GRADER.md": b"x86-64 instructions"}
    assert Counter(r["group"] for r in rows) == {"격리 채점기": 124, "pip 내장": 18}
    assert all(r["path"] == path.name + "!/python.tar" and r["sha256"] == grader.IMAGE for r in rows)
    assert len(texts) == 145
    assert set(texts) == {name for row in rows for name in row["notices"]}
    assert texts["notices/graders/amd64/notices/debian/pkg0.txt"] == b"pkg0"
    assert texts["notices/pip-source/notices/cachecontrol/LICENSE.txt"] == b"cachecontrol/LICENSE.txt\r\n"
    assert all("arm64" not in k for k in texts)


@pytest.mark.parametrize("fault", ["name", "grader", "archive", "linked", "review", "hardlink"])
def test_rejects_wrong_input_or_platform(trial, fault):
    path, review, _, _, _ = trial
    if fault == "name":
        path = path.rename(path.with_name(path.name.replace("amd64", "arm64")))
    elif fault == "grader":
        path.write_bytes(path.read_bytes() + b"changed")
    elif fault == "archive":
        review.write_bytes(b"not a ZIP")
    elif fault == "linked":
        path.symlink_to(path.rename(path.with_suffix(".source")))
    elif fault == "review":
        review.symlink_to(review.rename(review.with_suffix(".source")))
    else:
        os.link(review, review.with_suffix(".extra"))
    with pytest.raises(ValueError):
        grader.reviewed_grader(path, review)


@pytest.mark.parametrize("fault", ["architecture", "origin", "notice", "extra", "layer"])
def test_new_grader_pin_still_requires_image_and_its_own_notices(trial, fault, monkeypatch):
    path, _, report, _, write = trial
    with zipfile.ZipFile(path) as original:
        files = {name: original.read(name) for name in original.namelist()}
    if fault == "layer":
        files["python.tar"] += b"changed"
    elif fault == "notice":
        files["notices/CPython.txt"] += b"changed"
    elif fault == "extra":
        files["copied.txt"] = b"unrelated"
    else:
        record = json.loads(files["inventory.json"])
        if fault == "origin":
            record["upstream"] = "other"
        else:
            record["arch"] = "arm64"
        files["inventory.json"] = _json(record)
    with zipfile.ZipFile(path, "w") as new:
        for name, data in files.items():
            new.writestr(name, data)
    pin = _hash(path.read_bytes())
    monkeypatch.setattr(grader, "PIN", pin)
    monkeypatch.setitem(vendor.GRADERS, grader.GRADER, pin)
    report["images"][0]["grader_sha256"] = pin
    write()
    with pytest.raises(ValueError):
        grader.reviewed_grader(path)


@pytest.mark.parametrize("fault", ["vendor", "image", "notice", "mapping", "approval", "missing", "source"])
def test_matching_versions_and_updated_outer_hash_cannot_hide_vendor_mismatch(trial, fault):
    path, _, report, notices, write = trial
    if fault == "vendor":
        report["matched_sha256"]["file-34"] = _hash(b"different pip code")
    elif fault == "image":
        report["images"][0]["arch"] = "arm64"
    elif fault == "notice":
        notices["notices/cachecontrol/LICENSE.txt"] += b"altered"
    elif fault == "mapping":
        report["vendors"][0]["name"] = "wrong-component"
    elif fault == "approval":
        report["license_review_complete"] = True
    elif fault == "missing":
        notices.pop("notices/cachecontrol/LICENSE.txt")
    else:
        report["source_sha256"] = _hash(b"wrong source")
    write()
    with pytest.raises(ValueError):
        grader.reviewed_grader(path)
