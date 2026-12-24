"""Match version evidence against the installed bytes, independent of the network."""
from __future__ import annotations

import json
from pathlib import Path
import re

if __package__:
    from . import mac_trial_sources as sources
else:
    import mac_trial_sources as sources

RECEIPT = Path(__file__).with_name("next-16.4.6.versions.json")
PIN = "36672a2c35273e269f688c48a9572cca86d50cb32efc68f9574a5dc79335349a"
REBUILT = Path(__file__).with_name("next-16.4.6.rebuilt.json")
REBUILT_PIN = "0485ba1c773de26baf64f0ab2a92fd4923d82191a5fdb22f2ad6920977c41f55"
GRAPH = Path(__file__).with_name("next-16.4.6.graph.json")
GRAPH_PIN = "c54435b56de6c80f511e3e4ed4626e0d177c98877a26313376362162474ca93d"
NPM = "https://registry.npmjs.org/next/-/next-16.4.6.tgz"
SRI = "sha512-QZJiYhaZLJMo2KpkQGQIwvmd79WVsAWeYIU554a8d7zArS3si/IRy3lBNV/rtYhE70oLwdLYhPAXLPx8HwcwtA=="
TREE = "ce53aff9bce0667f1fff84326034c9dba39b6249384301327a1fb9d8dd5d5b92"
ROOT = ".runtime/Autograde-Institution-Python/source/web/"
BASE = ROOT + "node_modules/next/dist/compiled/"
# Exact API fields in the pinned, minified files. A similar substring, range,
# banner, compatibility value or transitive package does not count.
LABELS = {
    "@opentelemetry/api": ("index.js", rb't.VERSION=void 0;t.VERSION="([\d.]+)"', b".VERSION.split("),
    "acorn": ("acorn.js", rb'var Ke="([\d.]+)";K.acorn={Parser:K,version:Ke,', b""),
    "babel": ("bundle.js", rb'const d=t.version="([\d.]+)";const resolvePlugin=', b""),
    "neo-async": ("async.js", rb'var z={VERSION:"([\d.]+)",each:', b""),
    "ua-parser-js": ("ua-parser.js", rb'var r="([\d.]+)",t="",n="\?"', b"UAParser.VERSION=r;"),
    "webpack": ("bundle5.js", rb'71910:function\(v\){"use strict";v.exports={rE:"([\d.]+)"}', b"version(){return P(71910).rE}"),
    "punycode": ("punycode.js", rb'const v={version:"([\d.]+)",ucs2:', b""),
}


def check(ok):
    if not ok:
        raise ValueError("Next.js 내장 파일과 버전 확인 자료가 일치하지 않습니다.")


def read_receipt():
    check(RECEIPT.is_file() and not RECEIPT.is_symlink() and RECEIPT.stat().st_size < 128 << 10)
    raw = RECEIPT.read_bytes()
    check(sources.digest(raw) == PIN)
    data = json.loads(raw)
    check(len(data) == 137)
    return data


def provenance():
    return {"source": NPM, "integrity": SRI, "tree_sha256": TREE, "receipt_sha256": PIN,
            "files": 1112, "references": [
                {"url": sources.FIXED[key][0], "sha256": sources.FIXED[key][1]}
                for key in ("deps", "lock", "task", "font")]}


def label(path, read):
    filename, pattern, marker = LABELS[path]
    code = read(path + "/" + filename)
    matches = list(re.finditer(pattern, code))
    check(len(matches) == 1 and marker in code)
    match, = matches
    return dict(runtime=match.group(1).decode("ascii"), file=filename, offset=match.start(1))


def verify_tree(files):
    check(len(files) == 1112 and sources.digest(sources.encode(files)) == TREE)


def apply(row, entry, path, tree, read):
    check(row["name"] == entry["name"] and not row["version"])
    part = {k[len(path)+1:]: v for k, v in tree.items() if k.startswith(path + "/")}
    check(part)
    proof = dict(entry, directory=path, files=len(part), tree_sha256=sources.digest(sources.encode(part)))
    del proof["name"]
    kind = proof["kind"]
    if kind == "reproduced":
        # The developer command compared every rewritten file, not just the manifest.
        check(proof["tree_sha256"] == proof.pop("expected_sha256"))
        row["version"] = proof["input_version"]
    elif path in LABELS:
        proof.update(label(path, read))
        same = proof["runtime"] == proof["input_version"]
        check(kind == ("runtime" if same else "discrepancy"))
        if same:
            row["version"] = proof["runtime"]
    else:
        check(kind in {"reference", "unresolved"})
    row["version_proof"] = proof


def read_reproduction():
    check(REBUILT.is_file() and not REBUILT.is_symlink() and REBUILT.stat().st_size < 128 << 10)
    raw = REBUILT.read_bytes()
    check(sources.digest(raw) == REBUILT_PIN)
    receipt = json.loads(raw)
    check(len(receipt["modules"]) == 60 and sum(len(m["files"]) for m in receipt["modules"].values()) == 174)
    return receipt


def apply_reproduction(rows, files, receipt):
    """Match each compiled directory to the exact original inputs and all output hashes."""
    check(receipt["inputs_sha256"] == PIN and receipt["schema"] == "autograde.next-reproduction.v1")
    todo = dict(receipt["modules"])
    inputs = read_receipt()
    for row in rows:
        proof = row.get("version_proof", {})
        directory = proof.get("directory")
        if row["group"] != "next" or directory not in todo:
            continue
        rebuilt = todo.pop(directory)
        package = receipt["packages"][rebuilt["spec"]]
        ref = inputs[directory]
        check(not row["version"] and proof["kind"] == ref["kind"] == "reference" and row["name"] == ref["name"])
        for field, target in (("input_name", "name"), ("input_version", "version"), ("integrity", "integrity")):
            check(proof[field] == ref[field] == package[target])
        subtree = {k[len(directory)+1:]: v for k, v in files.items() if k.startswith(directory + "/")}
        check(subtree and subtree == rebuilt["files"] and len(subtree) == proof["files"]
              and sources.digest(sources.encode(subtree)) == proof["tree_sha256"])
        proof.update(kind="reproduced", receipt_sha256=REBUILT_PIN)
        row["version"] = proof["input_version"]
    check(not todo)


def read_graph():
    check(GRAPH.is_file() and not GRAPH.is_symlink() and GRAPH.stat().st_size < 128 << 10)
    raw = GRAPH.read_bytes()
    check(sources.digest(raw) == GRAPH_PIN)
    return json.loads(raw)


def apply_graph(rows, files, receipt):
    """Require both the complete Next.js tree and the exact 54 additional module outputs."""
    check(sources.digest(sources.encode(receipt) + b"\n") == GRAPH_PIN)
    check(receipt["schema"] == "autograde.next-graph.v1" and receipt["inputs_sha256"] == PIN)
    verify_tree(files)
    remaining = dict(receipt["modules"])
    inputs = read_receipt()
    check(len(remaining) == 54 and sum(len(m["files"]) for m in remaining.values()) == 162)
    for row in rows:
        proof = row.get("version_proof", {})
        directory = proof.get("directory")
        if row["group"] != "next" or directory not in remaining:
            continue
        ref = inputs[directory]
        module = remaining.pop(directory)
        check(not row["version"] and row["name"] == ref["name"] and "receipt_sha256" not in proof)
        check(proof["kind"] == ref["kind"] == ("discrepancy" if directory == "punycode" else "reference"))
        if directory == "punycode":
            check(proof["runtime"] == "2.1.0" and proof["input_version"] == "2.1.1")
        for field in ("input_name", "input_version", "integrity"):
            check(proof[field] == ref[field])
        if directory == "@vercel/og/satori":
            check(module["integrity"] == ref["integrity"] and module["spec"] == "satori@0.29.0")
            check(set(module["files"]) == {"LICENSE", "index.d.ts"})
        else:
            package = receipt["packages"][module["spec"]]
            check(package["name"] == ref["input_name"] and package["version"] == ref["input_version"]
                  and package["integrity"] == ref["integrity"])
        subtree = {k[len(directory)+1:]: v for k, v in files.items() if k.startswith(directory + "/")}
        check(subtree and subtree == module["files"] and len(subtree) == proof["files"]
              and sources.digest(sources.encode(subtree)) == proof["tree_sha256"])
        row["version"] = proof["input_version"]
        proof.update(kind="reproduced", receipt_sha256=GRAPH_PIN)
    check(not remaining)


def attach(archive, index, rows):
    receipt = read_receipt()
    lock_path = ROOT + "package-lock.json"
    check(lock_path in index and archive.getinfo(lock_path).file_size < 8 << 20)
    lock = json.loads(archive.read(lock_path))["packages"]["node_modules/next"]
    check(lock["version"] == "16.4.6" and lock["integrity"] == SRI and lock["resolved"] == NPM)

    def read(path):
        return archive.read(BASE + path)

    files = {name[len(BASE):]: meta[0] for name, meta in index.items() if name.startswith(BASE)}
    verify_tree(files)
    # The index alone cannot establish that the reader sees those same bytes.
    for path, pin in files.items():
        check(archive.getinfo(BASE + path).file_size < 3 << 20 and sources.digest(read(path)) == pin)
    for row in rows:
        if row["group"] == "next" and not row["version"]:
            directory = row["source"].removeprefix(BASE).rsplit("/", 1)[0]
            check(directory in receipt)
            apply(row, receipt.pop(directory), directory, files, read)
    check(not receipt)
    rebuilt = read_reproduction()
    apply_reproduction(rows, files, rebuilt)
    graph = read_graph()
    apply_graph(rows, files, graph)
    return rebuilt, graph
