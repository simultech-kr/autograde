"""Offline checks for Autograde application aliases, installed manifests and runtime trees."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import zipfile

import pytest


SPEC = importlib.util.spec_from_file_location(
    "origin", Path(__file__).resolve().parents[2] / "scripts/ide/product_manifest_origins.py")
origin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(origin)


@pytest.fixture
def sample(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), "-c", "user.name=QA",
                                        "-c", "user.email=qa@example.invalid", *args])

    files = {
        origin.PROFILE: b'{"name":"autograde-ide-profile"}\n',
        origin.RECIPE: b"throw Error('never execute the recipe')\n",
        origin.INVENTORY: (b"{type: 'application', 'bom-ref': 'autograde-ide', name: 'IDE'},\n"
                           b"{type: 'application', 'bom-ref': 'autograde-extension', name: 'Extension'},\n"),
    }
    git("init", "--template=")
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        monkeypatch.setitem(origin.PINS, name, sha256(content).hexdigest())
    git("-c", "core.autocrlf=false", "add", ".")
    git("commit", "--no-gpg-sign", "-m", "fixture")
    monkeypatch.setattr(origin, "COMMIT", git("rev-parse", "HEAD").decode().strip())
    for name in files:
        (tmp_path / name).unlink()  # Only the committed versions should matter.

    path = tmp_path / origin.VSIX
    manifest = json.dumps({"scripts": {"postinstall": "never-run"}, "name": "수업", "devDependencies": {},
                           "dependencies": {"keep": "1"}}).encode()
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(origin.MEMBER, manifest)
    monkeypatch.setattr(origin, "VSIX_SHA256", sha256(path.read_bytes()).hexdigest())
    monkeypatch.setattr(origin, "MEMBER_SHA256", sha256(manifest).hexdigest())
    return {origin.PROFILE_REF: files[origin.PROFILE],
            origin.EXT_REF: '{\n  "name": "수업",\n  "dependencies": {\n    "keep": "1"\n  }\n}\n'.encode()}


def test_pinned_identities_and_transform(tmp_path, sample):
    evidence = origin.product_evidence(tmp_path, sample, source=tmp_path)
    assert {key: row["kind"] for key, row in evidence.items()} == {
        "autograde-ide": "application", "autograde-extension": "application",
        origin.EXT_REF: "extension", origin.PROFILE_REF: "profile"}
    assert evidence["autograde-extension"]["evidence"]["line"] == 2
    assert evidence[origin.EXT_REF]["evidence"]["runtime_sha256"] == sha256(sample[origin.EXT_REF]).hexdigest()


@pytest.mark.parametrize("ref", [origin.PROFILE_REF, origin.EXT_REF])
def test_changed_archive_bytes_rejected(tmp_path, sample, ref):
    sample[ref] += b" "
    with pytest.raises(ValueError, match=ref):
        origin.product_evidence(tmp_path, sample, source=tmp_path)


@pytest.mark.parametrize("name", list(origin.PINS))
def test_git_blob_mismatch_rejected(tmp_path, sample, monkeypatch, name):
    monkeypatch.setitem(origin.PINS, name, "0" * 64)
    with pytest.raises(ValueError, match=name):
        origin.product_evidence(tmp_path, sample, source=tmp_path)


def test_vsix_and_manifest_pins(tmp_path, sample, monkeypatch):
    monkeypatch.setattr(origin, "MEMBER_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="매니페스트 해시"):
        origin.product_evidence(tmp_path, sample, source=tmp_path)
    (tmp_path / origin.VSIX).write_bytes(b"changed")
    with pytest.raises(ValueError, match="VSIX 해시"):
        origin.product_evidence(tmp_path, sample, source=tmp_path)


EXT = origin.EXT_REF.removesuffix("package.json")
PROFILE = origin.PROFILE_REF.removesuffix("package.json")
TEXT = b"[reference](../relative)\r\n" * 14 + b"[external](https://example.invalid)\n"


def _append(tmp_path, monkeypatch, files):
    path = tmp_path / origin.VSIX
    with zipfile.ZipFile(path, "a") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    monkeypatch.setattr(origin, "VSIX_SHA256", sha256(path.read_bytes()).hexdigest())


@pytest.fixture
def installed(tmp_path, sample, monkeypatch):
    runtime = {"out/extension.js": b'throw Error("never execute module")',
               "media/icon.svg": b"<svg/>", "resources/python/runtime.wasm": b"\0asm",
               "node_modules/utility/index.js": b"module.exports = 42"}
    extras = {"extension/readme.md": TEXT.replace(b"](../", b"](" + origin._README_LINK + b"../"),
              "extension/DEVELOPMENT.md": b"Developer guide", "extension/changelog.md": b"History",
              "extension.vsixmanifest": b"<manifest/>", "[Content_Types].xml": b"<types/>"}
    _append(tmp_path, monkeypatch, extras | {"extension/" + k: v for k, v in runtime.items()})
    runtime.update({"package.json": sample[origin.EXT_REF], "README.md": TEXT})
    return {PROFILE: {"package.json": sha256(sample[origin.PROFILE_REF]).hexdigest()},
            EXT: {k: sha256(v).hexdigest() for k, v in runtime.items()},
            "node_modules/unrelated/": {"ignored": ""}}


def test_compare_runtime_and_git_profile_including_nested_files(tmp_path, sample, installed):
    records = origin.product_evidence(tmp_path, sample, installed=installed, platform="macos-native", source=tmp_path)
    assert origin.PRODUCT_ROOTS == {EXT, PROFILE}
    profile = records[origin.PROFILE_REF]
    assert profile["installed"] == profile["matched"] == profile["direct"] == 1
    assert profile["files"]["package.json"]["commit"] == origin.COMMIT
    ext = records[origin.EXT_REF]
    assert ext["installed"] == ext["matched"] == len(installed[EXT]) == 6
    assert (ext["direct"], ext["transformed"]) == (4, 2)
    assert ext["files"]["package.json"]["recipe_sha256"] == origin.PINS[origin.RECIPE]
    assert ext["files"]["package.json"]["source_sha256"] == origin.MEMBER_SHA256
    assert ext["files"]["README.md"]["source_path"] == "extension/readme.md"
    assert ext["files"]["README.md"]["sha256"] == sha256(TEXT).hexdigest()
    assert ext["files"]["README.md"]["links"] == 14
    for path, item in ext["files"].items():
        assert item["state"] == "matched" and item["origin"] == "vsix"
        assert (item["sha256"] == item["source_sha256"]) == (path not in {"package.json", "README.md"})
    assert all(records[alias]["installed"] == 0 for alias in ("autograde-extension", "autograde-ide"))


def test_platform_readme_variants_are_not_interchangeable(tmp_path, sample, installed):
    def validate(platform):
        return origin.product_evidence(tmp_path, sample, installed=installed, platform=platform, source=tmp_path)

    with pytest.raises(ValueError, match="플랫폼"):
        validate(None)
    with pytest.raises(ValueError, match="README.md"):
        validate("linux-native")
    with zipfile.ZipFile(tmp_path / origin.VSIX) as archive:
        installed[EXT]["README.md"] = sha256(archive.read("extension/readme.md")).hexdigest()
    ext = validate("linux-native")[origin.EXT_REF]
    assert (ext["direct"], ext["transformed"]) == (5, 1)
    assert "transform" not in ext["files"]["README.md"]
    with pytest.raises(ValueError, match="README.md"):
        validate("macos-native")


@pytest.mark.parametrize("root,name,mode", [
    (EXT, "node_modules/utility/index.js", "missing"),
    (EXT, "resources/python/runtime.wasm", "missing"),
    (EXT, "out/extension.js", "changed"),
    (EXT, "README.md", "changed"),
    (EXT, "package.json", "changed"),
    (EXT, "node_modules/utility/unexpected.js", "extra"),
    (EXT, "changelog.md", "extra"),
    (PROFILE, "package.json", "missing"),
    (PROFILE, "other.json", "extra"),
    (PROFILE, "package.json", "changed"),
])
def test_reject_tree_mismatch_even_when_manifest_inputs_match(tmp_path, sample, installed, root, name, mode):
    if mode == "missing":
        del installed[root][name]
    else:
        assert (name in installed[root]) == (mode == "changed")
        installed[root][name] = "f" * 64
    with pytest.raises(ValueError, match=root + name):
        origin.product_evidence(tmp_path, sample, installed=installed, platform="macos-native", source=tmp_path)


def test_no_manifest_only_fallback_with_absent_extension_directory(tmp_path, sample, installed):
    installed.pop(EXT)
    with pytest.raises(ValueError, match=EXT):
        origin.product_evidence(tmp_path, sample, installed=installed, platform="macos-native", source=tmp_path)


@pytest.mark.parametrize("name", ["extension/../file", "extension\\file", "other/name", "extension/PACKAGE.JSON"])
def test_unsafe_vsix_sources_rejected(tmp_path, sample, monkeypatch, name):
    _append(tmp_path, monkeypatch, {name: b"data"})
    with pytest.raises(ValueError, match="VSIX"):
        origin.product_evidence(tmp_path, sample, platform="macos-native", source=tmp_path)


def test_reject_changed_readme_transform(tmp_path, sample, monkeypatch):
    _append(tmp_path, monkeypatch, {"extension/readme.md": b"Unexpected README rewrite"})
    with pytest.raises(ValueError, match="README"):
        origin.product_evidence(tmp_path, sample, platform="macos-native", source=tmp_path)
