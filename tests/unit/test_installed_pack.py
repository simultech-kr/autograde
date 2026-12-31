"""Post-installation reference, component drift, privacy and offline operator packaging."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Only approved POSIX installation targets", allow_module_level=True)

from scripts import build_installed_pack as app, check_gradebook_site as reader
from scripts.installed_pack import cli, npm_tree, sources


@pytest.fixture(scope="module")
def media():
    path = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    folder = Path(path or app.ROOT.parent / "output").resolve()
    if not path and not (folder / sources.source.base.FOLDER).exists():
        pytest.skip("Supply reviewed component media")
    return folder


def archive(rows):
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as out:
        for path, body in rows:
            file = tarfile.TarInfo(path)
            file.size = len(body)
            out.addfile(file, BytesIO(body))
    return stream.getvalue()


def tree(tmp_path):
    package = tmp_path.resolve() / "node_modules/@example/package"
    package.mkdir(parents=True)
    files = {"package.json": b'{"name":"@example/package","version":"1.0.0"}', "index.js": b"good",
             "LICENSE": b"text", "other/asset": b""}
    for path, data in files.items():
        (package / path).parent.mkdir(parents=True, exist_ok=True)
        (package / path).write_bytes(data)
    info = dict(path="node_modules/@example/package", name="@example/package", status="present",
                manifest_sha256=sha256(files["package.json"]).hexdigest())
    pin = sources.npm_digest(archive([("Typed v3/" + name, body) for name, body in files.items()]))
    return package, info, {info["path"]: pin}


@pytest.mark.parametrize("change", ["none", "extra", "modified", "missing", "renamed", "license", "empty",
                                     "link", "hardlink", "folder_link", "nested", "permissions_only"])
def test_compare_all_package_files(tmp_path, change):
    package, row, pins = tree(tmp_path)
    body = package / "index.js"
    if change == "extra":
        (package / "marker").touch()
    if change == "modified":
        body.write_bytes(b"evil")
    if change == "missing":
        body.unlink()
    if change == "renamed":
        body.rename(body.with_name("replacement.js"))
    if change == "license":
        (package / "LICENSE").write_bytes(b"")
    if change == "empty":
        (package / "other/asset").unlink()
    if change == "permissions_only":
        body.chmod(0o600)
    if change in ("link", "hardlink", "folder_link"):
        alias = package / "alias"
        if change == "hardlink":
            alias.hardlink_to(body)
        else:
            alias.symlink_to(body if change == "link" else package / "other")
        with pytest.raises(ValueError):
            npm_tree.verify(tmp_path.resolve(), [row], pins)
        return
    if change == "nested":
        child = package / "node_modules"
        child.mkdir()
        (child / "child").mkdir()
    npm_tree.verify(tmp_path.resolve(), [row], pins)
    assert row["status"] == ("present" if change in ("none", "nested", "permissions_only") else "mismatch")


@pytest.mark.parametrize("paths", [["first/package.json", "second/index.js"], ["root/package.json", "root/../bad"],
                                    ["a/package.json", "a/package.json"], ["pkg/index.js"]])
def test_invalid_archives(paths):
    with pytest.raises(ValueError):
        sources.npm_digest(archive([(name, b"body") for name in paths]))


def test_semver_replacement_is_deliberately_scoped():
    key = npm_tree.REPLACED + "index.js"
    payload = archive([("p/package.json", b"{}"), ("p/" + key, b"upstream")])
    pin = sha256(b"vendored").hexdigest()
    actual = sources.npm_digest(payload, {"index.js": pin})
    assert actual != sources.npm_digest(payload)
    assert actual == npm_tree.fingerprint({"package.json": sha256(b"{}").hexdigest(), key: pin})
    with pytest.raises(ValueError):
        sources.npm_digest(payload, {"LICENSE": pin})


@pytest.mark.parametrize(("name", "installed", "available", "result"), [
    ("@emnapi/runtime", False, True, "optional_absent"), ("@img/sharp-wasm32", False, True, "optional_absent"),
    ("@next/swc-linux-arm64-gnu", False, True, "missing"), ("sharp", False, True, "missing"),
    ("@next/swc-darwin-arm64", False, False, "optional_absent"),
    ("@next/swc-darwin-arm64", True, False, "foreign"),
])
def test_platform_specific_rules(tmp_path, name, installed, available, result):
    row = dict(name=name, path="node_modules/" + name, optional=True, status="present" if installed else "optional_absent")
    npm_tree.verify(tmp_path.resolve(), [row], {row["path"]: "unused"} if available else {})
    assert row["status"] == result


@pytest.mark.parametrize(("host", "machine", "deploy", "accepted"), [
    ("linux", "x86_64", "ubuntu", "ubuntu-amd64"), ("linux", "aarch64", "ubuntu", "ubuntu-arm64"),
    ("darwin", "arm64", "macos", "macos-arm64"), ("linux", "x86_64", "macos", None),
    ("darwin", "x86_64", "macos", None), ("linux", "armv7l", "ubuntu", None),
    ("linux", "aarch64", "unexpected", None), ("linux", "x86_64", "ubuntu-22", None),
])
def test_actual_platform_required(monkeypatch, host, machine, deploy, accepted):
    monkeypatch.setattr(cli, "sys", SimpleNamespace(platform=host))
    monkeypatch.setattr(cli, "os", SimpleNamespace(uname=lambda: SimpleNamespace(machine=machine)))
    version = "22.04" if deploy == "ubuntu-22" else "24.04"
    monkeypatch.setattr(cli.platform, "freedesktop_os_release", lambda: {"ID": "ubuntu", "VERSION_ID": version})
    if accepted:
        assert cli.target(deploy) == accepted
    else:
        with pytest.raises(cli.Stopped, match="target"):
            cli.target(deploy.split("-")[0])


@pytest.fixture
def mock_root(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "server"
    root.mkdir(mode=0o700)
    (root / "source").mkdir()
    (root / "run").mkdir()
    (root / reader.MANIFEST).write_bytes(b"{}")
    (root / "installation.json").write_bytes(b"{}")
    (root / "deployment.json").write_bytes(b'{"platform":"macos"}')
    site = SimpleNamespace(MANIFESTS={"standard": reader._digest({})}, MANIFEST=reader.MANIFEST,
                           _dir=reader._dir, _object=reader._object, _digest=reader._digest,
                           _metadata=reader._metadata, _read=reader._read, _inspect=lambda *_: "verified")
    spec = dict(edition="standard", target="macos-arm64", python={}, npm={})
    monkeypatch.setattr(cli, "target", lambda *_: spec["target"])
    return root, site, {"standard-macos-arm64": spec}


@pytest.mark.parametrize("change", ["upgrade", "permissions", "unverified", "release", "between", "root",
                                     "state", "later", "ok"])
def test_stability_checks(mock_root, monkeypatch, change):
    root, site, spec = mock_root
    seen = []

    def collect(*_):
        seen.append(1)
        if len(seen) == 1:
            if change == "root":
                root.rename(root.with_name("different"))
                root.mkdir()
            if change == "state":
                (root / "deployment.json").write_bytes(b"{}")
            if change == "later":
                site._inspect = lambda *_: "web"
        return [len(seen) if change == "between" else 1]

    monkeypatch.setattr(cli, "_read_rows", collect)
    if change == "upgrade":
        (root / "run/upgrade.json").touch()
    if change == "permissions":
        root.chmod(0o755)
    if change == "unverified":
        site._inspect = lambda *_: "source"
    if change == "release":
        (root / reader.MANIFEST).write_bytes(b'{"new":1}')
    if change == "ok":
        assert cli.inspect(*mock_root) == ([1], spec["standard-macos-arm64"])
        assert len(seen) == 2
    else:
        with pytest.raises(cli.Stopped):
            cli.inspect(*mock_root)
        if change in ("upgrade", "permissions", "unverified", "release"):
            assert not seen


@pytest.mark.parametrize("kind", ["npm", "python"])
def test_no_local_name_is_copied_to_output(kind):
    rows = [dict(name="local-private-name", path="path/private", ecosystem=kind, status="unexpected", version="")]
    spec = dict(edition="standard", target="macos-arm64", python={}, npm={})
    result = cli.summary(rows, spec, app.site.VERSION)
    assert result["components"][0]["name"] == f"unexpected-{kind}-1"
    assert "private" not in json.dumps(result) and result["code"] == "difference"
    with pytest.raises(cli.Stopped):
        cli.inventory(rows, spec, app.site.VERSION)


def test_real_catalogue_and_profiles_are_consistent(media):
    assert sources.catalogue(media) == app.catalogue()
    catalogue = json.loads(app.catalogue())
    profiles = sources.select(media, json.loads((app.ASSETS / "baseline.json").read_bytes()))
    assert len(profiles) == 6 and profiles.keys() == catalogue["profiles"].keys()
    assert "undici-types@7.24.6" in catalogue["foreign"] and "undici-types@8.12.3" in catalogue["foreign"]
    for key, spec in profiles.items():
        data = catalogue["profiles"][key]
        assert len(spec["npm"]) == len(data["npm"]) == 68
        assert len(spec["python"]) + 1 == len(data["python"])
        assert sum(not pair[1] for pair in spec["npm"].values()) == 5
        assert all(len(pin) == 64 for kind in ("npm", "python") for pin, _ in spec[kind].values())


def test_reproducible_package_and_protection(media, tmp_path):
    folder = tmp_path.resolve() / app.FOLDER
    output = folder.with_suffix(".zip")
    record = app.build(media, folder)
    assert record == app.build(media, folder, check=True)
    with ZipFile(output) as package:
        assert len(package.namelist()) == 3
        for name, pin in record["entries"].items():
            assert sha256(package.read(app.FOLDER + "/" + name)).hexdigest() == pin
    with pytest.raises(ValueError):
        app.build(media, folder)
    output.unlink()
    assert app.build(media, folder) == record
    output.unlink()
    (folder / "START.html").write_bytes(b"changed")
    with pytest.raises(ValueError):
        app.build(media, folder)
    assert not output.exists()


def test_archive_cannot_override_original_inputs(media):
    data = json.loads((app.ASSETS / "baseline.json").read_bytes())
    data.pop(next(iter(data)))
    with pytest.raises(ValueError):
        sources.select(media, data)
