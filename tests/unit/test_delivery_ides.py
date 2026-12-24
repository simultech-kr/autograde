"""Exercise offline IDE delivery checks with small synthetic packages on any OS."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import zipfile

import pytest

spec = importlib.util.spec_from_file_location(
    "delivery_ides", Path(__file__).resolve().parents[2] / "scripts/delivery_ides.py")
ides = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ides)
recipe = ides.recipe
VERSION = "0.5.34"
PYTHON = "3.12.12"
LINUX = f"Autograde-IDE-{VERSION}-linux-x64"
TAR = f"linux-{VERSION}/{LINUX}.tar.gz"
VSIX = f"autograde-vscode-{VERSION}.vsix"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _json(data):
    return json.dumps(data).encode()


def _inputs(root, issue=None):
    # Pins and SBOM are built separately so a change to the archive can be
    # exercised even if its updated outer digest is accepted by the caller.
    pins = {}
    with zipfile.ZipFile(root / VSIX, "w") as archive:
        archive.writestr("extension/package.json", _json({
            "name": "autograde-vscode", "publisher": "autograde", "version": VERSION}))
        archive.writestr("extension/resources/local-python/runtime.json", _json({
            "version": PYTHON, "wasi": "preview1"}))
        for name in recipe.PYTHON_NOTICES:
            archive.writestr("extension/" + name, b"unexpected" if issue == "vsix" else b"Python")
    pins[VSIX] = _sha((root / VSIX).read_bytes())
    review = {"schema": "autograde.classroom-package-review.v1", "extension": VERSION, "python": PYTHON,
              "vsix_sha256": pins[VSIX], "license_review_complete": False, "deployment_ready": False,
              "platforms": {}, "inventory": {}}
    for key, path in (("macos-native", ides.MAC), ("linux-native", TAR)):
        mac = path == ides.MAC
        prefix = "Contents/Resources/" if mac else ""
        component = "autograde-extension"
        runtime = "runtime:" + prefix + recipe.PREFIX + recipe.LOCAL_PYTHON + "runtime.json"
        entries = {prefix + n: b"Python" if n.startswith(recipe.PREFIX) else b"vendor"
                   for n in recipe.required_notices(mac)}
        chromium = next(n for n in entries if n.endswith(".html"))
        entries[chromium] = b"<script>throw 1</script>"
        hashes = {name: _sha(data) for name, data in entries.items()}
        rows = [{"ref": component, "name": "Autograde extension", "version": VERSION,
                 "declarations": ["UNLICENSED"], "notice_paths": []},
                {"ref": runtime, "name": "CPython", "version": "3.11.0" if issue == "runtime" else PYTHON,
                 "declarations": ["NOASSERTION"], "notice_paths": [prefix + recipe.PREFIX +
                                                                    recipe.LOCAL_PYTHON + "notices/NOTICE.txt"],
                 "legacy_license_types": ["PSF-2.0"]}]
        sbom = _json({
            "bomFormat": "CycloneDX", "metadata": {"properties": [{"name": recipe.REVIEW, "value": "false"}]},
            "properties": [{"name": recipe.NOTICE_REF + n, "value": h} for n, h in hashes.items()],
            "components": [{"bom-ref": r["ref"], "name": r["name"], "version": r["version"],
                            "licenses": [{"license": {"name": r["declarations"][0]}}]} for r in rows]})
        entries[prefix + recipe.SBOM] = sbom
        supplemental = prefix + ("secrets.csv" if issue == "wrong_extra" else "PRODUCT_EXTENSION_LICENSE.md")
        entries[supplemental] = b"extra"
        if mac:
            if issue == "missing":
                entries.pop(chromium)
            if issue == "digest":
                entries[chromium] += b"changed"
            if issue == "traversal":
                entries["../NOTICE"] = b"outside"
            with zipfile.ZipFile(root / path, "w") as archive:
                for name, raw in entries.items():
                    info = zipfile.ZipInfo("Autograde IDE.app/" + name)
                    if issue == "symlink" and name == chromium:
                        info.external_attr = 0o120777 << 16
                    archive.writestr(info, raw)
        else:
            (root / path).parent.mkdir()
            with tarfile.open(root / path, "w:gz") as archive:
                for name, raw in entries.items():
                    item = tarfile.TarInfo(LINUX + "/" + name)
                    if issue == "hardlink" and name == chromium:
                        item.type, item.linkname = tarfile.LNKTYPE, "outside"
                        archive.addfile(item)
                    else:
                        item.size = len(raw)
                        archive.addfile(item, io.BytesIO(raw))
        pins[path] = _sha((root / path).read_bytes())
        review["platforms"][key] = {
            "archive_sha256": pins[path], "sbom_sha256": _sha(sbom), "components": rows,
            "notice_sha256": hashes, "supplemental_notice_sha256": {supplemental: _sha(b"extra")},
            "priority": {"UNLICENSED": [component], "NOASSERTION": [runtime]},
            "manual_review": {"missing_declarations": [], "without_notice_paths": [component]}}
        review["inventory"][key] = {
            "components": 2, "license_review_complete": False, "notice_files_verified": len(hashes),
            "sbom_sha256": _sha(sbom), "declarations_needing_review": {"UNLICENSED": 1, "NOASSERTION": 1}}
    if issue == "approval":
        review["deployment_ready"] = True
    if issue == "row":
        review["platforms"]["linux-native"]["components"][0]["name"] = "different"
    if issue == "summary":
        review["inventory"]["macos-native"]["components"] = 3
    body = _json(review)
    (root / ides.REVIEW).write_bytes(body)
    pins[ides.REVIEW] = _sha(body)
    return pins


def test_includes_only_evidence_and_deduplicates_by_exact_bytes(tmp_path):
    root = tmp_path.resolve()
    pins = _inputs(root)
    info, files = ides.inspect_ides(root, VERSION, pins)
    assert ides.inspect_ides(root, VERSION, pins) == (info, files)
    assert not info["deployment_ready"] and not info["license_review_complete"]
    assert info["unique_notices"] == 4 and info["vsix_notices"] == len(recipe.PYTHON_NOTICES)
    assert {a["path"]: a["sha256"] for a in info["artifacts"]} == pins
    assert _sha(files[info["review_path"]]) == pins[ides.REVIEW]
    assert b"PSF-2.0" in files[info["priority_path"]]
    index = json.loads(files[info["index_path"]])
    assert set(index) == {"macos-native", "linux-native", "vsix"}
    for key, summary in info["platforms"].items():
        assert summary["notice_count"] == len(index[key])
        assert summary["unlicensed"] == summary["noassertion"] == summary["without_notice_paths"] == 1
        assert summary["sbom_path"] in files
    for entries in index.values():
        for name, path in entries.items():
            assert path == "notices/ides/text/" + _sha(files[path]) + ".txt"
            if name.endswith(".html"):
                assert files[path] == b"<script>throw 1</script>"
    assert not any(n.endswith((".html", ".zip", ".vsix", ".js", ".py")) for n in files)


@pytest.mark.parametrize("issue", ["vsix", "runtime", "wrong_extra", "missing", "digest", "traversal", "symlink",
                                   "hardlink", "approval", "row", "summary"])
def test_inconsistent_data_even_when_outer_pin_matches(tmp_path, issue):
    root = tmp_path.resolve()
    pins = _inputs(root, issue)
    with pytest.raises(ides.InvalidDelivery):
        ides.inspect_ides(root, VERSION, pins)


@pytest.mark.parametrize("path", [ides.MAC, TAR, VSIX, ides.REVIEW])
def test_all_four_pins_required(tmp_path, path):
    root = tmp_path.resolve()
    pins = _inputs(root)
    pins[path] = "a" * 64
    with pytest.raises(ides.InvalidDelivery, match="SHA-256 mismatch"):
        ides.inspect_ides(root, VERSION, pins)
    del pins[path]
    with pytest.raises(ides.InvalidDelivery, match="four independent"):
        ides.inspect_ides(root, VERSION, pins)


def test_rebuilt_mac_uses_its_own_review_and_original_linux_and_vsix(tmp_path):
    root = tmp_path.resolve()
    pins = _inputs(root)
    original = ides.inspect_ides(root, VERSION, pins)
    rebuilt = root / "rebuilt"
    rebuilt.mkdir()
    for name in (ides.MAC, ides.REVIEW):
        (root / name).rename(rebuilt / name)
    assert ides.inspect_ides(root, VERSION, pins, mac_rebuild=rebuilt) == original
    (rebuilt / ides.REVIEW).rename(root / ides.REVIEW)
    with pytest.raises(ides.InvalidDelivery):
        ides.inspect_ides(root, VERSION, pins, mac_rebuild=rebuilt)


def test_rejects_unexpected_version_before_reading(tmp_path):
    with pytest.raises(ides.InvalidDelivery, match="version"):
        ides.inspect_ides(tmp_path, "../private", {})


@pytest.mark.parametrize("release", ["R10.21", "0.5.37", "0.5.38", "", None])
def test_instructor_rejects_unknown_release_before_reading(tmp_path, release):
    with pytest.raises(ides.InvalidDelivery, match="unknown Mac instructor IDE release"):
        ides.inspect_instructor_mac(tmp_path, tmp_path, release=release)
