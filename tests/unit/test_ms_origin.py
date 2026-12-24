"""Simulate the four Git/npm comparisons without checking out or running upstream code."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location(
    "check_ms_origin", Path(__file__).resolve().parents[2] / "scripts/ide/check_ms_origin.py")
ms = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ms)


def digest(raw):
    return sha256(raw).hexdigest()


@pytest.mark.parametrize("owner", list(ms._PINS))
def test_proof_compares_readme_and_manifest_and_retains_uncertainty(monkeypatch, owner):
    commit, folder, *_ = ms._PINS[owner]
    name, version = owner.rsplit("@", 1)
    package = {"name": name, "version": version}
    contents = {folder + "/README.md": b"intro\nsecond line\n"}
    readme = contents[folder + "/README.md"]
    if folder == "l10n":
        source = release = json.dumps(package).encode()
    else:
        shell = {"name": name, "version": "", "scripts": {"build": "not run"},
                 "dependencies": {"@microsoft/dev-tunnels-ssh": "dev", "external": "1"}}
        source = json.dumps(shell).encode()
        package.update(dependencies={"@microsoft/dev-tunnels-ssh": "~3.12", "external": "1"},
                       author="example", main="./index.js")
        release = json.dumps(package, indent="\t").encode()
        contents.update({
            "package.json": b'{"name":"@microsoft/dev-tunnels-ssh","author":"example"}',
            "version.json": b'{"version":"3.12"}',
            "build.js": b"throw new Error('do not run');",
            folder + "/LICENSE": b"test notice",
        })
        monkeypatch.setattr(ms, "_SSH_RECIPE", {p: digest(contents[p]) for p in ms._SSH_RECIPE})
        monkeypatch.setattr(ms, "_LICENSE", digest(contents[folder + "/LICENSE"]))
        readme = b"intro\r\nsecond line\r\n"
    contents[folder + "/package.json"] = source
    monkeypatch.setitem(ms._PINS, owner, (commit, folder, digest(source), digest(contents[folder + "/README.md"])))
    hashes = {"package.json": digest(release), "README.md": digest(readme)}

    def fetch(path, pin):
        assert digest(contents[path]) == pin
        return contents[path]

    proof = ms.verify(owner, commit, hashes, package, fetch)
    assert proof["commit"] == commit and proof["npm_git_head"] is False
    assert "검토 후보" in proof["basis"]
    assert proof["evidence"] == {path: digest(raw) for path, raw in contents.items()}
    for path in contents:
        with pytest.raises(ValueError, match="원본 검사값"):
            ms.verify(owner, commit, hashes, package, lambda p, pin: contents[p] + b"!" if p == path else contents[p])
    for name in hashes:
        with pytest.raises(ValueError, match="npm 원본"):
            ms.verify(owner, commit, {**hashes, name: "0" * 64}, package, fetch)
    with pytest.raises(ValueError, match="매니페스트"):
        ms.verify(owner, commit, hashes, dict(package, license="invalid"), fetch)


def test_wrong_release_never_fetches():
    def forbidden(*_):
        pytest.fail("unexpected path lookup")

    name = "@vscode/l10n"
    package = dict(name=name, version="0.0.11")
    for owner, commit in ((name + "@0.0.11", "main"), (name + "@0.0.12", "a" * 40),
                          (name + "@0.0.18", ms._PINS[name + "@0.0.18"][0])):
        with pytest.raises(ValueError, match="검토 커밋"):
            ms.verify(owner, commit, {}, package, forbidden)


def test_package_version_cannot_be_applied_to_other_ssh_series():
    recipe = {"package.json": b"{}", "version.json": b'{"version": "3.11"}'}
    with pytest.raises(ValueError, match="버전 계열"):
        ms._ssh_manifest(b"{}", recipe, "3.12.22")
