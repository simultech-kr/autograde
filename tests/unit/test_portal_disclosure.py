"""Check supplier-only disclosures against the six offline inputs. Never install or publish to the media."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The offline supplier archives require POSIX", allow_module_level=True)

from scripts import export_portal_components as export
from scripts.portal_components import disclosure, readiness_inventory as ref

PLATFORMS = {
    "ubuntu-amd64": ("linux-x64", "linux-x64-gnu", "x86_64"),
    "ubuntu-arm64": ("linux-arm64", "linux-arm64-gnu", "aarch64"),
    "macos-arm64": ("darwin-arm64", "darwin-arm64", "macosx_11_0_arm64"),
}


@pytest.fixture(scope="module")
def medium():
    supplied = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    root = Path(supplied or Path(__file__).resolve().parents[3] / "output").resolve()
    if not supplied and not all((root / folder).is_dir() for folder in (
            "Autograde-Portal-Review-e0d6c0c18db4", "Autograde-Ubuntu-Field-R10.49.50",
            "Autograde-Python-R10.49.18/operations/offline")):
        pytest.skip("Provide the original portal installers and six offline dependency packs.")
    return root


@pytest.fixture(scope="module")
def reviewed(medium):
    return export.review(medium)


def _pin(item):
    entry, = item["hashes"]
    assert entry["alg"] == "SHA-256"
    return entry["content"]


def _flatten(items):
    for item in items:
        yield item
        yield from _flatten(item.get("components", []))


def _source(medium, edition):
    return (medium / "Autograde-Portal-Review-e0d6c0c18db4/candidate/portal"
            / f"Autograde-Portal-{edition}.zip").read_bytes()


@pytest.mark.parametrize("edition,python", [("standard", 12), ("google", 20)])
@pytest.mark.parametrize("target", PLATFORMS)
def test_profile_only_links_matching_input_files(medium, reviewed, edition, python, target):
    payload, inventory = reviewed
    key = f"{edition}-{target}"
    profile = inventory["profiles"][key]
    assert (profile["edition"], profile["target"]) == (edition, target)
    assert profile["bom"] == f"sbom/{key}.cdx.json"
    raw = payload[profile["bom"]]
    assert sha256(raw).hexdigest() == profile["bom_sha256"]
    bom = json.loads(raw)
    top = bom["metadata"]["component"]
    assert _pin(top) == profile["installer_sha256"] == sha256(_source(medium, edition)).hexdigest()
    assert top["name"] == f"Autograde-Portal-{edition}.zip"
    refs = [top["bom-ref"], *(c["bom-ref"] for c in _flatten(bom["components"]))]
    assert len(refs) == len(set(refs))
    assert bom["compositions"] == [{"aggregate": "incomplete", "assemblies": refs}]
    external, = [item for item in bom["components"] if item["bom-ref"] == "reference-inputs"]
    assert external["name"] == target + ".zip" and _pin(external) == profile["bundle_sha256"]
    pins = profile["dependencies"]
    assert len(pins) == len(set(pins)) == 68 + python
    rows = [inventory["packages"][p] for p in pins]
    npm = {r["name"] for r in rows if r["ecosystem"] == "npm"}
    wheels = {r["name"]: r for r in rows if r["ecosystem"] == "pypi"}
    sharp, swc, wheel_suffix = PLATFORMS[target]
    assert len(wheels) == python and ("google-auth" in wheels) == (edition == "google")
    assert all(wheels[p]["path"].endswith(wheel_suffix + ".whl") for p in ("cffi", "cryptography"))
    assert {p for p in npm if p.startswith(("@next/swc-", "@img/sharp-"))} == {
        "@next/swc-" + swc, "@img/sharp-" + sharp, "@img/sharp-libvips-" + sharp, "@img/sharp-wasm32"}
    assert len(profile["optional_not_in_bundle"]) == 30
    assert not set(profile["optional_not_in_bundle"]) & {r["path"] for r in rows}
    missing = {inventory["packages"][p]["name"] for p in profile["missing_direct_notice"]}
    assert missing == {"@next/env", "@next/swc-" + swc, "@img/sharp-libvips-" + sharp, "client-only", "saxes"}
    for dep, row in zip(external["components"], rows, strict=True):
        assert _pin(dep) == row["sha256"]
        assert (dep["name"], dep["version"]) == (row["name"], row["version"])
        assert ("licenses" in dep) == bool(row["declared"])
        if row["declared"]:
            assert dep["licenses"] == [{"license": {"name": row["declared"], "acknowledgement": "declared"}}]
        for child, notice in zip(dep.get("components", []), row["notices"], strict=True):
            assert (child["type"], child["name"]) == ("file", notice["path"])
            assert child["properties"] == [{"name": "autograde:notice", "value": notice["kind"]}]
            assert _pin(child) != _pin(dep)
            assert _pin(child) == notice["sha256"] == sha256(payload[f"notices/{_pin(child)}.txt"]).hexdigest()


def test_embedded_texts_are_bound_to_their_own_parent(medium, reviewed):
    payload, inv = reviewed
    files = ref.verified_server(BytesIO(_source(medium, "standard")), "standard", ref.release.ARCHIVES["standard"])
    bom = json.loads(payload["sbom/standard-macos-arm64.cdx.json"])
    roots = {c["bom-ref"]: c for c in bom["components"]}
    with ZipFile(BytesIO(files[ref.LAB])) as lab:
        html = lab.read(ref.PAGE)
        lab_notices = json.loads(html.split(b'<script type="application/json" id="data">', 1)[1]
                                 .split(b"</script>", 1)[0])["notices"]
    with ZipFile(BytesIO(files[ref.WHEEL])) as wheel:
        wheel_notices = json.loads(wheel.read(ref.SUPPLEMENT))
    assert len(lab_notices) == 9 and len(wheel_notices) == 5
    for parent, path, originals in (("lab", ref.LAB, lab_notices), ("wheel", ref.WHEEL, wheel_notices)):
        assert _pin(roots[parent]) == sha256(files[path]).hexdigest()
        for item, original in zip(roots[parent]["components"], originals, strict=True):
            assert item["name"] == original["title"] and _pin(item) != _pin(roots[parent])
            assert payload[f"notices/{_pin(item)}.txt"] == original["text"].encode()
    replacement = roots["replacement"]
    assert replacement["version"] == "7.8.6" and "hashes" not in replacement
    pins = {part["name"]: _pin(part) for part in replacement["components"]}
    assert pins == inv["vendor"]["files_sha256"]
    assert payload["notices/" + pins["LICENSE"] + ".txt"] == files[inv["vendor"]["notice_path"]]


def test_no_forged_profile_for_a_different_edition_or_cpu(medium, reviewed):
    _, index = reviewed
    inv = ref.inventory(_source(medium, "standard"), "standard")
    mac = index["profiles"]["standard-macos-arm64"]
    ubuntu = index["profiles"]["standard-ubuntu-arm64"]
    google = index["profiles"]["google-macos-arm64"]
    rows = [index["packages"][p] for p in mac["dependencies"]]
    wrong_version = [dict(row, version="0.0.0") if row["name"] == "cffi" else row for row in rows]
    wrong_name = [dict(row, name="unknown") if row["name"] == "cffi" else row for row in rows]
    for target, pack, packages in (
            ("ubuntu-arm64", mac, rows), ("ubuntu-arm64", ubuntu, rows),
            ("macos-arm64", google, rows), ("macos-arm64", mac, wrong_version), ("macos-arm64", mac, wrong_name)):
        with pytest.raises(ValueError):
            disclosure.profile(inv, target, packages, pack["bundle_sha256"], inv["lab"]["notices"])


def test_all_files_pinned_review_only_and_safe_to_embed(reviewed):
    payload, inventory = reviewed
    assert json.loads(payload["inventory.json"]) == inventory
    assert len(inventory["profiles"]) == 6 and len({p["bundle_sha256"] for p in inventory["profiles"].values()}) == 6
    assert all(inventory[k] is False for k in ("production_approved", "license_review_complete", "full_sbom",
                                               "redistribution_approved", "installed_environment_checked"))
    lines = payload["SHA256SUMS"].decode().splitlines()
    assert lines == [f"{sha256(raw).hexdigest()}  {key}" for key, raw in sorted(payload.items()) if key != "SHA256SUMS"]
    assert set(payload) == ({"SHA256SUMS", "index.html", "inventory.json"}
                            | {row["bom"] for row in inventory["profiles"].values()}
                            | {f"notices/{sha256(data).hexdigest()}.txt" for key, data in payload.items()
                               if key.startswith("notices/")})
    page = export._screen({"test": "</script><script>bad()</script>"}).decode()
    assert page.count("</script>") == 1 and "default-src 'none'" in page
    for tag in ("script", "style"):
        code, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        assert b64encode(sha256(code.encode()).digest()).decode() in page


def test_recheck_is_read_only_and_refuses_edited_linked_or_extra_files(medium, reviewed, monkeypatch):
    # Reuse the in-memory reconstruction, never edit official media or permanently stage output.
    monkeypatch.setattr(export, "review", lambda path: reviewed)
    with TemporaryDirectory(prefix="ag-notices-") as tmp:
        work = Path(tmp).resolve()
        folder = work / export.FOLDER
        with pytest.raises(FileNotFoundError):
            export.export(medium, folder, check=True)
        assert not folder.exists()
        receipt = export.export(medium, folder)
        assert receipt["files"] == len(reviewed[0])
        stamp = {p: p.stat().st_mtime_ns for p in folder.rglob("*")}
        assert export.export(medium, folder, check=True) == receipt
        assert stamp == {p: p.stat().st_mtime_ns for p in folder.rglob("*")}
        extra = folder / "notices/keep.txt"
        extra.write_bytes(b"untouched")
        with pytest.raises(ValueError):
            export.export(medium, folder, check=True)
        assert extra.read_bytes() == b"untouched"
        extra.unlink()
        old = folder / "inventory.json"
        old.write_bytes(b"edited")
        for check in (False, True):
            with pytest.raises(ValueError):
                export.export(medium, folder, check=check)
            assert old.read_bytes() == b"edited"
        old.unlink()
        same = work / "original"
        same.write_bytes(reviewed[0]["inventory.json"])
        old.symlink_to(same)
        with pytest.raises(ValueError):
            export.export(medium, folder, check=True)
        assert same.read_bytes() == reviewed[0]["inventory.json"] and old.is_symlink()
        assert not list(work.glob(".ag-review-*"))
