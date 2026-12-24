"""Small synthetic inputs exercise the limited, unsigned Linux trial recipe."""
import hashlib
import io
import json
from pathlib import Path
import runpy
import tarfile

import pytest


recipe = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/ide/package-linux-python-demo.py"))
prefix = recipe["PREFIX"]


def _baseline(path, *, symlink=False, change=None):
    inventory = {"bomFormat": "CycloneDX", "properties": [
        {"name": recipe["NOTICE_REF"] + "editor/app/license-update.mjs",
         "value": hashlib.sha256(b"updater").hexdigest()}],
                 "metadata": {"properties": [{"name": recipe["REVIEW"], "value": "false"}]}, "components": [
        {"bom-ref": "autograde-extension", "version": "0.5.26"},
        {"bom-ref": "package:" + prefix + "package.json", "version": "0.5.26"},
    ]}
    if change == "stale-notice":
        inventory["properties"].append({"name": recipe["NOTICE_REF"] + "runtime/LICENSE", "value": "f" * 64})
    if change == "reviewed":
        inventory["metadata"]["properties"][0]["value"] = "true"
    files = {
        "linux-package.json": b'{"extensionVersion":"0.5.26","platform":"linux","arch":"x64","lifecycle":"shared"}',
        "autograde/sbom.cdx.json": json.dumps(inventory).encode(),
        "editor/electron/autograde-ide": b"unchanged executable",
        prefix + "package.json": b'{"version":"0.5.26"}',
        **{prefix + name: b"previous" for name in recipe["DELTA"] - recipe["ADDED"] if name != "package.json"},
        prefix + "resources/local-python/python.wasm": b"same runtime",
        **{key: key.encode() for key in recipe["required_notices"](False)},
        "editor/app/licenses.d.ts": b"module",
        "editor/app/license-update.mjs": b"updater",
    }
    if change == "pre-existing-module":
        files[prefix + "out/practiceExamples.js"] = b"existing"
    if change == "missing-license":
        del files["editor/electron/LICENSES.chromium.html"]
    with tarfile.open(path, "w:gz") as out:
        for name, data in files.items():
            item = tarfile.TarInfo(recipe["BASE"] + "/" + name)
            item.size = len(data)
            out.addfile(item, io.BytesIO(data))
        if symlink:
            item = tarfile.TarInfo(recipe["BASE"] + "/unapproved")
            item.type = tarfile.SYMTYPE
            item.linkname = "../outside"
            out.addfile(item)
    return {**{name: b"updated" for name in recipe["DELTA"]},
            **{name: files[prefix + name] for name in recipe["PYTHON_NOTICES"]},
            "package.json": b'{"version":"0.5.34"}',
            "resources/local-python/python.wasm": b"same runtime"}


def test_refresh_consistent_linux_manifest_sbom_and_portable_files(tmp_path):
    base, output = tmp_path / "old.tar.gz", tmp_path / "new.tar.gz"
    files = _baseline(base)
    previous = base.read_bytes()
    recipe["refresh"](base, output, files)
    assert base.read_bytes() == previous
    with tarfile.open(output) as result:
        def payload(relative):
            return result.extractfile(recipe["NAME"] + "/" + relative).read()

        assert payload("editor/electron/autograde-ide") == b"unchanged executable"
        assert json.loads(payload("linux-package.json"))["extensionVersion"] == "0.5.34"
        sbom = json.loads(payload("autograde/sbom.cdx.json"))
        assert all(row["version"] == "0.5.34" for row in sbom["components"])
        assert sbom["metadata"]["properties"][-1]["value"] == "unsigned-trial"
        assert recipe["notice_records"](sbom) == {
            name: hashlib.sha256(payload(name)).hexdigest() for name in recipe["required_notices"](False)}
        for key, expected in files.items():
            assert payload(prefix + key) == expected
    with pytest.raises(FileExistsError):
        recipe["refresh"](base, output, files)


@pytest.mark.parametrize("change", ["extra", "native", "permissions", "symlink", "stale-history",
                                    "pre-existing-module", "missing-module", "oversized-module",
                                    "stale-notice", "reviewed", "missing-license"])
def test_trial_refuses_unapproved_deltas(tmp_path, change):
    base, output = tmp_path / "old.tar.gz", tmp_path / "new.tar.gz"
    files = _baseline(base, symlink=change == "symlink", change=change)
    if change == "extra":
        files["other.js"] = b"outside approved delta"
    elif change == "missing-module":
        del files["out/practiceExamples.js"]
    elif change == "oversized-module":
        files["out/practiceExamples.js"] = b"X" * (128 * 1024 + 1)
    elif change == "native":
        files["resources/local-python/python.wasm"] = b"unexpected replacement"
    elif change == "permissions":
        files["package.json"] = b'{"version":"0.5.34","capabilities":{"changed":true}}'
    elif change == "stale-history":
        files["out/submissionHistory.js"] = b"previous"
    with pytest.raises(ValueError):
        recipe["refresh"](base, output, files)
