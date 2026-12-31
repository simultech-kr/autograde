"""Supplementary libvips notices must be traceable, not promoted to direct licenses."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import tarfile

import pytest

if os.name != "posix":
    pytest.skip("POSIX supplier tools", allow_module_level=True)

from scripts.school_evidence import vips

LICENSE = b"See other entries\r\n"
PIN = sha256(LICENSE).hexdigest()


def archive(*members):
    raw = BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        for path, body in members:
            item = tarfile.TarInfo("root/" + path)
            item.size = len(body)
            tar.addfile(item, BytesIO(body))
    return raw.getvalue()


def row():
    return dict(notice_candidates={"LICENSE": PIN}, gif_inputs={})


def test_preserves_bytes_and_explicit_reference_even_when_duplicate():
    raw = archive(("README.ijg", LICENSE), ("LICENSE", LICENSE), ("test/NOTICE", b"note"), ("other.c", b"code"))
    texts = {}
    notices = vips._source("jpeg", raw, row(), texts)
    assert [(n["path"], n["kind"]) for n in notices] == [
        ("LICENSE", "source"), ("README.ijg", "reference"), ("test/NOTICE", "nested"),
    ]
    assert texts == {PIN: LICENSE, sha256(b"note").hexdigest(): b"note"}


@pytest.mark.parametrize("members", [
    [("LICENSE", b"changed")],
    [("NOTICE", LICENSE)],
    [("LICENSE", LICENSE), ("LICENSE", LICENSE)],
    [("LICENSE", LICENSE), ("../COPYING", b"bad")],
    [("LICENSE", LICENSE), ("test/LICENSE", b"\x00")],
])
def test_rejects_missing_modified_ambiguous_and_invalid_text(members):
    with pytest.raises(ValueError, match="libvips"):
        vips._source("aom", archive(*members), row(), {})


def test_incomplete_reference_and_unmatched_gif_proof_are_rejected():
    raw = archive(("LICENSE", LICENSE))
    with pytest.raises(ValueError, match="libvips"):
        vips._source("jpeg", raw, row(), {})
    with pytest.raises(ValueError, match="libvips"):
        vips._source("vips", raw, dict(row(), gif_inputs={"gif.c": PIN}), {})


def test_wrong_inventory_rejected_before_opening_cache(monkeypatch):
    monkeypatch.setattr(vips, "_pinned", lambda *_: pytest.fail("opened unverified inventory"))
    with pytest.raises(ValueError, match="libvips"):
        vips.collect(Path.cwd(), {"release": "3405e7cc80d5"})


def test_recorded_sha_required_even_for_same_size(tmp_path):
    path = tmp_path.resolve() / "source"
    path.write_bytes(LICENSE)
    assert vips._pinned(path, PIN, len(LICENSE)) == LICENSE
    path.write_bytes(LICENSE.upper())
    with pytest.raises(ValueError, match="libvips"):
        vips._pinned(path, PIN, len(LICENSE))


def test_native_pin_and_both_editions_are_required():
    report = json.loads(vips.REPORT.read_bytes())
    current, packages, profiles = {}, {}, {}
    for target, details in report["bundles"].items():
        for name, pin in details["sha256"].items():
            packages[pin] = {"name": name}
            if name.startswith("@img/sharp-libvips-"):
                current[target] = dict(package=name, sha256=pin, native_sha256=details["binary_sha256"])
        for edition in ("google", "standard"):
            profiles[edition + "-" + target] = dict(dependencies=list(details["sha256"].values()))
    inventory = dict(packages=packages, profiles=profiles)
    assert vips._targets(inventory, current, report) == current
    changed = {**current, target: dict(current[target], native_sha256="0" * 64)}
    with pytest.raises(ValueError, match="libvips"):
        vips._targets(inventory, changed, report)
    profiles["google-macos-arm64"]["dependencies"].pop()
    with pytest.raises(ValueError, match="libvips"):
        vips._targets(inventory, current, report)


def test_real_release_profiles_and_originals():
    override = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    media = Path(override or vips.review.ROOT.parent / "output").resolve()
    path = media / vips.review.base.FOLDER / "inventory.json"
    if not override and not (path.is_file() and vips.CACHE.is_dir()):
        pytest.skip("Requires the original supplier media and image source archives")
    records, texts = vips.collect(media, json.loads(path.read_bytes()))
    assert records["release"] == "3d1ca87cd4ba"
    assert records["production_approved"] is records["license_review_complete"] is False
    assert records["redistribution_approved"] is records["original_build_reproduced"] is False
    assert len({t["native_sha256"] for t in records["targets"].values()}) == 3
    libraries = {l["name"]: l for l in records["libraries"]}
    assert len(libraries) == 29 and sum(bool(v["patch"]) for v in libraries.values()) == 5
    assert libraries["libnsgif"]["version"] is None
    assert "비교본" in libraries["libnsgif"]["scope"] and "musl" in libraries["proxy-libintl"]["scope"]
    assert libraries["libvips"]["version"] == "8.18.7"
    notices = [n for lib in libraries.values() for s in lib["sources"] for n in s["notices"]]
    assert Counter(n["kind"] for n in notices) == {"source": 46, "reference": 5, "nested": 43}
    assert {n["sha256"] for n in notices} == texts.keys()
    assert len(texts) == 84 and sum(map(len, texts.values())) == 676850
    assert all(sha256(raw).hexdigest() == pin for pin, raw in texts.items())
    assert {n["path"] for n in notices if n["kind"] == "reference"} == {
        "docs/FTL.TXT", "docs/GPLv2.TXT", "src/bdf/README", "src/pcf/README", "README.ijg",
    }
