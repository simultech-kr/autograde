"""Match Next's private @next/font workspace to all installed output files.

Offline callers use read_receipt() and apply(). The developer command fetches
the pinned sources and runs only the locked TypeScript and ncc compilers under
Node 26 without permission to write files. It verifies emitted bytes, not a
type check of the Next.js monorepo or an npm release of the private workspace.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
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
RECEIPT = Path(__file__).with_name("next-16.4.6.fontbuild.json")
PIN = "ed0523c3e32ca9a0e8295271c76528f708e5f87e2b2acbefbefb00fbaae4bde3"
NAME = "@next/font"
TREE = "671ceaf12cc58d06590e3244aa1a89ea450a99693dab23382314a05f8fdb338b"
SOURCE = "bdb5d7bd11f41bf7cfbd1aa66319f916be1745402b2cd2cdcff2d90a596f0303"
GRAPH_DRIVER = "0cb1f88cdde257536333c6d4b1b80294719b2e031a9795e270f65e52c25ed178"
COPY = [d + "/" + f for d in ("google", "local") for f in ("index.d.ts", "index.js", "loader.d.ts", "loader.js")]
SOURCE_FILES = COPY + """
fontkit.js package.json tsconfig.build.json tsconfig.json
src/constants.ts src/format-available-values.ts src/google/fetch-css-from-google-fonts.ts
src/google/fetch-font-file.ts src/google/fetch-resource.ts src/google/find-font-files-in-css.ts
src/google/font-data.json src/google/get-fallback-font-override-metrics.ts src/google/get-font-axes.ts
src/google/get-google-fonts-url.ts src/google/get-proxy-agent.ts src/google/google-fonts-metadata.ts
src/google/index.ts src/google/loader.ts src/google/retry.ts src/google/sort-fonts-variant-values.ts
src/google/validate-google-font-function-call.ts src/local/get-fallback-metrics-from-font-file.ts
src/local/index.ts src/local/loader.ts src/local/pick-font-file-for-fallback-generation.ts
src/local/validate-local-font-function-call.ts src/next-font-error.ts src/types.ts
""".split()
# Emit with the repository's declaration flag and tsconfig. Ambient types
# outside this package are not used to assert semantic type correctness.
DRIVER = """
const dir = path.join(root, 'packages/font')
process.chdir(dir)
const ts = require('./packages/font/node_modules/typescript')
const options = ts.getParsedCommandLineOfConfigFile(path.join(dir,'tsconfig.build.json'),{declaration:true},ts.sys)
assert.equal(options.errors.length,0)
const out = {}
function add(key,bytes){
  assert(!Object.hasOwn(out,key) && key.startsWith('dist/') && !key.includes('..'))
  out[key]=hash(bytes)
}
const program=ts.createProgram(options.fileNames, options.options)
assert.equal(program.getSyntacticDiagnostics().length,0)
const result=program.emit(undefined,(file,bytes)=>add(path.relative(dir,file),bytes))
assert(!result.emitSkipped && !result.diagnostics.length)
async function run(){
  const result=await ncc(path.join(dir,'fontkit.js'),{minify:true,cache:false,quiet:true})
  assert.deepEqual(Object.keys(result.assets),[])
  add('dist/fontkit/index.js',result.code)
  process.stdout.write(JSON.stringify(out))
}
run().catch(err=>{console.error(String(err).slice(0,400));process.exitCode=1})
"""


def read_receipt():
    check(RECEIPT.is_file() and not RECEIPT.is_symlink() and RECEIPT.stat().st_size < 24576)
    data = RECEIPT.read_bytes()
    check(sources.digest(data) == PIN)
    return json.loads(data)


def apply(rows, files, receipt):
    check(sources.digest(sources.encode(receipt) + b"\n") == PIN)
    check(receipt["inputs_sha256"] == versions.PIN and receipt["schema"] == "autograde.next-fontbuild.v1")
    versions.verify_tree(files)
    selected = [row for row in rows if row["group"] == "next" and row.get("version_proof", {}).get("directory") == NAME]
    check(len(selected) == 1)
    row, = selected
    module = receipt["modules"][NAME]
    subtree = {k[len(NAME)+1:]: v for k, v in files.items() if k.startswith(NAME + "/")}
    check(subtree == module["files"] and len(subtree) == 57 and sources.digest(sources.encode(subtree)) == TREE)
    check(not row["version"] and row["name"] == NAME and row["source"] == versions.BASE + NAME + "/package.json")
    reference = dict(versions.read_receipt()[NAME])
    check(reference.pop("name") == NAME and reference["input_version"] == receipt["packages"][module["spec"]]["version"])
    check(row["version_proof"] == dict(reference, directory=NAME, files=57, tree_sha256=TREE))
    row.update(version=reference["input_version"],
               version_proof=dict(row["version_proof"], kind="reproduced", receipt_sha256=PIN,
                                  workspace_source=sources.NEXT + "packages/font/", source_sha256=SOURCE))


def plan(lock):
    check(sources.digest(lock) == sources.FIXED["lock"][1])
    text = lock.decode()
    integrity = dict(re.findall(r"^  '?([^\n']+)'?:\n    resolution: \{integrity: (sha512-[A-Za-z0-9+/=]+)\}",
                                text, re.M))
    snapshots = dict(re.findall(r"^  '?([^\n']+)'?:[^\n]*\n((?:    [^\n]*\n)*)",
                                text.split("\nsnapshots:\n")[1], re.M))
    packages, links = {}, []

    def include(key):
        if key in packages:
            return
        name, version = key.rsplit("@", 1)
        check(graph.NAME.fullmatch(name) and graph.VERSION.fullmatch(version))
        packages[key] = dict(name=name, version=version, integrity=integrity[key])
        for dep, ver in re.findall(r"^      '?(@?[a-z0-9_./-]+)'?: '?([^' \n]+)'?$", snapshots[key], re.M):
            target = dep + "@" + ver
            include(target)
            links.append((key, dep, target))

    for key in ("typescript@6.0.2", "fontkit@2.0.2", graph.core.COMPILER):
        include(key)
        links.append((NAME, packages[key]["name"], key))
    check(len(packages) == 15)
    return packages, links


def _compile(root, driver, raw, packages, links, node):
    store = root / "node_modules/.pnpm"
    directory = root / "packages/font"
    for filename, data in raw.items():
        path = directory / filename
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)

    def modules(key):
        return directory / "node_modules" if key == NAME else store / key.replace("/", "+") / "node_modules"

    def package(key):
        return modules(key) / packages[key]["name"]

    def fetch(key):
        info = packages[key]
        graph.unpack(package(key), graph._registry(info), info)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch, packages))
    for key, name, dep in links:
        link = modules(key) / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(package(dep))
    entry = root / "build.cjs"
    entry.write_bytes(driver)
    run = subprocess.run([node, "--permission", f"--allow-fs-read={root}", "--no-addons", str(entry)],
                         cwd=root, env={"HOME": str(root)}, check=True, timeout=100,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    result = json.loads(run.stdout)
    check(len(result) == 48 and "dist/fontkit/index.js" in result)
    return result


def generate():
    node = shutil.which("node")
    check(node and subprocess.check_output([node, "--version"], env={}, timeout=6).startswith(b"v26."))
    task = sources._fixed("task")[1]
    check(b"ncc_next_font" in task and b"{dist,google,local}/**/*.{js,json,d.ts}" in task)
    packages, links = plan(sources._fixed("lock")[1])
    url = sources.NEXT + "packages/font/"
    with ThreadPoolExecutor(max_workers=5) as pool:
        raw = dict(zip(SOURCE_FILES, pool.map(sources._fetch, [url + name for name in SOURCE_FILES]), strict=True))
    files = {name: sources.digest(data) for name, data in raw.items()}
    check(sources.digest(sources.encode(files)) == SOURCE and files["package.json"] == sources.FIXED["font"][1])
    pkg = json.loads(raw["package.json"])
    check(pkg["private"] is True and pkg["version"] == "16.4.6" and pkg["name"] == NAME)
    driver = graph.DRIVER.read_bytes()
    check(sources.digest(driver) == GRAPH_DRIVER)
    driver = driver.split(b"const entrypoints =", 1)[0] + DRIVER.encode()
    with TemporaryDirectory(prefix="ag-fontbuild-") as tmp:
        outputs = _compile(Path(tmp).resolve(), driver, raw, packages, links, node)
    outputs.update({k: files[k] for k in COPY})
    manifest = dict(name=NAME, license=pkg["license"], types=pkg["types"])
    outputs["package.json"] = sources.digest(json.dumps(manifest, separators=(",", ":")).encode() + b"\n")
    check(len(outputs) == 57 and sources.digest(sources.encode(outputs)) == TREE)
    spec = NAME + "@" + pkg["version"]
    packages[spec] = dict(name=NAME, version=pkg["version"], private=True, source=url, sha256=SOURCE)
    return sources.encode(dict(schema="autograde.next-fontbuild.v1", inputs_sha256=versions.PIN,
                               compiler=graph.core.COMPILER, typescript="6.0.2", driver_sha256=sources.digest(driver),
                               packages=packages, files=files, links=links,
                               modules={NAME: dict(spec=spec, files=outputs)})) + b"\n"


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
    print("Verified @next/font 16.4.6, 57 installed files", sources.digest(evidence))
