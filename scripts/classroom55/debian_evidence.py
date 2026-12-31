"""Bind Debian source declarations to the binary and notice in each pinned grader.

The dpkg status record supplies the package name when Source is absent, and
Version when Source omits its parenthesized version. Preserve epochs, revisions
and binary rebuild suffixes verbatim. The two *_field flags distinguish defaults
from explicit declarations. These are installed metadata, not proof of source
delivery, or a decision about redistribution.
"""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from scripts.classroom_trial import GRADERS, IMAGES
from scripts.delivery_signature.verify import _require
from scripts.grading import build_python_runtime as runtime, python_runtime_inventory as oci


_SCALARS = {"Package", "Version", "Architecture", "Status", "Source"}
_LOWER = {key.lower() for key in _SCALARS}
_SOURCE = re.compile(rf"({oci.PACKAGE.pattern})(?: \(({oci.VERSION.pattern})\))?")


def _declarations(status: bytes, cpu: str) -> dict[str, dict]:
    """Parse the single-line fields of the supported dpkg layout, preserving line numbers."""
    result = {}
    line = 1
    for block in status.decode("utf-8").rstrip("\n").split("\n\n"):
        fields = {}
        previous = None
        for item in block.split("\n"):
            if item.startswith((" ", "\t")):
                _require(previous and previous not in _SCALARS, "dpkg 단일 행 필드를 확인하세요.")
                continue
            key, sep, value = item.partition(":")
            _require(sep and re.fullmatch(r"[A-Za-z0-9-]+", key) and key not in fields,
                     "dpkg 필드가 중복되거나 누락되었습니다.")
            _require(key in _SCALARS or key.lower() not in _LOWER, "dpkg 필드 이름을 확인하세요.")
            if key in _SCALARS:
                _require(value.startswith(" ") and value[1:], "dpkg 필드 값을 확인하세요.")
            fields[key] = value.removeprefix(" ")
            previous = key
        name, version = fields.get("Package", ""), fields.get("Version", "")
        _require(oci.PACKAGE.fullmatch(name) and name not in result and oci.VERSION.fullmatch(version)
                 and fields.get("Architecture") in (cpu, "all") and fields.get("Status") == "install ok installed",
                 "dpkg 설치 패키지와 CPU를 확인하세요.")
        source = _SOURCE.fullmatch(fields.get("Source", name))
        _require(source and (not source[2] or source[2][0].isdigit()), "dpkg Source 형식을 확인하세요.")
        result[name] = dict(source=source[1], source_version=source[2] or version,
                            source_field="Source" in fields, source_version_field=source[2] is not None,
                            status_line=line)
        line += block.count("\n") + 2
    return result


def collect(data: bytes, cpu: str, grader: dict, *, status_by_cpu=None) -> list[dict]:
    """Re-read the pinned OCI layers without executing or installing the PYZ."""
    _require(isinstance(cpu, str) and cpu in GRADERS and isinstance(data, bytes) and sha256(data).hexdigest() == GRADERS[cpu]
             and isinstance(grader, dict), "채점기 파일과 CPU를 확인하세요.")
    manifest, archive = runtime.PINS[cpu]
    _require(manifest == IMAGES[cpu], "채점기 이미지 지문을 확인하세요.")
    with ZipFile(BytesIO(data)) as package:
        with TemporaryDirectory(prefix="ag-dpkg-") as work:
            path = Path(work) / "python.tar"
            path.write_bytes(package.read("python.tar"))
            python, config, layers = oci._read_oci(path, archive, manifest, cpu)
        files, aliases = oci._read_layers(layers)
        binaries, pip, vendors, missing, texts = oci._summarize(files, aliases, cpu)
        catalog = package.read("inventory.json")
        notices = {name: sha256(text).hexdigest() for name, text in texts.items()}
        _require(not missing and sorted(n for n in package.namelist() if n.startswith("notices/")) == sorted(texts)
                 and all(package.read(name) == text for name, text in texts.items()),
                 "채점기 이미지의 고지 원문을 확인하세요.")
    facts = dict(arch=cpu, os="linux", archive_sha256=archive, manifest_sha256=manifest,
                 upstream="docker.io/library/python:3.12-slim-bookworm@sha256:" + runtime.INDEX,
                 python_version=python, pip_version=pip, pip_vendored=vendors, debian_packages=binaries,
                 debian_package_count=len(binaries), notices=notices, notice_count=len(notices))
    inventory = dict(**facts, schema="autograde.python-runtime-inventory.v1", config_sha256=config,
                     layer_count=len(layers), missing_notices=[], license_review_complete=False,
                     production_approved=False)
    _require(runtime.encode(inventory) + b"\n" == catalog, "채점기 내부 패키지 목록을 확인하세요.")
    expected = dict(**facts, path=f"grader/Autograde-Python-Grader-linux-{cpu}.pyz", sha256=GRADERS[cpu],
                    size=len(data), inventory_sha256=sha256(catalog).hexdigest(), pip_vendored_count=len(vendors))
    _require(runtime.encode(grader) == runtime.encode(expected), "통합판 채점기 구성과 dpkg 기록이 다릅니다.")
    status = files[oci.STATUS]
    declared = _declarations(status, cpu)
    _require(declared.keys() == {b["name"] for b in binaries}, "dpkg 패키지 목록을 확인하세요.")
    status_sha256 = sha256(status).hexdigest()
    rows = []
    for binary in binaries:
        name = binary["name"]
        doc = oci.DOC + name
        origin = aliases.get(doc, doc) + "/copyright"
        rows.append(dict(**binary, **declared[name], status_sha256=status_sha256,
                         image_notice=origin, notice_sha256=notices[binary["notice"]]))
    if status_by_cpu is not None:
        # Share the verified bytes, not another temporary copy of the OCI image.
        _require(cpu not in status_by_cpu, "동일한 채점기 상태를 두 번 읽었습니다.")
        status_by_cpu[cpu] = status
    return rows
