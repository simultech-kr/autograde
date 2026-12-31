"""Offline npm lock v3 graph for the pinned classroom archives.

The caller authenticates the release ZIP. Read package.json as data only.
Only stable versions and the range forms in the reviewed lock are supported.
"""
from base64 import b64encode
from collections import Counter, defaultdict
from hashlib import sha256, sha512
from io import BytesIO
import json
import re
import tarfile


ROOT = "classroom:web"
TARGETS = {
    "macos-arm64": ("darwin", "arm64", None),
    "ubuntu-arm64": ("linux", "arm64", "glibc"),
    "ubuntu-amd64": ("linux", "x64", "glibc"),
}
PLATFORM = ("os", "cpu", "libc")
GROUPS = {"dependencies": "required", "optionalDependencies": "optional",
          "peerDependencies": "peer", "devDependencies": "dev"}
NAME = re.compile(r"(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*")
NUMBER = r"(?:0|[1-9][0-9]{0,15})"
VERSION = rf"{NUMBER}\.{NUMBER}\.{NUMBER}"


def _require(valid, issue):
    if not valid:
        raise ValueError(f"npm · {issue}")


def _unique(items):
    obj = dict(items)
    _require(len(obj) == len(items), "duplicate manifest field")
    return obj


def _json(data):
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    _require(isinstance(obj, dict), "invalid manifest")
    return obj


def _version(text):
    _require(isinstance(text, str) and re.fullmatch(VERSION, text), "unsupported locked version")
    return tuple(map(int, text.split(".")))


def _matches(actual, clause):
    if clause == "*":
        return True
    if re.fullmatch(rf"{NUMBER}\.x\.x", clause):
        return actual[0] == int(clause.split(".")[0])
    if clause.startswith("^"):
        low = _version(clause[1:].removesuffix("-0"))
        stop = 1 if low[0] else 2 if low[1] else 3
        return low <= actual and low[:stop] == actual[:stop]
    if match := re.fullmatch(rf">= *({VERSION})(?: <({VERSION}))?", clause):
        return _version(match[1]) <= actual and (not match[2] or actual < _version(match[2]))
    # The React peer declaration includes an exact RC alternative. A stable
    # target never satisfies that alternative, even at the same base version.
    if re.fullmatch(rf"{VERSION}-rc-[0-9a-z]+-[0-9]+", clause):
        return False
    return _version(clause) == actual


def _ranges(version, spec):
    # Parse all alternatives so an unsupported syntax is never silently ignored.
    actual = _version(version)
    matches = [_matches(actual, s.strip()) for s in spec.split("||")]
    return any(matches)


def _metadata(raw):
    found = None
    try:
        with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as stream:
            for i, member in enumerate(stream):
                _require(i < 50000 and member.offset_data + member.size <= 256 << 20, "oversized archive")
                if re.fullmatch(r"[^/]+/package\.json", member.name):
                    _require(found is None and member.isfile() and member.size <= 1 << 20
                             and member.name.split("/")[0] not in (".", ".."), "invalid package.json entry")
                    found = _json(stream.extractfile(member).read())
    except (OSError, EOFError, tarfile.TarError) as exc:
        raise ValueError("npm · unreadable archive") from exc
    _require(found is not None, "missing package.json")
    return found


def _validate_package(raw, name, entry):
    expected = "sha512-" + b64encode(sha512(raw).digest()).decode("ascii")
    _require(entry["integrity"] == expected, "archive integrity mismatch")
    obj = _metadata(raw)
    _require(obj.get("name") == name and obj.get("version") == entry["version"], "package identity mismatch")
    for field in ("dependencies", "optionalDependencies", "peerDependencies", "peerDependenciesMeta"):
        _require(obj.get(field, {}) == entry.get(field, {}), "package dependencies differ from lock")
    _require(all(obj.get(key) == entry.get(key) for key in PLATFORM), "package platform differs from lock")
    _require(not any(obj.get(k) for k in ("bundledDependencies", "bundleDependencies")), "unsupported bundled package")


def _supports(entry, target):
    for key, value in zip(PLATFORM, target):
        if key not in entry:
            continue
        allow = entry[key]
        _require(isinstance(allow, list) and allow and all(isinstance(s, str) and s and not s.startswith("!")
                                                          for s in allow), "unsupported platform selector")
        if value not in allow:
            return False
    return True


def _declarations(row, root):
    peers = row.get("peerDependenciesMeta", {})
    _require(isinstance(peers, dict) and isinstance(row.get("optionalDependencies", {}), dict),
             "dependency metadata")
    for group, kind in GROUPS.items():
        deps = row.get(group, {})
        _require(isinstance(deps, dict) and (root or kind != "dev" or not deps), "dependency group")
        for name, spec in deps.items():
            _require(NAME.fullmatch(name) and isinstance(spec, str) and 0 < len(spec) <= 256, "dependency")
            if kind == "required" and name in row.get("optionalDependencies", {}):
                continue
            if kind == "peer" and name in peers:
                _require(peers[name] == {"optional": True} and peers[name]["optional"] is True, "peer metadata")
                yield "optional-peer", name, spec
            else:
                yield kind, name, spec


def _lookup(rows, source, name, peer):
    # Resolve from the installed location, not by a single global name map.
    # A peer must resolve at the parent level or above its requesting package.
    prefix = source
    while True:
        path = (prefix + "/" if prefix else "") + "node_modules/" + name
        if path in rows:
            _require(not peer or not source or prefix != source, "nested peer")
            return path
        if not prefix:
            return None
        prefix = prefix.rpartition("/node_modules/")[0]


def _reachable(links):
    seen, todo = set(), [""]
    while todo:
        path = todo.pop()
        if path not in seen:
            seen.add(path)
            todo.extend(links[path])
    return seen


def resolve(profile: str, manifest: bytes, lock: bytes, packages: dict[str, bytes],
            refs: dict[str, str]) -> dict:
    """Check the archive graph against the target, npm integrity and supplied BOM identities."""
    edition, _, system = profile.partition("/")
    _require(edition in {"standard", "google"} and system in TARGETS, "unsupported profile")
    app, catalog = _json(manifest), _json(lock)
    rows = catalog.get("packages")
    _require(catalog.get("lockfileVersion") == 3 and isinstance(rows, dict)
             and isinstance(rows.get(""), dict), "expected lockfile v3")
    for key in ("name", "version"):
        _require(app.get(key) and catalog.get(key) == rows[""].get(key) == app[key], "root identity")
    for key in (*GROUPS, "peerDependenciesMeta"):
        _require(rows[""].get(key, {}) == app.get(key, {}), "root declarations differ from lock")

    members, eligible = {}, {""}
    for path, row in rows.items():
        if not path:
            continue
        chain = path.removeprefix("node_modules/").split("/node_modules/")
        _require(isinstance(row, dict) and path.startswith("node_modules/") and all(map(NAME.fullmatch, chain))
                 and not row.get("link") and not row.get("inBundle"), "invalid lock entry")
        name = chain[-1]
        _version(row.get("version"))
        filename = name.split("/")[-1] + "-" + row["version"] + ".tgz"
        _require(row.get("resolved") == f"https://registry.npmjs.org/{name}/-/{filename}"
                 and isinstance(row.get("integrity"), str), "unexpected lock origin")
        members[path] = "npm/" + path.removeprefix("node_modules/") + "/" + filename
        if _supports(row, TARGETS[system]):
            eligible.add(path)

    links, runtime, all_links = defaultdict(set), defaultdict(set), defaultdict(set)
    dependencies, missing_peers = [], []
    origins = {}
    for source, row in sorted(rows.items()):
        for kind, name, spec in _declarations(row, not source):
            node = _lookup(rows, source, name, kind.endswith("peer"))
            detail = dict(source=source or ROOT, target=name, kind=kind, range=spec)
            if not node:
                _require(kind == "optional-peer", "dependency absent from lock")
                missing_peers.append(dict(detail, reason="optional-peer"))
                continue
            _require(_ranges(rows[node]["version"], spec), "locked version outside declared range")
            all_links[source].add(node)
            origins.setdefault(node, dict(detail, lock_path=node))
            dependencies.append((source, node, kind))
            if node not in eligible:
                continue
            links[source].add(node)
            if kind != "dev":
                runtime[source].add(node)

    active = _reachable(links)
    _require(_reachable(all_links) == set(rows), "unreachable lock entry")
    counts = Counter()
    for source, target, kind in dependencies:
        if source in active:
            if target in active:
                counts[kind] += 1
            else:
                _require(kind in ("optional", "optional-peer"), "required dependency incompatible with platform")
    _require(set(packages) == {members[p] for p in active if p}, "wrong set of npm archives for profile")
    bound = {"": ROOT}
    excluded = [d for d in missing_peers if d["source"] in active or d["source"] == ROOT]
    absent = len(excluded)
    for path in sorted(set(rows) - active):
        _require(rows[path].get("optional") is True, "excluded non-optional package")
        excluded.append(dict(origins[path], reason="platform-parent" if path in eligible else "platform"))
    for path in sorted(active - {""}):
        raw = packages[members[path]]
        _validate_package(raw, path.split("node_modules/")[-1], rows[path])
        ref = refs.get(sha256(raw).hexdigest())
        _require(isinstance(ref, str) and ref and ref not in bound.values(), "missing or ambiguous BOM identity")
        bound[path] = ref
    edges = {bound[p]: sorted(bound[n] for n in links[p]) for p in sorted(active)}
    live = _reachable(runtime)
    counts.update(packages=len(active)-1, runtime=len(live)-1, dev_only=len(active-live),
                  edges=sum(map(len, edges.values())), excluded_packages=len(rows)-len(active),
                  optional_peers_absent=absent)
    return dict(root=ROOT, edges=edges, excluded=excluded, counts=dict(counts),
                dev_only=sorted(bound[p] for p in active-live))
