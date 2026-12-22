"""Build a pinned, self-contained Pyodide payload for the local teaching page.

Fetching requires explicit opt-in. No npm hooks or package code run at build time.
The archive contains no stand-alone license text. Keep the source links and
notices with the page, including CPython's notices for incorporated software.
These are materials for evaluation, not a third-party license clearance.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import ssl
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen


VERSION = "0.27.7"
PYTHON = "3.12.7"
ARCHIVE = f"pyodide-{VERSION}.tgz"
PACKAGE_URL = f"https://registry.npmjs.org/pyodide/-/{ARCHIVE}"
# dist.integrity from https://registry.npmjs.org/pyodide/0.27.7
SHA512 = base64.b64decode(
    "RUSVJlhQdfWfgO9hVHCiXoG+nVZQRS5D9FzgpLJ/VcgGBLSAKoPL8kTiOikxbHQm1kRISeWUBdulEgO26qpSRA==",
    validate=True,
).hex()
NOTICES = (
    ("pyodide", "Pyodide 0.27.7", "pyodide/pyodide/0.27.7/LICENSE",
     "1f256ecad192880510e84ad60474eab7589218784b9a50bc7ceee34c2b91f1d5"),
    ("stackframe", "Stackframe", "pyodide/pyodide/0.27.7/src/js/vendor/stackframe/LICENSE",
     "899da9d991cb211a3642b84e82a9ae0b4b4e44546fd207e34d7d4ec2eb40f420"),
    ("cpython", "CPython 3.12.7", "python/cpython/v3.12.7/LICENSE",
     "3b2f81fe21d181c499c59a256c8e1968455d6689d269aa85373bfb6af41da3bf"),
    ("cpython-notices", "CPython에 포함된 소프트웨어의 고지", "python/cpython/v3.12.7/Doc/license.rst",
     "bad93f2d7f71f6729b12cf0080951ace371acaf5e3fd6835118d53cd4bfd9120"),
    ("emscripten", "Emscripten 3.1.58", "emscripten-core/emscripten/3.1.58/LICENSE",
     "620a78084fc7ca97c0b5dea9abf891f3ffcadfdbf305276f099c9c4e12fc1d86"),
    ("musl", "musl", "emscripten-core/emscripten/3.1.58/system/lib/libc/musl/COPYRIGHT",
     "f9bc4423732350eb0b3f7ed7e91d530298476f8fec0c6c427a1c04ade22655af"),
    ("compiler-rt", "LLVM compiler-rt", "emscripten-core/emscripten/3.1.58/system/lib/compiler-rt/LICENSE.TXT",
     "1a8f1058753f1ba890de984e48f0242a3a5c29a6a8f2ed9fd813f36985387e8d"),
    ("zlib", "zlib 1.2.13", "madler/zlib/v1.2.13/LICENSE",
     "845efc77857d485d91fb3e0b884aaa929368c717ae8186b66fe1ed2495753243"),
    ("expat", "Expat 2.6.3", "libexpat/libexpat/R_2_6_3/expat/COPYING",
     "122f2c27000472a201d337b9b31f7eb2b52d091b02857061a8880371612d9534"),
)
BOOT = ("pyodide.asm.js", "pyodide.js")
ASSETS = ("pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")


def _read(path: Path, url: str, digest: str, download: bool) -> bytes:
    maximum = 6_000_000 if path.name == ARCHIVE else 80_000
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"일반 캐시 파일만 사용할 수 있습니다. {path.name}")
    missing = not path.exists()
    if missing:
        if not download:
            raise FileNotFoundError(f"오프라인 빌드에 필요한 파일이 없습니다. {path.name}")
        ctx = ssl.create_default_context()
        # Python.org Mac binaries may not have run Install Certificates.command.
        if sys.platform == "darwin" and not ctx.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
            ctx.load_verify_locations("/etc/ssl/cert.pem")
        with urlopen(url, timeout=30, context=ctx) as source:
            if source.geturl() != url:
                raise ValueError(f"지정한 다운로드 주소와 다릅니다. {path.name}")
            data = source.read(maximum + 1)
    else:
        with path.open("rb") as source:
            data = source.read(maximum + 1)
    algorithm = hashlib.sha512 if path.name == ARCHIVE else hashlib.sha256
    if len(data) > maximum or algorithm(data).hexdigest() != digest:
        raise ValueError(f"실행 자료의 크기 또는 해시가 다릅니다. {path.name}")
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as work:
            temporary = Path(work) / path.name
            temporary.write_bytes(data)
            temporary.replace(path)
    return data


def _notice(cache: Path, download: bool, key: str, title: str, source: str, digest: str) -> dict:
    data = _read(
        cache / f"{key}-LICENSE.txt",
        f"https://raw.githubusercontent.com/{source}",
        digest,
        download,
    )
    org, repo, ref, _ = source.split("/", 3)
    return {
        "title": title,
        "url": f"https://github.com/{org}/{repo}/tree/{ref}",
        "text": data.decode("utf-8"),
    }


def runtime_payload(cache: Path, *, download: bool = False) -> dict:
    """Return JSON data. The HTML producer must escape '<' in the serialized JSON."""
    data = _read(cache / ARCHIVE, PACKAGE_URL, SHA512, download)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        # Whitelist entries, read into memory only, never unpack archive paths.
        files = {}
        for name in (*BOOT, *ASSETS):
            member = archive.getmember("package/" + name)
            if not member.isfile() or not 0 < member.size <= 11_000_000:
                raise ValueError(f"예상한 실행 자료 형식이 아닙니다. {name}")
            files[name] = archive.extractfile(member).read()
    info = json.loads(files["pyodide-lock.json"])["info"]
    if (info["version"], info["python"], info["platform"]) != (VERSION, PYTHON, "emscripten_3_1_58"):
        raise ValueError("Python 실행 환경 버전을 확인해 주세요.")
    return {
        "scripts": "\n".join(files[name].decode("utf-8") for name in BOOT) + "\n",
        "assets": {name: base64.b64encode(files[name]).decode("ascii") for name in ASSETS},
        "version": PYTHON,
        "pyodide": VERSION,
        "notices": [_notice(cache, download, *entry) for entry in NOTICES],
    }
