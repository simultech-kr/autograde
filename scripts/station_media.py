"""Build-time, offline inputs for the Ubuntu R10.49.54 classroom rehearsal.

No previous application, field runner or package cache is delivered. Only the
pinned grader and QA wheels are copied. Nothing from those archives is executed.
"""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from scripts import check_portal_classroom as station, delivery_wheels
from scripts.delivery_signature.verify import _require
from scripts.grading import build_python_runtime as runtime, python_runtime_inventory
from scripts.qa_files import _cli_path, _read


# SHA256SUMS of exactly grader.pyz and the 25 wheels for a single CPU.
# Computed from the reviewed field ZIP independently of the new kit manifest.
MEDIA_PINS = {
    "amd64": "08c189af046b2c7dee54161b74c266b6ac3332b77d55e1d2ea7881f37bfbce67",
    "arm64": "abb43de6abe2bde152a598ecdbc720667388c9d5c6730848cea88788c37a4d70",
}


def digest(files: dict[str, bytes]) -> str:
    lines = (f"{sha256(files[name]).hexdigest()}  {name}\n" for name in sorted(files))
    return sha256("".join(lines).encode("utf-8")).hexdigest()


def _check(files, cpu):
    _require(cpu in MEDIA_PINS and len(files) == 26 and "grader.pyz" in files
             and all(isinstance(data, bytes) and data for data in files.values())
             and digest(files) == MEDIA_PINS[cpu]
             and sha256(files["grader.pyz"]).hexdigest() == station.GRADERS[cpu],
             "선택한 CPU의 채점 도구와 QA wheel 25개를 확인하세요.")


def material(media: Path, cpu: str) -> dict[str, bytes]:
    """Reuse the station's independently verified archive selection, without an installer."""
    _require(cpu in MEDIA_PINS, "시험 서버용 CPU를 확인하세요.")
    field = _cli_path(media) / station.FIELD / (station.FIELD + ".zip")
    with TemporaryDirectory(prefix="ag-qa-") as tmp:
        stage = Path(tmp).resolve(strict=True) / "qa"
        try:
            # Both input-directory guards protect the same source at this build step.
            count = station.prepare_qa(field, stage, field, cpu)
        except station.Stop as exc:
            raise ValueError(station.GUIDANCE[str(exc)]) from exc
        _require(count == 25, "QA wheel 목록을 확인하세요.")
        files = {"grader.pyz": _read(stage / f"Autograde-Python-Grader-linux-{cpu}.pyz", 64 << 20)}
        for path in (stage / "wheels").iterdir():
            files["wheels/" + path.name] = _read(path, 32 << 20)
        _check(files, cpu)
        return files


def _file(name, data):
    return dict(path=name, size=len(data), sha256=sha256(data).hexdigest())


def _wheel(name, data):
    """Use the distribution reader but keep original, wheel-relative notice paths."""
    match = delivery_wheels.WHEEL.fullmatch("server/offline/" + name.removeprefix("wheels/"))
    _require(name.startswith("wheels/") and match, "QA wheel 파일명을 확인하세요.")
    prefix = f"{match[2]}-{match[3]}.dist-info/"
    with ZipFile(BytesIO(data)) as package:
        texts = {}
        info = delivery_wheels._inspect(package, match, texts)
        paths = sorted(p for p in package.namelist() if not p.endswith("/") and p.startswith(prefix)
                       and (p.startswith(prefix + "licenses/") or delivery_wheels.NOTICE.fullmatch(p[len(prefix):])))
        _require(not info["first_party"] and paths and len(paths) == len(info["notices"]),
                 "QA wheel의 고지 파일을 확인하세요.")
        notices = {path: sha256(texts[key]).hexdigest()
                   for path, key in zip(paths, info["notices"], strict=True)}
    return dict(**_file(name, data), name=info["name"], version=info["version"],
                declared=info["declared"], notices=notices)


def _grader(data, cpu):
    """Rebuild the published inventory from the pinned OCI image, never Docker."""
    manifest_pin, archive_pin = runtime.PINS[cpu]
    with ZipFile(BytesIO(data)) as package:
        with TemporaryDirectory(prefix="ag-grader-") as temp:
            path = Path(temp) / "python.tar"
            path.write_bytes(package.read("python.tar"))
            report, notices = python_runtime_inventory.inventory(
                path, archive_sha256=archive_pin, manifest_sha256=manifest_pin, arch=cpu)
        report["upstream"] = "docker.io/library/python:3.12-slim-bookworm@sha256:" + runtime.INDEX
        catalog = package.read("inventory.json")
        _require(manifest_pin == station.IMAGES[cpu] and not report["missing_notices"]
                 and catalog == runtime.encode(report) + b"\n"
                 and {p for p in package.namelist() if p.startswith("notices/")} == notices.keys()
                 and all(package.read(p) == text for p, text in notices.items()),
                 "채점 이미지의 구성 명세와 고지 원본을 확인하세요.")
    summary = {k: report[k] for k in ("arch", "os", "python_version", "pip_version", "archive_sha256",
                                     "manifest_sha256", "upstream", "debian_package_count", "notice_count", "notices")}
    return dict(**_file("grader.pyz", data), **summary, inventory_sha256=sha256(catalog).hexdigest(),
                pip_vendored_count=len(report["pip_vendored"]))


def describe(files: dict[str, bytes], cpu: str) -> dict:
    """Describe only the QA subset. A reproduction of notices is not an approval."""
    _check(files, cpu)
    wheels = [_wheel(name, files[name]) for name in sorted(files) if name != "grader.pyz"]
    origins = {
        "field": {"path": station.FIELD + ".zip", "sha256": station.FIELD_PIN},
        "grader": {"path": f"{station.FIELD}/{cpu}/{station.FIELD}-{cpu}.zip",
                   "sha256": station.FIELD_KITS[cpu]},
        "wheels": {"path": f"{station.FIELD}/offline/google/ubuntu-{cpu}.zip", "sha256": station.QA_DEPS[cpu]},
    }
    return dict(schema="autograde.station-media.v1", release=station.release.VERSION, cpu=cpu,
                qa_sha256=MEDIA_PINS[cpu], size=sum(map(len, files.values())), origins=origins, wheels=wheels,
                grader=_grader(files["grader.pyz"], cpu), internal_only=True, full_sbom=False,
                license_review_complete=False, redistribution_approved=False, production_approved=False)
