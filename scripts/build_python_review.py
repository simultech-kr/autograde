"""Build an offline Python evaluation review from pinned release and notice artifacts.

Use Python 3.12 with -I -B. No input PYZ, wheel, JavaScript or app runs.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from delivery_graders import EVALUATION_FILES, inspect_graders
from delivery_ides import inspect_ides
from delivery_ide_sources import inspect_sources
from delivery_pip import inspect_pip
from delivery_server import inspect_server
from delivery_wheels import inspect_wheels
from delivery_catalog import render

RELEASE = "R8.9"
VERSION = "0.5.34"
PRESENTER = "Autograde-Python-Presenter-0.5.34-R8.9-Classroom.zip"
INSTITUTION = "Autograde-Institution-Evaluation-R8.9.zip"
KITS = {
    PRESENTER: "11b0fedf339328387091f770ba43ae5cb9e9725721471f014d28287df3d7be2c",
    INSTITUTION: "a714ad1f49ecaa3e1ffc3d51b31dc8473cc9d334cacc1ee752be451b66cfb840",
}
R90_PRESENTER = "Autograde-Python-Presenter-0.5.34-R9.0-Teaching.zip"
R90_INSTITUTION = "Autograde-Institution-Evaluation-R9.0.zip"
R90_INSTITUTION_SHA256 = "ed4d0f61340fc7b9fa9b13c3a9d862630dc2fd7cffb11f6b3a11637a6369b10c"
R95_PRESENTER = "Autograde-Python-Presenter-0.5.34-R9.5.zip"
R95_INSTITUTION = "Autograde-Institution-Evaluation-R9.5.zip"
R95_INSTITUTION_SHA256 = "cca53d6a9a7056b45c247068dafb02f94c55db8d8f44a11bf08837f79a6ebc6f"
RELEASES = {
    RELEASE: (PRESENTER, INSTITUTION, KITS),
    "R9.0": (R90_PRESENTER, R90_INSTITUTION, {
        R90_PRESENTER: "c03477c940dc5a13b40cb963a48f476838856caac5d7c3981b8a59adfc546de3",
        R90_INSTITUTION: R90_INSTITUTION_SHA256,
    }),
    "R9.5": (R95_PRESENTER, R95_INSTITUTION, {
        R95_PRESENTER: "63973c4a92025136348b14072f15df260693a9d524edb0282d52fe508f18c213",
        R95_INSTITUTION: R95_INSTITUTION_SHA256,
    }),
}
MAC = "Autograde IDE.app.zip"
IDE_PINS = {
    MAC: "75ac3a6066080412336e065740c8f595bb271db1cd46d605ec457031f3350d43",
    "linux-0.5.34/Autograde-IDE-0.5.34-linux-x64.tar.gz": "2925a9f34b694569d91d830ca6c6a6bb418f3c86aa375586ec93df586ad2258a",
    "autograde-vscode-0.5.34.vsix": "d09112c54de000c223d5197998d6fa7d4ab01edeefc5ad65624dc64311b6dd5f",
    "ide-notice-review.json": "188ac2a58fa7ac3304a1ad6de7b29365c34aa46fc3d9aa9ba912d09db9329962",
}
R95_IDE_PINS = {
    **IDE_PINS,
    MAC: "56ecd9c76a2c8d15bf1ba856c8bd41fb84a412e4fa35558c4739671c92341054",
    "ide-notice-review.json": "b800171310d82ee9fa9751662b15b802561b648227f475d240769ed2cc601caa",
}
TOP = "Autograde-Python-Review-" + RELEASE
MIB = 1 << 20


def _safe(name: str) -> bool:
    return 0 < len(name) <= 200 and all(
        re.fullmatch(r"[A-Za-z0-9_+-][A-Za-z0-9_ .+-]*", part) and not part.endswith((" ", "."))
        and not re.fullmatch(r"(?:AUX|CON|PRN|NUL|COM[0-9]|LPT[0-9])(?:\..*)?", part, re.I)
        for part in name.split("/")
    )


def _verified_zip(path: Path, digest: str, prefix: str, *, required=None) -> zipfile.ZipFile:
    # Read once, authenticate before opening, use only this private snapshot.
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 128 * MIB:
        raise ValueError("일반 ZIP 파일과 용량을 확인하세요.")
    with path.open("rb") as stream:
        data = stream.read(128 * MIB + 1)
    if sha256(data).hexdigest() != digest:
        raise ValueError("기준 ZIP의 SHA-256과 다릅니다.")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > 128 or sum(x.file_size for x in members) > 160 * MIB:
            raise ValueError("ZIP의 파일 수 또는 크기를 확인하세요.")
        contents = {}
        for item in members:
            path = item.filename.removeprefix(prefix)
            if (item.orig_filename != prefix + path or not _safe(path) or "/" in path
                    or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)
                    or item.flag_bits & 1 or path.casefold() in contents):
                raise ValueError("ZIP에 중복 경로 또는 지원하지 않는 파일이 있습니다.")
            contents[path.casefold()] = path
        manifest = archive.read(prefix + "SHA256SUMS").decode("ascii")
        names = sorted(x for x in contents.values() if x != "SHA256SUMS")
        sums = {name: sha256(archive.read(prefix + name)).hexdigest() for name in names}
        expected = "".join(pin + "  " + name + "\n" for name, pin in sums.items())
        if not names or expected != manifest:
            raise ValueError("ZIP 내부 파일 목록 또는 해시가 다릅니다.")
        if required is not None and not required.items() <= sums.items():
            raise ValueError("기관 설치 파일 또는 점검 도구가 선택한 버전과 다릅니다.")
    return zipfile.ZipFile(io.BytesIO(data))


def mac_signature(directory: Path, pins=IDE_PINS) -> dict:
    if sys.platform != "darwin":
        return {"deep_strict": None, "signature": "not_checked", "notarization_checked": False}
    # Reuse the Mac trial's independent private copy, member, symlink, bundle
    # and ad-hoc identity checks. This function never starts the application.
    unpack = runpy.run_path(str(HERE / "ide/check-python-mac-trial.py"))["unpack"]
    with tempfile.TemporaryDirectory() as scratch:
        unpack(directory / MAC, pins[MAC], Path(scratch).resolve(), VERSION)
    return {"deep_strict": True, "signature": "adhoc", "notarization_checked": False}


def _publish(output: Path, files: dict[str, bytes], *, release=RELEASE) -> str:
    if release not in RELEASES:
        raise ValueError("검토할 버전을 확인하세요.")
    top = "Autograde-Python-Review-" + release
    if len(files) > 5000 or sum(len(b) for b in files.values()) > 128 * MIB:
        raise ValueError("검토 자료 크기를 확인하세요.")
    keys = {k.casefold() for k in files}
    if ("sha256sums" in keys or len(keys) != len(files) or
            any(not _safe(k) or not k.endswith((".txt", ".json", ".html"))
                or (k != "index.html" and k.endswith(".html"))
                or any(part.casefold() in keys for part in _parents(k)) for k in files)):
        raise ValueError("검토 자료에 허용되지 않는 경로가 있습니다.")
    sums = "".join(sha256(files[k]).hexdigest() + "  " + k + "\n" for k in sorted(files))
    files = {**files, "SHA256SUMS": sums.encode("ascii")}
    # A hard link publishes a complete archive only if the target does not exist.
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        candidate = Path(scratch) / "review.zip"
        with zipfile.ZipFile(candidate, "x") as archive:
            for name in sorted(files):
                item = zipfile.ZipInfo(top + "/" + name)
                item.create_system = 3
                item.external_attr = (stat.S_IFREG | 0o600) << 16
                archive.writestr(item, files[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        with zipfile.ZipFile(candidate) as archive:
            for name, data in files.items():
                if archive.read(top + "/" + name) != data:
                    raise ValueError("검토 ZIP 재검사에 실패했습니다.")
        digest = sha256(candidate.read_bytes()).hexdigest()
        candidate.chmod(0o600)
        os.link(candidate, output)
        return digest


def _parents(name):
    parts = name.split("/")
    return ("/".join(parts[:i]) for i in range(1, len(parts)))


def build(presenter: Path, institution: Path, directory: Path, output: Path, *,
          release=RELEASE, pip_notices: Path | None = None, mac_rebuild: Path | None = None,
          ide_catalog: Path | None = None, ubuntu: Path | None = None) -> dict:
    if release not in RELEASES:
        raise ValueError("검토할 버전을 확인하세요.")
    presenter_name, institution_name, kits = RELEASES[release]
    if not all(re.fullmatch("[0-9a-f]{64}", pin) for pin in kits.values()):
        raise ValueError("선택한 버전의 배포본 SHA-256 검토가 완료되지 않았습니다.")
    if (release in {"R9.0", "R9.5"}) != (pip_notices is not None):
        raise ValueError("R9.0과 R9.5에서는 --pip-notices로 pip 고지 검토 ZIP을 지정하세요.")
    if any((release == "R9.5") != (p is not None) for p in (mac_rebuild, ide_catalog, ubuntu)):
        raise ValueError("R9.5에서만 --mac-rebuild, --ide-catalog, --ubuntu 세 항목을 함께 지정하세요.")
    if output.suffix != ".zip" or output.exists() or output.is_symlink() or not output.parent.is_dir():
        raise ValueError("출력은 기존 폴더 내 새 .zip 파일이어야 합니다.")
    prefix = f"Autograde-Python-{VERSION}/"
    with (_verified_zip(presenter, kits[presenter_name], prefix) as teacher,
          _verified_zip(institution, kits[institution_name], "", required=EVALUATION_FILES[release]) as school,
          zipfile.ZipFile(io.BytesIO(teacher.read(prefix + "Autograde-Python-Offline-macOS-arm64.zip"))) as offline):
        wheels, bundled = inspect_wheels(offline)
        server = inspect_server(school, offline, wheels)
        graders, runtime = inspect_graders(offline, school, release=release)
    supplement = {}
    if pip_notices is not None:
        graders["pip_source"], supplement = inspect_pip(pip_notices, graders, runtime)
    pins = R95_IDE_PINS if release == "R9.5" else IDE_PINS
    ide, notices = inspect_ides(directory, VERSION, pins, mac_rebuild=mac_rebuild)
    if release == "R9.5":
        ide["sources"], extra = inspect_sources(ide_catalog, ubuntu, ide, notices)
        notices = {**notices, **extra}
    evidence = {**bundled, **runtime, **notices, **supplement}
    if len(evidence) != len(bundled) + len(runtime) + len(notices) + len(supplement):
        raise ValueError("검토 자료가 중복되었습니다.")
    report = dict(schema="autograde.python-delivery-review.v1", release=release, kits=kits,
                  wheels=wheels, server=server, graders=graders, ide=ide,
                  mac=mac_signature(mac_rebuild or directory, pins), production_approved=False, license_review_complete=False)
    page = render(report, evidence)
    encoded = (json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    digest = _publish(output, {**evidence, "index.html": page, "review.json": encoded}, release=release)
    return dict(ok=True, release=release, evidence_files=len(evidence), sha256=digest,
                mac=report["mac"], production_approved=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", choices=tuple(RELEASES), default=RELEASE,
                        help="검토할 배포 버전 (기본값 %(default)s)")
    parser.add_argument("--presenter", type=Path, required=True)
    parser.add_argument("--institution", type=Path, required=True)
    parser.add_argument("--ide-dir", type=Path, required=True)
    parser.add_argument("--pip-notices", type=Path, help="R9.0, R9.5 필수 · Autograde-Pip-Vendor-Review.zip")
    parser.add_argument("--mac-rebuild", type=Path, help="R9.5 필수 · 새 Mac 앱 ZIP과 IDE 검토 JSON 폴더")
    parser.add_argument("--ide-catalog", type=Path, help="R9.5 필수 · Autograde-IDE-0.5.34-Review.zip")
    parser.add_argument("--ubuntu", type=Path, help="R9.5 필수 · Autograde-Ubuntu-0.5.34-R9.4.zip")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = build(args.presenter, args.institution, args.ide_dir, args.output, release=args.release,
                       pip_notices=args.pip_notices, mac_rebuild=args.mac_rebuild,
                       ide_catalog=args.ide_catalog, ubuntu=args.ubuntu)
    except (OSError, KeyError, RuntimeError, ValueError, subprocess.SubprocessError, tarfile.TarError,
            zipfile.BadZipFile) as exc:
        reason = (str(exc) if type(exc) is ValueError and not isinstance(exc, UnicodeError)
                  else "입력 파일, IDE 묶음, 서명 검사, 여유 공간을 확인하세요.")
        print(json.dumps(dict(ok=False, error=type(exc).__name__, message=reason), ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
