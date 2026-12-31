"""Bind Linux ARM64 references to both actual tarballs without loading native code."""
from io import BytesIO
import json
from pathlib import Path
import tarfile
from zipfile import ZipFile

import pytest

from scripts.portal_inventory import arm_evidence as arm


def test_bad_comparison_archive_stops_before_opening_field_media(monkeypatch):
    monkeypatch.setattr(arm.field, "packages", lambda _: pytest.fail("opened field medium"))
    with pytest.raises(ValueError, match="비교용"):
        arm.collect({}, b"broken ZIP", Path("."))


@pytest.mark.parametrize("change", ["duplicate", "wrong_release", "wrong_field", "missing_target"])
def test_wrong_review_or_missing_arm_target_is_not_silently_matched(monkeypatch, change):
    rows = [{"name": name} for name in (arm.SWC, arm.VIPS)]
    media = dict(release="R10.49.49", field_sha256=arm.field.FIELD_DIGEST, packages=rows)
    if change == "duplicate":
        rows.append(rows[0])
    elif change == "wrong_release":
        media["release"] = "R10.49.48"
    elif change == "wrong_field":
        media["field_sha256"] = "f" * 64
    monkeypatch.setattr(arm.field, "packages", lambda _: iter([("standard/ubuntu-amd64", "", b"")]))
    with pytest.raises(ValueError):
        arm._archives(media, Path("."))


@pytest.mark.parametrize("change", ["amd64", "linux_musl", "wrong_hash", "extra_notice"])
def test_amd64_and_unreviewed_arm_variants_cannot_match_despite_version(change):
    manifest = dict(name=arm.SWC, version="16.4.6", os=["linux"], cpu=["arm64"],
                    libc=["musl" if change == "linux_musl" else "glibc"], license="MIT")
    machine = 62 if change == "amd64" else 183
    header = b"\x7fELF\x02\x01\x01" + bytes(9) + bytes([3, 0, machine, 0])
    pin = arm.digest(header) if change != "wrong_hash" else "e" * 64
    files = {"package.json": json.dumps(manifest).encode(), "sample.node": header}
    if change == "extra_notice":
        files["LICENSE"] = b"new notice"
    raw = BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as archive:
        for name, data in files.items():
            entry = tarfile.TarInfo("package/" + name)
            entry.size = len(data)
            archive.addfile(entry, BytesIO(data))
    row = dict(name=arm.SWC, version="16.4.6", declared="MIT", native_files={"sample.node": pin})
    with pytest.raises(ValueError):
        arm._contents(row, raw.getvalue())


def test_arm_field_matches_manifest_and_comparison_candidates():
    folder = Path(__file__).resolve().parents[3] / "output"
    reference = folder / arm.inventory.REFERENCE
    locks = folder / "Autograde-Portal-Inventory-R10.49.49" / "locks.json"
    if not all(p.is_file() for p in (reference, locks, folder / arm.field.FIELD / (arm.field.FIELD + ".zip"))):
        pytest.skip("Requires the packaging host's .49 field ZIP, inventory and .32 review archive")
    wanted = {r["name"]: r for r in json.loads(locks.read_bytes())["npm"] if r["name"] in arm.COMPARISONS}
    media = dict(release="R10.49.49", field_sha256=arm.field.FIELD_DIGEST, packages=[], archives={})
    for target, path, payload in arm.field.packages(folder):
        if target not in arm.TARGETS:
            continue
        media["archives"][target] = dict(path=path, sha256=arm.digest(payload))
        if not media["packages"]:
            with ZipFile(BytesIO(payload)) as z:
                for member in z.namelist():
                    name = member[4:].rsplit("/", 1)[0]
                    if member.startswith("npm/") and name in wanted:
                        raw = z.read(member)
                        row = arm.field._npm(raw, wanted[name], {}, {})
                        media["packages"].append(dict(**row, member=member, kind="npm",
                                                      targets=sorted(arm.TARGETS), sha256=arm.digest(raw)))
        if media["archives"].keys() == arm.TARGETS:
            break
    actual = arm.collect(media, reference.read_bytes(), folder)
    assert len(actual) == 2 and actual == json.loads(json.dumps(actual))
    results = {r["name"]: actual[r["sha256"]] for r in media["packages"]}
    with ZipFile(reference) as archive:
        for row in actual.values():
            assert row["review_required"] and not row["redistribution_approved"]
            assert not row["license_review_complete"]
            for path in row["sources"] + row["candidate_notice_paths"] + row.get("notice_candidates", []):
                assert path in archive.namelist() and path.endswith((".json", ".txt"))
    swc, vips = results[arm.SWC], results[arm.VIPS]
    assert swc["registry_paths"] == 1469 and len(swc["rust_candidates"]) == 259
    assert swc["notice_counts"]["package"] == 190 and sum(swc["notice_counts"].values()) == 259
    assert swc["unresolved"] == ["parcel_sourcemap-2.1.1", "swc_sourcemap-10.0.2"]
    assert not swc["linked_set_confirmed"] and len(swc["notice_candidates"]) == 166
    assert len(vips["libraries"]) == 29
    assert [lib["name"] for lib in vips["libraries"] if not lib["version"]] == ["libnsgif"]
    assert not vips["libnsgif_binary_version_confirmed"]
