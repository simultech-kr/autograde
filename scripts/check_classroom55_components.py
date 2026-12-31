"""Reconcile the six classroom ZIPs with the matching server reviews and actual OCI layers."""

import json
import sys
from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_classroom55 as kits
from scripts import station_media
from scripts.delivery_signature.verify import _require
from scripts.qa_files import _cli_path


def _server(file, profile, version=kits.VERSION):
    review = json.loads(file.read("server/review.json"))
    _require(
        review["release"] == version
        and review["profile"] == profile
        and not any(
            review[k]
            for k in (
                "full_sbom",
                "production_approved",
                "license_review_complete",
                "redistribution_approved",
                "signed",
            )
        ),
        "서버 설치판과 구성 검토 범위를 확인하세요.",
    )
    rows = sorted(row["id"] for row in review["rows"])
    _require(
        rows and len(rows) == len(set(rows)), "서버 검토 항목이 없거나 중복됩니다."
    )
    return rows


def _grader(file, cpu, cache):
    name = f"grader/Autograde-Python-Grader-linux-{cpu}.pyz"
    data = file.read(name)
    pin = kits.digest(data)
    _require(pin == kits.GRADERS[cpu], "채점기 지문이 다릅니다.")
    # Every occurrence is rehashed. Re-read the OCI layers only for distinct CPUs.
    if cpu not in cache:
        facts = station_media._grader(data, cpu)
        _require(
            facts["manifest_sha256"] == kits.IMAGES[cpu] and facts["arch"] == cpu,
            "채점 이미지와 CPU가 일치하지 않습니다.",
        )
        with ZipFile(BytesIO(data)) as inner:
            report = json.loads(inner.read("inventory.json"))
        cache[cpu] = dict(
            facts,
            path=name,
            debian_packages=report["debian_packages"],
            pip_vendored=report["pip_vendored"],
        )
    return name


def examine(media, folder, pin, number=55):
    folder = _cli_path(folder)
    version = kits.selected(number).release.VERSION
    manifest = kits.build(media, folder, with_update=True, check=True, number=number)
    _require(manifest["sums_sha256"] == pin, "배포 파일 목록의 지문이 다릅니다.")
    packages, graders, issues = {}, {}, set()
    for name, record in sorted(manifest["files"].items()):
        if record["kind"] != "install":
            continue
        target = record["target"]
        cpu = target.split("-")[1]
        raw = kits.checked(folder / name, record["sha256"], 180 << 20)
        with ZipFile(BytesIO(raw)) as file:
            items = _server(file, record["edition"] + "/" + target, version)
            grader = _grader(file, cpu, graders)
            files = {
                n: kits.digest(file.read(n)) for n in file.namelist() if n != grader
            }
            files[grader] = kits.GRADERS[cpu]
        del raw
        issues.update(items)
        packages[name] = {
            "zip_sha256": record["sha256"],
            "source_server_sha256": record["source"],
            "review_ids": items,
            "grader_cpu": cpu,
            "files": files,
        }
    _require(
        len(issues) == 43 and len(packages) == 6 and set(graders) == {"amd64", "arm64"},
        "서버 6종과 채점기 2종의 검토 대상을 다시 확인하세요.",
    )
    return {
        "schema": f"autograde.classroom{number}.components.v1",
        "release": version,
        "sums_sha256": pin,
        "packages": packages,
        "graders": graders,
        "server_review_id_count": len(issues),
        "full_sbom": False,
        "license_review_complete": False,
        "redistribution_approved": False,
        "production_approved": False,
        "signed": False,
    }


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--kits", type=Path, required=True)
    parser.add_argument("--release", type=int, choices=tuple(kits.SEATS), default=55)
    parser.add_argument(
        "--sha256", required=True, help="Independent SHA-256 of SHA256SUMS"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            examine(args.media, args.kits, args.sha256, args.release), indent=2, sort_keys=True
        )
    )
