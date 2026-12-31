"""Small synthetic archives only. No app, signing identity or student data required."""
import json
import os
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts.ide import build_macos_seat as kit

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX private staging and archive checks")


def runtime():
    paths = [*kit.CHANGED, "out/submissionResultMonitor.js", *(f"out/{i}.js" for i in range(75)),
             *(f"node_modules/{i}" for i in range(165))]
    return {key: b"original" for key in paths}


def package(folder, destination):
    with ZipFile(destination, "w") as z:
        for path in [folder, *folder.rglob("*")]:
            z.write(path, str(path.relative_to(folder.parent)))


@pytest.fixture
def stage(tmp_path, monkeypatch, request):
    extension = getattr(request, "param", kit.DEFAULT)
    root = tmp_path.resolve()
    app = root / kit.verified_builds.APP
    manifest = {"version": kit.base.PROGRESS_VERSION, "name": "autograde-vscode"}
    old = kit._encode(manifest)
    index = {"metadata": {}, "components": [
        {"bom-ref": "autograde-extension", **manifest},
        {"bom-ref": "package:" + kit.PACKAGE, **manifest,
         "hashes": [{"alg": "SHA-256", "content": sha256(old).hexdigest()}]},
        {"bom-ref": "other", "version": "1.143.0"}]}
    changed = {key: b"patched" for key in kit.PATCH}
    assets = {kit.META: kit._encode({"extensionVersion": kit.base.PROGRESS_VERSION, "version": "1.143.0"}),
              kit.SBOM: kit._encode(index), kit.PACKAGE: old, **{key: b"before" for key in changed},
              **{kit.EXT + key: data for key, data in runtime().items()}}
    for name, body in assets.items():
        target = app / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    source = root / "input.zip"
    package(app, source)
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr("extension/package.json", kit._encode(dict(manifest, version=extension.version,
                                                               scripts={"test": "never"}, devDependencies={})))
        z.writestr("extension/../../untrusted", "must not extract")
        for key, data in runtime().items():
            z.writestr("extension/" + key, b"updated" if key in kit.CHANGED else data)
    monkeypatch.setattr(kit, "PATCH", {key: sha256(body).hexdigest() for key, body in changed.items()})

    def patch(args, **kwargs):
        assert args[-2:] == ["--app", app] and "NODE_OPTIONS" not in kwargs["env"]
        for path, data in changed.items():
            (app / path).write_bytes(data)
        return SimpleNamespace(stdout=kit._encode({"schema": 1, "privacy": kit.COMPACT, "files": [
            {"path": key, "changed": True, "sha256": value} for key, value in kit.PATCH.items()]}))

    monkeypatch.setattr(kit.subprocess, "run", patch)
    return app, source, stream.getvalue(), "node"


def test_reviewed_delta_and_new_single_archive_match(stage):
    app, source, *_ = stage
    original = source.read_bytes()
    expected, preview, meta = kit._prepare(*stage)
    assert not (app.parent / "untrusted").exists() and source.read_bytes() == original
    assert meta == {"extensionVersion": kit.VERSION, "version": "1.143.0"}
    assert set(expected) == {kit.SBOM, kit.PACKAGE, kit.META, *kit.PATCH, *(kit.EXT + k for k in kit.CHANGED)}
    assert json.loads((app / kit.PACKAGE).read_bytes()) == {"version": kit.VERSION, "name": "autograde-vscode"}
    inventory = json.loads((app / kit.SBOM).read_bytes())
    components = {item["bom-ref"]: item for item in inventory["components"]}
    assert components["autograde-extension"]["version"] == kit.VERSION
    assert components["other"]["version"] == "1.143.0"
    for key in (kit.PACKAGE, *kit.PATCH):
        item = components[("package:" if key == kit.PACKAGE else "file:") + key]
        assert item["hashes"] == [{"alg": "SHA-256", "content": expected[key]}]
    destination = app.parent / kit.ZIP
    package(app, destination)
    pin, size = kit._check_archive(destination, expected, preview, app)
    assert pin == kit._digest(destination) and size > 0


@pytest.mark.parametrize("stage", [kit.Extension.RECOVERY], indirect=True)
def test_recovery_runtime_uses_its_own_version_and_inventory(stage):
    app, source, *_ = stage
    original = source.read_bytes()
    with pytest.raises(ValueError):
        kit._prepare(*stage)
    recovery = kit.Extension.RECOVERY
    expected, preview, meta = kit._prepare(*stage, extension=recovery)
    assert source.read_bytes() == original
    assert meta["extensionVersion"] == "0.5.46"
    assert json.loads((app / kit.PACKAGE).read_bytes())["version"] == recovery.version
    index = json.loads((app / kit.SBOM).read_bytes())
    assert [c["version"] for c in index["components"][:3]] == ["0.5.46", "0.5.46", "1.143.0"]
    destination = app.parent / kit.ZIP
    package(app, destination)
    with pytest.raises(ValueError):
        kit._check_archive(destination, expected, preview, app)
    assert kit._check_archive(destination, expected, preview, app, extension=recovery)[0] == kit._digest(destination)


def test_only_registered_versions_can_select_an_extension():
    assert kit.VERSION == "0.5.45"
    assert kit.EXTENSIONS[kit.VERSION].file == kit.VSIX
    assert kit.EXTENSIONS[kit.VERSION].pin == kit.VSIX_PIN
    assert kit.EXTENSIONS["0.5.46"] is kit.Extension.RECOVERY
    recovery = kit.Extension.RECOVERY
    assert recovery.file == "Autograde-VSCode-0.5.46-bc8ea4dd/autograde-vscode-0.5.46-local-preview.vsix"
    assert recovery.pin == "bc8ea4dd7a85dc590e404399ea17475e7d021c1ff25da6d7a597d0bc3f2e4684"
    assert "0.5.46/../0.5.45" not in kit.EXTENSIONS
    assert "0.5.47" not in kit.EXTENSIONS


@pytest.mark.parametrize("bad", ["new", "missing", "unexpected", "version", "changed-setting"])
def test_reject_unreviewed_runtime_changes(bad):
    old = {"version": kit.base.PROGRESS_VERSION}
    incoming = {"version": kit.VERSION}
    files = runtime()
    updated = files | dict.fromkeys(kit.CHANGED, b"updated")
    if bad == "new":
        updated["out/new.js"] = b"unexpected"
    if bad == "missing":
        del updated["node_modules/0"]
    if bad == "unexpected":
        updated["node_modules/0"] = b"changed"
    if bad == "version":
        incoming["version"] = "0.5.46"
    if bad == "changed-setting":
        incoming["activationEvents"] = ["*"]
    with pytest.raises(ValueError):
        kit._plan((old, files), (incoming, updated))


@pytest.mark.parametrize("member", [kit.PACKAGE, kit.SBOM, kit.META, *kit.PATCH])
def test_archive_cannot_mix_metadata_or_editor_assets(stage, member):
    app = stage[0]
    expected, preview, _ = kit._prepare(*stage)
    (app / member).write_bytes(b"{}")
    destination = app.parent / kit.ZIP
    package(app, destination)
    with pytest.raises(ValueError):
        kit._check_archive(destination, expected, preview, app)


def test_unexpected_link_does_not_change_external_files(stage):
    app = stage[0]
    target = app / kit.EXT / kit.CHANGED[-1]
    private = app.parent / "private"
    target.rename(private)
    target.symlink_to(private)
    with pytest.raises(ValueError):
        kit._prepare(*stage)
    assert private.read_bytes() == b"original"
    assert json.loads((app / kit.META).read_bytes())["extensionVersion"] == kit.base.PROGRESS_VERSION


def test_output_must_be_new_and_outside_the_sources(tmp_path):
    media = tmp_path.resolve()
    trials = media / "trials"
    for parent in (media / kit.base.MAC, (media / kit.VSIX).parent, trials,
                   media / "Autograde-IDE-Mac-0.5.45-test", media / "Autograde-VSCode-0.5.46-test"):
        parent.mkdir()
        with pytest.raises(ValueError):
            kit._output(parent / "new", media, trials)
    alias = media / "alias"
    alias.symlink_to(media)
    with pytest.raises(ValueError):
        kit._output(alias / "new", media, trials)
    target = media / "result"
    kit._output(target, media, trials)
    with pytest.raises(FileExistsError):
        kit._output(target, media, trials)
