"""No installation or cache required. Compare four ZIPs with one sealed inventory in memory."""
from base64 import b64encode
from hashlib import sha256, sha512
import json
import os
from pathlib import Path
import re

import pytest

from scripts.portal_offline import cache_path
from scripts.portal_update import deadlines_release, interruptions_release as release, rehearsal_inputs as inputs


@pytest.fixture(scope="module")
def media():
    location = os.getenv("AUTOGRADE_SOURCE_TEST_KITS") or os.getenv("AUTOGRADE_ASSISTED_MEDIA")
    path = Path(location or Path(__file__).resolve().parents[3] / "output").resolve()
    if not location and not (path / "Autograde-Components-3d1ca87cd4ba/inventory.json").is_file():
        pytest.skip("Supply the reviewed school inventory and both portal versions.")
    return path


def test_exact_build_inputs_without_reading_any_cache(media, monkeypatch):
    actual, read = [], inputs._read

    def observe(path, limit):
        actual.append(path.relative_to(media).as_posix())
        return read(path, limit)

    monkeypatch.setattr(inputs, "_read", observe)
    result = inputs.catalog(media)
    versions = ("3d1ca87cd4ba", "e27cbae6b282")
    editions = ("standard", "google")
    assert sorted(actual) == sorted(["Autograde-Components-3d1ca87cd4ba/inventory.json"] + [
        f"Autograde-Portal-Review-{v}/candidate/portal/Autograde-Portal-{e}.zip"
        for v in versions for e in editions])
    assert set(result) == {"installers", "packages"}
    assert result["installers"] == {
        release.INSTALLERS[edition, n]: dict(release=version, edition=edition,
            server_sha256=(deadlines_release if n == 1 else release).ARCHIVES[edition])
        for n, version in enumerate(versions, 1) for edition in editions}
    cache = result["packages"]
    targets = ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")
    assert cache.keys() == {f"{ed}-{target}" for target in targets for ed in editions}
    for target in targets:
        for ed, count in (("standard", 12), ("google", 20)):
            profile = cache[f"{ed}-{target}"]
            assert len(profile) == len(set(profile.values())) == 68 + count
            assert sum(path.startswith("wheels/") for path in profile) == count
            assert sum(bool(re.fullmatch("npm/_cacache/content-v2/sha512/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{124}",
                                         name)) for name in profile) == 68
            assert not any("pytest" in path or "playwright" in path for path in profile)
        assert cache["standard-" + target].items() < cache["google-" + target].items()
    assert len({frozenset(cache["standard-" + t]) for t in targets}) == 3
    raw = json.dumps(result, sort_keys=True, separators=(",", ":")).encode()
    assert sha256(raw).hexdigest() == "47a28991cb664cea664a67544e8ae59906a212094816838ea2938ac40a55adfa"


def _npm(integrity):
    return dict(name="@scope/test", path="node_modules/@scope/test", version="1.0.0",
                member="npm/@scope/test/test-1.0.0.tgz", integrity=integrity)


def test_content_address_matches_the_existing_offline_reader():
    body = b"example package"
    item = _npm("sha512-" + b64encode(sha512(body).digest()).decode())
    assert inputs._npm_path(item, item) == cache_path(item["member"], body).as_posix()


@pytest.mark.parametrize("value", ["sha256-" + "A"*86 + "==", "sha512-A", "sha512-" + "/"*86 + "==",
                                   "sha512-" + "A"*86 + "=!", "sha512-" + "A"*86 + "==\n"])
def test_malformed_or_noncanonical_integrity_is_rejected(value):
    with pytest.raises(ValueError):
        inputs._npm_path(_npm(value), _npm(value))


@pytest.mark.parametrize("name,folder", [
    ("inventory.json", "3d1ca87cd4ba"),
    *((f"Autograde-Portal-{ed}.zip", v) for ed in ("standard", "google")
      for v in ("3d1ca87cd4ba", "e27cbae6b282")),
])
def test_each_original_must_match_its_own_fingerprint(media, monkeypatch, name, folder):
    read = inputs._read

    def different(path, limit):
        data = read(path, limit)
        return data + b" " if name == path.name and folder in str(path) else data

    monkeypatch.setattr(inputs, "_read", different)
    with pytest.raises(ValueError):
        inputs.catalog(media)


@pytest.mark.parametrize("field", ["source/web/package-lock.json", "source/release/server-requirements.txt"])
def test_even_a_parseable_lock_change_blocks_reuse_between_versions(media, monkeypatch, field):
    verified = inputs.verified_server

    def changed(bundle, edition, pin):
        files = verified(bundle, edition, pin)
        if pin == release.ARCHIVES["google"]:
            files[field] += b"\n"
        return files

    monkeypatch.setattr(inputs, "verified_server", changed)
    with pytest.raises(ValueError):
        inputs.catalog(media)


@pytest.mark.parametrize("change", ["qa", "path", "duplicated", "target", "integrity", "missing"])
def test_reject_inconsistent_profile_even_with_an_updated_inventory_pin(media, monkeypatch, change):
    path = media / "Autograde-Components-3d1ca87cd4ba/inventory.json"
    inventory = json.loads(path.read_bytes())
    profile = inventory["profiles"]["standard-macos-arm64"]
    data = [inventory["packages"][pin] for pin in profile["dependencies"]]
    python = next(row for row in data if row["ecosystem"] == "pypi")
    npm = next(row for row in data if row["ecosystem"] == "npm")
    if change == "qa":
        python.update(name="pytest", path="pytest.whl", member="wheels/pytest.whl")
    elif change == "path":
        python.update(path="../file.whl", member="wheels/../file.whl")
    elif change == "duplicated":
        profile["dependencies"][0] = profile["dependencies"][1]
    elif change == "target":
        profile["target"] = "ubuntu-amd64"
    elif change == "integrity":
        npm["integrity"] = "sha512-" + "A"*86 + "=="
    else:
        del inventory["profiles"]["standard-ubuntu-amd64"]
    raw = json.dumps(inventory).encode()
    original = inputs._read
    monkeypatch.setattr(inputs, "INVENTORY", sha256(raw).hexdigest())
    monkeypatch.setattr(inputs, "_read", lambda f, n: raw if f == path else original(f, n))
    with pytest.raises(ValueError):
        inputs.catalog(media)
