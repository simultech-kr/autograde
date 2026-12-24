"""Select a reviewed child image and build the single-file classroom Python runtime, offline."""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import stat
import tarfile
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
INDEX = "0f5b26b9518d002b6173fd61daad821fa340635ebfec5bba471013f9ca114579"
PINS = {
    "arm64": ("457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6",
              "3013a372a6dd2582d759bdb22f2a1910ed5b4aaaedf65c3318f1898c58b26320"),
    "amd64": ("4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab",
              "b66ec3bbadb76b01979091e70db5c977abd24616f6d6733512af3396a44e8567"),
}


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")


def normalized(source: Path, arch: str) -> bytes:
    """Reconstruct the tag/index from approved blobs. Never load supplier tags or extra images."""
    pin, expected = PINS[arch]
    if not (ROOT / "runtime/fixed-stdio/Dockerfile").read_text().startswith(
            f"FROM python:3.12-slim-bookworm@sha256:{INDEX}\n"):
        raise ValueError("Python image root must be reviewed")
    if source.is_symlink() or not source.is_file() or not 0 < source.stat().st_size <= 200 << 20:
        raise ValueError("Invalid image source")
    files = {}
    with tarfile.open(source, "r:") as archive:
        entries = {}
        for item in archive:
            if len(entries) >= 512 or item.name in entries:
                raise ValueError("Invalid image inventory")
            entries[item.name] = item

        def get(digest, size=None):
            name = "blobs/sha256/" + digest
            item = entries.get(name)
            if (not item or not item.isreg() or item.sparse is not None or item.size <= 0
                    or (item.size != size if size is not None else item.size > 16384)):
                raise ValueError("Incorrect Python image or missing architecture")
            content = archive.extractfile(item).read()
            if sha256(content).hexdigest() != digest:
                raise ValueError("Image blob changed")
            files[name] = content
            return content

        # docker image save can emit either the full OCI index or only one
        # child. The trusted child is always a fixed digest, never a user tag.
        raw = get(pin)
        manifest = json.loads(raw)
        for ref in (manifest["config"], *manifest["layers"]):
            get(ref["digest"].removeprefix("sha256:"), ref["size"])
    tag = f"docker.io/library/autograde-kit-python-312-{pin[:16]}:offline"
    platform = dict(architecture=arch, os="linux")
    if arch == "arm64":
        platform["variant"] = "v8"
    child = {"mediaType": manifest["mediaType"], "digest": "sha256:" + pin, "size": len(raw),
             "platform": platform, "annotations": {"io.containerd.image.name": tag,
                                                   "org.opencontainers.image.ref.name": "offline"}}
    files["oci-layout"] = encode({"imageLayoutVersion": "1.0.0"})
    files["index.json"] = encode({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json",
                                  "manifests": [child]})
    files["manifest.json"] = encode([{"Config": "blobs/" + manifest["config"]["digest"].replace(":", "/"),
                                      "RepoTags": [tag],
                                      "Layers": ["blobs/" + layer["digest"].replace(":", "/")
                                                 for layer in manifest["layers"]]}])
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.USTAR_FORMAT) as package:
        for name, data in sorted(files.items()):
            header = tarfile.TarInfo(name)
            header.size, header.mode = len(data), 0o644
            package.addfile(header, io.BytesIO(data))
    if sha256(buffer.getvalue()).hexdigest() != expected:
        raise ValueError("Unexpected normalized image")
    return buffer.getvalue()


def build(source: Path, arch: str, output: Path):
    if arch not in PINS or output.suffix != ".pyz" or os.path.lexists(output):
        raise ValueError("Choose a reviewed architecture and a new .pyz output")
    pin, expected = PINS[arch]
    data = normalized(source, arch)
    inventory = runpy.run_path(str(HERE / "python_runtime_inventory.py"))["inventory"]
    output.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as scratch:
        image = Path(scratch) / "python.tar"
        image.write_bytes(data)
        report, notices = inventory(image, archive_sha256=expected, manifest_sha256=pin, arch=arch)
        if report["missing_notices"] or report["python_version"] != "3.12.14":
            raise ValueError("Runtime or notice coverage needs review")
        report["upstream"] = "docker.io/library/python:3.12-slim-bookworm@sha256:" + INDEX
        files = {"python.tar": data, "inventory.json": encode(report) + b"\n",
                 "README.md": (HERE / "RUNTIME.md").read_bytes(), **notices}
        hashes = {name: [len(body), sha256(body).hexdigest()] for name, body in sorted(files.items())}
        code = (HERE / "prepare_runtime.py").read_text("utf-8")
        for name, value in (("EXPECTED", hashes), ("ARCH", arch), ("MANIFEST", pin)):
            marker = f"\n{name} = None\n"
            if code.count(marker) != 1:
                raise ValueError("Entry point template changed")
            code = code.replace(marker, f"\n{name} = {value!r}\n")
        compile(code, "__main__.py", "exec")
        files["__main__.py"] = code.encode()
        handoff = Path(scratch) / output.name
        with zipfile.ZipFile(handoff, "x") as package:
            for name, body in sorted(files.items()):
                item = zipfile.ZipInfo(name)
                item.create_system = 3
                item.external_attr = (stat.S_IFREG | 0o600) << 16
                package.writestr(item, body)
        handoff.chmod(0o600)
        with handoff.open("rb") as file:
            digest = sha256(file.read()).hexdigest()
        os.link(handoff, output)
    return dict(sha256=digest, arch=arch, image_sha256=pin, packages=report["debian_package_count"],
                notices=len(notices), production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Docker image save archive")
    parser.add_argument("--arch", choices=tuple(PINS), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.source, args.arch, args.output)))
    except (OSError, ValueError, tarfile.TarError) as exc:
        parser.error(str(exc))
