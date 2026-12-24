"""Rebuild Next 16.4.6's generated babel-packages files and compare with its npm tarball.

Developer command only. Downloads locked inputs, never runs their lifecycle scripts,
and invokes only the checked ncc compiler in read-only Node. No classroom required.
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
    from . import collect_mac_trial_extra as extra, collect_mac_trial_versions as npm
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import collect_mac_trial_extra as extra
        import collect_mac_trial_versions as npm
    finally:
        sys.path.pop(0)

graph, versions, sources, check = extra.graph, extra.versions, extra.sources, extra.check
RECEIPT = Path(__file__).with_name("next-16.4.6.babel-lineage.json")
PIN = "5aaa182fa0a59130f0090dca3c14bea5ea4edd6e663cfd5d31623a7f23ea080e"
DRIVER = "0cb1f88cdde257536333c6d4b1b80294719b2e031a9795e270f65e52c25ed178"
PARSER = "@babel/eslint-parser"
ENTRY = "src/bundles/babel/packages-bundle.js"
PARSE_SHA = "7aede3d120d16e7bd6e43f709294a838e4a705179c4705b3caba54a58f21ea11"


def read_receipt():
    check(not RECEIPT.is_symlink() and RECEIPT.is_file() and RECEIPT.stat().st_size < 16384)
    data = RECEIPT.read_bytes()
    check(sources.digest(data) == PIN)
    return json.loads(data)


def _plan(original):
    """Use only the immutable upstream importer and pnpm peer snapshots."""
    for key in ("task", "lock", "babel", "deps"):
        check(sources.digest(original[key]) == sources.FIXED[key][1])
    task, lock = original["task"].decode(), original["lock"].decode()
    deps = json.loads(original["deps"])["devDependencies"]
    check("@vercel/ncc@" + deps["@vercel/ncc"] == graph.core.COMPILER)
    external = dict(re.findall(r"^externals\['([^']+)'\] =\s*'([^']+)'", task, re.M))
    for declaration in ("const externals = {", "const babelCorePackages = {"):
        block = task.split(declaration)[1].split("\n}")[0]
        external.update(re.findall(r"^  '?([^' ]+)'?:\s*'([^']+)'", block, re.M))
    importer = lock.split("\n  packages/next:\n")[1].split("\n  packages/")[0]
    roots = dict(re.findall(r"^      '?([@./a-zA-Z0-9_-]+)'?:\n        specifier: [^\n]+\n"
                            r"        version: ([^ \n]+)", importer, re.M))
    pins = dict(re.findall(r"^  '?([^\n']+)'?:\n    resolution: \{integrity: (sha512-[A-Za-z0-9+/=]+)\}",
                           lock, re.M))
    snapshots = dict(re.findall(r"^  '?([^\n']+)'?:[^\n]*\n((?:    [^\n]*\n)*)",
                                lock.split("\nsnapshots:\n")[1], re.M))
    packages, links, direct = {}, {}, {}

    def include(key):
        name, version = key.split("(")[0].rsplit("@", 1)
        spec = extra._spec(key)
        if spec in packages:
            return spec
        check(graph.NAME.fullmatch(name) and "patch_hash=" not in key)
        packages[spec] = dict(name=name, version=version, integrity=pins[name + "@" + version])
        # Only the eslint package version and a runtime helper are read by this bundle.
        if name not in {"eslint", "@babel/runtime"}:
            for dep, ver in re.findall(r"^      '?(@?[a-z0-9_./-]+)'?: '?([^' \n]+)'?$", snapshots[key], re.M):
                if dep not in external and not dep.startswith("@types/"):
                    links[spec, dep] = include(dep + "@" + ver)
        return spec

    include(graph.core.COMPILER)
    for name in re.findall(r"require\('([^']+)'\)", original["babel"].decode()):
        check(roots[name].split("(")[0] == deps[name] and name not in direct)
        direct[name] = include(name + "@" + roots[name])
    runtime = include("@babel/runtime@" + roots["@babel/runtime"])
    check((len(direct), len(packages), len(links), len(external)) == (17, 135, 251, 141))
    return direct, packages, links, runtime, external


def _resolve(path, data, info):
    # resolve ships test fixtures with nested node_modules. Keep only the library.
    check(info["version"] == "1.22.10" and "sha512-" + b64encode(sha512(data).digest()).decode() == info["integrity"])
    path.mkdir(parents=True)
    (path / "lib").mkdir()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for member in archive:
            if re.fullmatch(r"package/(?:lib/[\w.-]+\.js(?:on)?|index\.js|package\.json)", member.name):
                check(member.isfile() and not member.issparse() and 0 < member.size <= 64 << 10)
                with (path / member.name[8:]).open("xb") as stream:
                    stream.write(archive.extractfile(member).read())


def _package(path, info):
    name, version = info["name"], info["version"]
    if graph.VERSION.fullmatch(version):
        data = graph._registry(info)
    else:
        check(version in {"5.1.1-v1", "7.21.0-placeholder-for-preset-env.2", "0.1.6-no-external-plugins"})
        data = sources._fetch(f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz")
    unpack = _resolve if name == "resolve" else graph.unpack
    unpack(path, data, info)
    return sources.digest(data)


def _compile(root, node, original, plan):
    direct, packages, links, runtime, external = plan
    store = root / "node_modules/.pnpm"
    base = root / "packages/next"
    (base / ENTRY).parent.mkdir(parents=True)
    (base / ENTRY).write_bytes(original["babel"])
    (base / "package.json").write_bytes(original["deps"])

    def path(spec):
        return store / spec / "node_modules" / packages[spec]["name"]

    with ThreadPoolExecutor(max_workers=5) as pool:
        hashes = dict(zip(packages, pool.map(lambda k: _package(path(k), packages[k]), packages), strict=True))

    # Mirror ncc_babel_bundle_packages. Reproduce the parser shim before adding any links.
    parser = path(direct[PARSER]) / "lib/parse.cjs"
    patched = parser.read_bytes().replace(b"const babelParser = require((",
        b"function noop(){};\nconst babelParser = require('@babel/parser');noop((", 1).replace(b"require.resolve", b"noop")
    check(sources.digest(patched) == PARSE_SHA)
    parser.write_bytes(patched)

    def link(directory, name, spec):
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(path(spec))

    for (spec, name), dest in links.items():
        link(store / spec / "node_modules", name, dest)
    for name, spec in direct.items():
        link(base / "node_modules", name, spec)
    link(root / "node_modules", "@babel/runtime", runtime)

    # Reuse the reviewed ncc bootstrap, with a single direct entry and no asset rewrites.
    shared = graph.DRIVER.read_bytes()
    check(sources.digest(shared) == DRIVER)
    driver = shared.split(b"async function compile(")[0] + b"""
process.chdir(path.join(root, 'packages/next'))
build(path.resolve('src/bundles/babel/packages-bundle.js'), { externals: JSON.parse(checkedRead(path.join(root, 'external.json'))) })
  .then(({code, assets}) => { assert.deepEqual(Object.keys(assets), []); process.stdout.write(code) })
"""
    (root / "external.json").write_bytes(sources.encode(external))
    (root / "build.cjs").write_bytes(driver)
    run = subprocess.run([node, "--permission", f"--allow-fs-read={root}", "--no-addons", str(root / "build.cjs")],
                         cwd=root, env={"HOME": str(root)}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         check=True, timeout=120)
    outputs = {"packages-bundle.js": run.stdout, "package.json": b'{"name":"babel-packages","main":"./packages-bundle.js"}\n'}
    return outputs, hashes, sources.digest(driver)


def generate():
    node = shutil.which("node")
    check(node and subprocess.check_output([node, "--version"], env={}, timeout=6).startswith(b"v26."))
    check(sources.digest(sources._fetch(graph.core.PLUGIN)) == graph.core.PLUGIN_PIN)
    original = dict(sources._fixed(key) for key in ("task", "lock", "babel", "deps"))
    plan = _plan(original)
    direct, packages, links, runtime, external = plan
    raw = subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--retry", "1",
                          "--connect-timeout", "8", "--max-time", "100", "--max-filesize", "50000000",
                          versions.NPM], check=True, timeout=240, stdout=subprocess.PIPE).stdout
    expected = {n.split("/", 1)[1]: data for n, data in npm.compiled(raw).items() if n.startswith("babel-packages/")}
    with TemporaryDirectory(prefix="ag-babel-proof-") as folder:
        outputs, hashes, driver = _compile(Path(folder).resolve(), node, original, plan)
    check(outputs == expected)
    materials = dict(packages=packages, links=sorted((*k, v) for k, v in links.items()),
                     external=external, runtime=runtime, direct=direct, hashes=hashes)
    return sources.encode(dict(
        schema="autograde.next-babel.v1", compiler=graph.core.COMPILER, inputs_sha256=versions.PIN,
        packages=len(packages), links=len(links), externals=len(external),
        materials_sha256=sources.digest(sources.encode(materials)), driver_sha256=driver,
        plugin_sha256=graph.core.PLUGIN_PIN, parser_sha256=PARSE_SHA,
        source_sha256={k: sources.digest(v) for k, v in original.items()},
        direct=[dict(name=name, version=packages[key]["version"], sha256=hashes[key]) for name, key in direct.items()],
        files={name: sources.digest(data) for name, data in outputs.items()})) + b"\n"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--output", type=Path, help="Save the candidate receipt to a new file")
    args = cli.parse_args()
    receipt = generate()
    if args.output:
        with args.output.open("xb") as target:
            target.write(receipt)
    else:
        check(read_receipt() == json.loads(receipt) and sources.digest(receipt) == PIN)
    print("Verified 17 direct inputs and both bundled files", sources.digest(receipt))
