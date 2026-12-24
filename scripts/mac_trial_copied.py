"""Reproduce the two Satori files copied by Next.js, without running package code.

Developer command only. This covers the declarations and license in the Satori
directory, not code bundled into @vercel/og. The private @next/font workspace
requires a separate TypeScript and fontkit build, so it has no copy proof here.
"""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha512
import io
import json
import re
import tarfile

if __package__:
    from . import mac_trial_sources as sources, mac_trial_versions as versions
else:
    import mac_trial_sources as sources
    import mac_trial_versions as versions

DIRECTORY = "@vercel/og/satori"
COPY = {"dist/index.d.ts": "index.d.ts", "LICENSE": "LICENSE"}
# SHA-256 of the entire relative path -> digest map in the verified Next 16.4.6 tree.
TREE = "2990715e316f0c6dcd3d953a56429ef36d2830b47e9b4aeef98b5e50fe8840c3"
check = versions.check


def _copy(data, version, integrity):
    check(len(data) <= 3_000_000 and "sha512-" + b64encode(sha512(data).digest()).decode() == integrity)
    seen, files, manifest = set(), {}, None
    total = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for member in archive:
            total += member.size
            check(member.isfile() and not member.issparse() and len(seen) < 64
                  and 0 <= member.size <= 2 << 20 and total <= 8 << 20
                  and re.fullmatch(r"package/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*", member.name)
                  and member.name not in seen)
            seen.add(member.name)
            path = member.name.removeprefix("package/")
            if path == "package.json":
                manifest = json.loads(archive.extractfile(member).read())
            elif path in COPY:
                files[COPY[path]] = sources.digest(archive.extractfile(member).read())
    check(isinstance(manifest, dict) and manifest.get("name") == "satori" and manifest.get("version") == version)
    check(set(files) == set(COPY.values()) and sources.digest(sources.encode(files)) == TREE)
    return files


def generate():
    """Return evidence only after checking the pinned recipe, input and complete copied tree."""
    ref = versions.read_receipt()[DIRECTORY]
    version, integrity = ref["input_version"], ref["integrity"]
    check(ref["kind"] == "reference" and ref["name"] == DIRECTORY and ref["input_name"] == "satori"
          and re.fullmatch(r"\d+\.\d+\.\d+", version))
    _, task = sources._fixed("task")
    recipe = task.decode()
    check(recipe.count(f".target('src/compiled/{DIRECTORY}')") == len(COPY))
    for path in COPY:
        check(f"join(dirname(require.resolve('satori/package.json')), '{path}')" in recipe)
    data = sources._fetch(f"https://registry.npmjs.org/satori/-/satori-{version}.tgz")
    files = _copy(data, version, integrity)
    return {DIRECTORY: dict(spec="satori@" + version, files=files, integrity=integrity)}
