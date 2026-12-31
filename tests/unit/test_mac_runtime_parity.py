"""Compare web payloads on disk and over synthetic HTTP without launching a server."""
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "isolated/check_mac_runtime_parity.py"


@pytest.fixture
def parity():
    return SimpleNamespace(**runpy.run_path(str(SCRIPT)))


def test_verified_builds_keep_separate_static_pins(parity):
    profiles = parity.STATIC_PROFILES
    assert {release: count for release, count, _ in profiles.values()} == {
        "10.46.1": 32, "10.47.0": 32, "10.48.0": 32, "10.48.1": 32, "10.49.0": 33, "10.49.2": 33,
    }
    assert len({pin for _, _, pin in profiles.values()}) == len(profiles) == 6
    assert profiles["61db4aeeeac14c00b85830dd6696abd20661da100f8758bab47f746de0b380cb"] == (
        "10.49.0", 33, "a72f7a79d0c29c1b61ce27d567f6bbbf679f9e9bea10cd2bb957da7a3a5e0a1f")


@pytest.mark.parametrize("version,count", [("10.48.1", 32), ("10.49.0", 33), ("10.49.2", 33)])
@pytest.mark.parametrize("change", [None, "count", "both-contents", "both-paths", "response",
                                     "mime", "mixed-builds", "unknown-build"])
def test_compare_rejects_equal_but_unreviewed_trees_and_http_mismatches(
        parity, tmp_path, monkeypatch, version, count, change):
    full, small = [tmp_path.resolve() / name for name in ("full", "compact")]
    files = {f"chunk-{i}.js": str(i).encode() for i in range(count)}
    expected = {name: sha256(data).hexdigest() for name, data in files.items()}
    inventory = sha256(json.dumps(expected, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    build = version.encode()
    monkeypatch.setitem(parity.STATIC_PROFILES, sha256(build).hexdigest(), (version, count, inventory))
    if change == "count":
        if count == 32:
            files["extra.js"] = b"unexpected"
        else:
            del files["chunk-0.js"]
    elif change == "both-contents":
        files["chunk-0.js"] = b"replaced"
    elif change == "both-paths":
        files["renamed.js"] = files.pop("chunk-0.js")
    for root in (full, small):
        web = root / parity.WEB
        static = web / ".next/static"
        static.mkdir(parents=True)
        wrong = change == "unknown-build" or (change == "mixed-builds" and root == small)
        (static.parent / "BUILD_ID").write_bytes(b"other" if wrong else build)
        for name, data in files.items():
            (static / name).write_bytes(data)
        marker = web / "node_modules/client-only"
        marker.mkdir(parents=True)
        for name in ("index.js", "package.json"):
            (marker / name).touch()
    for name in parity.EXCLUDED:
        (full / parity.WEB / "node_modules/next/dist/compiled" / name).mkdir(parents=True)

    def fetch(root, path):
        data = files[path.removeprefix("/app/_next/static/")]
        mime = "text/html" if root == small and change == "mime" else "application/javascript"
        return (200, SimpleNamespace(get_content_type=lambda: mime),
                b"unexpected" if root == small and change == "response" else data)

    env = parity.compare.__globals__
    monkeypatch.setitem(env, "TemporaryDirectory", lambda **kwargs: nullcontext(str(tmp_path)))
    monkeypatch.setitem(env, "server", lambda root, home: nullcontext((root / parity.WEB, root)))
    monkeypatch.setitem(env, "page", lambda root, path, seen: path)
    monkeypatch.setitem(env, "fetch", fetch)
    monkeypatch.setitem(env, "check_startup_files", lambda original, seen: 116)
    if change:
        with pytest.raises(parity.ParityError):
            parity.compare(full, small)
    else:
        result = parity.compare(full, small)
        assert result["release"] == version and result["static_files"] == count
        assert result["static_inventory_sha256"] == inventory and not result["production_approved"]
