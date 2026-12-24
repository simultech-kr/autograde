"""Collect or verify the 16.4.6 Next Babel build input review.

Run with CPython 3.12 -ISB. Collection uses the trusted Autograde source,
its pinned read-only ncc rebuild, Node 26 and curl. Offline verification
needs only this file and the collected directory. No package is installed.

    python3.12 -ISB scripts/check_babel_inputs.py --root "$PWD" --collect NEW_DIR
    python3.12 -ISB scripts/check_babel_inputs.py --verify NEW_DIR

The report is tied to an independently reviewed build receipt. It covers
the reproduced chunk, not every nested dependency of external references.
It never marks a release or license as approved.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

RECEIPT = "5aaa182fa0a59130f0090dca3c14bea5ea4edd6e663cfd5d31623a7f23ea080e"
JS = "1a20ee41e0ac0a702c4fa96a1b85530a14f8bc35a58c38df5cd0e3e738cc3c8e"
MATERIALS = "854382293cf14163f9befac4405acd0efd6f3e121c4480d430be45f19a5774f7"
REVIEW = "79b9372d80252efca03a5869c200da9a162c831f9db41e6bff013ba72bbfcdfa"
FILE = "babel-inputs.json"
PROBE = b"""
.then(({code,assets,stats}) => {
  assert.deepEqual(Object.keys(assets), [])
  const c=stats.compilation
  const resources=[], external=[], runtime=[]
  for (const m of c.modules) {
    assert.equal(c.chunkGraph.getNumberOfModuleChunks(m), 1)
    const id=c.chunkGraph.getModuleId(m)
    if (m.resource) resources.push([path.relative(root,m.resource),id])
    else if (m.externalType) external.push([m.request,id])
    else { assert.equal(m.type,'runtime'); runtime.push(m.constructor.name) }
  }
  process.stdout.write(JSON.stringify({sha256:hash(code),resources,external,runtime}))
})
"""


def check(ok):
    if not ok:
        raise ValueError("Babel build inputs or review data differ from the reviewed reference")


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def safe(path):
    p = path.absolute()
    check(p == p.resolve() and not any(ord(c) < 32 for c in str(p)))
    return p


def read(path, limit=1 << 20):
    p = safe(path)
    meta = p.lstat()
    check(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and 0 < meta.st_size <= limit)
    with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        check(os.path.samestat(meta, os.fstat(stream.fileno())))
        raw = stream.read(limit + 1)
    check(len(raw) == meta.st_size)
    return raw


def probe(root, node, receipt):
    common = read(root / "build.cjs")
    check(digest(common) == receipt["driver_sha256"])
    before, pivot, _ = common.partition(b".then(({code, assets}) => {")
    check(pivot)
    driver = before + PROBE
    path = root / "probe.cjs"
    with path.open("xb") as stream:
        stream.write(driver)
    proc = subprocess.run([node, "--permission", f"--allow-fs-read={root}", "--no-addons", path],
                          cwd=root, env={"HOME": str(root)}, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, check=True, timeout=120)
    trace = json.loads(proc.stdout)
    check(trace["sha256"] == JS)
    check(sorted(trace["runtime"]) == ["CompatRuntimeModule", "NodeModuleDecoratorRuntimeModule"])
    return trace, digest(driver)


def package_url(info):
    name = info["name"]
    return f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{info['version']}.tgz"


def extras(b, info, archive_sha):
    # The existing proof omits resolve's license (filtered test tree) and
    # modifies one Babel parser file. Check those two tarballs directly.
    data = b.graph._registry(info)
    check(digest(data) == archive_sha)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as z:
        def member(item):
            entry = z.getmember("package/" + item)
            check(entry.isfile() and not entry.issparse() and 0 < entry.size < (512 << 10))
            return z.extractfile(entry).read()
        if info["name"] == "resolve":
            return member("package.json"), member("LICENSE")
        return member("package.json"), member("lib/parse.cjs")


def notice(b, base, info, archive_sha):
    name = info["name"]
    patch = None
    if name == "resolve":
        meta, text = extras(b, info, archive_sha)
        key, origin = "LICENSE", digest(text)
    else:
        meta = read(base / "package.json")
        names = [x.name for x in base.iterdir() if x.is_file()
                 and x.name.lower().startswith(("licen", "notice", "copy"))]
        if name == "esrecurse":
            check(not names)
            key = "README.md"
            source = read(base / key)
            prefix = b"### License\n"
            check(source.count(prefix) == 1)
            text = source.split(prefix)[1].strip() + b"\n"
            check(text.startswith(b"Copyright") and b"Redistribution and use" in text)
            origin = digest(source)
        else:
            check(len(names) == 1)
            key = names[0]
            text = read(base / key)
            origin = digest(text)
        if name == b.PARSER:
            original, parser = extras(b, info, archive_sha)
            check(original == meta)
            patch = digest(parser)
    pkg = json.loads(meta)
    check((pkg["name"], pkg["version"]) == (name, info["version"]))
    text.decode("utf-8")
    return pkg["license"], dict(member=key, member_sha256=origin,
                                scope="license-section" if key == "README.md" else "whole-file",
                                sha256=digest(text)), text, patch


def inventory(b, root, plan, hashes, trace, driver_sha, receipt):
    direct, packages, _, _, _ = plan
    paths = defaultdict(list)
    entry = "packages/next/" + b.ENTRY
    modules = dict(trace["resources"])
    check(len(trace["resources"]) == len(modules) == 292)
    entry_id = modules.pop(entry)
    for name, number in modules.items():
        parts = name.split("/")
        check(parts[:2] == ["node_modules", ".pnpm"] and parts[3] == "node_modules")
        key = parts[2]
        prefix = "node_modules/.pnpm/" + key + "/node_modules/" + packages[key]["name"] + "/"
        check(name.startswith(prefix) and not set(parts) & {"", ".", ".."} and type(number) is int)
        paths[key].append(dict(member=name[len(prefix):], module_id=number, sha256=digest(read(root / name, 5 << 20))))
    check(len(paths) == 129 and set(direct.values()) <= set(paths) and len(trace["external"]) == 14)
    texts, entries = {}, []
    for key in sorted(paths):
        info = packages[key]
        base = root / "node_modules/.pnpm" / key / "node_modules" / info["name"]
        lic, proof, content, original = notice(b, base, info, hashes[key])
        texts[proof["sha256"] + ".txt"] = content
        sources = sorted(paths[key], key=lambda item: item["member"])
        if original:
            parsed, = [m for m in sources if m["member"] == "lib/parse.cjs"]
            check(parsed["sha256"] == b.PARSE_SHA)
            parsed["before_next_patch_sha256"] = original
        entries.append(dict(name=info["name"], version=info["version"],
                            relationship="direct" if key in direct.values() else "transitive",
                            url=package_url(info), sha256=hashes[key], integrity=info["integrity"],
                            license=lic, notice=proof, modules=sources))
    check(len({(p["name"], p["version"]) for p in entries}) == 129)
    payload = dict(schema="autograde.next-babel-input-review.v1", name="babel-packages", version=None,
                   host="next@16.4.6", review_required=True, production_approved=False, license_review_complete=False,
                   scope="Reproduced ncc chunk input modules. External references, runtime modules and build-only candidates listed separately. No independent bundle version asserted.",
                   original_receipt_sha256=RECEIPT, compiler=receipt["compiler"], graph_sha256=MATERIALS,
                   probe_sha256=driver_sha, outputs=receipt["files"],
                   inputs={k: dict(url=b.sources.FIXED[k][0], sha256=h) for k, h in receipt["source_sha256"].items()},
                   entry=dict(name=entry, module_id=entry_id, sha256=digest(read(root / entry))),
                   build_only=[dict(name=packages[k]["name"], version=packages[k]["version"], sha256=hashes[k],
                                    url=package_url(packages[k])) for k in sorted(set(packages) - set(paths))],
                   external=[dict(name=n, module_id=i) for n,i in sorted(trace["external"])],
                   runtime=sorted(trace["runtime"]), packages=entries,
                   counts=dict(packages=len(entries), direct=len(direct), transitive=len(entries)-len(direct),
                               input_modules=len(modules), external=len(trace["external"]), runtime=len(trace["runtime"]),
                               unique_texts=len(texts), declarations=dict(Counter(p["license"] for p in entries))))
    return {FILE: encode(payload), **texts}


def collect(source, parent):
    # --root is a trusted developer checkout. Never load code from a report.
    root = safe(source)
    sys.path.insert(0, str(root))
    try:
        from scripts import collect_mac_babel_lineage as b
    finally:
        sys.path.pop(0)
    check(Path(b.__file__).resolve() == root / "scripts/collect_mac_babel_lineage.py" and b.PIN == RECEIPT)
    receipt = b.read_receipt()
    node = shutil.which("node")
    check(node and subprocess.check_output([node, "--version"], env={}, timeout=5).startswith(b"v26."))
    original = dict(b.sources._fixed(k) for k in ("task", "lock", "babel", "deps"))
    plan = b._plan(original)
    direct, packages, links, runtime, external = plan
    with TemporaryDirectory(dir=parent) as tmp:
        root = Path(tmp)
        outputs, hashes, driver = b._compile(root, node, original, plan)
        materials = dict(packages=packages, links=sorted((*k,v) for k,v in links.items()),
                         external=external, runtime=runtime, direct=direct, hashes=hashes)
        check(b.sources.digest(b.sources.encode(materials)) == receipt["materials_sha256"] == MATERIALS)
        check({n:digest(d) for n,d in outputs.items()} == receipt["files"])
        check(driver == receipt["driver_sha256"] and receipt["files"]["packages-bundle.js"] == JS)
        trace, driver_sha = probe(root, node, receipt)
        return inventory(b, root, plan, hashes, trace, driver_sha, receipt)


def check_scope(report):
    check(report["production_approved"] is False and report["license_review_complete"] is False
          and report["review_required"] is True and report["version"] is None)
    check(report["original_receipt_sha256"] == RECEIPT and report["graph_sha256"] == MATERIALS
          and report["outputs"]["packages-bundle.js"] == JS)
    packages = report["packages"]
    counts = report["counts"]
    check(len(packages) == counts["packages"] == 129
          and len({(p["name"], p["version"]) for p in packages}) == 129)
    check(Counter(p["relationship"] for p in packages) == {"direct": 17, "transitive": 112}
          and counts["direct"] == 17 and counts["transitive"] == 112)
    check(sum(len(p["modules"]) for p in packages) == counts["input_modules"] == 291
          and len(report["external"]) == counts["external"] == 14
          and len(report["runtime"]) == counts["runtime"] == 2 and len(report["build_only"]) == 6)
    check(len({p["notice"]["sha256"] for p in packages}) == counts["unique_texts"] == 27)
    for p in [*packages, *report["build_only"], *report["inputs"].values()]:
        url = urlsplit(p["url"])
        check(url.scheme == "https" and url.netloc in {"registry.npmjs.org", "raw.githubusercontent.com"}
              and not (url.query or url.fragment))


def verify(folder):
    folder = safe(folder)
    data = read(folder / FILE)
    check(digest(data) == REVIEW)
    report = json.loads(data)
    check_scope(report)
    pins = {i["notice"]["sha256"] for i in report["packages"]}
    check(({FILE} | {pin + ".txt" for pin in pins}) == {p.name for p in folder.iterdir()})
    for pin in sorted(pins):
        check(digest(read(folder / (pin + ".txt"))) == pin)
    return report["counts"]


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", type=Path, help="trusted Autograde repository for collection")
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--collect", type=Path, help="new output directory, HTTPS downloads required")
    group.add_argument("--verify", type=Path, help="offline directory verification")
    args = cli.parse_args(argv)
    check(os.name == "posix")
    if args.collect:
        if not args.root:
            cli.error("--root is required for collection")
        folder = safe(args.collect)
        check(folder.parent.is_dir() and not os.path.lexists(folder))
        result = collect(args.root, folder.parent)
        check(digest(result[FILE]) == REVIEW)
        folder.mkdir(mode=0o700)
        for name, raw in result.items():
            with (folder / name).open("xb") as stream:
                stream.write(raw)
    else:
        if args.root:
            cli.error("no --root for offline verification")
        folder = args.verify
    print(json.dumps(dict(counts=verify(folder), sha256=REVIEW, production_approved=False,
                          license_review_complete=False), sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (OSError, ValueError, KeyError, ImportError, tarfile.TarError, subprocess.SubprocessError):
        sys.exit("입력 원본, 검토 자료, 도구 버전과 새 출력 폴더를 확인하세요.")
