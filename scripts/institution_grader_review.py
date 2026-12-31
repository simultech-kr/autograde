"""Verify one offline grading runtime and its optional, separate pip source notices.

Only the local readers are imported. The reviewed ZIPs, OCI layers and vendored
libraries are read as data, without importing any code from an installation.
"""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import delivery_graders as graders
    import delivery_pip as pip
    from delivery_wheels import _require, _unique
    from grading import pip_vendor_notices as vendor
finally:
    sys.path.pop(0)


def _runtime(data, arch):
    _require(arch in ("amd64", "arm64"), "지원하는 Linux 채점기 아키텍처를 확인하세요.")
    _require(isinstance(data, bytes) and 0 < len(data) <= graders.MAX_GRADER, "채점기 파일 크기를 확인하세요.")
    name = f"Autograde-Python-Grader-linux-{arch}.pyz"
    # The existing archive reader expects the bare filename. Rebase this one
    # member only, then verify the pinned PYZ, reconstruct the OCI inventory and
    # require a byte-for-byte match with every bundled notice.
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr(name, data)
    with ZipFile(stream) as archive:
        summary, texts = graders._inspect_image(archive, arch, vendor.GRADERS)
    inventory = json.loads(texts.pop(summary["inventory_path"]), object_pairs_hook=_unique)
    return inventory, texts


def _supplement(archive, data, arch):
    # The supplement is optional, but when supplied it must be the reviewed
    # original. Match the source evidence to the actual vendored bytes again.
    files = pip._contents(archive)
    review = json.loads(files.pop("review.json"), object_pairs_hook=_unique)
    _require(review["source_sha256"] == vendor.PIN and review["source_prefix"] == vendor.PREFIX
             and review["installed_prefix"] == vendor.VENDOR
             and review["license_review_complete"] is False and review["production_approved"] is False,
             "pip 원본 증빙을 확인하세요.")
    with TemporaryDirectory() as tmp:
        path = Path(tmp).resolve()
        (path / f"Autograde-Python-Grader-linux-{arch}.pyz").write_bytes(data)
        image = vendor._image(path, arch, review["matched_sha256"])
    _require([row for row in review["images"] if row["arch"] == arch] == [image],
             "고지 보충 자료에 기록된 채점기가 다릅니다.")
    texts, links = {}, {}
    for item in review["vendors"]:
        key = item["name"] + "==" + item["version"]
        _require(key not in links and key in vendor.NOTICES, "pip 내장 항목을 확인하세요.")
        entries = []
        links[key] = []
        for name in vendor.NOTICES[key]:
            member = "notices/" + name + ("" if name.endswith(".txt") else ".txt")
            raw = files.pop(member)
            _require(b"\0" not in raw and raw.decode().strip(), "pip 고지 원문이 비어 있습니다.")
            entries.append(dict(path=member, source=vendor.PREFIX + name, sha256=sha256(raw).hexdigest()))
            dest = pip.PREFIX + member
            texts[dest] = raw
            links[key].append(dest)
        _require(item["notices"] == entries, "pip 고지 원문의 경로나 내용이 다릅니다.")
    _require(list(links) == list(vendor.NOTICES) and len(texts) == review["notice_count"] and not files,
             "pip 내장 고지 원문 수를 확인하세요.")
    return links, texts


def collect(data: bytes, arch: str, *, vendor_archive: Path | None = None) -> tuple[list[dict], dict[str, bytes]]:
    """Return component rows and original text bytes. No approval is implied."""
    try:
        inventory, texts = _runtime(data, arch)
        prefix = f"notices/graders/{arch}/notices/"
        manifest = inventory["manifest_sha256"]
        common = sorted(path for path in texts if path.startswith(prefix + "common-licenses/"))
        rows = [
            dict(group="grader-runtime", name="docker.io/library/python", version=inventory["python_version"],
                 notices=common, evidence=manifest, note=f"Linux {arch} 채점 이미지의 Debian 공통 고지입니다."),
            dict(group="grader-python", name="CPython", version=inventory["python_version"],
                 notices=[prefix + "CPython.txt"], evidence=manifest),
            dict(group="grader-python", name="pip", version=inventory["pip_version"],
                 notices=[prefix + "pip.txt"], evidence=manifest),
        ]
        for package in inventory["debian_packages"]:
            rows.append(dict(group="grader-os", name=package["name"], version=package["version"],
                             notices=[f'notices/graders/{arch}/' + package["notice"]], evidence=manifest))

        links = {}
        if vendor_archive is not None:
            links, extra = _supplement(vendor_archive, data, arch)
            texts.update(extra)
        for package in inventory["pip_vendored"]:
            key = package["name"] + "==" + package["version"]
            rows.append(dict(group="grader-vendor", name=package["name"], version=package["version"],
                             notices=links[key] if vendor_archive is not None else [],
                             evidence=pip.PIN if vendor_archive is not None else manifest,
                             note="pip 소스에서 별도로 확인한 고지입니다. 채점기에 동봉되지 않았습니다."
                             if vendor_archive is not None else "채점기 미동봉 고지입니다. pip 소스 보충 자료를 확인하세요."))
        _require({path for row in rows for path in row["notices"]} == texts.keys(),
                 "채점기 구성요소와 원문의 연결이 일치하지 않습니다.")
        return rows, texts
    except (OSError, EOFError, KeyError, TypeError, AttributeError, IndexError, RuntimeError,
            BadZipFile, tarfile.TarError, zlib.error) as exc:
        raise ValueError("채점기 원본과 pip 고지 보충 자료를 확인하세요.") from exc
