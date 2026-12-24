"""Offline checks of the pinned Satori declaration and license copy."""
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
    from scripts import mac_trial_copied as copied
finally:
    sys.path.pop(0)

sources = copied.sources


def package(items):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tar:
        for name, data in items:
            member = tarfile.TarInfo("package/" + name)
            if data is None:
                member.type, member.linkname = tarfile.SYMTYPE, "LICENSE"
                tar.addfile(member)
            else:
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
    raw = stream.getvalue()
    return raw, "sha512-" + b64encode(sha512(raw).digest()).decode()


def test_integrity_is_checked_before_opening_the_archive():
    ref = copied.versions.read_receipt()[copied.DIRECTORY]
    assert ref["input_name"] == "satori" and ref["input_version"] == "0.29.0"
    with pytest.raises(ValueError):
        copied._copy(b"not a tar file", ref["input_version"], ref["integrity"])


@pytest.mark.parametrize("case", ["ok", "name", "version", "missing", "changed", "duplicate",
                                  "symlink", "parent", "wrong-recipe", "extra-installed"])
def test_copy_requires_both_exact_files_and_the_reviewed_recipe(monkeypatch, case):
    meta = {"name": "other" if case == "name" else "satori", "version": "0.29.1" if case == "version" else "0.29.0"}
    items = [("package.json", json.dumps(meta).encode()), ("dist/index.js", b"throw Error()"),
             ("dist/index.d.ts", b"types\n"), ("LICENSE", b"license\r\n")]
    expected = {"index.d.ts": sources.digest(items[-2][1]), "LICENSE": sources.digest(items[-1][1])}
    if case == "missing":
        items.pop()
    if case == "changed":
        items[-1] = ("LICENSE", b"license\n")
    if case == "duplicate":
        items.append(items[-1])
    if case == "symlink":
        items.append(("link", None))
    if case == "parent":
        items.append(("../other", b"data"))
    if case == "extra-installed":
        expected["other"] = sources.digest(b"extra")
    raw, integrity = package(items)
    ref = copied.versions.read_receipt()[copied.DIRECTORY]
    ref["integrity"] = integrity
    monkeypatch.setattr(copied.versions, "read_receipt", lambda: {copied.DIRECTORY: ref})
    monkeypatch.setattr(copied, "TREE", sources.digest(sources.encode(expected)))
    task = "".join(f"join(dirname(require.resolve('satori/package.json')), '{name}')"
                   ".target('src/compiled/@vercel/og/satori')" for name in ("LICENSE", "dist/index.d.ts")).encode()
    if case == "wrong-recipe":
        task = task.replace(b"dist/index.d.ts", b"dist/other.d.ts")
    task_url = sources.FIXED["task"][0]
    monkeypatch.setitem(sources.FIXED, "task", (task_url, sources.digest(task)))
    inputs = {task_url: task, "https://registry.npmjs.org/satori/-/satori-0.29.0.tgz": raw}
    monkeypatch.setattr(sources, "_fetch", inputs.__getitem__)
    if case == "ok":
        assert copied.generate() == {"@vercel/og/satori": dict(spec="satori@0.29.0", files=expected, integrity=integrity)}
    else:
        with pytest.raises(ValueError):
            copied.generate()
