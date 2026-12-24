"""Exercise the reviewed npm-to-Git differences without any network or installed IDE."""
from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest


legacy = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/ide/check_legacy_origin.py"))
verify = legacy["verify"]
BOOL = "boolbase@1.0.0"
FMT = "format@0.2.2"
TR = "tr46@0.0.3"
LOAD = "load-yaml-file@0.2.0"


def digest(raw):
    return sha256(raw).hexdigest()


def example(owner, monkeypatch):
    name, version = owner.split("@")
    commit, paths, _ = legacy["_COMMITS"][owner]
    package = dict(name=name, version=version, license="ISC" if owner == BOOL else "MIT")
    upstream = package.copy()
    files = {p: ("npm " + p).encode() for p in paths}
    remote = files.copy()
    if owner == BOOL:
        package["scripts"] = {"test": 'echo "Error: no test specified" && exit 1'}
        upstream["scripts"] = {"test": "node tests.js"}
    elif owner == FMT:
        package["homepage"] = "http://samhuri.net/proj/format"
        upstream["homepage"] = "https://samhuri.net/projects/format"
        remote["Readme.md"] = b"updated project readme"
    files["package.json"] = json.dumps(package).encode()
    remote["package.json"] = json.dumps(upstream).encode()
    hashes = {path: digest(raw) for path, raw in files.items()}
    if owner == TR:
        hashes["lib/mappingTable.json"] = legacy["_MAPPING"]
    for path, original in files.items():
        if original != remote[path]:
            monkeypatch.setitem(legacy["_DIFFERENCES"], (owner, path), (digest(original), digest(remote[path])))
    return commit, hashes, package, remote


@pytest.mark.parametrize("owner", [BOOL, FMT, LOAD, TR])
def test_selected_files_and_only_reviewed_differences(owner, monkeypatch):
    commit, hashes, package, remote = example(owner, monkeypatch)
    calls = []

    def fetch(path, expected):
        calls.append(path)
        assert digest(remote[path]) == expected
        return remote[path]

    before = json.dumps(package)
    result = verify(owner, commit, hashes, package, fetch)
    assert json.dumps(package) == before
    assert result["commit"] == commit and "같은 버전" in result["basis"]
    assert sorted(remote) == sorted(calls)
    changed = {"package.json"} if owner == BOOL else {"package.json", "Readme.md"} if owner == FMT else set()
    assert {k for k, v in result["files"].items() if v["state"] == "different"} == changed
    for path in remote:
        record = result["files"][path]
        assert record["git_sha256"] == digest(remote[path])
        assert record["npm_sha256"] == hashes[path]
        assert (record["state"] == "matched") == (path not in changed)
    if owner == TR:
        assert result["files"]["lib/mappingTable.json"]["state"] == "not_compared"


@pytest.mark.parametrize("wrong", ["owner", "commit", "version", "namespace"])
def test_invalid_requests_never_fetch(wrong, monkeypatch):
    commit, hashes, package, _ = example(BOOL, monkeypatch)
    owner = BOOL
    if wrong == "owner":
        owner = "other@1.0.0"
    elif wrong == "commit":
        commit = "a" * 40
    elif wrong == "version":
        package["version"] = "1.0.1"
    else:
        package["name"] = "../boolbase"
    with pytest.raises(ValueError):
        verify(owner, commit, hashes, package, lambda *_: pytest.fail("unexpected fetch"))


@pytest.mark.parametrize("owner,changed", [
    (BOOL, "npm_manifest"), (FMT, "npm_readme"), (FMT, "git_readme"), (FMT, "git_main"),
    (TR, "mapping_table"), (BOOL, "scripts"), (LOAD, "missing"), (LOAD, "license"),
])
def test_unreviewed_difference_is_rejected(owner, changed, monkeypatch):
    commit, hashes, package, remote = example(owner, monkeypatch)
    if changed == "npm_manifest":
        hashes["package.json"] = "a" * 64
    elif changed == "npm_readme":
        hashes["Readme.md"] = "b" * 64
    elif changed == "git_readme":
        remote["Readme.md"] += b"!"
    elif changed == "git_main":
        remote["format.js"] += b"!"
    elif changed == "mapping_table":
        hashes.pop("lib/mappingTable.json")
    elif changed == "scripts":
        package["scripts"]["install"] = "new command"
    elif changed == "missing":
        del hashes["index.js"]
    elif changed == "license":
        package["license"] = "unreviewed"
    with pytest.raises(ValueError):
        verify(owner, commit, hashes, package, lambda path, _: remote[path])
