"""Compare published Cargo inputs to their exact upstream source, without executing them."""
from hashlib import sha256
from io import BytesIO
import json
import re
import subprocess
import tarfile
import tomllib

REACT = "a2942732b7959cab5ad382e17eb120458e7ccc75"
PARENT = "ff7445e636429ab26ce3d388535a79c845d88c94"
PARCEL = "a136bd6ba9f1d3cded501ae824341be0a54c5ce3"
SWC = "swc_sourcemap-10.0.2"
SOURCE = {
    "react-code": ("https://codeload.github.com/facebook/react/tar.gz/" + REACT,
                   "b215959fdaf930ac03a2f6f8de61b457e23c75bfa8b4de4b9708a4f475f95ab4"),
    "parcel": ("https://codeload.github.com/parcel-bundler/source-map/tar.gz/" + PARCEL,
               "96c05034adfdea8d96aace85143255a6ae3a4db14c68f5203b40102c7ff68931"),
    "swc-9": ("https://static.crates.io/crates/swc_sourcemap/swc_sourcemap-9.3.4.crate",
              "de08ef00f816acdd1a58ee8a81c0e1a59eefef2093aefe5611f256fa6b64c4d7"),
}
COMMIT_API = "https://api.github.com/repos/facebook/react/commits/" + REACT
PROJECTION = "23ce520e541820cb308839c31554d1a8a52ef8d6b6d3653e7d37d68a1449c850"
LIMIT = 16 << 20


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def compare_commit(raw):
    # API metadata such as human profiles and counters is volatile. Pin the commit,
    # its parent, tree and changed paths only. Never export contributor details.
    obj = json.loads(raw)
    fields = [obj["sha"], [e["sha"] for e in obj["parents"]], obj["commit"]["tree"]["sha"],
              sorted(e["filename"] for e in obj["files"])]
    require(fields[:2] == [REACT, [PARENT]] and
            digest(json.dumps(fields, separators=(",", ":")).encode()) == PROJECTION,
            "React workspace revision or parent mismatch")
    return dict(commit=REACT, parent=PARENT, tree=fields[2], changed=fields[3],
                projection_sha256=PROJECTION, url=COMMIT_API)


def read_file(path, pin, limit=LIMIT):
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= limit, path.name)
    with path.open("rb") as src:
        data = src.read(limit + 1)
    require(len(data) <= limit and digest(data) == pin, "Digest mismatch: " + path.name)
    return data


def material(cache, name, url, pin, fetch):
    require(re.fullmatch(r"[a-z0-9._-]+", name) and name[0].isalnum(), "Unsafe cache name")
    dest = cache / name
    if fetch and not dest.exists():
        raw = subprocess.run(["curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                              "--max-filesize", str(LIMIT), "--max-time", "45", "--", url],
                             check=True, stdout=subprocess.PIPE, timeout=50).stdout
        require(0 < len(raw) <= LIMIT, "Input too large")
        if pin:
            require(digest(raw) == pin, name)
        else:
            compare_commit(raw)
        with dest.open("xb") as file:
            file.write(raw)
    if pin:
        return read_file(dest, pin)
    require(dest.is_file() and not dest.is_symlink() and dest.stat().st_size < LIMIT, name)
    return dest.read_bytes()


def members(data, prefix, keep):
    """Read regular files from an already digest-matched archive, never extract paths."""
    found = {}
    total = 0
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        for info in archive:
            if not info.isfile() or not info.name.startswith(prefix):
                continue
            name = info.name[len(prefix):]
            if not keep(name):
                continue
            total += info.size
            require(name not in found and total <= 140 << 20 and len(found) < 20000
                    and all(part not in ("", ".", "..") for part in name.split("/")), "Duplicate or unsafe member")
            found[name] = archive.extractfile(info).read()
    require(found, "Empty archive selection")
    return found


def toml(data):
    return tomllib.loads(data.decode())


def react_files(name, files, upstream, root):
    package = toml(files["Cargo.toml"])["package"]
    require(package["name"] + "-" + package["version"] == name and package["version"] == "0.1.0",
            "Cargo package differs")
    folder = "compiler/crates/" + package["name"] + "/"
    vcs = json.loads(files[".cargo_vcs_info.json"])
    require(vcs["git"] == {"sha1": PARENT} and vcs["path_in_vcs"] + "/" == folder, "Recorded React parent differs")
    original = toml(files["Cargo.toml.orig"])["package"]
    require(original["name"] == package["name"] and
            all(original[k] == {"workspace": True} and root[k] == package[k]
                for k in ("version", "license", "edition", "rust-version", "repository")), "Workspace metadata differs")
    selected = {p: data for p, data in files.items() if p.endswith(".rs")}
    selected["Cargo.toml"] = files["Cargo.toml.orig"]
    expected = {p[len(folder):]: data for p, data in upstream.items()
                if p.startswith(folder) and p.endswith((".rs", "/Cargo.toml"))}
    require(len(selected) > 1 and selected == expected, "Published React inputs differ: " + name)
    return {p: digest(v) for p, v in sorted(selected.items())}


def source_maps(files, parcel, earlier):
    unit = files["parcel_sourcemap-2.1.1"]
    selected = {p: data for p, data in unit.items() if p.endswith(".rs")}
    selected["Cargo.toml"] = unit["Cargo.toml.orig"]
    require(len(selected) == 7 and all(parcel.get("parcel_sourcemap/" + p) == data
            for p, data in selected.items()) and json.loads(unit[".cargo_vcs_info.json"])["git"]["sha1"] == PARCEL
            and toml(selected["Cargo.toml"])["package"]["license"] == "MIT", "Parcel source mismatch")
    require(not any(re.search(r"(^|/)(license|licence|copying)(\.|$)", p, re.I) for p in parcel),
            "Reassess Parcel notice")
    raw = files[SWC]
    require(all(toml(payload["Cargo.toml"])["package"]["license"] == "BSD-3-Clause"
                for payload in (raw, earlier)) and "LICENSE" not in raw and "LICENSE" in earlier, "SWC notice mismatch")
    def names(group):
        return {p for p in group if p.startswith("src/") and p.endswith(".rs")}
    require(names(raw) == names(earlier) and len(names(raw)) == 15, "Source map scope mismatch")
    # Keep this separate from the current version. A shared filename proves no license rights.
    comparison = [{"path": p, "older": digest(earlier[p]), "published": digest(raw[p])}
                  for p in sorted(names(raw))]
    require(all(i["older"] != i["published"] for i in comparison), "Review changed comparison")
    return {"parcel_sourcemap-2.1.1": dict(source={p: digest(b) for p, b in selected.items()},
             manifest_license="MIT", standalone_license_found=False),
            SWC: dict(previous_version="9.3.4", comparison=comparison, manifest_license="BSD-3-Clause",
                      previous_notice_sha256=digest(earlier["LICENSE"]), current_license_file_found=False,
                      notice_transfer_allowed_by_tool=False)}


def review(cache, src, pins, fetch=False):
    require(not cache.is_symlink(), "Unsafe cache")
    if fetch:
        cache.mkdir(parents=True, exist_ok=True)
    def prior(name):
        key = "review/prior/reference/web/" + name
        return read_file(src / key, pins[key])
    rows = json.loads(prior("rust/review.json"))["rows"]
    lock = {p["name"] + "-" + p["version"]: p.get("checksum") for p in toml(prior("node/Cargo.lock.txt"))["package"]}
    selected = {k: v for k, v in rows.items() if v["kind"] in ("workspace-version-differs", "unresolved")}
    require(len(selected) == 13, "Unexpected previous review")
    lineage = compare_commit(material(cache, "react-change", COMMIT_API, None, fetch))
    sources = {k: material(cache, k, url, pin, fetch) for k, (url, pin) in SOURCE.items()}
    upstream = members(sources["react-code"], "react-" + REACT + "/",
                       lambda p: p in ("LICENSE", "compiler/Cargo.toml") or p.startswith("compiler/crates/"))
    root = toml(upstream["compiler/Cargo.toml"])["workspace"]["package"]
    notice = upstream["LICENSE"]
    require(root["license"] == "MIT" and notice == prior("rust/references/" + digest(notice) + ".txt"),
            "React notice differs")
    records, other = {}, {}
    for key, row in selected.items():
        require(lock[key] == row["crate_sha256"] and row["crate_url"].startswith("https://static.crates.io/crates/"),
                "Cargo.lock differs: " + key)
        raw = material(cache, key + ".crate", row["crate_url"], lock[key], fetch)
        files = members(raw, key + "/", lambda p: True)
        if key.startswith("react_compiler"):
            records[key] = react_files(key, files, upstream, root)
        else:
            other[key] = files
    require(len(records) == 11 and sum(map(len, records.values())) == 127, "Incomplete React scope")
    maps = source_maps(other, members(sources["parcel"], "source-map-" + PARCEL + "/", lambda p: True),
                       members(sources["swc-9"], "swc_sourcemap-9.3.4/", lambda p: True))
    return dict(react=records, source_maps=maps, lineage=lineage, react_notice_sha256=digest(notice),
                root_version=root["version"], workspace_sha256=digest(upstream["compiler/Cargo.toml"]),
                source_inputs=[dict(name=k, url=r["crate_url"], sha256=lock[k]) for k, r in selected.items()] +
                              [dict(name=k, url=url, sha256=pin) for k, (url, pin) in SOURCE.items()])
