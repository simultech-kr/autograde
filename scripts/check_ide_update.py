"""Reproduce the original .61 updater independently of the full installation ZIPs."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_operations_update import PORTAL_61, _cli_path
from scripts.classroom_maintenance import checked
from scripts.maintenance import qa_run
from scripts.portal_update import ide_release as current


def _archives(folder, release):
    path = folder / Path(release.UPDATE).stem / release.UPDATE
    raw = checked(path, release.DELIVERIES[release.UPDATE], 24 << 20)
    with ZipFile(BytesIO(raw)) as bundle:
        for edition, pin in release.ARCHIVES.items():
            data = bundle.read(f"server/{edition}.tar.gz")
            if sha256(data).hexdigest() != pin:
                raise ValueError("갱신 파일 안의 서버 지문이 다릅니다.")
            yield edition, data


def _read(data, entry):
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        return archive.extractfile("Autograde-Institution-Python/" + entry).read()


def reproduce(media, work, *, from_source, updater=PORTAL_61, update_media=None):
    current = updater.release
    prior = {}
    for ed, data in _archives(media, current.previous):
        prior[ed] = json.loads(_read(data, "RELEASE.json"))
        if from_source and ed == "standard":
            from scripts import build_python_institution as kit
            lab = work / "lab.zip"
            lab.write_bytes(_read(data, "source/" + kit.deploy.PYTHON_LAB))
            if kit.sha(lab) != kit.deploy.PYTHON_LAB_SHA256:
                raise ValueError("기준판의 Python 실습 패키지를 확인하세요.")

    receipts = {}
    for ed, data in _archives(update_media or media, current):
        path = work / f"Autograde-Operations-{ed}-trial.tar.gz"
        if from_source:
            kit.build(path, trial=True, python_lab=lab, with_google=ed == "google")
            if checked(path, current.ARCHIVES[ed], 16 << 20) != data:
                raise ValueError("현재 소스로 만든 서버와 내부 시험본이 다릅니다.")
        else:
            path.write_bytes(data)
        release = json.loads(_read(data, "RELEASE.json"))
        manifest = _read(data, "source/.autograde-source-manifest.json")
        normalized = json.dumps(json.loads(manifest), sort_keys=True).encode()
        if (release["requirements_sha256"] != prior[ed]["requirements_sha256"]
                or release["wheel_sha256"] != current.WHEEL
                or release["manifest_sha256"] != current.ARCHIVE_MANIFESTS[ed]
                or sha256(manifest).hexdigest() != current.ARCHIVE_MANIFESTS[ed]
                or sha256(normalized).hexdigest() != current.MANIFESTS[ed]
                or release.get("google_client_available", False) is not (ed == "google")
                or release["trial"] is not True or release["production_approved"] is not False):
            raise ValueError("대상 설치판과 의존성, 시험 범위를 확인하세요.")
        receipts[ed] = dict(release, archive_sha256=current.ARCHIVES[ed], previous=current.previous.ARCHIVES[ed])

    bundle = work / current.UPDATE
    digest = updater.build(work, bundle)
    if digest != current.DELIVERIES[current.UPDATE]:
        raise ValueError("재조립한 갱신 파일이 확인된 버전과 다릅니다.")
    checked(bundle, digest, 24 << 20)
    return dict(servers=receipts, from_source=from_source, update_sha256=digest, update_bytes=bundle.stat().st_size)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--from-source", action="store_true", help="Also require the same source tree and build tools.")
    args = parser.parse_args()
    os.umask(0o077)
    with qa_run.attempt(args.output, args.media) as (work, report):
        result = reproduce(args.media, work, from_source=args.from_source)
        size = sum(p.stat().st_size for p in work.iterdir() if p.is_file() and not p.is_symlink())
        report.update(result, passed=True, production_approved=False, temporary_file_bytes=size)
    print(args.output / "summary.json")


if __name__ == "__main__":
    main()
