"""Match the offline Python lab to Pyodide and its vendored source references.

Only the explicit --verify-upstream reviewer command uses public HTTPS.
It never runs the JS, WASM, or build scripts it checks.
"""
import argparse
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
import subprocess
import tarfile
from zipfile import ZipFile


LAB = ".runtime/Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip"
HTML = "Autograde-Python-Lab.html"
LAB_PIN = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
# All five files are byte-identical to package/<name> in the reviewed npm archive.
FILES = {
    "pyodide.asm.js": "6b4c90de5b7172873f04f21884d0e9d2274e305fe32116558fe3e4fbe3618d51",
    "pyodide.js": "b4cb23a53aba19c221659b9fb40a2f18281d685691dc06647fb0afd0681baf98",
    "pyodide.asm.wasm": "a50dd1843f805a0b7c45b61037ee0d7b26dfe85efe0e18ef95a34ad24e401f5f",
    "pyodide-lock.json": "9c45b916001a750f4102fc287494f3eab215909c7535c626a20db80fd6333e2c",
    "python_stdlib.zip": "16611534726e5d8ac2bd8f926410b2dcb8d6f49aa24913463533b457a2115c16",
}
PY = "https://raw.githubusercontent.com/pyodide/pyodide/8250fdc3dc7bfd587fd8f4cc267e173095c58445/"
EM = "https://raw.githubusercontent.com/emscripten-core/emscripten/a41843e0860e52c948c1fce20307933c6631c800/system/lib/"
STACK = "src/js/vendor/stackframe/stackframe.ts"
REFS = {
    "npm": ("https://registry.npmjs.org/pyodide/-/pyodide-0.27.7.tgz",
            "89d5d952675eb08e11286e52c7238f1248ce71726e896db9703e73bef23dc343"),
    "env": (PY + "Makefile.envs", "a1d85af83f258f491118f280039abeb612546ae50c2868bd40692aa4209c2ad7"),
    "sdk": (PY + "emsdk/Makefile", "8b0d2bfdb07a3d01327359067e16981b3c5bbbedd8bf79dc1584083374a4ea6b"),
    "port": (PY + STACK, "f1ac1bce24f9a936957975f6205cf49337c46f6b32591e807f168ca377b392a4"),
    "musl": (EM + "libc/musl/VERSION", "fe2b7c237b5a6e42818aa3e4f7fc5820f49c32289c32c96260ef89a8c8f6d3d7"),
    "llvm": (EM + "compiler-rt/readme.txt", "64a546737a166bad8f150f137ca65e705609203bcbf535f19c3de15ff8fd692f"),
    "stackframe.txt": (PY + "src/js/vendor/stackframe/LICENSE",
                       "899da9d991cb211a3642b84e82a9ae0b4b4e44546fd207e34d7d4ec2eb40f420"),
    "musl.txt": (EM + "libc/musl/COPYRIGHT", "f9bc4423732350eb0b3f7ed7e91d530298476f8fec0c6c427a1c04ade22655af"),
    "compiler-rt.txt": (EM + "compiler-rt/LICENSE.TXT",
                        "1a8f1058753f1ba890de984e48f0242a3a5c29a6a8f2ed9fd813f36985387e8d"),
}
SOURCES = {
    "Stackframe": (None, ("npm", "port", "stackframe.txt"),
                   "Pyodide 0.27.7의 소스 맵에서 직접 이식한 TypeScript 파일을 확인했습니다. 원본 패키지의 버전은 확인되지 않았습니다."),
    "musl": ("1.2.5", ("npm", "env", "sdk", "musl", "musl.txt"),
             "Pyodide의 기본 빌드 도구인 Emscripten 3.1.58에 포함된 musl 소스의 표기입니다. 빌드 시 변경 여부는 확인되지 않았습니다."),
    "LLVM compiler-rt": ("17.0.4", ("npm", "env", "sdk", "llvm", "compiler-rt.txt"),
                         "Emscripten 3.1.58에서 수정한 compiler-rt의 기반 버전입니다. 실제 포함된 수정본의 독립 버전은 확인되지 않았습니다."),
}


def _check(ok):
    if not ok:
        raise ValueError("학생 실습실의 Pyodide 파일과 소스 근거를 다시 확인하세요.")


def _digest(data):
    return sha256(data).hexdigest()


def _embedded(data):
    _check(data["pyodide"] == "0.27.7")
    worker = data["worker"].encode()
    # npm member sizes. The worker joins them with a newline, then appends our adapter.
    asm, api = 1_255_688, 14_913
    _check(worker[asm:asm+1] == b"\n")
    pins = {"pyodide.asm.js": _digest(worker[:asm]), "pyodide.js": _digest(worker[asm+1:asm+1+api])}
    _check(data["assets"].keys() == FILES.keys() - pins.keys())
    pins.update({key: _digest(b64decode(value, validate=True)) for key, value in data["assets"].items()})
    _check(pins == FILES)
    return _digest(json.dumps(pins, separators=(",", ":"), sort_keys=True).encode())


def _read(archive, index, path, pin, limit):
    _check(path in index and index[path][0] == pin and 0 < archive.getinfo(path).file_size <= limit)
    raw = archive.read(path)
    _check(_digest(raw) == pin)
    return raw


def attach(archive, index, rows):
    raw = _read(archive, index, LAB, LAB_PIN, 8 << 20)
    with ZipFile(BytesIO(raw)) as lab:
        _check(lab.namelist() == [HTML] and lab.getinfo(HTML).file_size < 20 << 20)
        data = json.loads(lab.read(HTML).partition(b'id="data">')[2].partition(b"</script>")[0])
    tree = _embedded(data)
    texts = {n["title"]: n["text"].encode() for n in data["notices"]}
    selected = [r for r in rows if r["group"] == "lab" and r["name"] in SOURCES]
    _check(len(selected) == len(SOURCES) and {r["name"] for r in selected} == SOURCES.keys())
    for row in selected:
        name = row["name"]
        version, keys, note = SOURCES[name]
        path = "browser/" + keys[-1]
        _check(not row["version"] and row["source"] == LAB + "!/" + HTML and row["notices"] == [path])
        _check(_read(archive, index, "notices/" + path, REFS[keys[-1]][1], 32 << 10) == texts.get(name))
        proof = dict(kind="reference" if version else "unresolved", input_name=name, note=note,
                     directory=row["source"].split("/source/")[1], files=len(FILES), tree_sha256=tree,
                     references=[dict(url=REFS[k][0], sha256=REFS[k][1]) for k in keys])
        if version:
            proof["input_version"] = version
        row["version_proof"] = proof


def _fetch(url):
    return subprocess.run(["/usr/bin/curl", "-q", "--proto", "=https", "-fsS", "--connect-timeout", "6",
                           "--max-time", "25", "--max-filesize", "6500000", url],
                          stdout=subprocess.PIPE, check=True, timeout=30).stdout


def verify_upstream():
    public = {}
    for key, (url, pin) in REFS.items():
        body = _fetch(url)
        _check(_digest(body) == pin)
        public[key] = body
    _check(b"PYODIDE_EMSCRIPTEN_VERSION ?= 3.1.58" in public["env"])
    _check(b"install --build=Release $(PYODIDE_EMSCRIPTEN_VERSION)" in public["sdk"])
    _check(public["musl"].strip().decode() == SOURCES["musl"][0])
    _check("based on release " + SOURCES["LLVM compiler-rt"][0] in public["llvm"].decode())
    # Only inspect the digest-pinned archive in memory. Never extract to disk.
    with tarfile.open(fileobj=BytesIO(public["npm"]), mode="r:gz") as tar:
        digests = {}
        for member in tar:
            _check(member.isfile() and not member.issparse() and 0 < member.size < 12 << 20)
            _check(member.name.startswith("package/") and member.name not in digests)
            data = tar.extractfile(member).read()
            digests[member.name] = _digest(data)
            if member.name == "package/pyodide.js.map":
                mapping = json.loads(data)
                pairs = zip(mapping["sources"], mapping["sourcesContent"], strict=True)
                _check([v.encode() for k, v in pairs if k == "../" + STACK] == [public["port"]])
        _check("package/pyodide.js.map" in digests and all(digests.get("package/" + k) == v for k, v in FILES.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--verify-upstream", action="store_true", required=True)
    parser.parse_args()
    verify_upstream()
    print("Verified Pyodide 0.27.7, five embedded files, the Stackframe source map and upstream references.")
