"""Derive installed-tree references from the six verified supplier bundles, never from a host."""
from hashlib import sha256
from io import BytesIO
import json
import tarfile
from zipfile import ZipFile

from scripts import history_components as source
from scripts.installed_pack import npm_tree
from scripts.portal_components.dependency_sources import _bundle
from scripts.qa_files import _read

require = npm_tree.require


def npm_digest(raw, replacement=None):
    files = {}
    total = 0
    prefix = None
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as tar:
        for member in tar:
            root, _, path = member.name.partition("/")
            prefix = prefix or root
            require(prefix == root and not member.issparse())
            if member.isdir():
                continue
            total += member.size
            require(member.isfile() and len(files) < npm_tree.MAX_FILES and total <= npm_tree.MAX_BYTES
                    and 0 <= member.size <= npm_tree.MAX_FILE and 0 < len(path) <= 1024 and path not in files
                    and all(p not in ("", ".", "..") for p in path.split("/")))
            stream = tar.extractfile(member)
            digest = sha256()
            while chunk := stream.read(256 << 10):
                digest.update(chunk)
            files[path] = digest.hexdigest()
    if replacement:
        prefix = npm_tree.REPLACED
        require({p.removeprefix(prefix) for p in files if p.startswith(prefix)} == set(replacement))
        files.update({prefix + name: pin for name, pin in replacement.items()})
    return npm_tree.fingerprint(files)


def inventory(media):
    folder = media / source.base.FOLDER
    index = source._pinned(folder / "inventory.json", source.INVENTORY)
    require(index["release"] == source.VERSION and len(index["profiles"]) == 6)
    for profile in index["profiles"].values():
        require(sha256(_read(folder / profile["bom"], 512 << 10)).hexdigest() == profile["bom_sha256"])
    return index


def compute(media):
    from scripts.installed_pack.wheels import wheel_digest

    source._inputs(media)
    data = inventory(media)
    payloads = {}
    for profile in data["profiles"].values():
        raw, pin = _bundle(media, profile["edition"], profile["target"])
        require(pin == profile["bundle_sha256"])
        with ZipFile(BytesIO(raw)) as parts:
            for digest in profile["dependencies"]:
                entry = data["packages"][digest]
                member = parts.getinfo(entry["member"])
                require(member.file_size <= 80 << 20)
                if digest in payloads:
                    continue
                body = parts.read(member)
                require(sha256(body).hexdigest() == digest)
                if entry["ecosystem"] == "npm":
                    patch = data["vendor"]["files_sha256"] if entry["name"] == "next" else None
                    payloads[digest] = npm_digest(body, patch)
                else:
                    require(entry["ecosystem"] == "pypi")
                    payloads[digest] = wheel_digest(body)
    require(len(payloads) == 98 and payloads.keys() == data["packages"].keys())
    return (json.dumps(payloads, indent=2, sort_keys=True) + "\n").encode()


def select(media, payloads):
    """Never ship archive bytes, customer addresses or supplier paths to the inspection host."""
    index = inventory(media)
    require(payloads.keys() == index["packages"].keys())
    selections = {}
    for key, profile in index["profiles"].items():
        require(key == profile["edition"] + "-" + profile["target"])
        selected = {"python": {}, "npm": {}, "edition": profile["edition"], "target": profile["target"],
                    "installer": profile["installer_sha256"], "reference": profile["bom_sha256"]}
        for pin in profile["dependencies"]:
            row = index["packages"][pin]
            kind = "npm" if row["ecosystem"] == "npm" else "python"
            identifier = row["path"] if kind == "npm" else row["name"]
            require(identifier not in selected[kind])
            selected[kind][identifier] = [payloads[pin], any(n["kind"] == "direct" for n in row["notices"])]
        require(len(selected["npm"]) == 68 and len(selected["python"]) == (12 if profile["edition"] == "standard" else 20))
        selections[key] = selected
    return selections


def catalogue(media):
    """Build an independent display contract with the correct versions, targets and notice status."""
    data = inventory(media)
    raw = _read(source.ROOT / "web/package-lock.json", 2 << 20)
    rows = json.loads(raw)["packages"]
    locked = sorted(path.rsplit("node_modules/", 1)[-1] + "@" + item["version"]
                    for path, item in rows.items() if path)
    require(len(locked) == len(set(locked)) == 98)
    profiles = {}
    for key, profile in data["profiles"].items():
        require(sha256(raw).hexdigest() == profile["lock_sha256"])
        py = {data["wheel"]["name"]: [data["wheel"]["version"], None]}
        node = {}
        for pin in profile["dependencies"]:
            row = data["packages"][pin]
            name, version = row["name"], row["version"]
            pair = [version, any(n["kind"] == "direct" for n in row["notices"])]
            if row["ecosystem"] == "npm":
                node[name + "@" + version] = pair
            else:
                py[name] = pair
        require(len(py) == profile["python"] + 1 and len(node) == 68 and node.keys() <= set(locked))
        profiles[key] = dict(python=py, npm=node)
    return (json.dumps(dict(profiles=profiles, foreign=locked), sort_keys=True, separators=(",", ":")) + "\n").encode()
