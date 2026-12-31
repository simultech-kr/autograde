"""Compare the Mac lab's SDK with the musl and LLVM base trees, without executing code.

--collect NEW_DIR reads fixed public GitHub URLs only. --verify DIR re-runs the
comparison offline using the installed lab and the pinned Git blob inventories.
This report neither modifies a trial nor asserts a separate binary version.
"""
import argparse
from base64 import b64decode
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

if __package__:
    from . import mac_lab_lineage as lineage
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import mac_lab_lineage as lineage
    finally:
        sys.path.pop(0)


lab = lineage.lab
MUSL = "0784374d561435f7c787a555aeab8ede699ed298"  # v1.2.5 parent of Emscripten's musl merge
LLVM = "309d55140c46384b6de7a7573206cbeba3f7077f"  # llvmorg-17.0.4
CRT = "624aadaafddac1259cafd6e368bb48c394f083e5"  # compiler-rt subtree, not the LLVM commit
API = "https://api.github.com/repos/"
TREES = {
    "sdk": (API + "emscripten-core/emscripten/git/trees/", lineage.EM),
    "musl": (API + "emscripten-core/musl/git/trees/", MUSL),
    "llvm": (API + "llvm/llvm-project/git/trees/", LLVM),
    "builtins": (API + "llvm/llvm-project/git/trees/", CRT),
}
# Hash only the relevant paths and Git blob IDs, independent of API formatting.
PINS = {
    "sdk_musl": "8ba0d109925cfe26cac8af4a0227df48c07e0ec77fa75e92d08f79ce2627d1b3",
    "sdk_builtins": "fcb087c526cd7217ea8c379de49baea3c2644fd9453a0a0da49786d128fc36d4",
    "musl": "2541113ef5ddd7126540cbf53a4f8d9fb9b96bf80850490fc80aaea3addfb3dd",
    "builtins": "5f6265750c17945b024c63698631c691e5e7e175012b6bf219d6aa8a8ac95694",
}
SOURCE = "sdk-source-files.json"
REPORT = "sdk-delta.json"


def _check(ok):
    if not ok:
        raise ValueError("실습실과 SDK 소스 검토 자료가 일치하지 않습니다.")


def _encode(value, pretty=False):
    if pretty:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2).encode()
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def _url(key):
    base, revision = TREES[key]
    return base + revision + ("" if key == "llvm" else "?recursive=1")


def _tree(key):
    tree = json.loads(lab._fetch(_url(key)))
    _check(tree["sha"] == TREES[key][1] and tree["truncated"] is False)
    entries = {item["path"]: item for item in tree["tree"]}
    _check(len(entries) == len(tree["tree"]))
    return entries


def _files(tree, prefix="", *, builtins=False):
    return {path.removeprefix(prefix): item["sha"] for path, item in tree.items()
            if item["type"] == "blob" and path.startswith(prefix)
            and (not builtins or path == prefix + "LICENSE.TXT" or path.startswith(prefix + "lib/builtins/"))}


def collect():
    root = _tree("llvm")["compiler-rt"]
    _check(root["type"] == "tree" and root["sha"] == CRT)
    sdk = _tree("sdk")
    return {
        "sdk_musl": _files(sdk, "system/lib/libc/musl/"),
        "sdk_builtins": _files(sdk, "system/lib/compiler-rt/", builtins=True),
        "musl": _files(_tree("musl")),
        "builtins": _files(_tree("builtins"), builtins=True),
    }


def _delta(sdk, base):
    changed = sorted(k for k in sdk.keys() & base.keys() if sdk[k] != base[k])
    added = sorted(sdk.keys() - base.keys())
    return dict(sdk_files=len(sdk), matching=len(sdk) - len(changed) - len(added),
                changed=changed, sdk_only=added, base_only_count=len(base.keys() - sdk.keys()))


def _markers(raw):
    with ZipFile(BytesIO(raw)) as archive:
        data = json.loads(archive.read(lab.HTML).partition(b'id="data">')[2].partition(b"</script>")[0])
    wasm = b64decode(data["assets"]["pyodide.asm.wasm"], validate=True)
    paths = re.findall(rb"system/lib/compiler-rt/(lib/builtins/[a-z0-9_]+\.(?:c|inc))\x00", wasm)
    _check(len(paths) == len(set(paths)) == wasm.count(b"system/lib/compiler-rt/lib/builtins/") == 14)
    return sorted(p.decode("ascii") for p in paths)


def report(info, paths, files):
    _check(isinstance(files, dict) and files.keys() == PINS.keys())
    for name, pin in PINS.items():
        _check(lab._digest(_encode(files[name])) == pin)
    a, b = files["sdk_musl"], files["musl"]
    c, d = files["sdk_builtins"], files["builtins"]
    _check(a["VERSION"] == b["VERSION"] and a["COPYRIGHT"] == b["COPYRIGHT"])
    _check(c["LICENSE.TXT"] == d["LICENSE.TXT"] and set(paths) <= c.keys() & d.keys())
    return dict(
        lab_sha256=lab.LAB_PIN, wasm_sha256=lab.FILES["pyodide.asm.wasm"],
        sources={k: _url(k) for k in TREES}, inventory_sha256=PINS,
        basis={k: info[k] for k in ("musl", "LLVM compiler-rt")},
        musl=_delta(a, b),
        compiler_rt_builtins=_delta({k: v for k, v in c.items() if k != "LICENSE.TXT"},
                                    {k: v for k, v in d.items() if k != "LICENSE.TXT"}),
        wasm_paths=[dict(path=k, sdk_blob=c[k], upstream_blob=d[k], matches=c[k] == d[k]) for k in paths],
        matching_notice_blobs={"musl": a["COPYRIGHT"], "LLVM compiler-rt": c["LICENSE.TXT"]},
        version_confirmed=False,
        scope="SDK 소스의 동일 경로별 Git 파일 ID를 비교했습니다. WASM에 남은 경로만으로 빌드에 사용한 "
              "모든 소스나 개별 버전을 확정할 수 없습니다. 기존 배포 심사 상태는 유지됩니다.")


def _read(path, limit):
    _check(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= limit)
    return path.read_bytes()


def inspect(path, directory, *, online=False):
    raw = _read(path, 8 << 20)
    info = lineage.inspect_lab(raw)
    paths = _markers(raw)
    _check(not directory.is_symlink())
    if online:
        _check(not directory.exists())
        files = collect()
    else:
        files = json.loads(_read(directory / SOURCE, 1 << 20))
    result = report(info, paths, files)
    if online:
        directory.mkdir(mode=0o700)
    for name, payload in [(SOURCE, files), (REPORT, result)]:
        data = _encode(payload, pretty=name == REPORT) + b"\n"
        if online:
            with (directory / name).open("xb") as f:
                f.write(data)
        else:
            _check(_read(directory / name, 1 << 20) == data)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lab", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--collect", type=Path, metavar="NEW_DIR")
    mode.add_argument("--verify", type=Path, metavar="DIR")
    args = parser.parse_args()
    result = inspect(args.lab, args.collect or args.verify, online=args.collect is not None)
    for name in ("musl", "compiler_rt_builtins"):
        item = result[name]
        print(f"{name}  일치 {item['matching']}  변경 {len(item['changed'])}  SDK 추가 {len(item['sdk_only'])}")
    print("WASM 경로 중 소스 차이", ", ".join(i["path"] for i in result["wasm_paths"] if not i["matches"]))
    print(result["scope"])
