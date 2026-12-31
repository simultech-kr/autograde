"""Small offline fixtures for the classroom lock resolver. No npm CLI is run."""
from base64 import b64encode
from hashlib import sha256, sha512
from io import BytesIO
import json
import tarfile

import pytest

from scripts.classroom55 import npm_graph as graph


def _encode(obj):
    return json.dumps(obj, sort_keys=True).encode()


def _pack(fields, copies=1):
    data = _encode(fields)
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as files:
        for _ in range(copies):
            item = tarfile.TarInfo("package/package.json")
            item.size = len(data)
            files.addfile(item, BytesIO(data))
    return buffer.getvalue()


class Fixture:
    def __init__(self, **root):
        self.app = dict(name="school", version="1.0.0", **root)
        self.rows = {"": dict(self.app)}
        self.lock = dict(name="school", version="1.0.0", packages=self.rows, lockfileVersion=3)
        self.files, self.refs = {}, {}

    def add(self, path, version="1.0.0", *, include=True, metadata=None, copies=1, **fields):
        name = path.split("node_modules/")[-1]
        filename = f"{name.split('/')[-1]}-{version}.tgz"
        contents = dict(name=name, version=version, **fields)
        data = _pack(contents | (metadata or {}), copies)
        row = dict(version=version, resolved=f"https://registry.npmjs.org/{name}/-/{filename}",
                   integrity="sha512-" + b64encode(sha512(data).digest()).decode("ascii"), **fields)
        self.rows["node_modules/" + path] = row
        if include:
            self.files[f"npm/{path}/{filename}"] = data
            self.refs[sha256(data).hexdigest()] = path
        return row

    def run(self, profile="standard/ubuntu-amd64"):
        return graph.resolve(profile, _encode(self.app), _encode(self.lock), self.files, self.refs)


def test_scoped_nested_build_and_runtime_versions_are_not_collapsed():
    app = Fixture(dependencies={"app": "1.0.0"}, devDependencies={"@types/jsdom": "^1.0.0"})
    app.add("app", dependencies={"undici-types": ">=7.24.0 <7.24.7"})
    app.add("@types/jsdom", dependencies={"undici-types": "^8.9.0"}, dev=True)
    app.add("undici-types", "7.24.6")
    nested = "@types/jsdom/node_modules/undici-types"
    app.add(nested, "8.12.3", dev=True)
    result = app.run()
    assert result["edges"] == {
        "classroom:web": ["@types/jsdom", "app"], "app": ["undici-types"],
        "@types/jsdom": [nested], "undici-types": [], nested: [],
    }
    assert (result["counts"]["runtime"], result["counts"]["dev_only"]) == (2, 2)
    assert result["counts"]["dev"] == 1 and result["counts"]["required"] == 3
    del app.rows["node_modules/" + nested]
    with pytest.raises(ValueError, match="range"):
        app.run()


@pytest.mark.parametrize(("profile", "os_name", "cpu"), [
    ("standard/macos-arm64", "darwin", "arm64"),
    ("standard/ubuntu-amd64", "linux", "x64"),
    ("google/ubuntu-arm64", "linux", "arm64"),
])
def test_native_optional_closure_distinguishes_target_and_disabled_descendants(profile, os_name, cpu):
    app = Fixture(dependencies={"next": "1.0.0"})
    app.add("next", optionalDependencies={"native": "1.0.0", "other": "1.0.0", "musl": "1.0.0"})
    app.add("native", os=[os_name], cpu=[cpu], optional=True)
    app.add("musl", os=["linux"], libc=["musl"], include=False, optional=True)
    app.add("other", os=["freebsd"], dependencies={"wasm": "^0.1.0"}, optional=True, include=False)
    app.add("wasm", "0.1.9", optional=True, include=False)
    result = app.run(profile)
    assert result["edges"]["next"] == ["native"]
    assert [(row["target"], row["reason"]) for row in result["excluded"]] == [
        ("musl", "platform"), ("other", "platform"), ("wasm", "platform-parent")]
    assert result["counts"]["excluded_packages"] == 3
    app.rows["node_modules/native"]["cpu"] = ["ppc64"]
    with pytest.raises(ValueError, match="wrong set"):
        app.run(profile)


def test_required_platform_target_cannot_be_elided_as_optional():
    app = Fixture(dependencies={"native": "1.0.0"})
    app.add("native", cpu=["arm64"], optional=True, include=False)
    with pytest.raises(ValueError, match="incompatible"):
        app.run()


def test_optional_peer_omission_differs_from_missing_required_peer():
    app = Fixture(dependencies={"ui": "^1.0.0", "react": "^19.0.0"})
    app.add("ui", peerDependencies={"react": "^18.0.0 || 19.0.0-rc-f0a1-20241001 || ^19.0.0", "sass": "*"},
            peerDependenciesMeta={"sass": {"optional": True}})
    app.add("react", "19.3.0")
    summary = app.run()
    assert summary["edges"]["ui"] == ["react"]
    assert summary["excluded"] == [dict(kind="optional-peer", range="*", reason="optional-peer",
                                        source="node_modules/ui", target="sass")]
    del app.rows["node_modules/react"]
    with pytest.raises(ValueError, match="absent"):
        app.run()


def test_nested_peer_is_not_a_valid_parent_binding():
    app = Fixture(dependencies={"ui": "*"})
    app.add("ui", peerDependencies={"react": "*"})
    app.add("ui/node_modules/react")
    with pytest.raises(ValueError, match="nested peer"):
        app.run()


@pytest.mark.parametrize(("spec", "version", "expected"), [
    ("^0.28.0", "0.29.0", False), ("^0.0.1", "0.0.2", False),
    ("^1.2.3", "1.2.2", False), ("^1.2.3", "1.2.3", True),
    (">=7.24.0 <7.24.7", "7.24.7", False),
    (">= 16.8.0 || 17.x.x || ^18.0.0-0 || ^19.0.0-0", "19.3.0", True),
    ("19.0.0-rc-a2b3-20241021", "19.0.0", False),
])
def test_selected_stable_ranges(spec, version, expected):
    assert graph._ranges(version, spec) is expected


@pytest.mark.parametrize("error", ["archive", "missing", "identity", "lock", "ref", "version", "duplicate",
                                   "metadata", "dangling", "range", "profile", "origin", "libc"])
def test_broken_inventory_never_produces_partial_graph(error):
    app = Fixture(dependencies={"app": "^1.0.0"})
    metadata = {"identity": dict(name="wrong"), "metadata": dict(dependencies={"other": "*"}),
                "libc": dict(libc=["musl"])}.get(error)
    row = app.add("app", metadata=metadata, copies=2 if error == "duplicate" else 1)
    if error == "archive":
        app.files[next(iter(app.files))] += b"!"
    if error == "missing":
        app.files.clear()
    if error == "ref":
        app.refs.clear()
    if error == "lock":
        app.rows[""]["dependencies"] = {}
    if error == "version":
        app.lock["lockfileVersion"] = 2
    if error == "dangling":
        app.add("extra")
    if error == "range":
        app.app["dependencies"]["app"] = "^1.0.0 || unknown"
    if error == "origin":
        row["resolved"] = "https://untrusted.invalid/app.tgz"
    with pytest.raises(ValueError):
        app.run("standard/windows-x64" if error == "profile" else "standard/ubuntu-arm64")
