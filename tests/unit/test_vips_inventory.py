"""Read-only checks of sharp-libvips declarations. No npm or native code is run."""
from base64 import b64encode
from hashlib import sha256, sha512
from io import BytesIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("POSIX supplier review", allow_module_level=True)

from scripts.portal_components import vips_inventory as vips


def test_unreviewed_inventory_stops_before_reading_media(monkeypatch):
    def reject(*args):
        pytest.fail("opened unreviewed media")

    monkeypatch.setattr(vips.upstream, "collect", reject)
    with pytest.raises(ValueError, match="libvips"):
        vips.collect(Path.cwd(), {"release": vips.history_components.VERSION, "profiles": {}})


@pytest.mark.parametrize("change", ["edition", "sha256", "sri", "membership", "member"])
def test_package_must_match_both_digests_and_the_selected_bundle(monkeypatch, change):
    data = b"never executed"
    raw = BytesIO()
    with ZipFile(raw, "w") as archive:
        archive.writestr("libvips.tgz", data)
    pin = sha256(data).hexdigest()
    bundle = sha256(raw.getvalue()).hexdigest()
    monkeypatch.setattr(vips.base.dependency_sources, "_bundle", lambda *_: (raw.getvalue(), bundle))
    profile = dict(edition="google", target="ubuntu-arm64", bundle_sha256=bundle, dependencies=[pin])
    package = dict(member="libvips.tgz", sha256=pin, integrity="sha512-" + b64encode(sha512(data).digest()).decode())
    assert vips._tarball(Path.cwd(), profile, package) == data
    if change == "edition":
        profile["bundle_sha256"] = "0" * 64
    elif change == "sha256":
        package["sha256"] = profile["dependencies"][0] = "1" * 64
    elif change == "sri":
        package["integrity"] = "sha512-" + b64encode(bytes(64)).decode()
    elif change == "membership":
        profile["dependencies"] = []
    else:
        package["member"] = "other.tgz"
    with pytest.raises(ValueError, match="libvips"):
        vips._tarball(Path.cwd(), profile, package)


@pytest.fixture(scope="module")
def media():
    location = os.environ.get("AUTOGRADE_ASSISTED_MEDIA")
    if not location:
        pytest.skip("Set AUTOGRADE_ASSISTED_MEDIA to the local reviewed media root.")
    return Path(location).resolve(strict=True)


@pytest.fixture(scope="module")
def inventory(media):
    return json.loads((media / vips.base.FOLDER / "inventory.json").read_bytes())


def test_six_original_bundles_show_declarations_without_inventing_a_libnsgif_version(media, inventory, monkeypatch):
    accessed = []
    original = vips.base.dependency_sources._bundle

    def record(root, edition, target):
        accessed.append(edition + "-" + target)
        return original(root, edition, target)

    monkeypatch.setattr(vips.base.dependency_sources, "_bundle", record)
    result = vips.collect(media, inventory)
    assert sorted(accessed) == sorted(inventory["profiles"]) and len(accessed) == 6
    assert set(result) == {"macos-arm64", "ubuntu-arm64", "ubuntu-amd64"}
    assert len({row["native_sha256"] for row in result.values()}) == 3
    assert len({row["readme_sha256"] for row in result.values()}) == 3
    for target, row in result.items():
        assert row["package"] == "@img/sharp-libvips-" + vips.upstream._TARGETS[target]
        assert row["declared"] == "LGPL-3.0-or-later" and row["version"] == "1.3.4"
        assert all(row["sha256"] in inventory["profiles"][ed + "-" + target]["dependencies"]
                   for ed in ("google", "standard"))
        assert row["versions_sha256"] == "e2611d5d854815a8b33c8a3d2ec649511a9596ccf16844e8eae7cf81e79881c4"
        assert row["notice_sha256"] == "6f0d5086e3bcbee12bcdacf5878b31d1104002aeecaeb241d3fff466108082fe"
        assert row["notice_url"].endswith("/THIRD-PARTY-NOTICES.md")
        assert (row["source_url"], row["source_sha256"]) == vips.node.LOCKS["versions.properties.txt"]
        assert row["archive_url"].startswith("https://registry.npmjs.org/" + row["package"] + "/-/")
        entries = {item["name"]: item for item in row["components"]}
        assert len(entries) == len(row["components"]) == 29
        assert entries["libvips"]["version"] == "8.18.7"
        assert [name for name, item in entries.items() if not item["version"]] == ["libnsgif"]
        assert all(item["declaration"] for item in entries.values())


def test_rejects_different_build_versions_notice_and_platform(media, inventory):
    target = "macos-arm64"
    profile = inventory["profiles"]["standard-" + target]
    package, = (row for row in inventory["packages"].values() if row["name"] == "@img/sharp-libvips-darwin-arm64")
    files = vips.node._tar(vips._tarball(media, profile, package))
    folder = media / vips.upstream.ARM / "vips"
    spec = (folder / "versions.txt").read_bytes()
    notice = (folder / "notice.txt").read_bytes()
    with pytest.raises(ValueError, match="버전"):
        vips._inspect(target, package, files, spec.replace(b"8.18.7", b"8.18.8"), notice)
    with pytest.raises(ValueError, match="고지"):
        vips._inspect(target, package, files, spec, notice + b"another declaration")
    with pytest.raises(ValueError, match="libvips"):
        vips._inspect("ubuntu-arm64", package, files, spec, notice)
