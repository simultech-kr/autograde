"""Trace Rust source references in the three delivered SWC binaries without loading native code.

A source path is a lead for a notice review. It does not establish linkage,
reachability or exhaustive coverage. Keep crate files separate from references.
"""
from base64 import b64encode
from collections import Counter
from hashlib import sha256, sha512
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile
import tomllib
from zipfile import ZipFile

from scripts import deadlines_components as school, delivery_wheels
from scripts.institution_node_lineage import LOCKS
from scripts.portal_components.dependency_sources import _bundle
from scripts.qa_files import _read, _require


ERROR = "설치본 SWC의 기종·지문, Rust 경로, Cargo.lock과 고지 원본을 확인하세요."
BASE = "Autograde-Provenance-R10.49.60/review/prior/reference/web"
LOCK_URL, LOCK_PIN = LOCKS["Cargo.lock.txt"]
INDEX = "332f79488f770f30f34c3a2dd6c5b754a55276445687219040431a1effb175e6"
REVIEW = "f95150e37e7aab2ac65752e24b64265da1fa13030aa3978e4fd4b8af725b41d4"
BUILDS = {
    "macos-arm64": ("darwin-arm64", "b0f699b32ecd5651ef416299ec0a57b3b7a003e7d85f3a2afb7ae078dc103ae3"),
    "ubuntu-amd64": ("linux-x64-gnu", "7af1dc4c46f19dccf485964112ad89f20fc5573c9992d8444bf489783b2abe76"),
    "ubuntu-arm64": ("linux-arm64-gnu", "6150688d2acfbe336797518835b2ea915da72f5c39e0ec737809e94802885f8a"),
}
REGISTRY = re.compile(rb"registry/src/index\.crates\.io-[0-9a-f]{16}/([A-Za-z0-9_.+-]{1,128})/")
GIT_COMMIT = "07688e832d27f04628f77793ad21b35021cd4efb"
GIT_URL = "https://github.com/vercel-labs/mdxjs-rs-turbopack"
GIT_SOURCE = "git+" + GIT_URL + ".git?branch=turbopack#" + GIT_COMMIT
GIT_ARCHIVE = "https://codeload.github.com/vercel-labs/mdxjs-rs-turbopack/tar.gz/" + GIT_COMMIT
GIT_SHA = "b55c62a43560ab3b5b282cd588088ea599ed6836877ca69b3a43b99fb2c01915"
GIT_NOTICE = "e620971c29d750df627f71f4e629618ef8fcbbea134ab95b344fc0c1a757cad1"
GIT_PREFIX = b"git/checkouts/mdxjs-rs-turbopack-04cd42826fb0f672/" + GIT_COMMIT[:7].encode() + b"/"
GIT_REF = re.compile(re.escape(GIT_PREFIX) + rb"(src/[a-z_]{1,100}\.rs)")
GIT_FILES = {
    "src/hast_util_to_swc.rs": "4406683f62ae8df766329fcc096c21b0561fbdc102c7e45ead114c14965aef01",
    "src/mdast_util_to_hast.rs": "d65ad53896966eb344343427964e2bd0612f6761f97ec78d331003970ec30cc8",
    "src/mdx_plugin_recma_document.rs": "011831105eb75d7ae3c5c34f463471654565dee0b2401983d2aa06f5436cc65e",
    "src/mdx_plugin_recma_jsx_rewrite.rs": "eeb0113c78ea59b1f0e71a9cf0f38e0708067a3d39b91f472acad3a7fc046228",
    "src/swc.rs": "3baeb95be5e2d614d2b66f9506625a4177430874a913419b7f2d51cc65f38b94",
    "src/swc_util_build_jsx.rs": "34c273096b1bd15b306e34f43a3e87d3777ff8ef50414bc1c1bc9f00ed2b8412",
    "src/swc_utils.rs": "7ffda683b16bf760d3d95c1ee7ad87ebd90a6d38d2e57689cfded5fa063e10ac",
}


def _verified(path, expected):
    raw = _read(path, 512 << 10)
    _require(sha256(raw).hexdigest() == expected, ERROR)
    return raw


def verify_git_source(raw):
    """Optional independent comparison of the upstream archive, kept out of the delivery."""
    _require(sha256(raw).hexdigest() == GIT_SHA, ERROR)
    prefix = "mdxjs-rs-turbopack-" + GIT_COMMIT + "/"
    pins = dict(GIT_FILES, license=GIT_NOTICE)
    pins["Cargo.toml"] = "d90135315f5f3c86eef73f8d13557dda4ab96792c28d774cb28d28b640f50590"
    selected = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as tar:
        for member in tar:
            name = member.name.removeprefix(prefix)
            if name not in pins:
                continue
            _require(member.name == prefix + name and name not in selected and member.isfile()
                     and not member.issparse() and 0 < member.size < 256 << 10, ERROR)
            data = tar.extractfile(member).read()
            _require(sha256(data).hexdigest() == pins[name], ERROR)
            selected[name] = data
    _require(selected.keys() == pins.keys(), ERROR)
    package = tomllib.loads(selected["Cargo.toml"].decode())["package"]
    _require((package["name"], package["version"], package["license"], package["include"])
             == ("mdxjs", "1.0.4", "MIT", ["license", "src/"]), ERROR)
    return selected["license"]


def _references(binary):
    ids = [v.decode() for v in REGISTRY.findall(binary)]
    paths = [v.decode() for v in GIT_REF.findall(binary)]
    # An unmatched registry, extra Git dependency or different Git revision
    # must be reviewed rather than silently dropped from a report.
    _require(0 < len(ids) == binary.count(b"registry/src/") and
             len(paths) == binary.count(b"git/checkouts/") and set(paths) == GIT_FILES.keys(), ERROR)
    return dict(ids=sorted(set(ids)), occurrences=len(ids), git_files=sorted(set(paths)))


def _inspect(target, raw, package):
    suffix, pin = BUILDS[target]
    node = "package/next-swc." + suffix + ".node"
    expected = {node, "package/package.json", "package/README.md"}
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as tar:
        for member in tar:
            _require(member.name in expected and member.isfile() and not member.issparse()
                     and 0 < member.size <= (100 << 20 if member.name == node else 64 << 10), ERROR)
            expected.remove(member.name)
            data = tar.extractfile(member).read()
            if member.name == node:
                _require(sha256(data).hexdigest() == pin, ERROR)
                refs = _references(data)
                size = len(data)
            elif member.name == "package/package.json":
                manifest = json.loads(data)
    _require(not expected and manifest["name"] == package["name"] == "@next/swc-" + suffix
             and manifest["main"] == node.removeprefix("package/") and manifest["license"] == "MIT"
             and manifest["version"] == package["version"] == "16.4.6", ERROR)
    return dict(name=manifest["name"], version=manifest["version"], binary_sha256=pin, bytes=size,
                archive_sha256=package["sha256"], member=node, editions=[], **refs)


def _targets(media, inventory):
    targets = {}
    for profile in inventory["profiles"].values():
        target, edition = profile["target"], profile["edition"]
        row, = [inventory["packages"][pin] for pin in profile["dependencies"]
                if inventory["packages"][pin]["name"].startswith("@next/swc-")]
        raw, pin = _bundle(media, edition, target)
        _require(pin == profile["bundle_sha256"] and row["sha256"] in profile["missing_direct_notice"], ERROR)
        with ZipFile(BytesIO(raw)) as archive:
            item, = [m for m in archive.infolist() if m.filename.startswith("npm/@next/swc-")]
            _require(item.filename == row["member"], ERROR)
            body = delivery_wheels._read(archive, item, 48 << 20)
            _require(sha256(body).hexdigest() == row["sha256"] and
                     "sha512-" + b64encode(sha512(body).digest()).decode() == row["integrity"], ERROR)
        del raw
        if target not in targets:
            targets[target] = _inspect(target, body, row)
        _require(targets[target]["archive_sha256"] == row["sha256"], ERROR)
        targets[target]["editions"].append(edition)
    _require(targets.keys() == BUILDS.keys() and all(sorted(t["editions"]) == ["google", "standard"]
                                                    for t in targets.values()), ERROR)
    return targets

def _record(folder, key, row, lock, supplement, texts):
    _require(key == row["name"] + "-" + row["version"]
             and row["url"] == "https://static.crates.io/crates/" + row["name"] + "/" + key + ".crate"
             and lock.get("source") == "registry+https://github.com/rust-lang/crates.io-index"
             and row["checksum"] == lock.get("checksum"), ERROR)
    if supplement is None:
        _require(row["status"] == "verified" and row["origins"]
                 and set(row["origins"].values()) == set(row["files"]), ERROR)
        sources = row["origins"]
        category, status = "notices", "crate"
    else:
        _require(row["status"] == "missing-text" and not row["files"] and not row["origins"] and
                 (supplement["crate_sha256"], supplement["license"], supplement["crate_url"])
                 == (row["checksum"], row["license"], row["url"]), ERROR)
        sources = supplement["references"]
        _require(all(url.startswith("https://raw.githubusercontent.com/") for url in sources)
                 and bool(sources) == (supplement["kind"] != "unresolved"), ERROR)
        category, status = "references", "repository" if sources else "unresolved"
    notices = {}
    for origin, filename in sources.items():
        _require(re.fullmatch(category + r"/[a-f0-9]{64}\.txt", filename), ERROR)
        pin = Path(filename).stem
        # Some identical texts occur both as a release notice and a reference.
        # Check each location and keep one exact copy in the evidence packet.
        data = _verified(folder / filename, pin)
        _require(data.decode("utf-8").strip() and texts.setdefault(pin, data) == data, ERROR)
        notices[origin] = pin
    return dict(name=row["name"], version=row["version"], declared=row["license"], url=row["url"],
                status=status, notices=notices, sha256=row["checksum"],
                source_kind=supplement["kind"] if supplement else "crate")


def _git(lock, texts):
    _require(lock.get("mdxjs-1.0.4", {}).get("source") == GIT_SOURCE, ERROR)
    url = "https://raw.githubusercontent.com/vercel-labs/mdxjs-rs-turbopack/" + GIT_COMMIT + "/license"
    data = _verified(Path(__file__).resolve().with_name("mdxjs-LICENSE.txt"), GIT_NOTICE)
    _require(texts.setdefault(GIT_NOTICE, data) == data, ERROR)
    return dict(name="mdxjs", version="1.0.4", commit=GIT_COMMIT, url=GIT_ARCHIVE, sha256=GIT_SHA,
                declared="MIT", status="git", notices={url: GIT_NOTICE}, files=sorted(GIT_FILES),
                source_files=dict(GIT_FILES))


def collect(media: Path, inventory: dict) -> tuple[dict, dict[str, bytes]]:
    """Return one per-binary path inventory and exact notice bytes indexed by SHA-256."""
    _require(sha256(school.base.encode(inventory)).hexdigest() == school.INVENTORY, ERROR)
    targets = _targets(media, inventory)
    prior = media / BASE
    locked = tomllib.loads(_verified(prior / "node/Cargo.lock.txt", LOCK_PIN).decode())["package"]
    by_id = {p["name"] + "-" + p["version"]: p for p in locked}
    index = json.loads(_verified(prior / "rust/index.json", INDEX))
    review = json.loads(_verified(prior / "rust/review.json", REVIEW))
    observed = {key for target in targets.values() for key in target["ids"]}
    _require(len(by_id) == len(locked) and observed == index.keys() and observed <= by_id.keys()
             and review["receipt_sha256"] == INDEX and review["rows"].keys() <= observed, ERROR)
    texts = {}
    crates = {key: _record(prior / "rust", key, index[key], by_id[key], review["rows"].get(key), texts)
              for key in sorted(observed)}
    git = _git(by_id, texts)
    return dict(release=school.VERSION, targets=targets, crates=crates, git=git,
                lock_url=LOCK_URL, lock_sha256=LOCK_PIN, counts=dict(Counter(c["status"] for c in crates.values())),
                static_only=True, complete_dependency_list=False, linkage_verified=False,
                production_approved=False, redistribution_approved=False, license_review_complete=False), texts
