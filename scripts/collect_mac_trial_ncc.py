"""Reproduce selected Mac 10.41.13 components from pinned Next.js inputs.

Developer command only. Requires Node 26 with the permission model. Never used
by the offline reader, installer, student IDE or classroom server.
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
    from . import mac_trial_sources as sources, mac_trial_versions as versions
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import mac_trial_sources as sources
        import mac_trial_versions as versions
    finally:
        sys.path.pop(0)

check = versions.check
PLUGIN = sources.NEXT + "packages/next/taskfile-ncc.js"
PLUGIN_PIN = "dee55a96dbe764d8d7fd1c74843aa018518b4289c82d07dd2bc5d68d134b1b65"
COMPILER = "@vercel/ncc@0.38.4"
DRIVER = Path(__file__).with_name("mac_trial_ncc.cjs")
RECEIPT = Path(__file__).with_name("next-16.4.6.rebuilt.json")
# Only reviewed recipes. Never search versions until one matches, or
# rewrite module IDs in the resulting bytes to fit an installed bundle.
TARGETS = """
anser async-retry async-sema browserify-zlib buffer bytes cli-select commander
constants-browserify content-disposition content-type cookie css.escape data-uri-to-buffer
devalue domain-browser events fresh gzip-size https-browserify icss-utils ignore-loader
ipaddr.js is-animated is-docker is-wsl json5 loader-runner lodash.curry nanoid os-browserify
p-limit path-browserify path-to-regexp picomatch postcss-flexbugs-fixes postcss-modules-extract-imports
postcss-modules-values postcss-value-parser process querystring-es3 safe-stable-stringify semver
setimmediate shell-quote source-map string-hash string_decoder strip-ansi superstruct text-table
tty-browserify unistore vm-browserify web-vitals web-vitals-attribution write-file-atomic ws zod
zod-validation-error
""".split()
# Only these transitive modules are bundled. Versions and integrity values
# come from the exact snapshot, not a range in an upstream manifest.
BUNDLED = {
    "async-retry": ["retry"], "browserify-zlib": ["pako"], "buffer": ["base64-js", "ieee754"],
    "cli-select": ["ansi-escapes"], "content-disposition": ["safe-buffer"],
    "gzip-size": ["duplexer", "pify"], "p-limit": ["yocto-queue"], "string_decoder": ["safe-buffer"],
    "strip-ansi": ["ansi-regex"], "write-file-atomic": ["signal-exit"],
}


def unpack(destination, data, sri):
    check("sha512-" + b64encode(sha512(data).digest()).decode() == sri)
    destination.mkdir(parents=True, exist_ok=False)
    size = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for i, member in enumerate(archive):
            size += member.size
            check(i < 4000 and 0 <= member.size and size < 48 << 20)
            if member.isdir():
                continue
            path = member.name.removeprefix("package/")
            check(path != member.name and not set(path.split("/")) & {"", ".", "..", "node_modules"}
                  and not re.search(r"[\\:\x00-\x1f]", path) and member.isfile() and not member.issparse())
            target = destination / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                shutil.copyfileobj(archive.extractfile(member), out)


def fetch(root, item):
    spec, info = item
    name, version = info["name"], info["version"]
    check(re.fullmatch(r"(?:@vercel/)?[a-z0-9][a-z0-9_.-]*", name) and re.fullmatch(r"\d+\.\d+\.\d+", version))
    url = f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"
    data = subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--connect-timeout", "8",
                           "--max-time", "45", "--max-filesize", "8000000", "--retry", "1", url],
                          stdout=subprocess.PIPE, check=True, timeout=110).stdout
    destination = root / spec / "node_modules" / name
    unpack(destination, data, info["integrity"])
    meta = json.loads((destination / "package.json").read_bytes())
    check(meta["name"] == name and meta["version"] == version)


def plan(lock, task):
    check(sources.digest(lock) == sources.FIXED["lock"][1] and sources.digest(task) == sources.FIXED["task"][1])
    task, lock = task.decode(), lock.decode()
    external = dict(re.findall(r"externals\['([^']+)'\] =\s*'([^']+)'", task))
    external["postcss"] = "postcss"
    integrity = dict(re.findall(r"^  '?([^\n']+)'?:\n    resolution: \{integrity: (sha512-[A-Za-z0-9+/=]+)\}",
                                lock, re.M))
    snapshots = lock.split("\nsnapshots:\n")[1]
    packages = {}
    links = {}
    inputs = versions.read_receipt()

    def include(key):
        name, version = key.rsplit("@", 1)
        matches = re.findall(r"^  '?" + re.escape(key) + r"(?:\(([^)\n]+)\))?'?:[^\n]*\n((?:    [^\n]*\n)*)",
                             snapshots, re.M)
        check(len(matches) == 1)
        peer, details = matches[0]
        spec = key.replace("/", "+") + ("_" + peer if peer else "")
        check(re.fullmatch(r"[@a-z0-9_.+-]+", spec))
        packages[spec] = dict(name=name, version=version, integrity=integrity[key])
        for dep in BUNDLED.get(name, []):
            ver, = re.findall(r"^      " + re.escape(dep) + r": (\d+\.\d+\.\d+)$", details, re.M)
            links[spec, dep] = include(dep + "@" + ver)
        return spec

    include(COMPILER)
    jobs = []
    for directory in TARGETS:
        ref = inputs[directory]
        name = ref["input_name"]
        spec = include(name + "@" + ref["input_version"])
        check(ref["kind"] == "reference" and ref["integrity"] == packages[spec]["integrity"])
        marker = ".target('src/compiled/" + directory + "')"
        check(marker in task)
        block = task.split(marker)[0].rsplit("export async function", 1)[-1]
        opts = {}
        if "target: 'es5'" in block:
            opts["target"] = "es5"
        if "mainFields: ['browser', 'main']" in block:
            opts["mainFields"] = ["browser", "main"]
        if "esm: false" in block:
            opts["esm"] = False
        if "externals" in block:
            opts["externals"] = {k: v for k, v in external.items() if k != name}
        jobs.append(dict(directory=directory, name=name, spec=spec, options=opts))
    return jobs, packages, links


def generate():
    node = shutil.which("node")
    check(node and subprocess.check_output([node, "--version"], env={}, timeout=6).startswith(b"v26."))
    check(sources.digest(sources._fetch(PLUGIN)) == PLUGIN_PIN)
    original = dict(sources._fixed(key) for key in ("lock", "deps", "task"))
    check(json.loads(original["deps"])["devDependencies"]["@vercel/ncc"] == COMPILER.split("@")[-1])
    jobs, packages, links = plan(original["lock"], original["task"])
    with TemporaryDirectory(prefix="ag-ncc-") as folder:
        root = Path(folder).resolve()
        store = root / "node_modules/.pnpm"
        (root / "packages/next").mkdir(parents=True)
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(lambda item: fetch(store, item), packages.items()))
        for (spec, name), dep in links.items():
            link = store / spec / "node_modules" / name
            link.symlink_to(store / dep / "node_modules" / name)
        (root / "plan.json").write_bytes(sources.encode(jobs))
        driver = root / "build.cjs"
        driver.write_bytes(DRIVER.read_bytes())
        output = subprocess.run([node, "--permission", f"--allow-fs-read={root}", "--no-addons", str(driver)],
                                cwd=root, env={"HOME": str(root)}, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, check=True, timeout=120).stdout
    trees = json.loads(output)
    check(trees.keys() == set(TARGETS))
    results = {job["directory"]: dict(spec=job["spec"], files=trees[job["directory"]]) for job in jobs}
    return sources.encode(dict(schema="autograde.next-reproduction.v1", inputs_sha256=versions.PIN,
                               plugin=dict(url=PLUGIN, sha256=PLUGIN_PIN), compiler=COMPILER,
                               driver_sha256=sources.digest(DRIVER.read_bytes()), packages=packages,
                               modules=results)) + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, help="Save a candidate receipt to a new file")
    args = parser.parse_args()
    actual = generate()
    if args.output:
        with args.output.open("xb") as f:
            f.write(actual)
    else:
        check(actual == RECEIPT.read_bytes())
    print(len(TARGETS), sources.digest(actual))


if __name__ == "__main__":
    main()
