"""Inspect the reviewed x86-64 grader as data and bind notices to its OCI layers."""
from __future__ import annotations

from hashlib import sha256
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import zipfile
import zlib

if __package__:
    from . import delivery_wheels as wheels
    from .grading import build_python_runtime, pip_vendor_notices as vendor
    from .installation_review import kit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import delivery_wheels as wheels
        from grading import build_python_runtime, pip_vendor_notices as vendor
        from installation_review import kit
    finally:
        sys.path.pop(0)

ARCH = "amd64"
GRADER = f"Autograde-Python-Grader-linux-{ARCH}.pyz"
PIN = vendor.GRADERS[GRADER]
MANIFEST, IMAGE = vendor.IMAGES[ARCH]
UPSTREAM = "docker.io/library/python:3.12-slim-bookworm@sha256:" + build_python_runtime.INDEX
PIP_REVIEW = "Autograde-Pip-Vendor-Review.zip"
PIP_PIN = "932fde6820648d3f8c866b2c845e19d27bb356ffe15460730a1e8f341eefa684"
_require = wheels._require


def _pinned(path, pin, maximum):
    data = kit._read(path, maximum)
    _require(sha256(data).hexdigest() == pin, "검토한 채점기 또는 pip 고지 자료와 SHA-256이 다릅니다.")
    return data


def _row(group, name, version, location, label, status, notices):
    return dict(group=group, name=name, version=version, location=location, license=label,
                status=status, notices=notices, path=GRADER + "!/python.tar", sha256=IMAGE,
                attention=[], note="")


def _runtime(raw, work):
    # The OCI reader walks a bounded set of members. Nothing in the PYZ is
    # executed or extracted by name, and no Docker service is contacted.
    image = work / "image.tar"
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = wheels._members(archive)
        image.write_bytes(wheels._read(archive, members["python.tar"], 64 << 20))
        guide = wheels._read(archive, members["README.md"], 1 << 20)
        declared = kit._json(wheels._read(archive, members["inventory.json"], 2 << 20))
        facts, texts = vendor.OCI["inventory"](image, archive_sha256=IMAGE,
                                                manifest_sha256=MANIFEST, arch=ARCH)
        _require(declared == dict(facts, upstream=UPSTREAM) and not facts["missing_notices"]
                 and facts["python_version"] == "3.12.14" and facts["pip_version"] == "25.0.1"
                 and len(texts) == 124 and len(facts["debian_packages"]) == 105,
                 "x86-64 채점 이미지와 구성 명세가 일치하지 않습니다.")
        expected = {"README.md", "__main__.py", "inventory.json", "python.tar", *texts}
        _require(set(members) == expected and len(members) == len(archive.infolist())
                 and all(wheels._read(archive, members[n], 1 << 20) == t for n, t in texts.items()),
                 "채점기와 동봉된 고지 원문이 다릅니다.")

    packages = {item["notice"]: item for item in facts["debian_packages"]}
    _require(len(packages) == 105 and packages.keys() <= texts.keys(), "Debian 고지 목록을 확인하세요.")
    prefix = "notices/graders/amd64/"
    rows = []
    for location in sorted(texts):
        package = packages.get(location)
        if package:
            name, version, label = package["name"], package["version"], "Debian 패키지"
        else:
            name = Path(location).stem
            version = {"pip": facts["pip_version"], "CPython": facts["python_version"]}.get(name, "")
            label = "Debian 공통 원문" if "/common-licenses/" in location else "실행 환경"
        rows.append(_row("격리 채점기", name, version, location, label, "동봉", [prefix + location]))
    return guide, facts, rows, {prefix + name: text for name, text in texts.items()}


def _pip(raw, work, facts):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = wheels._members(archive)
        _require(len(members) == len(archive.infolist()) == 24
                 and sum(m.file_size for m in members.values()) <= 1 << 20, "pip 소스 자료 구성을 확인하세요.")
        files = {k: wheels._read(archive, m, 1 << 20) for k, m in members.items()}
    review = kit._json(files.pop("review.json"))
    del files["README.md"], files["SHA256SUMS"]
    _require(review["schema"] == "autograde.pip-vendor-evidence.v1"
             and review["production_approved"] is review["license_review_complete"] is False
             and review["source_url"] == "https://" + vendor.HOST + vendor.URL_PATH
             and review["source_sha256"] == vendor.PIN and review["installed_prefix"] == vendor.VENDOR
             and review["source_prefix"] == vendor.PREFIX and len(review["matched_sha256"]) == 280,
             "검토한 pip 소스와 대상 경로를 확인하세요.")
    # Recompute *every* vendored file hash from the exact grader being delivered.
    # A matching pip version or the other image's entry is insufficient.
    observed = vendor._image(work, ARCH, review["matched_sha256"])
    _require([item for item in review["images"] if item["arch"] == ARCH] == [observed],
             "pip 소스 대조 기록이 x86-64 채점기와 다릅니다.")
    prefix = "notices/pip-source/"
    rows, vendors, declared = [], [], []
    for key, originals in vendor.NOTICES.items():
        name, version = key.split("==")
        declared.append(dict(name=name, version=version))
        links = []
        for original in originals:
            path = "notices/" + original + ("" if original.endswith(".txt") else ".txt")
            text = files[path]
            _require(b"\0" not in text and text.decode().strip(), "잘못된 pip 고지 원문입니다.")
            links.append(dict(path=path, source=vendor.PREFIX + original, sha256=sha256(text).hexdigest()))
        vendors.append(dict(name=name, version=version, notices=links))
        rows.append(_row("pip 내장", name, version, "pip/_vendor/vendor.txt", "pip " + facts["pip_version"],
                         "소스 원문", [prefix + n["path"] for n in links]))
    _require(len(rows) == 18 and declared == facts["pip_vendored"] and review["vendors"] == vendors
             and len(files) == review["notice_count"] == 21, "pip의 내장 라이브러리와 고지 목록이 다릅니다.")
    return rows, {prefix + name: text for name, text in files.items()}


def reviewed_grader(path: Path, pip_review: Path | None = None) -> tuple[dict, list[dict], dict]:
    """Return the pinned PYZ and guide, component rows, and referenced original texts."""
    try:
        path = kit.regular_path(path)
        _require(path.name == GRADER, "Linux x86-64용 채점기 파일을 선택하세요.")
        if pip_review is None:
            pip_review = path.parent.parent / "institution-r9.0" / PIP_REVIEW
        raw = _pinned(path, PIN, 64 << 20)
        pip = _pinned(pip_review, PIP_PIN, 1 << 20)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            guide, facts, rows, texts = _runtime(raw, work)
            # Use the pinned snapshot even if the input file changes mid-review.
            (work / GRADER).write_bytes(raw)
            additions, files = _pip(pip, work, facts)
        return {GRADER: raw, "GRADER.md": guide}, rows + additions, {**texts, **files}
    except (KeyError, IndexError, OSError, TypeError, AttributeError, zipfile.BadZipFile, tarfile.TarError,
            EOFError, zlib.error) as exc:
        raise ValueError("x86-64 채점기와 pip 고지 원본을 확인하세요.") from exc
