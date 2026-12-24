"""Reproduce Next 16.4.6's four patched React Server DOM packages.

Only the explicit reproduction command uses HTTPS. No JavaScript runs, source
archives stay in memory and the upstream diff is never passed to a shell.
With --installed, verify the complete installed Next tree offline instead.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha512
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

if __package__:
    from . import mac_trial_react as react, mac_trial_sources as sources, mac_trial_versions as versions
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import mac_trial_react as react
        import mac_trial_sources as sources
        import mac_trial_versions as versions
    finally:
        sys.path.pop(0)

check = versions.check
RECEIPT = Path(__file__).with_name("next-16.4.6.rsc.json")
PIN = "53d8cc5ba2d9d5acf6055244508ef25deb746fc7331828b2a13b15859fb439e3"
PARENT = "8df0d97d3f1443c9c38e3d91cf16c56359bcef42"
LOCK = f"https://raw.githubusercontent.com/vercel/next.js/{PARENT}/pnpm-lock.yaml"
LOCK_PIN = "af2c647ddd97a8d79de5da912d05f18d73c2f9c290dd8345cc9dfa7bb628a530"
COMMIT = "a4cea6aec5da89d116b8960e113189cf51745d2f"
PATCH = f"https://github.com/vercel/next.js/commit/{COMMIT}.patch"
PATCH_PIN = "f2a00a3a079563bb64168853f6dd9c5fd75be32823a7cbd5a7c3472ba7df41bd"
DIRECTORIES = tuple(f"react-server-dom-{bundle}{suffix}"
                    for bundle in ("webpack", "turbopack") for suffix in ("", "-experimental"))


def _inputs(lock, directory):
    """The commit switches to vendored file: aliases. Resolve npm from its parent."""
    check(directory in DIRECTORIES and sources.digest(lock) == LOCK_PIN)
    name = directory.removesuffix("-experimental")
    channel = "experimental" if name != directory else "canary"
    root, section = lock.decode().split("\npackages:\n", 1)
    importer = re.split(r"^  \S", root.split("\n  .:\n", 1)[1], maxsplit=1, flags=re.M)[0]
    spec = re.findall(rf"^      {directory}:\n        specifier: npm:{name}@"
                      rf"([0-9.]+-{channel}-[0-9a-f]{{8}}-\d{{8}})\n"
                      rf"        version: (?:{name}@)?\1\(", importer, re.M)
    check(len(spec) == 1)
    version, = spec
    sri = re.findall(rf"^  {name}@{re.escape(version)}:\n"
                     r"    resolution: \{integrity: (sha512-[A-Za-z0-9+/]{86}==)\}$",
                     section.split("\nsnapshots:\n", 1)[0], re.M)
    check(len(sri) == 1)
    return dict(name=name, version=version, integrity=sri[0],
                url=f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz")


def _vendor(blob, package, directory):
    """Recreate the selected files and loader aliases in copy_vendor_react."""
    check(len(blob) <= 3_000_000 and "sha512-" + b64encode(sha512(blob).digest()).decode() == package["integrity"])
    name = package["name"]
    check(directory in DIRECTORIES and directory.removesuffix("-experimental") == name)
    files, seen = {}, set()
    size = 0
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        for item in tar:
            size += item.size
            check(item.isfile() and not item.issparse() and len(seen) < 64 and 0 <= item.size <= 2_000_000
                  and size <= 12_000_000 and item.name not in seen
                  and re.fullmatch(r"package/(?:cjs/|esm/)?[A-Za-z0-9_][A-Za-z0-9_.-]*", item.name))
            seen.add(item.name)
            path = item.name.removeprefix("package/")
            if path.startswith("esm/") or path == "README.md":
                continue
            check(re.fullmatch(r"LICENSE|package\.json|(?:cjs/)?[^/]+\.js", path))
            data = tar.extractfile(item).read()
            if path == "package.json":
                meta = json.loads(data)
                check(meta["name"] == name and meta["version"] == package["version"])
                meta["name"] = directory + "-builtin"
                data = json.dumps({k: meta[k] for k in react._FIELDS if k in meta}, indent=2).encode()
            elif path.startswith((f"cjs/{name}-client.", f"cjs/{name}-server.")) and ".browser." not in path:
                # For these specific pinned inputs only, direct identifier replacements
                # are byte-identical to the upstream recast output.
                if name.endswith("webpack"):
                    data = data.replace(b"__webpack_require__", b"globalThis.__next_require__")
                else:
                    data = data.replace(b"__turbopack_load_by_url__", b"globalThis.__next_chunk_load__")
                    data = data.replace(b"__turbopack_require__", b"globalThis.__next_require__")
            files[path] = data
    check({"LICENSE", "index.js", "package.json"} <= files.keys())
    return files


def _hunks(data, lines):
    """Apply the pinned unified hunks at exact offsets without fuzzy matching."""
    source, output = data.splitlines(keepends=True), []
    previous = i = 0
    while i < len(lines):
        header = re.match(rb"@@ -(\d+),(\d+) \+(\d+),(\d+) @@", lines[i])
        check(header)
        start, old, target, new = map(int, header.groups())
        check(previous <= start - 1 <= len(source))
        output.extend(source[previous:start - 1])
        check(len(output) == target - 1)
        previous = start - 1
        i += 1
        while i < len(lines) and not lines[i].startswith(b"@@ "):
            line = lines[i]
            check(line[:1] in (b" ", b"+", b"-"))
            if line[:1] != b"+":
                check(previous < len(source) and line[1:] == source[previous])
                previous += 1
            if line[:1] != b"-":
                output.append(line[1:])
            i += 1
        check(previous == start - 1 + old and len(output) == target - 1 + new)
    return b"".join(output + source[previous:])


def _patch(blob, trees):
    check(sources.digest(blob) == PATCH_PIN and blob.startswith(f"From {COMMIT} ".encode()))
    prefix = "packages/next/src/compiled/"
    seen = set()
    for part in blob.split(b"\ndiff --git ")[1:]:
        lines = (part + b"\n").splitlines(keepends=True)
        left, right = lines[0].decode().split()
        path = left.removeprefix("a/")
        check(left == "a/" + path and right == "b/" + path and path not in seen)
        seen.add(path)
        if path in ("package.json", "pnpm-lock.yaml"):
            continue
        check(path.startswith(prefix) and lines[2] == f"--- {left}\n".encode()
              and lines[3] == f"+++ {right}\n".encode())
        directory, file = path[len(prefix):].split("/", 1)
        check(directory in trees and file in trees[directory] and file.startswith("cjs/"))
        trees[directory][file] = _hunks(trees[directory][file], lines[4:])
    check(len(seen) == 52 and {"package.json", "pnpm-lock.yaml"} <= seen)


def _get(url):
    check(url in (PATCH, LOCK, versions.NPM))
    limit = "50000000" if url == versions.NPM else "3000000"
    return subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--connect-timeout", "8",
                           "--max-time", "100", "--retry", "1", "--max-filesize", limit, url],
                          stdout=subprocess.PIPE, check=True, timeout=240).stdout


def generate():
    if __package__:
        from .collect_mac_trial_versions import compiled
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            from collect_mac_trial_versions import compiled
        finally:
            sys.path.pop(0)
    original = compiled(_get(versions.NPM))
    lock = _get(LOCK)
    task = sources._fixed("task")[1]
    check(b"copy_vendor_react" in task and b"replaceIdentifiersInAst" in task)
    modules = {key: _inputs(lock, key) for key in DIRECTORIES}
    trees = {k: _vendor(sources._fetch(v["url"]), v, k) for k, v in modules.items()}
    _patch(_get(PATCH), trees)
    for directory, files in trees.items():
        check(files == {k[len(directory)+1:]: v for k, v in original.items() if k.startswith(directory + "/")})
        modules[directory]["files"] = {path: sources.digest(data) for path, data in files.items()}
    return dict(schema="autograde.next-rsc.v1", inputs_sha256=versions.PIN, tree_sha256=versions.TREE,
                lock=dict(commit=PARENT, url=LOCK, sha256=LOCK_PIN),
                task=dict(url=sources.FIXED["task"][0], sha256=sources.FIXED["task"][1]),
                patch=dict(commit=COMMIT, url=PATCH, sha256=PATCH_PIN), modules=modules)


def read_receipt():
    check(RECEIPT.is_file() and not RECEIPT.is_symlink() and RECEIPT.stat().st_size < 64 << 10)
    raw = RECEIPT.read_bytes()
    check(sources.digest(raw) == PIN)
    return json.loads(raw)


def _verify(files, receipt):
    check(sources.digest(sources.encode(receipt) + b"\n") == PIN)
    check(receipt["schema"] == "autograde.next-rsc.v1" and receipt["inputs_sha256"] == versions.PIN
          and receipt["tree_sha256"] == versions.TREE and set(receipt["modules"]) == set(DIRECTORIES))
    versions.verify_tree(files)
    for directory, module in receipt["modules"].items():
        subtree = {k[len(directory)+1:]: v for k, v in files.items() if k.startswith(directory + "/")}
        check(subtree == module["files"] and len(subtree) == (31 if "webpack" in directory else 27))


def apply(rows, files, receipt):
    """Only update four unversioned rows after every byte and existing proof matches."""
    _verify(files, receipt)
    original, updates = versions.read_receipt(), {}
    for row in rows:
        proof = row.get("version_proof", {})
        directory = proof.get("directory")
        if row["group"] != "next" or directory not in DIRECTORIES:
            continue
        item = receipt["modules"][directory]
        check(directory not in updates and not row["version"] and proof["kind"] == "unresolved"
              and original[directory] == dict(name=row["name"], kind="unresolved")
              and row["source"] == versions.BASE + directory + "/package.json"
              and proof["files"] == len(item["files"])
              and proof["tree_sha256"] == sources.digest(sources.encode(item["files"])))
        updates[directory] = (row, item)
    check(len(updates) == len(DIRECTORIES))
    for row, item in updates.values():
        row["version"] = item["version"] + "+next." + COMMIT[:12]
        row["version_proof"].update(kind="reproduced", input_name=item["name"], input_version=row["version"],
                                    upstream_version=item["version"], integrity=item["integrity"],
                                    receipt_sha256=PIN, patch_commit=COMMIT, patch_url=PATCH, patch_sha256=PATCH_PIN)


def verify_installed(root):
    base = root / versions.BASE
    check(root.is_absolute() and base.resolve(strict=True) == base)
    files = {}
    for path in base.rglob("*"):
        check(not path.is_symlink())
        if not path.is_dir():
            check(path.is_file() and path.stat().st_size < 3 << 20 and len(files) < 1112)
            files[path.relative_to(base).as_posix()] = sources.digest(path.read_bytes())
    _verify(files, read_receipt())


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, help="Write the reproduced receipt to a new file")
    mode.add_argument("--installed", type=Path, help="Offline comparison with the absolute trial installation root")
    args = cli.parse_args()
    if args.installed:
        verify_installed(args.installed)
    else:
        blob = sources.encode(generate()) + b"\n"
        if args.output:
            with args.output.open("xb") as out:
                out.write(blob)
            print(sources.digest(blob))
            return
        check(sources.digest(blob) == PIN and json.loads(blob) == read_receipt())
    print("Next.js 16.4.6의 패치된 React Server DOM 4개 모듈과 파일 116개가 일치합니다.")


if __name__ == "__main__":
    main()
