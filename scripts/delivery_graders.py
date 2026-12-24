"""Check the shipped Python grader images as data, without starting Docker or a PYZ."""
from __future__ import annotations

from hashlib import sha256
import io
from pathlib import Path
import posixpath
import runpy
import shutil
import stat
import tempfile
import zipfile
import zlib


HERE = Path(__file__).resolve().parent
# Only execute the local build tools. None of the input archives are import paths.
EVALUATION_FILES = runpy.run_path(str(HERE / "build_python_evaluation.py"))["REVIEWED_FILES"]
GRADERS = EVALUATION_FILES["R8.9"]
BUILDER = runpy.run_path(str(HERE / "grading/build_python_runtime.py"))
inventory = runpy.run_path(str(HERE / "grading/python_runtime_inventory.py"))["inventory"]
PRESENTER_IMAGE = "server/offline/python-arm64.tar"
MAX_GRADER = 64 << 20


def _entry(archive: zipfile.ZipFile, name: str) -> zipfile.ZipInfo:
    matches = [item for item in archive.infolist()
               if posixpath.normpath(item.filename.replace("\\", "/")).lstrip("/").casefold() == name.casefold()]
    if len(matches) != 1 or matches[0].orig_filename != name:
        raise ValueError(f"Missing or ambiguous grader component {name}")
    item = matches[0]
    if (item.flag_bits & 1 or item.is_dir() or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)
            or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            or not 0 < item.file_size <= MAX_GRADER or not 0 < item.compress_size <= MAX_GRADER):
        raise ValueError(f"Unsupported grader component {name}")
    return item


def _inspect_image(archive: zipfile.ZipFile, arch: str, pins: dict) -> tuple[dict, dict[str, bytes]]:
    name = f"Autograde-Python-Grader-linux-{arch}.pyz"
    raw = archive.read(_entry(archive, name))
    digest = sha256(raw).hexdigest()
    # This also pins the launcher and the README, neither of which is redistributed here.
    if digest != pins[name]:
        raise ValueError(f"Unreviewed {arch} grader PYZ")
    manifest_pin, archive_pin = BUILDER["PINS"][arch]
    with zipfile.ZipFile(io.BytesIO(raw)) as grader:
        # Reconstruct the inventory from the actual pinned OCI layers. Never trust
        # a notice digest, filename or architecture declared by the PYZ itself.
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "python.tar"
            with grader.open(_entry(grader, "python.tar")) as source, image.open("xb") as output:
                shutil.copyfileobj(source, output, 1 << 20)
            report, notices = inventory(image, archive_sha256=archive_pin, manifest_sha256=manifest_pin, arch=arch)
        report["upstream"] = "docker.io/library/python:3.12-slim-bookworm@sha256:" + BUILDER["INDEX"]
        expected = {"inventory.json", "__main__.py", "README.md", "python.tar", *notices}
        if (report["missing_notices"] or len(grader.infolist()) != len(expected)
                or set(grader.namelist()) != expected):
            raise ValueError(f"Unexpected {arch} grader file or incomplete notice set")
        catalog = grader.read(_entry(grader, "inventory.json"))
        if catalog != BUILDER["encode"](report) + b"\n":
            raise ValueError(f"Inconsistent {arch} grader inventory")
        for path, original in notices.items():
            if grader.read(_entry(grader, path)) != original:
                raise ValueError(f"Changed {arch} grader notice {path}")

    # Preserve the inventory's relative paths, including notices/debian/*.txt.
    prefix = f"notices/graders/{arch}/"
    files = {prefix + path: content for path, content in notices.items()}
    summary = {key: report[key] for key in (
        "arch", "os", "python_version", "pip_version", "archive_sha256", "manifest_sha256",
        "debian_package_count", "notice_count", "missing_notices",
    )}
    summary.update(path=name, sha256=digest, pip_vendored_count=len(report["pip_vendored"]),
                   inventory_path=prefix + "inventory.json", notices=sorted(files))
    files[summary["inventory_path"]] = catalog
    return summary, files


def inspect_graders(offline: zipfile.ZipFile, institution: zipfile.ZipFile, *, release="R8.9") -> tuple[dict, dict[str, bytes]]:
    """Verify the presenter image and both institutional graders, then return only notices and inventories.

    Missing notice counts are scoped to Debian. The inventory records names and
    versions for pip's vendored packages, not individual notices for them.
    """
    if release not in ("R8.9", "R9.0", "R9.5"):
        raise ValueError("Unsupported grader release")
    try:
        with offline.open(_entry(offline, PRESENTER_IMAGE)) as stream:
            presenter = sha256()
            while block := stream.read(1 << 20):
                presenter.update(block)
        images, files = [], {}
        for arch in ("arm64", "amd64"):
            summary, contents = _inspect_image(institution, arch, EVALUATION_FILES[release])
            if arch == "arm64" and summary["archive_sha256"] != presenter.hexdigest():
                raise ValueError("Presenter image does not match the arm64 grader")
            images.append(summary)
            files.update(contents)
    except (EOFError, zipfile.BadZipFile, zlib.error, RuntimeError) as exc:
        raise ValueError("Invalid Python grader archive") from exc
    return {"images": images, "presenter_matches_arm64": True, "presenter_path": PRESENTER_IMAGE}, files
