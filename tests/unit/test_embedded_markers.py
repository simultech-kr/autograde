"""A matching marker package is a source comparison, not an approval."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("The offline source evidence reader requires POSIX", allow_module_level=True)

from scripts.portal_components import embedded_markers as evidence


@pytest.fixture(scope="module")
def media():
    requested = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    root = Path(requested or evidence.base.ROOT.parent / "output").resolve()
    if not requested and not ((root / evidence.base.FOLDER / "inventory.json").is_file()
                              and all((evidence.CACHE / item).is_file() for item in evidence.INPUTS)):
        pytest.skip("Provide the installation kits and the three pinned npm source inputs.")
    return root


@pytest.fixture(scope="module")
def inventory(media):
    path = media / evidence.base.FOLDER / "inventory.json"
    return json.loads(path.read_bytes()) if path.is_file() else evidence.base.review(media)[1]


def test_current_archives_match_three_original_files_each(media, inventory, monkeypatch):
    before = deepcopy(inventory)
    reader = evidence.sources._bundle
    reads = []

    def track(root, edition, target):
        reads.append(f"{edition}-{target}")
        return reader(root, edition, target)

    monkeypatch.setattr(evidence.sources, "_bundle", track)
    result = evidence.collect(media, inventory)
    assert inventory == before
    assert reads == result["profiles"] == sorted(inventory["profiles"]) and len(reads) == 6
    assert result["release"] == "e0d6c0c18db4"
    assert result["next_sha256"] == evidence.npm.NEXT
    assert inventory["packages"][result["styled_jsx_sha256"]]["name"] == "styled-jsx"
    assert result["static_only"] and result["review_required"]
    assert all(result[key] is False for key in evidence.base.FLAGS)
    assert result["upstream_files"] == {name: evidence.npm.INPUTS[name][1] for name in evidence.INPUTS}
    assert set(result["markers"]) == {"client-only", "server-only"}
    for name, marker in result["markers"].items():
        client = name == "client-only"
        assert marker["standalone"] is client
        assert marker["embedded_path"] == "package/dist/compiled/" + name
        assert marker["version"] == "0.0.1" and marker["declared"] == "MIT"
        assert marker["review_required"] and not marker["release_notice_confirmed"]
        assert marker["notice_files"] == [] and len(marker["alias_files"]) == 2
        assert set(marker["files"]) == {"index.js", "package.json", "error.js" if client else "empty.js"}
        assert marker["files"]["index.js" if client else "empty.js"] == sha256(b"").hexdigest()
        for profile in inventory["profiles"].values():
            assert (marker["sha256"] in profile["dependencies"]) is client
            assert (marker["sha256"] in profile["missing_direct_notice"]) is client
    client = result["markers"]["client-only"]
    assert client["integrity"] == inventory["packages"][client["sha256"]]["integrity"]
    assert result["markers"]["server-only"]["sha256"] == evidence.npm.INPUTS["server-only.tgz"][1]


@pytest.mark.parametrize("change", ["release", "profile", "integrity", "decision"])
def test_review_never_moves_to_changed_inventory(media, inventory, change):
    edited = deepcopy(inventory)
    if change == "release":
        edited["release"] = "abc69d6ee0b9"
    elif change == "profile":
        del edited["profiles"]["standard-ubuntu-amd64"]
    elif change == "integrity":
        edited["packages"][evidence.npm.NEXT]["integrity"] += "x"
    else:
        edited["redistribution_approved"] = True
    with pytest.raises(ValueError):
        evidence.collect(media, edited)


@pytest.mark.parametrize("filename", evidence.INPUTS)
def test_reject_changed_offline_source(media, filename, monkeypatch):
    read = evidence._read

    def altered(path, limit):
        return read(path, limit) + (b"x" if path.name == filename else b"")

    monkeypatch.setattr(evidence, "_read", altered)
    with pytest.raises(ValueError):
        evidence._upstream()


def _tar(names):
    data = BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        for name in names:
            archive.addfile(tarfile.TarInfo(name), BytesIO())
    return data.getvalue()


@pytest.mark.parametrize("standalone", [None, "client-only", "server-only"])
def test_marker_scope_rejects_omissions_duplicates_and_new_notice(standalone):
    prefix = "package/" if standalone else "package/dist/compiled/client-only/"
    paths = [prefix + path for path in ("package.json", "index.js", "empty.js" if standalone == "server-only" else "error.js")]
    if not standalone:
        paths += ["package/package.json", "package/dist/compiled/server-only/index.js",
                  "package/dist/compiled/server-only/empty.js", "package/dist/compiled/server-only/package.json",
                  "package/dist/build/create-compiler-aliases.js", "package/dist/esm/build/create-compiler-aliases.js"]
    assert set(evidence._scan(_tar(paths), standalone)) == set(paths)
    for edited in (paths[1:], paths + [paths[0]], paths + [prefix + "LICENSE"]):
        with pytest.raises(ValueError):
            evidence._scan(_tar(edited), standalone)
