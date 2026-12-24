"""Reproduce Next's copy_vendor_react from authenticated npm bytes, without executing JS."""
from base64 import b64encode
from hashlib import sha512
import io
import json
import re
import tarfile

if __package__:
    from . import mac_trial_sources as sources
else:
    import mac_trial_sources as sources

_FIELDS = ("name", "main", "exports", "dependencies", "peerDependencies", "browser")
_REQUIRE = re.compile(rb"""require\(["'](react|react-dom|scheduler)["']\)""")


def _check(ok):
    if not ok:
        raise ValueError("Next.js에 포함된 React 파일과 고정된 빌드 입력이 일치하지 않습니다.")


def _locked(root, packages, name, suffix):
    # Only the root importer of this pinned pnpm lockfile supplies these aliases.
    alias = name + suffix + "-builtin"
    matches = re.findall(rf"^      {alias}:\n        specifier: npm:{name}@([0-9a-z.-]+)\n"
                         rf"        version: {name}@\1(?:\(react@[0-9a-z.-]+\))?$", root, re.M)
    _check(len(matches) == 1)
    version = matches[0]
    channel = "experimental" if suffix else "canary"
    _check(re.fullmatch(rf"\d+\.\d+\.\d+-{channel}-[0-9a-f]{{8}}-\d{{8}}", version))
    sri = re.findall(rf"^  {name}@{re.escape(version)}:\n"
                     r"    resolution: \{integrity: (sha512-[A-Za-z0-9+/]{86}==)\}$", packages, re.M)
    _check(len(sri) == 1)
    return version, sri[0]


def _tree(name, suffix, version, sri, removed):
    data = sources._fetch(f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz")
    _check(len(data) <= 3_000_000 and "sha512-" + b64encode(sha512(data).digest()).decode() == sri)
    files, seen = {}, set()
    total = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            _check(member.isfile() and not member.issparse() and
                   re.fullmatch(r"package/(?:cjs/)?[A-Za-z0-9_][A-Za-z0-9_.-]*", member.name))
            path = member.name.removeprefix("package/")
            total += member.size
            _check(path not in seen and len(seen) < 64 and 0 <= member.size <= 2_000_000 and total <= 12_000_000)
            seen.add(path)
            if path == "README.md" or (name == "react-dom" and path in removed):
                continue
            _check(re.fullmatch(r"LICENSE|[^/]+\.(?:json|js)|cjs/[^/]+\.(?:js|map)", path))
            raw = archive.extractfile(member).read()
            if path == "package.json":
                meta = json.loads(raw)
                _check(meta.get("name") == name and meta.get("version") == version)
                meta["name"] = name + suffix + "-builtin"
                # JS JSON.stringify omits undefined keys but preserves the order of nested exports.
                raw = json.dumps({k: meta[k] for k in _FIELDS if k in meta},
                                 indent=2, ensure_ascii=False).encode()
            elif name != "scheduler" and path.startswith("cjs/"):
                raw = _REQUIRE.sub(rb'require("next/dist/compiled/\1' + suffix.encode() + b'")', raw)
            files[path] = raw
    _check(all(files.get(k) for k in ("package.json", "index.js", "LICENSE")) and
           any(k.startswith("cjs/") and k.endswith(".js") for k in files))
    return files


def verify(lock: str, task: str, read_tree) -> dict[str, tuple[str, str, str]]:
    """Return directory -> (registry name, npm version, SRI) only after six complete tree matches."""
    for key, value in (("lock", lock), ("task", task)):
        _check(sources.digest(value.encode()) == sources.FIXED[key][1])
    root = re.split(r"^  \S", lock.split("\n  .:\n", 1)[1], maxsplit=1, flags=re.M)[0]
    packages = lock.split("\npackages:\n", 1)[1].split("\nsnapshots:\n", 1)[0]
    removed = set(re.findall(r"'([^']+)'", task.split("const itemsToRemove = [", 1)[1].split("]", 1)[0]))
    _check(len(removed) == 10)
    verified = {}
    for name in ("react", "react-dom", "scheduler"):
        for suffix in ("", "-experimental"):
            directory = name + suffix
            version, sri = _locked(root, packages, name, suffix)
            expected = _tree(name, suffix, version, sri, removed)
            _check(read_tree(directory) == expected)
            verified[directory] = (name, version, sri)
    return verified
