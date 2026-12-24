"""Verify the digest-pinned lab bytes offline. Optional source checks execute no downloaded code."""
import argparse
from base64 import b64decode, b64encode
from hashlib import sha512
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tarfile
from zipfile import ZipFile

if __package__:
    from . import mac_trial_lab_evidence as lab
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import mac_trial_lab_evidence as lab
    finally:
        sys.path.pop(0)


PARENT = "8b3e7c4cf25ed9fd0a983ba33cdf0afc36b77647"
PORT = "b46e4a572d16dd96eb29b49f87fd8d34c2bc9c2e"
PY = "https://raw.githubusercontent.com/pyodide/pyodide/"
SDK = "a4d4afb626c5010f6ccda4638b8d77579a63782e"
EM = "a41843e0860e52c948c1fce20307933c6631c800"
CLANG = "0a8cd1ed1f4f35905df318015b0dbcb69d81d7c2"
PLATFORM = "emscripten_3_1_58"
STACK_JS = "017b970c9964edccaf02e87a656c11959e0149aa1a54f873a86442dc4257aeb9"
TOKEN_PIN = "377320e105c5196dfe2223a4c90061f12097a97548765a2b0370bf26fd99e775"
PATCHES = {
    "0001-Add-back-fs.findObject-and-fs.readFile-in-loadLibDat.patch":
        "299f3506c52ad249a3e2d825894a1b76048089a86be92b76c918fef8a9933193",
    "0002-Add-useful-error-when-symbol-resolution-fails.patch":
        "12613cacdec44a1af289fbe12052a8d4f449754dabac806f4d21a649c33362ba",
    "0003-Changes-for-JSPI.patch": "a8188210cb27b82671947818e5fd4fb0ff7c7aabec2acce8bd3b4770b0fd65d4",
    "0004-Upstream-PR-https-github.com-emscripten-core-emscrip.patch":
        "073f623eac0dda731d223f49481bef133baaabb2cf52983bcb95a47d643b880e",
    "0005-Raise-when-no-argument-is-given.patch":
        "5fef0f1fa1d187f21902230b0829dfa84538be71d5500d74eb3786df04c622d5",
    "0006-Make-RTLD_LOCAL-work-correctly-for-preloaded-DSOs-21.patch":
        "d885512b21b02f2baa5ecc36320731baf16e584a1cc43f34de430a2f6298fabb",
    "0007-Make-seek-work-on-dev-null-22886.patch":
        "a6d69bf8f2b5c769671cc3d2fb92223a257a71d70f6a7c6d1348193905a828b7",
}
EXTRA = {
    "before": (PY + PARENT + "/src/js/package-lock.json",
               "34cc94816d3cfdffe858e9c1f85c876f470fd886bd2de1063dd5d82199d84268"),
    "after": (PY + PORT + "/src/js/package-lock.json",
              "7248047f98873b56915c21249337205a23f02075a7666116b4d52c32f06c1402"),
    "added": (PY + PORT + "/" + lab.STACK, lab.REFS["port"][1]),
    "stack": ("https://registry.npmjs.org/stackframe/-/stackframe-1.3.4.tgz",
              "fb928460cb97df0ba99a1dfbeec6cb1dc9b12f9a9838a003fda25019ad9be929"),
    "tags": ("https://raw.githubusercontent.com/emscripten-core/emsdk/"
             "e0a6aa06b137fe7f3a3f87b2eec216fce6648f22/emscripten-releases-tags.json",
             "733b33afdc9662ced6eb53b315cb879fa6b4912fe0cc06eca62f03d8707378c2"),
    "deps": ("https://chromium.googlesource.com/emscripten-releases/+/" + SDK + "/DEPS?format=TEXT",
             "978f40c185a93be2798be4616b4b1787c80cbdd7f4db362d413dd399c854d07f"),
    **{name: (lab.PY + "emsdk/patches/" + name, pin) for name, pin in PATCHES.items()},
}


def _check(ok):
    if not ok:
        raise ValueError("실습실 원본과 공개 소스 대조 기록을 확인하세요.")


def _references(name, *keys):
    refs = {**lab.REFS, **EXTRA}
    return [dict(url=refs[k][0], sha256=refs[k][1]) for k in (*lab.SOURCES[name][1], *keys)]


def inspect_lab(lab_bytes: bytes) -> dict:
    """Check installed data only. Reference revisions are distinct from installed versions."""
    _check(type(lab_bytes) is bytes and lab._digest(lab_bytes) == lab.LAB_PIN)
    with ZipFile(BytesIO(lab_bytes)) as bundle:
        _check(bundle.namelist() == [lab.HTML] and bundle.getinfo(lab.HTML).file_size < 20 << 20)
        data = json.loads(bundle.read(lab.HTML).partition(b'id="data">')[2].partition(b"</script>")[0])
    lab._embedded(data)
    texts = {n["title"]: n["text"].encode() for n in data["notices"]}
    _check(len(texts) == len(data["notices"]))
    for name, (_, keys, _) in lab.SOURCES.items():
        _check(name in texts and lab._digest(texts[name]) == lab.REFS[keys[-1]][1])
    lock = json.loads(b64decode(data["assets"]["pyodide-lock.json"], validate=True))
    wasm = b64decode(data["assets"]["pyodide.asm.wasm"], validate=True)
    _check(lock["info"]["platform"] == PLATFORM and lock["info"]["version"] == data["pyodide"])
    _check(CLANG.encode() in wasm and b"system/lib/compiler-rt/lib/builtins/" in wasm)
    _check(data["worker"].count("StackFrame$$fromString") == 2)
    common = dict(lab_sha256=lab.LAB_PIN, version_confirmed=False)
    stack = dict(**common, reference_version="1.3.4", port_revision=PORT, tokens_sha256=TOKEN_PIN,
                 source_sha256=lab.REFS["port"][1], references=_references("Stackframe", "before", "after", "added", "stack"),
                 summary="Pyodide 이식 직전의 잠금 파일과 Stackframe 1.3.4의 구현 본문·고지문을 대조했습니다. "
                         "실습실에는 TypeScript로 이식한 코드가 들어 있습니다.")
    sdk = dict(**common, platform=PLATFORM, clang_revision=CLANG, emscripten_revision=EM,
               wasm_sha256=lab.FILES["pyodide.asm.wasm"], sdk_revision=SDK)
    notes = {"musl": "실습실의 플랫폼 기록과 컴파일러가 Emscripten 3.1.58 배포 기록과 일치합니다. "
                     "musl 1.2.5는 해당 소스의 표기입니다.",
             "LLVM compiler-rt": "실습실 바이너리에 compiler-rt 내장 함수 경로와 배포 기록에 맞는 컴파일러 식별자가 있습니다. "
                                 "17.0.4는 수정 전 기반 버전입니다."}
    return {"Stackframe": stack, **{
        name: dict(**sdk, reference_version=lab.SOURCES[name][0], summary=note,
                   references=_references(name, "tags", "deps", *PATCHES)) for name, note in notes.items()}}


# Only compare these two digest-pinned sources. Remove module wrappers and TS
# declarations. Account for quote style, trailing commas and two multiline
# return-expression parentheses. This is not a general JS equivalence checker.
_TOKEN = re.compile(r"""(?:"[^"\\]*"|'[^'\\]*'|[A-Za-z0-9_$]+|/[^\s/]+/|===|!==|&&|\|\||\+\+|\S)""")


def _tokens(body):
    raw = [f'"{token[1:-1]}"' if token.startswith("'") else token for token in _TOKEN.findall(body)]
    return [v for i, v in enumerate(raw) if v != "," or raw[i+1:i+2] not in (["}"], [")"])]


def _verify_stack(files):
    key = "node_modules/stackframe"
    entry = json.loads(files["before"])["packages"][key]
    _check(key not in json.loads(files["after"])["packages"] and entry["version"] == "1.3.4")
    _check(entry["resolved"] == EXTRA["stack"][0] and entry["integrity"] ==
           "sha512-" + b64encode(sha512(files["stack"]).digest()).decode())
    with tarfile.open(fileobj=BytesIO(files["stack"]), mode="r:gz") as tgz:
        source = tgz.extractfile("package/stackframe.js").read()
        _check(lab._digest(source) == STACK_JS)
        _check(lab._digest(tgz.extractfile("package/LICENSE").read()) == lab.REFS["stackframe.txt"][1])
    original = source.decode()
    port = files["added"].decode()
    js = _tokens(original[original.index("function _isNumber"):original.rindex("return StackFrame;")])
    ts = _tokens(port[port.index("function _isNumber"):port.index("declare namespace StackFrame")]
                 + port[port.index("function StackFrame(obj)"):port.index("export default StackFrame")])
    _check(len(js) == 891 and lab._digest(json.dumps(js, separators=(",", ":")).encode()) == TOKEN_PIN)
    for i in reversed([i for i, token in enumerate(ts) if token == "return" and ts[i+1] == "("]):
        end = ts.index(";", i)
        _check(ts[end-1] == ")")
        del ts[end-1]
        del ts[i+1]
    _check(js == ts)


def _verify_sdk(files):
    _check(json.loads(files["tags"])["releases"]["3.1.58"] == SDK)
    deps = b64decode(files["deps"], validate=True).decode()
    _check(f"'emscripten_revision': '{EM}'" in deps and f"'llvm_project_revision': '{CLANG}'" in deps)
    _check("/" + EM + "/" in lab.EM)
    for name in PATCHES:
        pairs = re.findall(rb"^diff --git a/(\S+) b/(\S+)$", files[name], re.M)
        _check(pairs and all(a == b and (a == b"emcc.py" or a.startswith(b"src/")) for a, b in pairs))


def verify_upstream():
    """Opt in to public, pinned HTTPS downloads only. Never execute third-party source."""
    lab.verify_upstream()
    files = {}
    for name, (url, pin) in EXTRA.items():
        files[name] = lab._fetch(url)
        _check(lab._digest(files[name]) == pin)
    _verify_stack(files)
    _verify_sdk(files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("lab", type=Path)
    parser.add_argument("--verify-upstream", action="store_true")
    args = parser.parse_args()
    _check(args.lab.is_file() and not args.lab.is_symlink() and args.lab.stat().st_size <= 8 << 20)
    result = inspect_lab(args.lab.read_bytes())
    if args.verify_upstream:
        verify_upstream()
    print(json.dumps(result, ensure_ascii=False, indent=2))
