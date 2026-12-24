"""Supplement the nine original offline-lab notices for the reviewed browser build.

The pinned pyodide.asm.wasm contains BZ2_bzlibVersion, "1.0.6, 6-Sept-2010",
"./Modules/_hacl/Hacl_Hash_SHA3.c", "KaRaMeL" and PyInit__blake2. These are
source notices for the corresponding projects, not clearance for distribution.
Neither this module nor the offline pages need to download the original sources.

Source provenance for the files in browser_notices/:
* bzip2-1.0.6/LICENSE from the Sourceware archive below, checked against
  https://sourceware.org/pub/bzip2/sha512.sum. Base64 preserves the exact
  whitespace of the original license through Git checkouts.
* The first complete copyright comment (with final LF) of each of the four
  Modules files linked below, from Python-3.12.7.tar.xz on www.python.org
  (SHA-256 24887b92e2afd4a2ac602419ad4b596372f67ac9b077190f459aba390faf5550).
  Modules/_hacl/refresh.sh identifies the imported KaRaMeL headers.
* Apache-2.0.txt and CC0-1.0.txt are the unmodified license texts from
  https://www.apache.org/licenses/LICENSE-2.0.txt and
  https://creativecommons.org/publicdomain/zero/1.0/legalcode.txt.
"""
from base64 import b64decode, encodebytes
from hashlib import sha256
import json
from pathlib import Path


DIRECTORY = Path(__file__).resolve().with_name("browser_notices")
_MODULES = "https://github.com/python/cpython/blob/v3.12.7/Modules/"
_NOTICES = (
    ("bzip2 / libbzip2 1.0.6", "https://sourceware.org/pub/bzip2/bzip2-1.0.6.tar.gz",
     ("bzip2-1.0.6.txt.b64",)),
    ("HACL* · CPython 3.12.7", _MODULES + "_hacl/Hacl_Hash_SHA3.c", ("HACL.txt",)),
    ("KaRaMeL · HACL* 지원 헤더", _MODULES + "_hacl/include/krml/internal/target.h",
     ("KaRaMeL.txt", "Apache-2.0.txt")),
    ("CPython 3.12.7 · _blake2", _MODULES + "_blake2/blake2b_impl.c", ("CPython-blake2.txt",)),
    ("BLAKE2 · 참조 구현", _MODULES + "_blake2/impl/blake2b-ref.c", ("BLAKE2.txt", "CC0-1.0.txt")),
)
_TEXT_SHA256 = {
    "bzip2-1.0.6.txt.b64": "4919cfb14a73cd64fcef67b107613970cf1659a09aa675dba31314f373bc7204",
    "HACL.txt": "998ce04fb8ad9dedb0bc1b44938f8c3dcf1089780fa105ce1c8c30fb5554d78c",
    "KaRaMeL.txt": "6b7cb4bd5441f287eeb8b745073c11bc5d2974252bec3b6d8c101ff67f918a26",
    "Apache-2.0.txt": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "CPython-blake2.txt": "74baf34496c290dd3b44efca41d040893117c9c1a901c2831b629c9cf235ceb1",
    "BLAKE2.txt": "071a570858ce312cfa2167828590e4926ad367e446d4f7774a89d2169e32123d",
    "CC0-1.0.txt": "a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499",
}


def _text(name: str) -> str:
    path = DIRECTORY / name
    if DIRECTORY.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size > 16_384:
        raise ValueError(f"브라우저 고지 원문을 확인하세요. {name}")
    raw = path.read_bytes()
    if name.endswith(".b64"):
        decoded = b64decode(b"".join(raw.splitlines()), validate=True)
        if encodebytes(decoded) != raw:
            raise ValueError(f"브라우저 고지 인코딩이 달라졌습니다. {name}")
        raw = decoded
    if sha256(raw).hexdigest() != _TEXT_SHA256[name]:
        raise ValueError(f"브라우저 고지 원문이 달라졌습니다. {name}")
    return raw.decode("utf-8")


def extra_notices() -> list[dict[str, str]]:
    """Return only the additional notices in the browser/runtime.py format."""
    return [{"title": title, "url": url, "text": "\n".join(_text(name) for name in names)}
            for title, url, names in _NOTICES]


# The worker includes both compiled JS files from the pinned Pyodide npm archive
# plus our wrapper. Only the runtime is compared here. Lesson access and public
# exercise projections are checked separately by the respective page builders.
_ASSETS = {
    "pyodide.asm.wasm": "a50dd1843f805a0b7c45b61037ee0d7b26dfe85efe0e18ef95a34ad24e401f5f",
    "python_stdlib.zip": "16611534726e5d8ac2bd8f926410b2dcb8d6f49aa24913463533b457a2115c16",
    "pyodide-lock.json": "9c45b916001a750f4102fc287494f3eab215909c7535c626a20db80fd6333e2c",
}
_SCRIPTS = {
    "worker": "074f06c0f1899983a23aca9006eeeb006ce3bf16ad642a30dce34170e21f47b9",
    "bridge": "6ce1a36e7cf8c34135b5dcf0c3f375c994a07cb69cb40e6270e043b8d9b832e9",
}
_ORIGINAL = "b19b6871f9ebd045c05774dbebe47c8203e26cbc09fde7f852d6a367fdda78f1"


def verify_runtime(data: dict) -> None:
    """Reject an unreviewed base or a modified/partial set of supplementary notices."""
    if not isinstance(data, dict) or (data.get("version"), data.get("pyodide")) != ("3.12.7", "0.27.7"):
        raise ValueError("브라우저 실행 환경의 버전을 확인하세요.")
    notices = data.get("notices")
    if not isinstance(notices, list) or len(notices) < 9:
        raise ValueError("기존 브라우저 고지가 없습니다.")
    original = json.dumps(notices[:9], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if sha256(original.encode()).hexdigest() != _ORIGINAL or (notices[9:] and notices[9:] != extra_notices()):
        raise ValueError("브라우저 고지 목록이 달라졌습니다.")
    for key, pin in _SCRIPTS.items():
        code = data.get(key)
        if not isinstance(code, str) or sha256(code.encode()).hexdigest() != pin:
            raise ValueError(f"브라우저 실행 코드가 달라졌습니다. {key}")
    assets = data.get("assets")
    if not isinstance(assets, dict) or assets.keys() != _ASSETS.keys():
        raise ValueError("브라우저 실행 파일 목록이 달라졌습니다.")
    for key, pin in _ASSETS.items():
        encoded = assets[key]
        if not isinstance(encoded, str) or sha256(b64decode(encoded, validate=True)).hexdigest() != pin:
            raise ValueError(f"브라우저 실행 파일이 달라졌습니다. {key}")
