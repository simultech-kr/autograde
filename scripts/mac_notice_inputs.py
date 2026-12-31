"""Supplement the Mac notice review with the actual fontkit chunk inputs.

Collection repeats the pinned ncc build with no write access. Verification needs
neither Node nor network access. The supplement does not resolve a missing notice
or modify the installed application, its inventory or its approval status.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

if __package__:
    from . import collect_mac_trial_fontbuild as font, mac_lineage_report as lineage
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import collect_mac_trial_fontbuild as font, mac_lineage_report as lineage
    finally:
        sys.path.pop(0)

kit, sources, graph = lineage.kit, font.sources, font.graph
digest = sources.digest
APACHE = ("https://www.apache.org/licenses/LICENSE-2.0.txt",
          "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30")
UNISTORE = {
    "3.0.3": "3da28e909667bf589bb5d6e71b316c045c4f541e8b0e9465e385fd70ff0623d1",
    "3.0.4": "a49c5184909ee6335817120a2aa93b3e3e987921c8801b701bdb658e33ae703d",
    "3.4.1": "894e04593ba98d04f8225eb3f3a9505e232853b27a03ad7d84318a2cf2fbee83",
}
TRACE = "704b6364aad6c1cf9453cf196a2d87edb720cc04adccada1f821d78c1bde3fdf"
REPORT = "2f6450429a6fa03fb589114a68fac8e82b256b6d4e9cc9dc36baf80bb1221469"

README = """Mac 전체 설치본의 추가 고지 검토 자료

이 자료는 고지 5건과 관련해 기존 검토 기록에 보태는 증거입니다.
재배포 승인과 전체 의존성에 대한 검토가 남아 있습니다.

1. fontkit 2.0.2
Next.js 16.4.6의 고정 ncc 빌드 결과와 설치된 index.js의 SHA-256이 같습니다.
Webpack 출력 청크의 입력은 시작 파일 1개와 12개 패키지의 파일 40개입니다.
실행된 범위나 압축 후 남은 코드의 양은 측정하지 않았습니다.
8개 입력 패키지에서 LICENSE와 CopyrightNotice 원문 9개를 수집했습니다.
@swc/helpers, brotli, dfa, fontkit에는 독립된 루트 LICENSE 파일이 없습니다.
각 입력 파일 이름과 해시는 evidence.json의 fontkit.packages에서 대조하세요.

2. brotli 1.3.3
패키지에는 MIT 표기가 있지만, 실제 빌드에 들어간 디코더 파일 7개의 앞부분에는
Google 2013 저작권 표기와 Apache License 2.0 표기가 있습니다.
공통 부분 발췌와 헤더가 연결한 라이선스 원문을 함께 제공합니다.
대상 경로는 evidence.json의 fontkit.brotli_apache_headers에서 확인하세요.

3. unistore
3.0.3 배포본의 과거 LICENSE 원문을 별도로 보관합니다. 3.0.4, 3.4.1에는
LICENSE 파일이 없고 README에서 생성기 주소를 안내합니다.
3.0.3 원문을 설치된 3.4.1의 고지로 대체하지 마세요.

4. client-only 두 사본 및 server-only 한 사본
설치된 파일과 원본 해시를 다시 대조했습니다. 별도 고지 원문이 확인되지
않아 제작자의 확인이 필요합니다. 저작권자를 임의로 기입하지 않았습니다.
"""

# Trace optimization groups as well as direct modules. Reading the package tree
# alone would include pako despite there being no corresponding chunk input.
DRIVER = b"""
const dir = path.join(root,'packages/font')
process.chdir(dir)
async function run() {
  const result = await ncc(path.join(dir,'fontkit.js'),{minify:true,cache:false,quiet:true})
  const modules=[], external=[]
  function trace(m) {
    if (m.resource) modules.push([path.relative(root,m.resource),hash(checkedRead(m.resource))])
    else if (m.modules) for (const dep of m.modules) trace(dep)
    else if (m.request) external.push(m.request)
    else external.push(m.type+"-"+m.constructor.name)
  }
  const compilation=result.stats.compilation
  for (const chunk of compilation.chunks) for (const m of compilation.chunkGraph.getChunkModulesIterable(chunk)) trace(m)
  process.stdout.write(JSON.stringify({digest:hash(result.code),modules:modules.sort(),external:external.sort()}))
}
run().catch(err=>{console.error(String(err).slice(0,400));process.exitCode=1})
"""


def check(condition):
    if not condition:
        raise ValueError("실습실 설치본, 빌드 입력 또는 고지 자료가 고정된 검토 기록과 다릅니다.")


def check_install(installed):
    root = kit.regular_path(installed)
    summary = lineage.tool.original.verify_installed(root)
    check(summary["release"] in lineage.babel.RELEASES)
    # The three marker copies have no license file. Do not invent an author
    # from a registry account, the React homepage or the bug tracker.
    modules = root / font.versions.ROOT / "node_modules"
    for number, name in lineage.NOTICES.items():
        base = modules if number == 65 else modules / "next/dist/compiled"
        path = kit.regular_path(base / ("@next/font/dist/fontkit" if number == 253 else name))
        check({item.name for item in path.iterdir()} == lineage.FILES[name].keys())
        for filename, pin in lineage.FILES[name].items():
            check(digest(kit._read(path / filename, 1 << 20)) == pin)
    return summary["release"]


def history(files):
    evidence = []
    for version, pin in UNISTORE.items():
        url = f"https://registry.npmjs.org/unistore/-/unistore-{version}.tgz"
        data = sources._fetch(url)
        check(digest(data) == pin)
        # Read only the pinned npm artifacts. Do not extract an archive to disk.
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            meta = json.load(tar.extractfile("package/package.json"))
            check(meta["version"] == version and meta["name"] == "unistore" and meta["license"] == "MIT")
            has_file = "package/LICENSE" in tar.getnames()
            check(has_file == (version == "3.0.3"))
            readme = tar.extractfile("package/README.md").read()
            if has_file:
                files["unistore-3.0.3-historical-LICENSE.txt"] = tar.extractfile("package/LICENSE").read()
            else:
                check(b"https://oss.ninja/mit/developit" in readme)
            evidence.append(dict(version=version, url=url, sha256=pin, license_file=has_file,
                                 readme_sha256=digest(readme), oss_ninja_link=b"https://oss.ninja/mit/developit" in readme))
    return evidence


def compiler_trace(root, packages, links):
    node = shutil.which("node")
    if not node or not subprocess.check_output([node, "--version"], env={}, timeout=5).startswith(b"v26."):
        raise ValueError("고지 원문을 수집하려면 Node.js 26이 필요합니다.")
    workspace = root / "packages/font"
    workspace.mkdir(parents=True)
    for filename, key in (("fontkit.js", "kit"), ("package.json", "font")):
        (workspace / filename).write_bytes(sources._fixed(key)[1])

    def modules(spec):
        base = workspace if spec == font.NAME else root / "node_modules/.pnpm" / spec.replace("/", "+")
        return base / "node_modules"

    def prepare(spec):
        info = packages[spec]
        graph.unpack(modules(spec) / info["name"], graph._registry(info), info)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(prepare, packages))
    for parent, name, child in links:
        if name != "typescript":
            link = modules(parent) / name
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(modules(child) / name)
    prefix = graph.DRIVER.read_bytes()
    check(digest(prefix) == font.GRAPH_DRIVER)
    entry = root / "trace.cjs"
    entry.write_bytes(prefix.split(b"const entrypoints =", 1)[0] + DRIVER)
    raw = subprocess.check_output([node, "--permission", f"--allow-fs-read={root}", "--no-addons", str(entry)],
                                  cwd=root, env={"HOME": str(root)}, timeout=100, stdin=subprocess.DEVNULL)
    check(digest(raw) == TRACE)
    trace = json.loads(raw)
    check(trace["digest"] == lineage.FILES["fontkit"]["index.js"])
    return trace


def collect():
    receipt = font.read_receipt()
    packages = {key: value for key, value in receipt["packages"].items()
                if value["name"] not in ("typescript", font.NAME)}
    apache = subprocess.check_output(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--connect-timeout", "6",
                                      "--max-time", "30", "--max-filesize", "32768", APACHE[0]], timeout=40)
    files = {"Apache-2.0.txt": apache, "README.txt": README.encode("utf-8")}
    check(digest(files["Apache-2.0.txt"]) == APACHE[1])
    inputs, headers = {}, []
    with tempfile.TemporaryDirectory(prefix="ag-font-notices-") as tmp:
        root = Path(tmp).resolve()
        trace = compiler_trace(root, packages, receipt["links"])
        for relative, sha in trace["modules"]:
            path = root / relative
            data = path.read_bytes()
            check(digest(data) == sha)
            if relative == "packages/font/fontkit.js":
                continue
            spec = path.relative_to(root / "node_modules/.pnpm").parts[0].replace("+", "/")
            package = packages[spec]
            name, version = package["name"], package["version"]
            folder = root / "node_modules/.pnpm" / spec.replace("/", "+") / "node_modules" / name
            if spec not in inputs:
                license_files = {}
                for filename in ("LICENSE", "LICENSE.txt", "CopyrightNotice.txt"):
                    if (folder / filename).is_file():
                        out = spec.replace("/", "-") + "-" + filename.removesuffix(".txt") + ".txt"
                        files[out] = (folder / filename).read_bytes()
                        license_files[filename] = out
                declaration = json.loads((folder / "package.json").read_bytes())["license"]
                inputs[spec] = dict(declaration=declaration, files=license_files, chunk_inputs={},
                    url=f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz",
                    integrity=package["integrity"])
            filename = path.relative_to(folder).as_posix()
            inputs[spec]["chunk_inputs"][filename] = sha
            if name == "brotli" and data.startswith(b"/* Copyright 2013 Google Inc."):
                header = data.split(b"limitations under the License.\n", 1)[0] + b"limitations under the License.\n"
                check(data.startswith(header) and b"Apache License, Version 2.0" in header)
                check(files.setdefault("brotli-1.3.3-header-excerpt.txt", header) == header)
                headers.append(filename)
    check(len(inputs) == 12 and len(headers) == 7)
    report = dict(schema="autograde.mac-notice-inputs.v1", evaluation_only=True, production_approved=False,
                  license_review_complete=False, pending_notices=lineage.NOTICES,
                  fontkit=dict(sha256=trace["digest"], trace_sha256=TRACE, receipt_sha256=font.PIN,
                               entry=sources.FIXED["kit"][0], external_and_runtime=trace["external"],
                               packages=inputs, brotli_apache_headers=headers, apache_source=APACHE[0]),
                  unistore_history=history(files))
    report["file_sha256"] = {key: digest(data) for key, data in files.items()}
    files["evidence.json"] = (json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    return files


def run(installed, destination, *, verify):
    release = check_install(installed)
    target = kit.regular_path(destination)
    check(not target.is_relative_to(kit.regular_path(installed)))
    if not verify:
        if target.exists():
            raise FileExistsError(target)
        files = collect()
        check(digest(files["evidence.json"]) == REPORT)
        target.mkdir(mode=0o700)
        for name, data in files.items():
            with (target / name).open("xb") as output:
                output.write(data)
    raw = kit._read(target / "evidence.json", 65536)
    check(digest(raw) == REPORT)
    expected = json.loads(raw)["file_sha256"]
    check({p.name for p in target.iterdir()} == {"evidence.json", *expected})
    for name, pin in expected.items():
        check(digest(kit._read(target / name, 65536)) == pin)
    return release


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--installed", type=Path, required=True)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--collect", type=Path, metavar="NEW_DIR")
    group.add_argument("--verify", type=Path, metavar="DIR")
    args = cli.parse_args()
    release = run(args.installed, args.collect or args.verify, verify=args.verify is not None)
    print(f"Mac {release}의 fontkit 입력 패키지 12개, brotli 헤더 7개, unistore 배포본 3개를 대조했습니다. "
          "고지 5건은 검토 대기 상태입니다.")
