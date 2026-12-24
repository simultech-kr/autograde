"""Rebuild the pinned follow-up set for the Mac 10.41.14 software inventory.

Developer tool only. Fetches locked inputs over HTTPS. Does not invoke npm,
run the upstream taskfile, or access an installed classroom or student data.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha512
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

if __package__:
    from . import collect_mac_trial_ncc as core, mac_trial_copied as copied
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import collect_mac_trial_ncc as core
        import mac_trial_copied as copied
    finally:
        sys.path.pop(0)

sources, versions, check = core.sources, core.versions, core.check
RECEIPT = Path(__file__).with_name("next-16.4.6.graph.json")
DRIVER = Path(__file__).with_name("mac_trial_graph.cjs")
TARGETS = """
@hapi/accept @mswjs/interceptors/ClientRequest @napi-rs/triples @vercel/blob
@vercel/detect-agent @vercel/nft @vercel/routing-utils assert browserslist busboy
comment-json compression conf cross-spawn crypto-browserify edge-runtime fast-jwt
find-up glob hash.js/sha256 http-proxy-agent https-proxy-agent httpxy image-size
jest-worker loader-utils2 loader-utils3 native-url node-html-parser ora p-queue
postcss-modules-local-by-default postcss-modules-scope postcss-preset-env
postcss-safe-parser postcss-scss punycode raw-body schema-utils2 schema-utils3 send
serve-handler source-map08 stacktrace-parser stream-browserify stream-http tar
terser timers-browserify util watchpack webpack-sources1 webpack-sources3
""".split()
STUBS = {"httpxy": "src/bundles/httpxy/index.js",
         "@mswjs/interceptors": "src/bundles/mswjs-interceptors/index.js"}
EXTRA = {
    STUBS["httpxy"]: "8d5ae5911ae37037107ebc13ebb7e431cfcc38d73c445df9a95611890c3669d3",
    STUBS["@mswjs/interceptors"]: "37edc5f04859093bbcd4860951774e475de16798bd497f87394c4d89ea93d3f9",
    "src/compiled/hash.js/sha256/LICENSE": "7261b3ab93df04c6d8f3398f87275d28f0e87d88cbd0033b788fb50402de03c5",
}
# The pnpm lock fixes both the name and SHA-256 of every applied patch.
PATCHES = {"@vercel/blob": "@vercel__blob.patch", "minizlib": "minizlib@3.1.0.patch",
           "postcss-scss": "postcss-scss.patch", "stacktrace-parser": "stacktrace-parser@0.1.10.patch",
           "webpack-sources": "webpack-sources@3.2.3.patch"}
NAME = re.compile(r"(?:@[a-z0-9][a-z0-9_.-]*/)?[a-z0-9][a-z0-9_.-]*")
VERSION = re.compile(r"\d+\.\d+\.\d+(?:-beta\.0)?")
DUPLICATES = {"@napi-rs/triples": "index.js", "@vercel/detect-agent": "dist/index.js",
              "@rollup/pluginutils": "dist/cjs/index.js", "@vercel/routing-utils": "dist/index.js"}


def unpack(destination, data, info):
    """Only materialize regular package data, before any dependency links exist."""
    check("sha512-" + b64encode(sha512(data).digest()).decode() == info["integrity"])
    name = info["name"]
    prefix = {"streamsearch": "mscdex-streamsearch-b9e9b39/",
              "busboy": "mscdex-busboy-9aadb7a/"}.get(name, "package/")
    destination.mkdir(parents=True, exist_ok=False)
    size, seen = 0, set()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for number, member in enumerate(archive):
            size += member.size
            check(number < 4000 and 0 <= member.size and size < 48 << 20)
            if member.isdir():
                continue
            path = member.name.removeprefix(prefix).removeprefix("./")
            check(member.name.startswith(prefix) and not set(path.split("/")) & {"", ".", "..", "node_modules"}
                  and not re.search(r"[\\:\x00-\x1f]", path) and member.isfile() and not member.issparse())
            target = destination / path
            source = archive.extractfile(member)
            if path in seen:
                # Four pinned packages repeat an entry with and without "./".
                check(path == DUPLICATES.get(name) and target.read_bytes() == source.read())
                continue
            seen.add(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                shutil.copyfileobj(source, stream)
    meta = json.loads((destination / "package.json").read_bytes())
    check(meta["name"] == name and meta["version"] == info["version"])


def _registry(info):
    name, version = info["name"], info["version"]
    check(NAME.fullmatch(name) and VERSION.fullmatch(version))
    url = f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"
    # The verified ncc archive is larger than the notice reader's 3 MB cap.
    return subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--connect-timeout", "8",
                           "--max-time", "45", "--max-filesize", "8000000", "--retry", "1", url],
                          stdout=subprocess.PIPE, check=True, timeout=110).stdout


def _options(directory, task, defaults):
    marker = ".target('src/compiled/" + directory + "')"
    check(task.count(marker) == 1)
    block = task.split(marker)[0].rsplit("export async function", 1)[1]
    package, = re.findall(r"packageName: '([^']+)'", block)
    opts = dict(packageName=package)
    for pattern, key, value in (("minify: false", "minify", False), ("target: 'es5'", "target", "es5"),
                                ("mainFields: ['browser', 'main']", "mainFields", ["browser", "main"]),
                                ("esm: false", "esm", False)):
        if pattern in block:
            opts[key] = value
    if "externals" in block:
        ext = defaults.copy()
        if directory == "timers-browserify":
            ext["setimmediate"] = "next/dist/compiled/setimmediate"
        if directory == "native-url":
            ext["querystring"] = "next/dist/compiled/querystring-es3"
        if "'postcss/lib/parser':" in block:
            ext["postcss/lib/parser"] = "postcss/lib/parser"
        if directory == "@vercel/nft":
            ext.pop("glob")
            ext.pop("lru-cache", None)
        ext.pop(package, None)
        opts["externals"] = ext
    return opts


def plan(lock, task):
    """Read only the reviewed, pinned pnpm snapshot format, never semver ranges."""
    for key, raw in (("lock", lock), ("task", task)):
        check(sources.digest(raw) == sources.FIXED[key][1])
    lock, task = lock.decode(), task.decode()
    defaults = dict(re.findall(r"^externals\['([^']+)'\] =\s*'([^']+)'", task, re.M))
    initial = task.split("const externals = {")[1].split("\n}")[0]
    defaults.update(re.findall(r"^  '?([^' ]+)'?:\s*'([^']+)'", initial, re.M))
    integrity = dict(re.findall(r"^  '?([^\n']+)'?:\n    resolution: \{integrity: (sha512-[A-Za-z0-9+/=]+)\}",
                                lock, re.M))
    snapshots = dict(re.findall(r"^  '?([^\n']+)'?:[^\n]*\n((?:    [^\n]*\n)*)",
                                lock.split("\nsnapshots:\n")[1], re.M))
    jobs, packages, links = [], {}, {}

    def include(key, external, visited):
        name, version = key.split("(")[0].rsplit("@", 1)
        check(NAME.fullmatch(name) and VERSION.fullmatch(version))
        spec = key.replace("/", "+").replace("(", "_").replace(")", "")
        check(re.fullmatch(r"[@a-z0-9_.+=-]{1,120}", spec))
        if spec in visited:
            return spec
        visited.add(spec)
        info = dict(name=name, version=version, integrity=integrity[name + "@" + version])
        if "patch_hash=" in key:
            pin, = re.findall(r"patch_hash=([0-9a-f]{64})", key)
            path = "patches/" + PATCHES[name]
            check(f"    hash: {pin}\n    path: {path}\n" in lock)
            info["patch"] = dict(path=path, sha256=pin)
        check(packages.setdefault(spec, info) == info)
        for dep, ver in re.findall(r"^      '?(@?[a-z0-9_./-]+)'?: '?([^' \n]+)'?$", snapshots[key], re.M):
            check(NAME.fullmatch(dep))
            # Retain referenced subpaths even if the package entry is external.
            if dep.startswith("@types/") or (dep in external and dep not in {
                    "postcss", "@edge-runtime/primitives", "@edge-runtime/ponyfill", "path-to-regexp"}):
                continue
            target = ver if dep == "path-to-regexp-updated" else dep + "@" + ver
            linked = include(target, external, visited)
            check(links.setdefault((spec, dep), linked) == linked)
        return spec

    include(core.COMPILER, {}, set())
    inputs = versions.read_receipt()
    for directory in TARGETS:
        ref = inputs[directory]
        name = ref["input_name"]
        key = name + "@" + ref["input_version"]
        if key not in snapshots:
            key, = (k for k in snapshots if k.startswith(key + "("))
        options = _options(directory, task, defaults)
        spec = include(key, options.get("externals", {}), set())
        check(packages[spec]["integrity"] == ref["integrity"])
        job = dict(directory=directory, name=name, spec=spec, options=options)
        if name in STUBS:
            job["entry"] = STUBS[name]
        jobs.append(job)
    check((len(packages), len(links)) == (444, 786))
    return jobs, packages, links


def _patch_inputs(path, info, root):
    if patch := info.get("patch"):
        data = sources._fetch(sources.NEXT + patch["path"])
        check(sources.digest(data) == patch["sha256"])
        # This is a disposable package, never the user's checkout. Disable
        # ancestor repository discovery to avoid git silently skipping hunks.
        subprocess.run(["/usr/bin/git", "apply", "-p1", "--whitespace=nowarn", "-"], input=data,
                       cwd=path, env={"HOME": str(root), "GIT_CEILING_DIRECTORIES": str(root)},
                       check=True, timeout=15)
    if info["name"] == "jest-worker":
        for filename in ("processChild.js", "threadChild.js"):
            worker = path / "build/workers" / filename
            with worker.with_name(filename + ".tmp.js").open("xb") as stream:
                stream.write(worker.read_bytes().replace(b"require(file)", b"__non_webpack_require__(file)"))
    if info["name"] == "browserslist":
        node = path / "node.js"
        node.write_bytes(node.read_bytes().replace(b"require(require.resolve(",
                                                   b"__non_webpack_require__(__non_webpack_require__.resolve("))
    if info["name"] == "@edge-runtime/vm":
        vm = path / "dist/edge-vm.js"
        vm.write_bytes(vm.read_bytes().replace(b"require.resolve('@edge-runtime/primitives",
                                              b"__non_webpack_require__.resolve('next/dist/compiled/@edge-runtime/primitives"))


def _compile(root, node, deps, jobs, packages, links):
    store = root / "node_modules/.pnpm"
    next_root = root / "packages/next"
    next_root.mkdir(parents=True)
    (next_root / "package.json").write_bytes(deps)
    for name, pin in EXTRA.items():
        data = sources._fetch(sources.NEXT + "packages/next/" + name)
        check(sources.digest(data) == pin)
        target = next_root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def package_dir(spec):
        return store / spec / "node_modules" / packages[spec]["name"]

    def prepare(spec):
        info = packages[spec]
        target = package_dir(spec)
        unpack(target, _registry(info), info)
        _patch_inputs(target, info, root)

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(prepare, packages))
    for (spec, name), dependency in links.items():
        link = store / spec / "node_modules" / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(package_dir(dependency))
    for job in jobs:
        if job.get("entry"):
            link = next_root / "node_modules" / job["name"]
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(package_dir(job["spec"]))

    (root / "plan.json").write_bytes(sources.encode(jobs))
    driver = root / "build.cjs"
    driver.write_bytes(DRIVER.read_bytes())
    run = subprocess.run([node, "--permission", f"--allow-fs-read={root}", "--no-addons", str(driver)],
                         cwd=root, env={"HOME": str(root)}, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, check=True, timeout=240)
    trees = json.loads(run.stdout)
    check(trees.keys() == set(TARGETS))
    return {job["directory"]: dict(spec=job["spec"], files=trees[job["directory"]]) for job in jobs}


def generate():
    node = shutil.which("node")
    check(node and subprocess.check_output([node, "--version"], env={}, timeout=6).startswith(b"v26."))
    check(sources.digest(sources._fetch(core.PLUGIN)) == core.PLUGIN_PIN)
    original = dict(sources._fixed(key) for key in ("lock", "deps", "task"))
    check(json.loads(original["deps"])["devDependencies"]["@vercel/ncc"] == core.COMPILER.split("@")[-1])
    jobs, packages, links = plan(original["lock"], original["task"])
    with TemporaryDirectory(prefix="ag-web-proof-") as tmp:
        modules = _compile(Path(tmp).resolve(), node, original["deps"], jobs, packages, links)
    modules.update(copied.generate())
    evidence = dict(schema="autograde.next-graph.v1", inputs_sha256=versions.PIN, compiler=core.COMPILER,
                    plugin=dict(url=core.PLUGIN, sha256=core.PLUGIN_PIN), extra=EXTRA,
                    driver_sha256=sources.digest(DRIVER.read_bytes()), packages=packages, modules=modules,
                    links_sha256=sources.digest(sources.encode(sorted((*k, v) for k, v in links.items()))))
    return sources.encode(evidence) + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, help="Save a candidate receipt to a new file")
    args = parser.parse_args()
    actual = generate()
    if args.output:
        with args.output.open("xb") as stream:
            stream.write(actual)
    else:
        check(actual == RECEIPT.read_bytes())
    print("Verified modules", len(TARGETS) + 1, sources.digest(actual))


if __name__ == "__main__":
    main()
