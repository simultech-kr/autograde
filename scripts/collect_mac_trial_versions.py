"""Reproduce the pinned Next.js version receipt on a developer machine.

Only this explicit review command downloads packages. No JavaScript is executed,
no tar members are extracted to disk and npm installation hooks are never run.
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
GENERATED = {"@mswjs/interceptors/ClientRequest": "@mswjs/interceptors", "hash.js/sha256": "hash.js",
             "babel": "@babel/core", "web-vitals-attribution": "web-vitals", "@vercel/og/satori": "satori"}


def compiled(data):
    check("sha512-" + b64encode(sha512(data).digest()).decode() == versions.SRI)
    files = {}
    prefix = "package/dist/compiled/"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as tar:
        for member in tar:
            if not member.name.startswith(prefix) or member.name.endswith(".map"):
                continue
            name = member.name[len(prefix):]
            check(member.isfile() and not member.issparse() and name not in files
                  and not {"", ".", ".."}.intersection(name.split("/")) and "\\" not in name
                  and 0 <= member.size < 3 << 20 and len(files) < 1112)
            files[name] = tar.extractfile(member).read()
    versions.verify_tree({n: sources.digest(data) for n, data in files.items()})
    return files


def importer(lock, path):
    section = re.split(r"^  \S", lock.split(f"\n  {path}:\n", 1)[1], maxsplit=1, flags=re.M)[0]
    return dict(re.findall(r"^      '?([@./a-zA-Z0-9_-]+)'?:\n        specifier: [^\n]+\n"
                           r"        version: ([^ (\n]+)", section, re.M))


def reference(path, name, build, direct, root, integrity, task):
    # Many compiled sources are checked into the framework repository before
    # release. A matching dependency pin alone is never an installed version.
    if path == "babel-packages" or path == "lru-cache" or path.startswith("react-server-dom-"):
        return dict(kind="unresolved")
    if path == "@next/font":
        check(direct[name] == "link:../font" and build[name] == "16.4.6" and "dist/compiled/@next/font" in task)
        return dict(kind="reference", input_name=name, input_version=build[name])
    check("src/compiled/" + path + "'" in task)
    if path == "ci-info":
        ref = build[path].split("#")[1]
        check(re.fullmatch(r"[a-f0-9]{40}", ref) and direct[path].endswith("/" + ref))
        return dict(kind="reference", input_name=path, input_revision=ref)
    key = GENERATED.get(path, path)
    if key in {"is-animated", "satori"}:
        value = root[key]
    else:
        value = direct[key]
        check(build[key] == ("npm:" if "@" in value else "") + value)
    module, _, version = value.rpartition("@")
    module = module or key
    check(name == module or (path, module) in {("source-map08", "source-map"), ("@vercel/og/satori", "satori")})
    check(re.fullmatch(r"\d+\.\d+\.\d+(-beta\.0)?", version))
    return dict(kind="reference", input_name=module, input_version=version,
                integrity=integrity[module + "@" + version])


def generate():
    with ThreadPoolExecutor(max_workers=4) as pool:
        original = dict(pool.map(sources._fixed, ("deps", "lock", "task", "font")))
    data = subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--retry", "1",
                           "--connect-timeout", "8", "--max-time", "100", "--max-filesize", "50000000",
                           versions.NPM], check=True, timeout=240, stdout=subprocess.PIPE).stdout
    files = compiled(data)
    deps = json.loads(original["deps"])
    check(deps["version"] == json.loads(original["font"])["version"] == "16.4.6")
    task, lock = original["task"].decode(), original["lock"].decode()
    direct = importer(lock, "packages/next")
    root = importer(lock, ".")
    integrity = dict(re.findall(r"^  '?([^\n']+)'?:\n    resolution: \{integrity: (sha512-[A-Za-z0-9+/=]+)\}", lock, re.M))

    def tree(path):
        return {k[len(path)+1:]: v for k, v in files.items() if k.startswith(path + "/")}

    reproduced = react.verify(lock, task, tree)
    paths = {"@vercel/og/satori": "@vercel/og/satori"}
    for name, raw in files.items():
        if name.endswith("/package.json"):
            meta = json.loads(raw)
            if "name" in meta and not meta.get("version"):
                paths[name.rsplit("/", 1)[0]] = meta["name"]
    check(len(paths) == 137 and set(reproduced) <= paths.keys() and versions.LABELS.keys() <= paths.keys())
    results = {}
    for path, name in paths.items():
        if path in reproduced:
            module, version, sri = reproduced[path]
            pins = {k: sources.digest(b) for k, b in tree(path).items()}
            proof = dict(kind="reproduced", input_name=module, input_version=version,
                         integrity=sri, expected_sha256=sources.digest(sources.encode(pins)))
        else:
            proof = reference(path, name, deps["devDependencies"], direct, root, integrity, task)
            if path in versions.LABELS:
                label = versions.label(path, files.__getitem__)
                proof["kind"] = "runtime" if label["runtime"] == proof["input_version"] else "discrepancy"
        results[path] = dict(name=name, **proof)
    return (json.dumps(results, sort_keys=True, indent=2) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, help="Save a fresh review copy in a new file")
    args = parser.parse_args()
    receipt = generate()
    if args.output:
        with args.output.open("xb") as f:
            f.write(receipt)
        print(sources.digest(receipt))
    else:
        check(json.loads(receipt) == versions.read_receipt() and sources.digest(receipt) == versions.PIN)
        print("Next.js 내장 모듈 137개와 버전 근거를 대조했습니다.")


if __name__ == "__main__":
    main()
