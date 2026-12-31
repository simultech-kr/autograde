"""Build the air-gapped Apple Silicon rehearsal payload from reviewed local inputs.

No registry, package index or Docker access during assembly. Only the pinned
Python runtime blobs and wheels authorized by the repository lock can enter it.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import tarfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
# linux/arm64 child of the same python:3.12-slim-bookworm image as fixed-stdio.
# This classroom is Python-only and needs neither APT nor a C toolchain.
BASE = "0f5b26b9518d002b6173fd61daad821fa340635ebfec5bba471013f9ca114579"
MANIFEST = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
REPO = "docker.io/library/autograde-kit-python-312-" + MANIFEST[:16]
TAG = REPO + ":offline"
PIN = REPO + "@sha256:" + MANIFEST
IMAGE = "offline/python-arm64.tar"
WHEELS = {
    "cffi": "cp312-cp312-macosx_11_0_arm64",
    "cryptography": "cp311-abi3-macosx_11_0_arm64",
    "defusedxml": "py2.py3-none-any", "dill": "py3-none-any",
    "et-xmlfile": "py3-none-any", "openpyxl": "py2.py3-none-any",
    "pycparser": "py3-none-any", "pyjevsim": "py3-none-any",
    "python-multipart": "py3-none-any",
}
# uv split the same pycparser version at 3.14. Both lock layouts still
# select one identical wheel for our CPython 3.12 build.
_PYCPARSER_BRANCHES = (
    ["python_full_version >= '3.11'"],
    ["python_full_version >= '3.14'", "python_full_version >= '3.11' and python_full_version < '3.14'"],
)


def mac_wheel_lock():
    """Select the same reviewed CPython 3.12 wheel set for assembly and inventory."""
    try:
        import tomllib
    except ImportError as exc:
        raise ValueError("오프라인 키트 빌드에는 Python 3.12를 사용하세요.") from exc
    packages = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    result = {}
    for name, suffix in WHEELS.items():
        candidates = []
        for package in packages:
            if package["name"] != name:
                continue
            markers = package.get("resolution-markers", [])
            if name == "pycparser" and markers == ["python_full_version < '3.11'"]:
                continue
            if markers != [] and (name != "pycparser" or markers not in _PYCPARSER_BRANCHES):
                raise ValueError(f"uv.lock의 Python 3.12 환경 조건을 확인하세요. {name}")
            candidates.append(package)
        if len(candidates) != 1:
            raise ValueError(f"uv.lock에서 Python 3.12용 {name} 버전을 확인하세요.")
        package, = candidates
        filename = f"{name.replace('-', '_')}-{package['version']}-{suffix}.whl"
        matches = [item for item in package["wheels"]
                   if Path(urlsplit(item["url"]).path).name == filename and item["url"].endswith("/" + filename)]
        if len(matches) != 1:
            raise ValueError(f"uv.lock에서 macOS용 {name} 패키지를 확인하세요.")
        item, = matches
        result[filename] = item["size"], item["hash"]
    return result


def wheel_files(root):
    result = {}
    for filename, (size, digest) in mac_wheel_lock().items():
        path = root / filename
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            raise ValueError(f"원본 wheel을 확인하세요. {filename}")
        data = path.read_bytes()
        if "sha256:" + hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"uv.lock과 SHA-256이 다릅니다. {filename}")
        result["offline/" + filename] = data
    return result


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def runtime_archive(path):
    """Rebuild a minimal single-image archive. Do not import names or tags from the input."""
    dockerfile = (ROOT / "runtime/fixed-stdio/Dockerfile").read_text()
    if not dockerfile.startswith(f"FROM python:3.12-slim-bookworm@sha256:{BASE}\n"):
        raise ValueError("채점 이미지가 변경되어 오프라인 Python 이미지를 다시 검토해야 합니다.")
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 150 * 1024 * 1024:
        raise ValueError("단일 Linux arm64 Python 이미지 파일을 확인하세요.")
    with tarfile.open(path, "r:") as archive:
        blobs = {}

        def read_blob(digest, size=None):
            name = "blobs/sha256/" + digest
            try:
                member = archive.getmember(name)
            except KeyError:
                raise ValueError("지정된 Python 3.12 arm64 이미지가 없습니다.") from None
            if not member.isreg() or (member.size > 16384 if size is None else member.size != size):
                raise ValueError("채점 이미지 구성 파일의 형식 또는 크기가 다릅니다.")
            data = archive.extractfile(member).read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("채점 이미지의 SHA-256이 다릅니다.")
            blobs[name] = data
            return data

        manifest_data = read_blob(MANIFEST)
        manifest = json.loads(manifest_data)
        for item in (manifest["config"], *manifest["layers"]):
            read_blob(item["digest"].removeprefix("sha256:"), item["size"])
    descriptor = {"mediaType": manifest["mediaType"], "digest": "sha256:" + MANIFEST,
                  "size": len(manifest_data), "platform": {"architecture": "arm64", "os": "linux", "variant": "v8"},
                  "annotations": {"io.containerd.image.name": TAG, "org.opencontainers.image.ref.name": "offline"}}
    members = {
        **blobs,
        "oci-layout": _json({"imageLayoutVersion": "1.0.0"}),
        "index.json": _json({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json",
                             "manifests": [descriptor]}),
        "manifest.json": _json([{"Config": "blobs/" + manifest["config"]["digest"].replace(":", "/"),
                                 "RepoTags": [TAG],
                                 "Layers": ["blobs/" + layer["digest"].replace(":", "/")
                                            for layer in manifest["layers"]]}]),
    }
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, data in sorted(members.items()):
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            entry.mode = 0o644
            archive.addfile(entry, io.BytesIO(data))
    return result.getvalue()


def payload(root):
    wheels = wheel_files(root / "wheels")
    data = {**wheels, IMAGE: runtime_archive(root / "image-arm64.tar")}
    # The installer knows the exact filenames and hashes before opening the
    # external manifest. Incomplete delivery must never fall back to a network build.
    hashes = {name: hashlib.sha256(content).hexdigest() for name, content in data.items()}
    config = {"wheels": sorted(wheels), "image": IMAGE, "tag": TAG, "pin": PIN, "hashes": hashes}
    return data, _json(config)
