"""Reproduce the checked-in Python/WASI classroom runtime from two pinned upstream archives.

The IDE ships the resulting files. No student-side package install is required.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile
import zipfile


ROOT = Path(__file__).resolve().parents[2]
DESTINATION = ROOT / "extensions/vscode/resources/local-python"
PYTHON_SHA256 = "e40dac3ae68c988b9dcbf2ff6a1fb1b84435aa05b20defcd155801339f35feb2"
SHIM_SHA256 = "9c0281520d0e99f027ec7c1c79b4036c0f8168ed9bf98aba19db4737a1333782"
MAX_PAGES = 2048  # WebAssembly pages are 64 KiB.


def pinned_archive(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256: {path}")
    return io.BytesIO(data)


def read_leb(data, offset):
    number = 0
    for shift in range(0, 35, 7):
        byte = data[offset]
        offset += 1
        number |= (byte & 127) << shift
        if byte < 128:
            return number, offset
    raise ValueError("Invalid wasm section length")


def leb(number):
    result = bytearray()
    while number >= 128:
        result.append(number % 128 + 128)
        number >>= 7
    result.append(number)
    return result


def bounded_wasm(data):
    if data[:8] != b"\x00asm\x01\x00\x00\x00":
        raise ValueError("Expected a WASM 1.0 module")
    offset = 8
    result = bytearray(data[:offset])
    limited = False
    while offset < len(data):
        section = data[offset]
        length, start = read_leb(data, offset + 1)
        offset = start + length
        payload = data[start:offset]
        if section == 0:
            size, pos = read_leb(payload, 0)
            if payload[pos:pos + size].startswith(b".debug_"):
                continue
        if section == 5:
            # Pinned preview1 build defines a single, unshared memory with no maximum.
            if limited or payload[:2] != b"\x01\x00":
                raise ValueError("Unexpected wasm memory declaration")
            initial, end = read_leb(payload, 2)
            if end != len(payload) or initial > MAX_PAGES:
                raise ValueError("Unsupported initial memory")
            payload = b"\x01\x01" + leb(initial) + leb(MAX_PAGES)
            limited = True
        result.append(section)
        result.extend(leb(len(payload)))
        result.extend(payload)
    if not limited:
        raise ValueError("Missing wasm memory ceiling")
    return result


def prepare(python_zip, shim_tgz, target):
    files = {}
    with zipfile.ZipFile(pinned_archive(python_zip, PYTHON_SHA256)) as upstream:
        files["python.wasm"] = bounded_wasm(upstream.read("python.wasm"))
        stdlib = io.BytesIO()
        with zipfile.ZipFile(stdlib, "w", zipfile.ZIP_STORED) as output:
            for name in sorted(upstream.namelist()):
                if name.startswith("lib/python3.12/") and not name.endswith("/"):
                    entry = zipfile.ZipInfo(name.removeprefix("lib/python3.12/"))
                    entry.create_system = 3
                    entry.external_attr = 0o100644 << 16
                    output.writestr(entry, upstream.read(name))
        files["python312.zip"] = stdlib.getvalue()
    with tarfile.open(fileobj=pinned_archive(shim_tgz, SHIM_SHA256), mode="r:gz") as archive:
        for entry in archive:
            name = entry.name.removeprefix("package/")
            if name in ("package.json", "LICENSE-APACHE", "LICENSE-MIT") or (name.startswith("dist/") and name.endswith(".js")):
                if not entry.isfile() or ".." in name.split("/"):
                    raise ValueError("Unexpected shim archive entry")
                files["shim/" + name] = archive.extractfile(entry).read()
    for name, content in files.items():
        file = target / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
    lock = {
        "version": "3.12.12", "wasi": "preview1", "memoryPages": MAX_PAGES,
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in sorted(files.items())},
    }
    (target / "runtime.json").write_bytes((json.dumps(lock, indent=2) + "\n").encode("utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("python_zip", type=Path)
    parser.add_argument("shim_tgz", type=Path)
    parser.add_argument("--output", type=Path, default=DESTINATION)
    args = parser.parse_args()
    prepare(args.python_zip, args.shim_tgz, args.output)
