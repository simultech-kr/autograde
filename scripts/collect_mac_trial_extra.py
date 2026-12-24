"""Reproduce five Next.js compiled trees for the Mac Python 10.45 classroom.

read_receipt() and apply() work offline. Only the developer command downloads
pinned inputs and runs the checked ncc compiler in a read-only Node sandbox.
The taskfile, package scripts and examined code are never executed.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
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
    from . import collect_mac_trial_graph as graph
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import collect_mac_trial_graph as graph
    finally:
        sys.path.pop(0)

sources, versions, check = graph.sources, graph.versions, graph.check
RECEIPT = Path(__file__).with_name("next-16.4.6.extra.json")
PIN = "3eba05c1db6709b2bbfe6fc6a750e4eaf6f7ea227b932ba97cd98da124cf0e99"
CI_REV = "f43f6a1cefff47fb361c88cf4b943fdbcaafe540"
CI_URL = "https://codeload.github.com/watson/ci-info/tar.gz/" + CI_REV
CI_PIN = "1bcf8c749d417662f240f1486813becb961ce435ef4e63b657fb09297e5a8ee8"
MINI = "mini-css-extract-plugin"
TREES = {
    "ci-info": "95481df0990324b2190d54c6912aa8089223878bad98750f53bd1bcc78285888",
    "debug": "496c1caffdf8b84a555e7e0d7e9dc08692186f0ed7fb7fec1855a29eaeba9746",
    "lru-cache": "83419689c34b1ab0059692a00411f268263716d1125f80673762fb17dbd056f7",
    MINI: "c7810ee63af787bfdb505b88beb86687b7d29886b230a2d7689497a341b52725",
    "sass-loader": "7605f2b0dab7d4b5c58632414ac977927b22f73e777690d5473ee40a24a5d2a2",
}


def read_receipt():
    check(RECEIPT.is_file() and not RECEIPT.is_symlink() and RECEIPT.stat().st_size < 16384)
    data = RECEIPT.read_bytes()
    check(sources.digest(data) == PIN)
    return json.loads(data)


def apply(rows, files, receipt):
    """Validate the complete input and compiled trees before changing any row."""
    check(sources.digest(sources.encode(receipt) + b"\n") == PIN)
    check(receipt["inputs_sha256"] == versions.PIN and receipt["schema"] == "autograde.next-extra.v1")
    versions.verify_tree(files)
    refs = versions.read_receipt()
    todo = dict(receipt["modules"])
    check(todo.keys() == TREES.keys())
    updates = []
    for row in rows:
        proof = row.get("version_proof", {})
        name = proof.get("directory")
        if row["group"] != "next" or name not in TREES:
            continue
        check(name in todo and not row["version"] and row["name"] == name)
        check(row["source"] == versions.BASE + name + "/package.json")
        module = todo.pop(name)
        package = receipt["packages"][module["spec"]]
        subtree = {k[len(name)+1:]: v for k, v in files.items() if k.startswith(name + "/")}
        check(subtree == module["files"] and sources.digest(sources.encode(subtree)) == TREES[name])
        expected = {k: v for k, v in refs[name].items() if k != "name"}
        check(proof == dict(expected, directory=name, files=len(subtree), tree_sha256=TREES[name]))
        check(package["name"] == name)
        if name == "ci-info":
            check(package["revision"] == proof["input_revision"] == CI_REV and package["sha256"] == CI_PIN)
        elif name != "lru-cache":
            check(proof["integrity"] == package["integrity"] and proof["input_version"] == package["version"])
        evidence = dict(proof, kind="reproduced", receipt_sha256=PIN,
                        input_name=name, input_version=package["version"])
        if name == "ci-info":
            evidence.update(source_archive=CI_URL, source_sha256=CI_PIN)
        else:
            evidence.update(integrity=package["integrity"])
        updates.append((row, evidence))
    check(not todo)
    for row, proof in updates:
        row.update(version=proof["input_version"], version_proof=proof)


def _spec(key):
    # pnpm 10's POSIX virtual-store filename. Peer suffixes and truncation
    # affect webpack module identifiers. Never rewrite the resulting JS.
    spec = re.sub(r"\)\(|\(|\)", "_", key.replace("/", "+").replace(":", "+").removesuffix(")"))
    if len(spec) > 120:
        spec = spec[:87] + "_" + sources.digest(spec.encode())[:32]
    check(re.fullmatch(r"[@a-z0-9_.+=-]{1,120}", spec))
    return spec


def _plan(lock, task):
    integrity = dict(re.findall(r"^  '?([^\n']+)'?:\n    resolution: \{integrity: (sha512-[A-Za-z0-9+/=]+)\}",
                                lock, re.M))
    check("ci-info@" + CI_URL + ":\n    resolution: {tarball: " + CI_URL + "}\n    version: 2.0.0" in lock)
    ci = _spec("ci-info@" + CI_URL)
    packages = {ci: dict(name="ci-info", version="2.0.0", revision=CI_REV, url=CI_URL, sha256=CI_PIN)}
    # lru-cache is not declared by the importer. The lock's v7 tarball
    # reproduces all three shipped files, including the executable.
    keys = [graph.core.COMPILER, "ms@2.1.3", "supports-color@8.1.1", "has-flag@4.0.0", "lru-cache@7.18.3"]
    refs = versions.read_receipt()
    for name in ("debug", MINI, "sass-loader"):
        key = name + "@" + refs[name]["input_version"]
        check(integrity[key] == refs[name]["integrity"])
        keys.append(key)
    for key in keys:
        name, version = key.rsplit("@", 1)
        resolved = key
        if name in (MINI, "sass-loader"):
            resolved, = re.findall(r"^  (" + re.escape(key) + r"\([^\n]+\)):$", lock, re.M)
        packages[_spec(resolved)] = dict(name=name, version=version, integrity=integrity[key])
    defaults = dict(re.findall(r"^externals\['([^']+)'\] =\s*'([^']+)'", task, re.M))
    initial = task.split("const externals = {")[1].split("\n}")[0]
    defaults.update(re.findall(r"^  '?([^' ]+)'?:\s*'([^']+)'", initial, re.M))
    jobs = []
    for spec, info in packages.items():
        name = info["name"]
        if name not in TREES:
            continue
        if name != MINI:
            opts = graph._options(name, task, defaults)
        else:
            opts = dict(packageName=name, externals={k: v for k, v in defaults.items() if k != name})
            for entry in ("index.js", "hmr/hotModuleReplacement.js"):
                ext = dict(defaults)
                ext["schema-utils"] = defaults["schema-utils3"]
                if entry.startswith("hmr/"):
                    ext["./hmr"] = "./hmr"
                else:
                    ext.update({"./index": "./index.js", "webpack-sources": defaults["webpack-sources1"]})
                jobs.append(dict(name=name, directory=name + "/" + entry, spec=spec,
                                 entry="../../node_modules/.pnpm/" + spec + "/node_modules/" + name + "/dist/" + entry,
                                 options=dict(externals=ext)))
            opts["externals"]["./index"] = "./index.js"
        if name in (MINI, "sass-loader"):
            opts["externals"]["schema-utils"] = defaults["schema-utils3"]
        if name == "sass-loader":
            opts["externals"]["loader-utils"] = defaults["loader-utils2"]
        jobs.append(dict(name=name, directory=name, spec=spec, options=opts))
    return packages, jobs


def _ci_source(path):
    raw = subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--connect-timeout", "8",
                          "--max-time", "35", "--max-filesize", "500000", "--retry", "1", CI_URL],
                         check=True, timeout=90, stdout=subprocess.PIPE).stdout
    check(sources.digest(raw) == CI_PIN)
    path.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for filename in ("index.js", "vendors.json", "LICENSE", "package.json"):
            member = archive.getmember("ci-info-" + CI_REV + "/" + filename)
            check(member.isfile() and not member.issparse() and 0 < member.size < 131072)
            (path / filename).write_bytes(archive.extractfile(member).read())
    manifest = json.loads((path / "package.json").read_bytes())
    check(manifest["name"] == "ci-info" and manifest["version"] == "2.0.0")


def _build(root, packages, jobs, deps, node):
    store = root / "node_modules/.pnpm"
    next_root = root / "packages/next"
    next_root.mkdir(parents=True)
    (next_root / "package.json").write_bytes(deps)
    paths = {info["name"]: store / spec / "node_modules" / info["name"] for spec, info in packages.items()}

    def prepare(info):
        path = paths[info["name"]]
        if info["name"] == "ci-info":
            _ci_source(path)
        else:
            graph.unpack(path, graph._registry(info), info)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(prepare, packages.values()))
    (paths["debug"].parent / "ms").symlink_to(paths["ms"])
    (store / "node_modules").mkdir()
    for dep in ("supports-color", "has-flag"):
        (store / "node_modules" / dep).symlink_to(paths[dep])
    utils = paths["sass-loader"] / "dist/utils.js"
    utils.write_text(re.sub(r"""require\.resolve\(["'](sass|node-sass|sass-embedded)["']\)""",
                            r'eval("require").resolve("\1")', utils.read_text()))
    (root / "plan.json").write_bytes(sources.encode(jobs))
    driver = root / "build.cjs"
    driver.write_bytes(graph.DRIVER.read_bytes())
    result = subprocess.run([node, "--permission", f"--allow-fs-read={root}", "--no-addons", str(driver)],
                            cwd=root, env={"HOME": str(root)}, check=True, timeout=60,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    trees = json.loads(result.stdout)
    # Only the final pass emits the plugin manifest and LICENSE in Next's task.
    # Our shared driver always emits them. Check both auxiliary copies first.
    for entry in ("index.js", "hmr/hotModuleReplacement.js"):
        part = trees.pop(MINI + "/" + entry)
        check(part.pop("LICENSE") == trees[MINI]["LICENSE"])
        part.pop("package.json")
        check(part.keys() == ({"loader.js", "index.js"} if entry == "index.js" else {"hotModuleReplacement.js"}))
        for name, digest in part.items():
            trees[MINI][str(Path(entry).parent / name)] = digest
    check(trees.keys() == TREES.keys())
    for name, tree in trees.items():
        check(sources.digest(sources.encode(tree)) == TREES[name])
    return {job["name"]: dict(spec=job["spec"], files=trees[job["name"]])
            for job in jobs if "entry" not in job}


def generate():
    node = shutil.which("node")
    check(node and subprocess.check_output([node, "--version"], env={}, timeout=6).startswith(b"v26."))
    check(sources.digest(sources._fetch(graph.core.PLUGIN)) == graph.core.PLUGIN_PIN)
    inputs = dict(sources._fixed(key) for key in ("lock", "task", "deps"))
    packages, jobs = _plan(inputs["lock"].decode(), inputs["task"].decode())
    with TemporaryDirectory(prefix="ag-next-extra-") as tmp:
        modules = _build(Path(tmp).resolve(), packages, jobs, inputs["deps"], node)
    return sources.encode(dict(schema="autograde.next-extra.v1", inputs_sha256=versions.PIN,
                               compiler=graph.core.COMPILER, driver_sha256=sources.digest(graph.DRIVER.read_bytes()),
                               plugin=dict(url=graph.core.PLUGIN, sha256=graph.core.PLUGIN_PIN),
                               packages=packages, modules=modules, plan_sha256=sources.digest(sources.encode(jobs)))) + b"\n"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, help="Save the candidate receipt to a new file")
    args = cli.parse_args()
    evidence = generate()
    if args.output:
        with args.output.open("xb") as out:
            out.write(evidence)
    else:
        check(evidence == RECEIPT.read_bytes() and sources.digest(evidence) == PIN)
    print("Verified five additional modules, 18 installed files", sources.digest(evidence))
