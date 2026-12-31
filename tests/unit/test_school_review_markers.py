"""Scope replies by container, path and release even when npm files are identical."""
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School delivery uses POSIX publication helpers.", allow_module_level=True)

from scripts.school_review import markers


@pytest.fixture
def trial(monkeypatch):
    profiles = {f"{edition}-{target}": dict(dependencies=["c", "n"], missing_direct_notice=["c"])
                for edition in ("google", "standard") for target in ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64")}
    archive = dict(profiles=profiles, packages={
        "c": dict(name="client-only", version="0.0.1", sha256="c"),
        "n": dict(name="next", version="16.4.6", sha256="n"),
    })
    originals = {name: dict(version="0.0.1", declared="MIT", sha256=name[0], archive="https://example.invalid/" + name,
                            embedded_path="package/dist/compiled/" + name,
                            files={"package.json": name, "index.js": "i", extra: "e"},
                            standalone=name == "client-only", notice_files=[],
                            release_notice_confirmed=False, review_required=True)
                 for name, extra in (("client-only", "error.js"), ("server-only", "empty.js"))}
    proof = dict(release=markers.school.VERSION, inventory_sha256=markers.school.INVENTORY,
                 profiles=sorted(profiles), markers=originals, next_sha256="n")
    monkeypatch.setattr(markers.origin, "collect", lambda *_: proof)
    return archive, proof


def test_same_files_have_separate_copy_scopes(tmp_path, trial):
    archive, proof = trial
    result = markers.collect(tmp_path, archive)
    assert result["review_required"] and not result["production_approved"] and not result["redistribution_approved"]
    standalone, client, server = result["copies"]
    assert [row["id"] for row in result["copies"]] == [
        "standalone-client-only", "embedded-client-only", "embedded-server-only"]
    assert standalone["files"] == client["files"] and standalone["npm_sha256"] == client["npm_sha256"]
    assert standalone["archive_path"] == "package/" and client["archive_path"] == "package/dist/compiled/client-only/"
    assert client["package_sha256"] == server["package_sha256"] != standalone["package_sha256"]
    assert len({row["scope_sha256"] for row in result["copies"]}) == 3
    assert not any(row["release_notice_confirmed"] for row in result["copies"])
    assert result == markers.collect(tmp_path, archive)
    proof["markers"]["server-only"]["files"]["index.js"] = "changed"
    changed = markers.collect(tmp_path, archive)["copies"]
    assert changed[:2] == [standalone, client]
    assert changed[2]["scope_sha256"] != server["scope_sha256"]


@pytest.mark.parametrize("key", ["version", "release", "pin", "next", "removed", "missing", "direct", "server"])
def test_different_trace_requires_a_new_review(tmp_path, trial, key):
    archive, proof = trial
    profile = next(iter(archive["profiles"].values()))
    if key == "version":
        archive["packages"]["c"]["version"] = "0.0.2"
    elif key == "release":
        proof["release"] = "other"
    elif key == "pin":
        proof["inventory_sha256"] = "other"
    elif key == "next":
        archive["packages"]["n"]["sha256"] = "other"
    elif key == "removed":
        profile["dependencies"].remove("n")
    elif key == "missing":
        profile["missing_direct_notice"].clear()
    elif key == "direct":
        proof["markers"]["client-only"]["notice_files"].append("LICENSE")
    else:
        proof["markers"]["server-only"]["standalone"] = True
    with pytest.raises(ValueError):
        markers.collect(tmp_path, archive)


def test_real_collector_refuses_unpinned_inventory_before_opening_media(tmp_path):
    with pytest.raises(ValueError):
        markers.collect(tmp_path, {"profiles": {}})
