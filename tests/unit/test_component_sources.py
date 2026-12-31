"""Compare the actual offline artifacts with the current installer as read-only inputs."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("The offline archive reader requires POSIX", allow_module_level=True)

from scripts.portal_components import dependency_sources as source, readiness_inventory as current


@pytest.fixture(scope="module")
def media():
    supplied = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    path = Path(supplied or Path(__file__).resolve().parents[3] / "output").resolve()
    if not supplied and not all((path / folder).is_dir() for folder in (
            "Autograde-Portal-Review-e0d6c0c18db4", "Autograde-Ubuntu-Field-R10.49.50", source.medium.ORIGIN)):
        pytest.skip("Supply the reviewed portal installers and offline dependency packs.")
    return path


@pytest.fixture(scope="module")
def installers(media):
    folder = media / "Autograde-Portal-Review-e0d6c0c18db4/candidate/portal"
    inputs = {}
    for edition in ("google", "standard"):
        data = (folder / f"Autograde-Portal-{edition}.zip").read_bytes()
        inv = current.inventory(data, edition)
        files = current.verified_server(BytesIO(data), edition, inv["server_sha256"])
        inputs[edition] = files, inv
    return inputs


@pytest.mark.parametrize("edition,target,total,count,pin", [
    ("standard", "macos-arm64", 80, 157, "2583a79d99739eb6b4734ae0a42b1f465174ccda5e3986822ce67eaced1bf792"),
    ("google", "ubuntu-amd64", 88, 164, "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5"),
])
def test_sources_bound_to_edition_and_original_notice_bytes(media, installers, edition, target, total, count, pin):
    files, inv = installers[edition]
    rows, texts, actual = source.collect(media, edition, target, files, inv)
    assert actual == pin and len(rows) == len({row["member"] for row in rows}) == total
    assert len(texts) == count and all(sha256(raw).hexdigest() == key for key, raw in texts.items())
    assert texts.keys() == {notice["sha256"] for row in rows for notice in row["notices"]}
    node = {p["path"]: p for p in rows if p["ecosystem"] == "npm"}
    python = {p["name"]: p for p in rows if p["ecosystem"] == "pypi"}
    assert len(node) == 68 and not source.medium.QA.keys() & python.keys()
    assert set(python) == {p["name"] for p in inv["python"]["requirements"] if p["applicable"]}
    assert ("google-auth" in python) == (edition == "google")
    assert all(p["notices"] and p["sha256"].encode() in files[current.REQUIREMENTS] for p in python.values())
    assert all(n["path"].startswith("cryptography-50.0.2.dist-info/") for n in python["cryptography"]["notices"])
    assert Counter(n["kind"] for p in node.values() for n in p["notices"]) == {
        "direct": 65, "supplement": 2, "nested": 133}
    assert not node["node_modules/@next/env"]["notices"]
    assert any(n["path"].startswith("package/dist/compiled/") for n in node["node_modules/next"]["notices"])


@pytest.mark.parametrize("target,variant", [
    ("ubuntu-arm64", "linux-arm64-gnu"), ("ubuntu-amd64", "linux-x64-gnu"), ("macos-arm64", "darwin-arm64"),
])
def test_target_requires_exact_native_packages_and_includes_build_deps(installers, target, variant):
    python, node = source._locks(*installers["standard"], target)
    assert len(python) == 12 and len(node) == 68
    assert {p for p in node if "/@next/swc-" in p} == {"node_modules/@next/swc-" + variant}
    assert any(p["dev"] for p in node.values()) and not any("musl" in p for p in node)


def test_wrong_edition_target_and_edited_locks_stop_before_reading_media(media, installers, monkeypatch):
    monkeypatch.setattr(source, "_bundle", lambda *args: pytest.fail("Unexpected archive read"))
    files, inv = installers["standard"]
    for ed, target in (("google", "macos-arm64"), ("standard", "ubuntu-x86")):
        with pytest.raises(ValueError):
            source.collect(media, ed, target, files, inv)
    for key in (current.REQUIREMENTS, current.LOCK):
        with pytest.raises(ValueError):
            source.collect(media, "standard", "ubuntu-arm64", {**files, key: files[key] + b" "}, inv)


def test_artifacts_require_exact_hash_per_package_before_parsing():
    package = "wheels/click-8.5.0-py3-none-any.whl"
    with pytest.raises(ValueError):
        source._wheel(package, b"not a wheel", "0" * 64, {"click": ("8.5.0", {"1" * 64})}, {}, {})
    with pytest.raises(ValueError):
        source._npm("npm/next/next-16.4.6.tgz", b"not a tarball", b"x" * 64,
                    {"node_modules/next": {"integrity": "sha512-wrong"}}, {})
