"""Build an offline review supplement for the pip code in the two pinned graders.

Explicit acquisition example (omit --fetch for repeatable offline builds):
  python3.12 -IB scripts/grading/pip_vendor_notices.py --graders PATH/verified \
      --cache PATH/cache --fetch --output PATH/pip-vendor-review.zip

No package installation, sdist builds, grader executions or Docker access.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
import io
import json
import os
from pathlib import Path
import runpy
import ssl
import stat
import sys
import tarfile
import tempfile
import tomllib
import zipfile


HERE = Path(__file__).resolve().parent
# Execute repository code only. No sys.path additions for the PYZs or PyPI files.
OCI = runpy.run_path(str(HERE / "python_runtime_inventory.py"))
IMAGES = runpy.run_path(str(HERE / "build_python_runtime.py"))["PINS"]
GRADERS = runpy.run_path(str(HERE.parent / "build_python_evaluation.py"))["REVIEWED_FILES"]["R9.0"]
MIB = 1 << 20
SOURCE = "pip-25.0.1.tar.gz"
HOST = "files.pythonhosted.org"
URL_PATH = "/packages/70/53/b309b4a497b09655cb7e07088966881a57d082f48ac3cb54ea729fd2c6cf/" + SOURCE
PIN = "88f96547ea48b940a3a385494e181e29fb8637898f88d88737c5049780f196ea"
PREFIX = "pip-25.0.1/src/pip/_vendor/"
VENDOR = OCI["SITE"] + "pip/_vendor/"
# Ordered exactly as declared in vendor.txt. Never scan arbitrary files for
# "license" (e.g. packaging/licenses/_spdx.py is executable Python).
NOTICES = {
    "CacheControl==0.14.1": ("cachecontrol/LICENSE.txt",),
    "distlib==0.3.9": ("distlib/LICENSE.txt",),
    "distro==1.9.0": ("distro/LICENSE",),
    "msgpack==1.1.0": ("msgpack/COPYING",),
    "packaging==24.2": ("packaging/LICENSE", "packaging/LICENSE.APACHE", "packaging/LICENSE.BSD"),
    "platformdirs==4.3.6": ("platformdirs/LICENSE",),
    "pyproject-hooks==1.2.0": ("pyproject_hooks/LICENSE",),
    "requests==2.32.3": ("requests/LICENSE",),
    "certifi==2024.8.30": ("certifi/LICENSE",),
    "idna==3.10": ("idna/LICENSE.md",),
    "urllib3==1.26.20": ("urllib3/LICENSE.txt",),
    "rich==13.9.4": ("rich/LICENSE",),
    "pygments==2.18.0": ("pygments/LICENSE",),
    "typing_extensions==4.12.2": ("typing_extensions.LICENSE",),
    "resolvelib==1.0.1": ("resolvelib/LICENSE",),
    "setuptools==70.3.0": ("pkg_resources/LICENSE",),
    "tomli==2.2.1": ("tomli/LICENSE", "tomli/LICENSE-HEADER"),
    "truststore==0.10.0": ("truststore/LICENSE",),
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _hash(data):
    return sha256(data).hexdigest()


def _write_new(path, data):
    _require(path.resolve() == path.absolute(), "Use a direct output path")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / "artifact"
        staged.write_bytes(data)
        staged.chmod(0o600)
        os.link(staged, path)  # No replacement of an existing or concurrently created file.


def _read(path, pin, limit):
    _require(path.resolve(strict=True) == path.absolute() and path.is_file() and
             0 < path.stat().st_size <= limit, "Invalid file or symlink")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    _require(len(data) <= limit and _hash(data) == pin, "SHA-256 mismatch: " + path.name)
    return data


def _download():
    context = ssl.create_default_context()
    if sys.platform == "darwin" and not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    conn = HTTPSConnection(HOST, timeout=30, context=context)
    try:
        conn.request("GET", URL_PATH)
        response = conn.getresponse()
        _require(response.status == 200, "PyPI download failed or redirected")
        return response.read(4 * MIB + 1)
    finally:
        conn.close()


def _cached(cache, fetch):
    path = cache / SOURCE
    if not os.path.lexists(path):
        _require(fetch, "No cached pip-25.0.1.tar.gz. Supply the pinned file or explicitly pass --fetch.")
        data = _download()
        _require(len(data) <= 4 * MIB and _hash(data) == PIN, "PyPI sdist SHA-256 mismatch")
        _write_new(path, data)
    return _read(path, PIN, 4 * MIB)


def _source(data):
    """Parse only verified source bytes. No setup hooks or member paths touch disk."""
    _require(_hash(data) == PIN, "Unreviewed sdist")
    vendor, seen = {}, set()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for entry in archive:
            name = entry.name
            _require((entry.isfile() or entry.isdir()) and entry.sparse is None and name not in seen
                     and "\\" not in name and not set(name.split("/")) & {"", ".", ".."}
                     and 0 <= entry.size <= 4 * MIB and len(seen) < 2000, "Unexpected sdist entry")
            seen.add(name)
            if name.startswith(PREFIX) and entry.isfile():
                vendor[name.removeprefix(PREFIX)] = archive.extractfile(entry).read()
        config = tomllib.loads(archive.extractfile("pip-25.0.1/pyproject.toml").read().decode())
        _require(config["tool"]["vendoring"]["license"]["directories"]["setuptools"] == "pkg_resources",
                 "Unexpected setuptools mapping")
    declared = [s.strip() for s in vendor["vendor.txt"].decode().splitlines() if s.strip()]
    _require(declared == list(NOTICES), "Different pip vendor declaration")
    notices = {}
    for names in NOTICES.values():
        for name in names:
            text = vendor.pop(name, b"")
            _require(0 < len(text) <= MIB and b"\0" not in text and text.decode().strip(),
                     "Missing or invalid notice: " + name)
            notices[name] = text
    del vendor["README.rst"]
    return {name: _hash(value) for name, value in vendor.items()}, notices


def _image(graders, arch, expected):
    filename = f"Autograde-Python-Grader-linux-{arch}.pyz"
    raw = _read(graders / filename, GRADERS[filename], 64 * MIB)
    manifest, image_sha = IMAGES[arch]
    with zipfile.ZipFile(io.BytesIO(raw)) as pyz, tempfile.TemporaryDirectory() as work:
        inventory = json.loads(pyz.read("inventory.json"))
        _require(inventory["pip_version"] == "25.0.1" and inventory["arch"] == arch and
                 [p["name"] + "==" + p["version"] for p in inventory["pip_vendored"]] == list(NOTICES),
                 "Unexpected grader inventory")
        image = Path(work) / "image.tar"
        image.write_bytes(pyz.read("python.tar"))
        _, _, layers = OCI["_read_oci"](image, image_sha, manifest, arch)
    files = {}
    remaining = OCI["MAX_TOTAL"]
    for layer, diff in layers:
        with tempfile.TemporaryFile() as stream:
            remaining -= OCI["_inflate"](layer, diff, stream, min(remaining, OCI["MAX_LAYER"]))
            stream.seek(0)
            with tarfile.open(fileobj=stream, mode="r:") as archive:
                for item in OCI["_members"](archive, 20000):
                    if not item.name.startswith(VENDOR) or item.isdir():
                        continue
                    name = item.name.removeprefix(VENDOR)
                    _require(item.isfile() and name not in files, "Unsupported vendor overlay")
                    files[name] = sha256(archive.extractfile(item).read()).hexdigest()
    _require(files == expected, "Installed vendor files differ from pinned pip source: " + arch)
    return dict(arch=arch, grader=filename, grader_sha256=GRADERS[filename],
                archive_sha256=image_sha, manifest_sha256=manifest, matched_files=len(files))


def _zip(files):
    files = dict(files)
    files["SHA256SUMS"] = "".join(f"{_hash(files[k])}  {k}\n" for k in sorted(files)).encode()
    contents = io.BytesIO()
    with zipfile.ZipFile(contents, "w") as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(info, files[name])
    return contents.getvalue()


def build(graders, cache, output, *, fetch=False):
    _require(output.suffix == ".zip" and not os.path.lexists(output), "Choose a new ZIP path")
    _require(not any(p.resolve().is_relative_to(graders.resolve()) for p in (cache, output)),
             "Keep the cache and review ZIP outside the grader delivery directory")
    expected, texts = _source(_cached(cache, fetch))
    images = [_image(graders, arch, expected) for arch in ("arm64", "amd64")]
    rows, files, packages = [], {}, []
    for label, names in NOTICES.items():
        items = []
        for name in names:
            dest = "notices/" + name + ("" if name.endswith(".txt") else ".txt")
            files[dest] = texts[name]
            items.append(dict(source=PREFIX + name, path=dest, sha256=_hash(texts[name])))
        project, version = label.split("==")
        packages.append(dict(name=project, version=version, notices=items))
        links = " · ".join(f"[{Path(item['source']).name}]({item['path']})" for item in items)
        rows.append(f"| {project} | {version} | {links} |")
    report = dict(schema="autograde.pip-vendor-evidence.v1", production_approved=False,
                  license_review_complete=False, source_url="https://" + HOST + URL_PATH, source_sha256=PIN,
                  images=images, vendors=packages, source_prefix=PREFIX, installed_prefix=VENDOR,
                  matched_sha256=dict(sorted(expected.items())), notice_count=len(texts))
    files["review.json"] = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    files["README.md"] = f"""# Python 채점기 내장 라이브러리 고지 검토

현재 Linux arm64와 amd64의 pip 25.0.1에서 _vendor 파일 {len(expected)}개씩을 원본 소스 배포본과 바이트 단위로 대조했습니다.
vendor.txt에 선언한 {len(packages)}개 패키지에 해당하는 고지 {len(texts)}개는 pip 소스 배포본에서 가져왔습니다.
두 채점기에는 이 고지와 README.rst가 들어 있지 않습니다. 원문은 바이트를 유지하고 텍스트 파일로 저장했습니다.

| 구성요소 | 버전 | pip 소스의 고지 |
| --- | --- | --- |
{chr(10).join(rows)}

## 검토 범위

pip는 내장 과정에서 일부 모듈을 수정하거나 제외합니다. 비교 기준은 pip 소스 배포본의 내장 사본입니다.
setuptools는 해당 배포본의 pyproject.toml에 따라 pkg_resources의 고지와 연결했습니다.
패키지별 원본과의 차이, 고지 적용 범위, 수정 및 배포 조건은 담당자가 별도로 검토해야 합니다.
이 ZIP은 검토 자료이며 재배포 또는 출시를 승인하지 않습니다. 채점기 자체는 변경하지 않았습니다.

[근거 목록](review.json)에 원본 URL, 설치 경로, 이미지와 파일별 SHA-256을 기록했습니다.
[내부 파일 대조 목록](SHA256SUMS)은 ZIP을 푼 뒤 사용하세요.
""".encode()
    data = _zip(files)
    _write_new(output, data)
    return dict(sha256=_hash(data), vendors=len(packages), notices=len(texts), matched_per_image=len(expected))


def main():
    parser = argparse.ArgumentParser(description="Python 채점기 두 종류의 pip 내장 고지 검토 ZIP 생성")
    parser.add_argument("--graders", required=True, type=Path, help="배포용 arm64 및 amd64 PYZ가 있는 폴더")
    parser.add_argument("--cache", required=True, type=Path, help="검사할 pip 소스 배포본 폴더")
    parser.add_argument("--fetch", action="store_true", help="캐시에 없는 경우에만 고정된 PyPI 파일 받기")
    parser.add_argument("--output", required=True, type=Path, help="새 검토 ZIP 경로")
    args = parser.parse_args()
    try:
        result = build(args.graders, args.cache, args.output, fetch=args.fetch)
    except (ValueError, OSError, HTTPException, KeyError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
