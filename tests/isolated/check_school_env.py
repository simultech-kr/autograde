"""Verify offline, or reproduce @next/env's JS from hash-pinned sources with Node 26.

The optional build neither runs lifecycle scripts nor executes the generated JS.
Use --inputs for a directory of originals, or --fetch to load them in memory.
"""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256, sha512
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import collect_mac_trial_ncc as ncc, next_semver_rebuild as prior
from scripts.qa_files import _cli_path, _read, _require
from scripts.school_evidence import env


ERROR = "@next/env 입력 버전과 지문, Node.js 26 또는 재현한 배포 파일을 확인하세요."
SPECS = {"@vercel/ncc": "0.38.4", "typescript": "6.0.2", **env.LIBRARIES}
PINS = {
    "typescript-6.0.2.tgz": "0ae5c188a2f5db22df72fe5e74dcbc122afb52031a86dbac33e78a86db39c65e",
    "dotenv-16.3.1.tgz": "2e4101233953ae94349e08a26df333a033972e8ba0abf5a80f4e441de188ca8b",
    "dotenv-expand-10.0.0.tgz": "1c48302f5cb3c45cb97b7186479ed56cbf765461464064157289fcbadaef1938",
    "index.ts": "b219a7b5608b45f7636b1b8d0054ea5792c09ee2b9ef280a72dede651adfee51",
    "package.json": "8b8323fa2707c55e4feecea93d9c6ed3db84a606c6476a2e7abcd33ad34979f2",
    "tsconfig.json": "ccfb05c701093a46f0839325c45295d1af3d2cda3e251e0e7534d7cec01925e1",
    "root-tsconfig.json": "9d33fad04ab54a7eac9e5ea5ee46c98b8f123a4b2ecbf48dcbc1253769d1608e",
}
DRIVER = r"""
const assert = require('node:assert/strict')
const fs = require('node:fs')
const root = process.env.HOME
assert(process.permission && !process.permission.has('fs.write', root))
// Webpack probes each parent with readlink. Python has already resolved this
// existing directory, so its parents cannot be links. Model EINVAL locally
// instead of granting webpack any read access above the scratch directory.
const readlink = fs.readlink
fs.readlink = (p,...args) => {
  if (p === '/' || root.startsWith(p+'/')) {
    return process.nextTick(args.at(-1), Object.assign(new Error('directory'), {code:'EINVAL'}))
  }
  return readlink(p,...args)
}
const ncc = require('@vercel/ncc')
ncc(process.cwd() + '/index.ts', {
  cache:false, minify:true, sourceMapRegister:false, quiet:true, transpileOnly:true
}).then(({code, assets}) => {
  assert.deepEqual(Object.keys(assets), [])
  process.stdout.write(code)
}).catch(() => process.exit(1))
"""


def _get(inputs, url, filename, expected):
    if inputs is not None:
        data = _read(inputs / filename, 8 << 20)
    else:
        data = subprocess.check_output(
            ["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--max-filesize", "8388608",
             "--connect-timeout", "8", "--max-time", "45", "--retry", "1", url], timeout=105)
    _require(sha256(data).hexdigest() == expected, ERROR)
    return data, dict(url=url, sha256=expected, size=len(data))


def _integrity(lock, name, version, raw):
    # Read the exact importer and package resolution. There are multiple
    # versions of both libraries in the same monorepo lock.
    if name != "typescript":
        _require(lock.count("\n  packages/next-env:\n") == 1, ERROR)
        block = lock.split("\n  packages/next-env:\n", 1)[-1].split("\n\n", 1)[0]
        key = repr(name) if name.startswith("@") else name
        _require(f"      {key}:\n        specifier: {version}\n        version: {version}\n" in block + "\n", ERROR)
    else:
        _require(lock.count("\n  .:\n") == 1, ERROR)
        root = lock.split("\n  .:\n", 1)[-1].split("\n  packages/", 1)[0]
        _require(f"      typescript:\n        specifier: {version}\n        version: {version}\n" in root, ERROR)
    spec = name + "@" + version
    entry = repr(spec) if name.startswith("@") else spec
    matches = re.findall(r"^  " + re.escape(entry) + r":\n    resolution: \{integrity: (sha512-[^}\n]+)\}$",
                         lock, re.M)
    integrity = "sha512-" + b64encode(sha512(raw).digest()).decode()
    _require(matches == [integrity], ERROR)
    return integrity


def _library(raw, ref, name, version, texts):
    selected = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as archive:
        for f in archive:
            if f.name in ("package/LICENSE", "package/package.json", "package/lib/main.js"):
                _require(f.name not in selected and f.isfile() and not f.issparse() and 0 < f.size < 65536, ERROR)
                selected[f.name] = archive.extractfile(f).read()
    meta = json.loads(selected["package/package.json"])
    _require((meta["name"], meta["version"], meta["main"], meta["license"]) ==
             (name, version, "lib/main.js", "BSD-2-Clause"), ERROR)
    body = selected["package/LICENSE"]
    pin = sha256(body).hexdigest()
    texts[pin] = body
    notice = dict(path="package/LICENSE", sha256=pin, kind="license")
    return dict(name=name, version=version, declaration=meta["license"],
                scope="@next/env 16.4.6의 배포용 JavaScript를 재현한 입력입니다. 원문은 이 라이브러리의 npm 패키지에서 가져왔습니다.",
                main_sha256=sha256(selected["package/lib/main.js"]).hexdigest(),
                sources=[dict(ref, notices=[notice])])


def _compile(node, files, archives):
    _require(node.is_absolute() and subprocess.check_output(
        [node, "--version"], env={}, timeout=10).startswith(b"v26."), ERROR)
    with TemporaryDirectory(prefix="school-env-") as tmp:
        root = Path(tmp).resolve(strict=True)
        package = root / "packages/next-env"
        package.mkdir(parents=True)
        for filename, body in files.items():
            path = root / "tsconfig.json" if filename == "root-tsconfig.json" else package / filename
            path.write_bytes(body)
        for name, (body, sri) in archives.items():
            spec = name.replace("/", "+") + "@" + SPECS[name]
            target = root / "node_modules/.pnpm" / spec / "node_modules" / name
            ncc.unpack(target, body, sri)
            link = (root if name == "typescript" else package) / "node_modules" / name
            link.parent.mkdir(exist_ok=True, parents=True)
            link.symlink_to(target)
        result = subprocess.run([node, "--permission", f"--allow-fs-read={root}", "--no-addons", "-e", DRIVER],
                                cwd=package, env={"HOME": str(root)}, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=55)
        _require(result.returncode == 0, ERROR)
    return result.stdout


def rebuild(media, inventory, node, inputs):
    expected, manifest = env._bundle(media, inventory)
    lock_url = prior.NEXT + "pnpm-lock.yaml"
    lock, lock_ref = _get(inputs, lock_url, "pnpm-lock.yaml", prior.INPUTS[lock_url])
    files, archives, refs, libraries, texts = {}, {}, {}, [], {}
    for filename in ("index.ts", "package.json", "tsconfig.json", "root-tsconfig.json"):
        item = "tsconfig.json" if filename == "root-tsconfig.json" else "packages/next-env/" + filename
        files[filename], refs[filename] = _get(inputs, prior.NEXT + item, filename, PINS[filename])
    _require(json.loads(files["package.json"]) == manifest, ERROR)
    for name, version in SPECS.items():
        filename = name.rsplit("/", 1)[-1] + "-" + version + ".tgz"
        url = prior.NPM + name + "/-/" + filename
        body, ref = _get(inputs, url, filename, prior.INPUTS.get(url) or PINS[filename])
        sri = _integrity(lock.decode(), name, version, body)
        archives[name] = body, sri
        refs[filename] = dict(ref, integrity=sri)
        if name in env.LIBRARIES:
            libraries.append(_library(body, refs[filename], name, version, texts))
    generated = _compile(node, files, archives)
    _require(generated == expected, ERROR)
    return dict(schema="autograde.next-env-rebuild.v1", release=env.review.VERSION, name=manifest["name"],
                version=manifest["version"], sha256=env.PACKAGE, declaration=manifest["license"],
                inventory_sha256=env.review.INVENTORY, profiles=sorted(inventory["profiles"]),
                dist_sha256=env.DIST, rebuilt_sha256=sha256(generated).hexdigest(), bytes=len(expected),
                exact_rebuild=True, path="package/dist/index.js", direct_notice=False,
                scope="배포용 JavaScript만 재현했습니다. 타입 선언과 전체 패키지 빌드는 포함하지 않습니다.",
                compiler="@vercel/ncc@0.38.4", typescript="6.0.2", node_major=26, transpile_only=True,
                driver_sha256=sha256(DRIVER.encode()).hexdigest(), lock=lock_ref, inputs=refs, libraries=libraries,
                production_approved=False, license_review_complete=False, redistribution_approved=False), texts


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--node", type=_cli_path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true")
    mode.add_argument("--inputs", type=_cli_path)
    args = parser.parse_args()
    if bool(args.node) != bool(args.fetch or args.inputs):
        parser.error("재현하려면 --node와 함께 --fetch 또는 --inputs를 지정하세요.")
    catalog = args.media / env.review.base.FOLDER / "inventory.json"
    inventory = json.loads(_read(catalog, 1 << 20))
    report, texts = env.collect(args.media, inventory)
    if args.node:
        rebuilt, raw = rebuild(args.media, inventory, args.node, args.inputs)
        _require(dict(rebuilt, report_sha256=env.RECEIPT) == report and raw == texts, ERROR)
    print(json.dumps(dict(record_verified=True, rebuilt_now=bool(args.node), bytes=report["bytes"],
                          dist_sha256=report["dist_sha256"], profiles=len(report["profiles"]),
                          original_notices=len(texts), production_approved=False), indent=2))


if __name__ == "__main__":
    main()
