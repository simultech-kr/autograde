"""Collect original notices for one inspected R10.35 Ubuntu installation, offline.

The caller pins Ubuntu's pip wheel independently of the downloaded wheels.
The index binds the exact inventory bytes. Verify both pins before publication.
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import re
import shutil
import sys
import tarfile
import zipfile

if __package__:
    from . import build_faculty_handoff as faculty, portal_notices_npm as npm, portal_notices_python as python
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_faculty_handoff as faculty
    import portal_notices_npm as npm
    import portal_notices_python as python

reference = faculty.reference
_require = faculty._require
_digest = faculty._digest
KIT_SHA256 = faculty.base.review.FACULTY_EDITOR_KIT


def _locks(kit: bytes, report: dict) -> tuple[bytes, bytes]:
    hashes, _ = faculty._material(kit, report)
    with tarfile.open(fileobj=io.BytesIO(kit), mode="r:gz") as archive:
        def read(name):
            raw = archive.extractfile("Autograde-Institution-Python/source/" + name).read()
            _require(_digest(raw) == hashes[name], "Installation lock digest mismatch")
            return raw

        return read("release/server-requirements.txt"), read("web/package-lock.json")


def _architecture(rows):
    names = {r["name"] for r in rows}
    matches = [cpu for cpu in ("arm64", "x64") if f"@next/swc-linux-{cpu}-gnu" in names]
    _require(len(matches) == 1 and not any("darwin-" in n for n in names), "Expected Linux GNU web packages")
    cpu, = matches
    _require({f"@img/sharp-linux-{cpu}", f"@img/sharp-libvips-linux-{cpu}"} <= names, "Incomplete Linux sharp")
    return {"arm64": "aarch64", "x64": "x86_64"}[cpu]


def _matches_runtime(path, arch):
    """Constrain the R10.35 wheel set to Ubuntu's CPython 3.12 ABI."""
    _, interpreter, abi, platform = path.stem.rsplit("-", 3)
    if platform == "any":
        return abi == "none" and "py3" in interpreter.split(".")
    if not all(re.fullmatch(r"manylinux[0-9_]+_" + arch, tag) for tag in platform.split(".")):
        return False
    return (interpreter == abi == "cp312" or
            (abi == "abi3" and interpreter in {f"cp3{minor}" for minor in range(2, 13)}))


def _python(pins, report, wheels, pip_sha256, arch):
    allowed = python._requirements(pins)
    _require(len(allowed) == 12 and "pip" not in allowed, "Unexpected R10.35 Python pins")
    rows = [r for r in report["components"] if r["ecosystem"] == "python" and r["first_party"] is False]
    versions = {r["name"]: r["version"] for r in rows}
    _require(len(rows) == len(versions) and re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", versions.get("pip", "")),
             "Expected exactly one installed pip tool")
    allowed["pip"] = (versions["pip"], {pip_sha256})
    _require(versions == {n: v for n, (v, _) in allowed.items()}, "Incomplete installed Python dependencies")
    for observed in sorted(rows, key=lambda r: r["name"]):
        name = observed["name"]
        version, hashes = allowed[name]
        _require(observed["status"] == ("tool" if name == "pip" else "present"), "Unexpected Python role")
        paths = list(wheels.glob(f"{name.replace('-', '_')}-{version}-*.whl"))
        _require(len(paths) == 1, f"Expected exactly one wheel for {name}")
        path, = paths
        _require(_matches_runtime(path, arch), "Not a matching Linux CPython 3.12 wheel")
        yield python._wheel(path, observed, hashes)


def _write(output, rows, files, inventory_sha256):
    refs = [name for row in rows for key in ("notices", "nested", "supplements") for name in row.get(key, [])]
    _require(set(refs) == files.keys() and len(refs) == len({p.casefold() for p in files})
             and sum(map(len, files.values())) <= 96 << 20, "Inconsistent notice references")
    for name in files:
        _require(name.startswith(("notices/npm/", "notices/wheels/")) and name.endswith(".txt")
                 and "\\" not in name and not {"", ".", ".."}.intersection(name.split("/")), "Invalid notice path")
    index = dict(schema="autograde.ubuntu-materials.v1", inventory_sha256=inventory_sha256,
                 components=rows, files={name: _digest(raw) for name, raw in files.items()})
    data = (json.dumps(index, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    output.mkdir(mode=0o700)
    try:
        for name, raw in sorted(files.items()):
            path = output / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(raw)
        with (output / "index.json").open("xb") as stream:
            stream.write(data)
    except BaseException:
        shutil.rmtree(output)
        raise
    return dict(components=len(rows), files=len(files), index_sha256=_digest(data))


def collect(kit: Path, inventory: Path, wheels: Path, npm_cache: Path, pip_sha256: str, output: Path):
    output = reference.regular_path(output)
    _require(not output.exists(), "Use a new output directory")
    _require(re.fullmatch("[0-9a-f]{64}", pip_sha256), "Provide an independent pip SHA-256")
    raw = reference._read(kit, 32 << 20)
    _require(_digest(raw) == KIT_SHA256, "Expected the R10.35 faculty editor kit")
    inventory_bytes = reference._read(inventory, 8 << 20)
    report = reference._json(inventory_bytes)
    _require(report["release"] == "R10.35" and all(
        r["ecosystem"] in ("python", "npm") and type(r["first_party"]) is bool for r in report["components"]
    ), "Invalid R10.35 inventory")
    pins, lock = _locks(raw, report)
    portal, files = npm.collect(lock, report, reference.regular_path(npm_cache))
    arch = _architecture(portal)
    rows = []
    for row, direct in _python(pins, report, reference.regular_path(wheels), pip_sha256, arch):
        _require(not files.keys() & direct.keys(), "Duplicate notice path")
        files.update(direct)
        rows.append(row)
    rows.extend(dict(r, group="웹 포털") for r in portal)
    return _write(output, rows, files, _digest(inventory_bytes))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("kit", "inventory", "wheels", "npm-cache", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--pip-sha256", required=True)
    args = parser.parse_args()
    try:
        result = collect(**vars(args))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
