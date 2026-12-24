"""Bind the Mac trial's actual npm and Next.js manifests to the shipped notice bytes.

The caller authenticates the input archive. No registry, installed tree, code
execution or package cache is used. Source paths, not display names, distinguish
multiple copies. A blank declaration is deliberately different from an inherited
license or an inferred version of a bundled module.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import re
import sys
from zipfile import ZipFile

if __package__:
    from .installation_review import web
    from .portal_notices_npm import _NOTICE
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from installation_review import web
        from portal_notices_npm import _NOTICE
    finally:
        sys.path.pop(0)


_ROOT = ".runtime/Autograde-Institution-Python/source/web/"
_COMPILED = "node_modules/next/dist/compiled/"
# The R10.41 release's check-*.txt binds npm SHA-512 to these upstream sources.
# Do not treat a check sheet, README, version list or declaration as license text.
_UPSTREAM = {
    "@next/env": ("env", ("next-license",)),
    "@next/swc-darwin-arm64": ("swc", ("next-license",)),
    "@img/sharp-libvips-darwin-arm64": ("vips", ("vips-notices", "libvips-license", "nsgif-copying", "lgpl3", "gpl3")),
    "saxes": ("sx", ("sx-license", "sx-authors")),
}


def _require(condition):
    if not condition:
        raise ValueError("Mac trial web manifest or notice mismatch")


def _owner(path):
    prefix, _, suffix = path.rpartition("node_modules/")
    parts = suffix.split("/")
    width = 2 if suffix.startswith("@") else 1
    _require(len(parts) > width and all(p and p not in {".", ".."} for p in parts))
    return prefix + "node_modules/" + "/".join(parts[:width])


def _upstream(item, read):
    if item["name"] not in _UPSTREAM:
        return []
    key, names = _UPSTREAM[item["name"]]
    check = read(f"notices/origins/check-{key}.txt").decode("utf-8").splitlines()
    _require(check and check[0] == item["name"] + " " + item["version"] and item["integrity"] in check)
    paths = [f"origins/{name}.txt" for name in names]
    for path in paths:
        raw = read("notices/" + path)
        _require(b"\0" not in raw and raw.decode("utf-8").strip()
                 and sha256(raw).hexdigest() in check)
    return paths


def _compiled(path, read, links):
    manifest = web._json(read(_ROOT + path))
    # ESM scope marker, not a component. Do not skip any unnamed declaration.
    if (path == _COMPILED + "@babel/runtime/helpers/esm/package.json"
            and manifest == {"type": "module", "dependencies": {}}):
        return None
    name = manifest["name"]
    version, license_name = manifest.get("version", ""), manifest.get("license", "")
    _require(web._NAME.fullmatch(name) and len(name) <= 256 and isinstance(version, str)
             and (not version or web._VERSION.fullmatch(version))
             and re.fullmatch(r"[A-Za-z0-9().+ -]{0,256}", license_name))
    return dict(group="next", name=name, version=version, license=license_name,
                source=_ROOT + path, notices=links.pop(path.rsplit("/", 1)[0], []))


def collect(archive: ZipFile, index: dict) -> tuple[list[dict], dict[str, bytes]]:
    """Reuse numbered portal texts only after matching their origin and bytes."""
    def read(path, limit=1 << 20):
        _require(path in index and 0 < archive.getinfo(path).file_size <= limit)
        data = archive.read(path)
        _require(sha256(data).hexdigest() == index[path][0])
        return data

    try:
        locked = web._expected(read(_ROOT + "package-lock.json", 8 << 20), read(_ROOT + "package.json"))
        present, compiled, links = {}, [], {}
        for full in sorted(index):
            if not full.startswith(_ROOT + "node_modules/"):
                continue
            path = full[len(_ROOT):]
            owner = _owner(path)
            _require(owner in locked)
            evidence = present.setdefault(owner, [])
            if path.startswith(_COMPILED) and path.endswith("/package.json"):
                compiled.append(path)
            if (_NOTICE.fullmatch(path.rsplit("/", 1)[1]) or
                    (owner == "node_modules/@img/sharp-libvips-darwin-arm64"
                     and path in (owner + "/README.md", owner + "/versions.json"))):
                evidence.append(path)

        _require(present and all(r["optional"] or path in present for path, r in locked.items()))
        rows, used = [], set()
        # Match the existing portal_notices_npm.collect ordering by logical path.
        # Path-object ordering is different for some sibling prefixes.
        for number, owner in enumerate(sorted(present), 1):
            item = locked[owner]
            source = _ROOT + owner + "/package.json"
            manifest = web._json(read(source))
            _require(all(manifest.get(key, "") == item[key] for key in ("name", "version", "license")))
            notices = []
            for seq, path in enumerate(present[owner], 1):
                ref = f"npm/{number:04d}/{seq:04d}.txt"
                data = read(_ROOT + path)
                _require(data == read("notices/" + ref) and b"\0" not in data and data.decode("utf-8").strip())
                used.add("notices/" + ref)
                if path.startswith(_COMPILED):
                    links.setdefault(path.rsplit("/", 1)[0], []).append(ref)
                elif _NOTICE.fullmatch(path.rsplit("/", 1)[1]):
                    notices.append(ref)
            if not notices:
                notices = _upstream(item, read)
            rows.append(dict(group="npm", name=item["name"], version=item["version"],
                             license=item["license"], source=source, notices=notices))
        _require(used == {n for n in index if n.startswith("notices/npm/")})
        for path in compiled:
            row = _compiled(path, read, links)
            if row:
                rows.append(row)
        # One notice is shipped without a matching package.json. Identify it by
        # its own path and do not apply @vercel/og's metadata to this subfolder.
        for directory, refs in links.items():
            _require(directory == _COMPILED + "@vercel/og/satori" and len(refs) == 1)
            source = _ROOT + directory + "/LICENSE"
            _require(read(source) == read("notices/" + refs[0]))
            rows.append(dict(group="next", name="@vercel/og/satori", version="", license="",
                             source=source, notices=refs))
        return rows, {}
    except (AttributeError, IndexError, KeyError, RecursionError, TypeError, UnicodeError) as exc:
        raise ValueError("Invalid web evidence in the Mac trial archive") from exc
