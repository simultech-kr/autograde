"""Supplement the teaching ZIP review with pinned upstream source comparisons.

--collect contacts only fixed public URLs. It runs no downloaded programs and
retains only selected tree IDs, paths, digests and the review, never source code.
--verify reproduces the comparison offline. A matching path is not a build record.
"""
import argparse
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from scripts import inspect_teaching_runtime as runtime, mac_trial_sdk_delta as sdk
finally:
    sys.path.pop(0)

lineage, lab = sdk.lineage, sdk.lab
require = runtime.portal.require
PYODIDE = "8250fdc3dc7bfd587fd8f4cc267e173095c58445"
STACK = "e07cfd43e89b0565f41856e9285d154aee6c0be3"
LLVM = "26a1d6601d727a96f4301d0d8647b5a42760ae0c"
FORK = "f0ef0878177f160bab02a1e8b2355e748a56a094"
UPDATE = "9293ec8eb9e717bddf495247ebefd452b5a53ca1"
MUSL_MERGE = "a761f48cb9103a3c45462b2b4d4ce7e85277e4be"
MUSL_FORK = "21b82592770f6441cc1c4b2c4ddb1c18a0f6c14b"
BUILTINS = "system/lib/compiler-rt/lib/builtins"
MUSL_DIR = "system/lib/libc/musl"
SDK_BUILTINS_ID = "fd8b6210f9ebac772075d8512a01ea413de3dc3a"
SDK_MUSL_ID = "18f58b0ac3cdd835f6aaacc27e48430148ae25a1"
TREE_IDS = {
    "sdk": ("emscripten-core/emscripten", lineage.EM),
    "update": ("emscripten-core/emscripten", UPDATE),
    "musl": ("emscripten-core/musl", sdk.MUSL),
    "musl_fork": ("emscripten-core/musl", MUSL_FORK),
    "llvm": ("llvm/llvm-project", LLVM),
    "llvm_fork": ("emscripten-core/llvm-project", FORK),
    "crt": ("llvm/llvm-project", "dba65c54a3b276fde12d21ed348a0f8a16770f0d"),
    "crt_fork": ("emscripten-core/llvm-project", "3c27abb3890ff83200107f238195e995dd30487a"),
}
PINS = {
    "sdk_musl": sdk.PINS["sdk_musl"],
    "sdk_builtins": sdk.PINS["sdk_builtins"],
    "musl": sdk.PINS["musl"],
    "musl_fork": "52aabba5f6b8a1b72fbbc189f6340d40792d0ad0eb5e588e3875e5a68a09c5ce",
    "crt": "e0a11c76b5888e5e8b3127c0c58535cf361f12c038ab0111644868ecfc4b4716",
    "crt_fork": "553cbff2ecabcc9c58ad2fc6de89449fcb6c5abfb6ee0da9a5b9c9666437b04f",
}
# These four relationships bind the selected comparison sources to the releases.
PARENTS = {
    "port_commit": ("pyodide/pyodide", lineage.PORT, lineage.PARENT),
    "fork_commit": ("emscripten-core/llvm-project", FORK, LLVM),
    "musl_merge": ("emscripten-core/musl", MUSL_MERGE, sdk.MUSL),
    "musl_fork_commit": ("emscripten-core/musl", MUSL_FORK, MUSL_MERGE),
}
RAW = "https://raw.githubusercontent.com/"
PUBLIC = {
    **lab.REFS, **lineage.EXTRA,
    "stack_git": (RAW + f"stacktracejs/stackframe/{STACK}/stackframe.js", lineage.STACK_JS),
    "stack_license": (RAW + f"stacktracejs/stackframe/{STACK}/LICENSE", lab.REFS["stackframe.txt"][1]),
    "musl_license": (RAW + f"emscripten-core/musl/{sdk.MUSL}/COPYRIGHT", lab.REFS["musl.txt"][1]),
    "llvm_license": (RAW + f"llvm/llvm-project/{LLVM}/compiler-rt/LICENSE.TXT", lab.REFS["compiler-rt.txt"][1]),
}
PACKAGES = {"npm": ("pyodide", "0.27.7", PYODIDE), "stack": ("stackframe", "1.3.4", STACK)}
INVENTORY = "source-trees.json"
REPORT = "source-review.json"


def _urls():
    urls = {k: v[0] for k, v in PUBLIC.items()}
    for key, (repo, sha) in TREE_IDS.items():
        query = "" if key in {"llvm", "llvm_fork"} else "?recursive=1"
        urls["tree_" + key] = sdk.API + repo + "/git/trees/" + sha + query
    for key, (repo, sha, _) in PARENTS.items():
        urls[key] = sdk.API + repo + "/git/commits/" + sha
    for key, (name, version, _) in PACKAGES.items():
        urls[key + "_meta"] = f"https://registry.npmjs.org/{name}/{version}"
    return urls


def _packages(files):
    for key, (name, version, sha) in PACKAGES.items():
        meta = json.loads(files[key + "_meta"])
        integrity = "sha512-" + b64encode(sha512(files[key]).digest()).decode()
        require((meta["name"], meta["version"], meta["gitHead"], meta["dist"]["integrity"],
                 meta["dist"]["tarball"]) == (name, version, sha, integrity, PUBLIC[key][0]),
                f"{name}의 npm 원본과 Git 기록이 일치하지 않습니다.")
    # Both tar files are digest pinned before inspecting their members.
    with tarfile.open(fileobj=BytesIO(files["npm"]), mode="r:gz") as package:
        for name, pin in lab.FILES.items():
            require(lab._digest(package.extractfile("package/" + name).read()) == pin, name)
        mapping = json.load(package.extractfile("package/pyodide.js.map"))
        sources = zip(mapping["sources"], mapping["sourcesContent"], strict=True)
        require([text.encode() for path, text in sources if path == "../" + lab.STACK] == [files["port"]],
                "npm의 Stackframe 소스 맵과 이식된 TypeScript가 일치하지 않습니다.")
    require(files["musl"].strip() == b"1.2.5" and b"based on release 17.0.4" in files["llvm"],
            "SDK 버전 파일이 다릅니다.")
    lineage._verify_stack(files)
    lineage._verify_sdk(files)
    require(b"PYODIDE_EMSCRIPTEN_VERSION ?= 3.1.58" in files["env"] and
            b"install --build=Release $(PYODIDE_EMSCRIPTEN_VERSION)" in files["sdk"], "SDK 선택 확인 필요")


def _tree(raw, expected):
    body = json.loads(raw)
    require(body["sha"] == expected and body["truncated"] is False, "Git 트리의 ID 또는 범위가 다릅니다.")
    by_path = {e["path"]: e for e in body["tree"]}
    require(len(by_path) == len(body["tree"]), "Git 트리에 중복 경로가 있습니다.")
    return by_path


def collect():
    urls = _urls()
    with ThreadPoolExecutor(max_workers=4) as pool:
        files = dict(zip(urls, pool.map(lab._fetch, urls.values()), strict=True))
    for key, (_, pin) in PUBLIC.items():
        require(lab._digest(files[key]) == pin, f"공개 소스 SHA-256 불일치 · {key}")
    _packages(files)
    for key, (_, revision, parent) in PARENTS.items():
        entry = json.loads(files[key])
        require(entry["sha"] == revision and entry["parents"] and entry["parents"][-1]["sha"] == parent, f"부모 커밋 불일치 · {key}")
    trees = {key: _tree(files["tree_" + key], sha) for key, (_, sha) in TREE_IDS.items()}
    for root, directory, sha in (
            ("llvm", "compiler-rt", TREE_IDS["crt"][1]), ("llvm_fork", "compiler-rt", TREE_IDS["crt_fork"][1]),
            ("sdk", BUILTINS, SDK_BUILTINS_ID), ("update", BUILTINS, SDK_BUILTINS_ID), ("sdk", MUSL_DIR, SDK_MUSL_ID)):
        row = trees[root][directory]
        require(row["type"] == "tree" and row["sha"] == sha, f"하위 트리 불일치 · {directory}")
    return {
        "sdk_musl": sdk._files(trees["sdk"], MUSL_DIR + "/"),
        "sdk_builtins": sdk._files(trees["sdk"], "system/lib/compiler-rt/", builtins=True),
        **{key: sdk._files(trees[key], builtins=key.startswith("crt"))
           for key in ("musl", "musl_fork", "crt", "crt_fork")},
    }


def validate(trees):
    require(type(trees) is dict and trees.keys() == PINS.keys(), "소스 목록 구성이 다릅니다.")
    for key, pin in PINS.items():
        require(lab._digest(sdk._encode(trees[key])) == pin, f"소스 목록 SHA-256 불일치 · {key}")


def compare(trees, paths):
    libc = trees["sdk_musl"]
    for key in ("musl", "musl_fork"):
        require(all(libc[k] == trees[key][k] for k in ("VERSION", "COPYRIGHT")), "musl 고지 확인 필요")
    for key in ("crt", "crt_fork"):
        require(trees["sdk_builtins"]["LICENSE.TXT"] == trees[key]["LICENSE.TXT"], "LLVM 고지 확인 필요")

    def builtins(key):
        return {k: v for k, v in trees[key].items() if k.startswith("lib/builtins/")}

    source, base, fork = map(builtins, ("sdk_builtins", "crt", "crt_fork"))
    require(len(paths) == len(set(paths)) == 14 and all(p in source and source[p] == fork.get(p) == base.get(p) for p in paths),
            "WASM에 남은 compiler-rt 경로를 확인하세요.")
    return dict(
        musl=dict(base_version="1.2.5", sdk_tree=SDK_MUSL_ID, base=sdk._delta(libc, trees["musl"]),
                  fork=sdk._delta(libc, trees["musl_fork"])),
        compiler_rt=dict(readme_version="17.0.4", update_base="18.1.2", sdk_builtins_tree=SDK_BUILTINS_ID,
                         base=sdk._delta(source, base), fork=sdk._delta(source, fork),
                         matching_wasm_paths=paths),
    )


def review(handoff, release, trees):
    validate(trees)
    inventory, texts = runtime.inspect(handoff, release)
    require(inventory["upstream"]["files"] == lab.FILES and inventory["pyodide"] == "0.27.7",
            "검토된 실행 파일과 다릅니다.")
    pins = {}
    for name in ("stackframe.txt", "musl.txt", "compiler-rt.txt"):
        pins[name] = lab._digest(texts["notices/" + name])
        require(pins[name] == lab.REFS[name][1], "고지 원문이 일치하지 않습니다.")
    paths = sdk._markers(runtime._read(handoff, "student", release))
    return dict(
        schema="autograde.browser-sources.v1", release=release, distribution=inventory["distribution"],
        files=lab.FILES, source_files_sha256={key: value[1] for key, value in PUBLIC.items()},
        source_trees_sha256=PINS, notices_sha256=pins, source_urls=_urls(),
        pyodide=dict(version="0.27.7", revision=PYODIDE, stackframe_port_revision=lineage.PORT,
                     stackframe_reference="1.3.4", stackframe_git_revision=STACK),
        sdk=dict(version="3.1.58", revision=lineage.EM), **compare(trees, paths),
        independent_binary_versions_confirmed=False, publisher_verified=False, production_approved=False,
        license_review_complete=False,
        scope="공개 원본과 SDK의 Git 파일 ID를 같은 경로별로 비교했습니다. 소스 일치만으로 WASM의 빌드 전체, "
              "개별 구성 요소의 실행 여부, 배포 권한을 확정할 수 없습니다.")


def run(handoff, release, folder, *, online=False, reuse=None):
    require(not (online and reuse is not None), "수집과 원본 재사용 중 하나만 지정하세요.")
    require(not folder.is_symlink() and not handoff.is_symlink(), "실제 폴더를 사용하세요.")
    handoff, folder = handoff.resolve(strict=True), folder.resolve()
    require(not folder.is_relative_to(handoff) and not handoff.is_relative_to(folder), "검토 폴더를 따로 지정하세요.")
    require(handoff.is_dir() and folder.parent.is_dir(), "전달 폴더와 검토 자료를 둘 상위 폴더를 확인하세요.")
    writing = online or reuse is not None
    if writing:
        require(not folder.exists(), "새 검토 폴더를 지정하세요.")
        if online:
            trees = collect()
        else:
            # Only reuse the source-tree inventory. Re-read every distribution
            # byte, notice, and WASM marker from this release before reporting.
            raw = sdk._read(reuse, 2 << 20)
            trees = json.loads(raw)
            require(sdk._encode(trees) == raw, "소스 파일 목록의 형식을 확인하세요.")
    else:
        require({p.name for p in folder.iterdir()} == {INVENTORY, REPORT}, "검토 폴더 구성이 다릅니다.")
        trees = json.loads(sdk._read(folder / INVENTORY, 2 << 20))
    report = review(handoff, release, trees)
    payloads = {INVENTORY: sdk._encode(trees), REPORT: sdk._encode(report, pretty=True) + b"\n"}
    if writing:
        with TemporaryDirectory(dir=folder.parent) as temp:
            for name, data in payloads.items():
                (Path(temp) / name).write_bytes(data)
            Path(temp).rename(folder)
    else:
        for name, data in payloads.items():
            require(sdk._read(folder / name, 2 << 20) == data, f"검토 자료 불일치 · {name}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--handoff", required=True, type=Path)
    parser.add_argument("--release", required=True, choices=runtime.APPROVED_EDITIONS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--collect", type=Path)
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--reuse-trees", type=Path, nargs=2, metavar=("SOURCE_TREES_JSON", "NEW_FOLDER"))
    args = parser.parse_args()
    try:
        result = (run(args.handoff, args.release, args.reuse_trees[1], reuse=args.reuse_trees[0])
                  if args.reuse_trees else
                  run(args.handoff, args.release, args.collect or args.verify, online=args.collect is not None))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    for family in ("musl", "compiler_rt"):
        row = result[family]
        print(f"{family} · SDK {row['base']['sdk_files']}개 중 기준 소스 일치 {row['base']['matching']}개, "
              f"수정 저장소 일치 {row['fork']['matching']}개")
    print("고지 원문 3건 일치 · 독립 빌드 버전과 재배포 승인은 별도 확인이 필요합니다.")
