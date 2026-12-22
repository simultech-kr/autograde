"""Build a single offline Python lab from reviewed public practice material."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import runpy
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parents[2] / "build/python-class-demo/python-browser-r10"


def _read(name: str) -> str:
    return (HERE / name).read_text(encoding="utf-8")


def _hash(value: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(value.encode()).digest()).decode() + "'"


def render(runtime: dict, lessons: list[dict]) -> bytes:
    bridge = _read("frame.js")
    app = _read("lab.js")
    css = _read("lab.css")
    worker = "\n".join([runtime["scripts"], _read("runtime.js"), _read("worker.js")])
    policy = (
        "default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
        "frame-src 'self'; worker-src blob:; "
        f"style-src {_hash(css)}; script-src {_hash(app)} {_hash(bridge)} 'wasm-unsafe-eval'"
    )
    data = {
        "lessons": lessons, "worker": worker, "bridge": "<script>" + bridge + "</script>",
        **{key: runtime[key] for key in ("assets", "notices", "version", "pyodide")},
    }
    page = _read("lab.html")
    for key, value in [
        ("POLICY", policy), ("APP", app), ("STYLE", css),
        ("DATA", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")),
    ]:
        token = f"@@{key}@@"
        if page.count(token) != 1:
            raise ValueError(f"Expected one template slot for {key}")
        page = page.replace(token, value)
    return page.encode("utf-8")


def build(directory: Path, cache: Path, *, download: bool = False) -> Path:
    lessons = runpy.run_path(str(HERE / "exercises.py"))["exercises"]()
    runtime = runpy.run_path(str(HERE / "runtime.py"))["runtime_payload"](cache, download=download)
    page = render(runtime, lessons)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "Autograde-Python-Lab.html"
    with tempfile.TemporaryDirectory(dir=directory) as folder:
        new = Path(folder) / target.name
        new.write_bytes(page)
        new.replace(target)
    return target


def pack(path: Path) -> Path:
    """Send one HTML file only. Never walk the cache or other classroom folders."""
    target = path.with_suffix(".zip")
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        new = Path(folder) / target.name
        info = ZipInfo(path.name)
        info.create_system = 3
        info.external_attr = 0o100644 << 16
        with ZipFile(new, mode="x") as archive:
            archive.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=6)
        new.replace(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    parser.add_argument("--cache", type=Path, default=OUTPUT / "runtime")
    parser.add_argument("--download", action="store_true", help="Download missing, pinned runtime files")
    parser.add_argument("--zip", action="store_true", help="Also create a ZIP containing only the HTML")
    options = parser.parse_args()
    path = build(options.out, options.cache, download=options.download)
    print(hashlib.sha256(path.read_bytes()).hexdigest(), path)
    if options.zip:
        bundle = pack(path)
        print(hashlib.sha256(bundle.read_bytes()).hexdigest(), bundle)
