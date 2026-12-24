"""Offline checks of Next's two React channels. No JS or package scripts are executed."""
from base64 import b64encode
from hashlib import sha512
import io
import json
from pathlib import Path
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_react as react
finally:
    sys.path.pop(0)


def archive(items):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tar:
        for path, contents in items:
            entry = tarfile.TarInfo("package/" + path)
            if contents is None:
                entry.type, entry.linkname = tarfile.SYMTYPE, "../outside"
                tar.addfile(entry)
            else:
                entry.size = len(contents)
                tar.addfile(entry, io.BytesIO(contents))
    data = stream.getvalue()
    return data, "sha512-" + b64encode(sha512(data).digest()).decode()


@pytest.fixture
def build(monkeypatch):
    lock, packages = "\nimporters:\n\n  .:\n    devDependencies:\n", "\npackages:\n\n"
    task = "const itemsToRemove = [" + ",".join(["'static.js'"] + [f"'{i}.js'" for i in range(9)]) + "]"
    registry, trees, proof = {}, {}, {}
    raw = b"""require('react');require("react-dom");require('scheduler');require('react/jsx-runtime')"""
    for name in ("react", "react-dom", "scheduler"):
        for suffix in ("", "-experimental"):
            directory = name + suffix
            alias = directory + "-builtin"
            version = ("0.0.0-experimental" if suffix else "19.3.0-canary") + "-278794d7-20261002"
            package = f"{name}@{version}"
            meta = dict(name=name, version=version, scripts={"start": "unused"}, exports={".": "./index.js"})
            files = {"package.json": json.dumps(meta).encode(), "index.js": raw, "LICENSE": b"license\n",
                     "cjs/library.js": raw}
            if name == "react-dom":
                files["static.js"] = b"omitted"
            data, sri = archive([*files.items(), ("README.md", b"not shipped")])
            registry[f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz"] = data
            lock += f"      {alias}:\n        specifier: npm:{package}\n        version: {package}\n"
            packages += f"  {package}:\n    resolution: {{integrity: {sri}}}\n"
            proof[directory] = name, version, sri
            files.pop("static.js", None)
            files["package.json"] = json.dumps(dict(name=alias, exports=meta["exports"]), indent=2).encode()
            if name != "scheduler":
                files["cjs/library.js"] = (
                    f'require("next/dist/compiled/react{suffix}");require("next/dist/compiled/react-dom{suffix}");'
                    f'require("next/dist/compiled/scheduler{suffix}");' + "require('react/jsx-runtime')").encode()
            trees[directory] = files
    lock += "\n  other:\n" + packages + "\nsnapshots:\n"
    for key, value in (("task", task), ("lock", lock)):
        monkeypatch.setitem(react.sources.FIXED, key, ("", react.sources.digest(value.encode())))
    monkeypatch.setattr(react.sources, "_fetch", registry.__getitem__)
    return lock, task, trees, proof


def test_matches_exact_files_with_aliased_cjs_and_unmodified_scheduler(build):
    lock, task, trees, expected = build
    assert react.verify(lock, task, trees.__getitem__) == expected


@pytest.mark.parametrize("change", ["task", "lock", "license", "manifest", "js", "missing", "extra", "swap"])
def test_proof_is_all_or_nothing(build, change):
    lock, task, trees, _ = build
    group = trees["react-dom-experimental"]
    if change == "task":
        task += " "
    if change == "lock":
        lock += " "
    if change == "license":
        group["LICENSE"] = b"license"
    if change == "manifest":
        group["package.json"] += b"\n"
    if change == "js":
        group["cjs/library.js"] = group["index.js"]
    if change == "missing":
        del group["index.js"]
    if change == "extra":
        group["static.js"] = b"omitted"
    if change == "swap":
        trees["scheduler-experimental"] = trees["scheduler"]
    with pytest.raises(ValueError):
        react.verify(lock, task, trees.__getitem__)


@pytest.mark.parametrize("change", ["duplicate", "traversal", "link", "name", "sri", "version"])
def test_rejects_ambiguous_and_mismatched_tar_inputs(monkeypatch, change):
    manifest = dict(name="other" if change == "name" else "react", version="0" if change == "version" else "1")
    items = [("package.json", json.dumps(manifest).encode()), ("LICENSE", b"test"),
             ("index.js", b"entry"), ("cjs/test.js", b"file")]
    if change == "duplicate":
        items.append(items[0])
    if change == "traversal":
        items.append(("../outside.js", b"unexpected"))
    if change == "link":
        items.append(("alias.js", None))
    data, sri = archive(items)
    monkeypatch.setattr(react.sources, "_fetch", lambda _: data)
    with pytest.raises(ValueError):
        react._tree("react", "", "1", "invalid" if change == "sri" else sri, set())
