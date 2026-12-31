"""Check the three R10.49.29 handouts against fixed browser evidence, offline.

No input code is imported, executed or unpacked to disk. The historical reference
contains only the prior source comparison, not a prior release or its approval.
"""
from __future__ import annotations

import argparse
from base64 import b64decode
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_classroom_receiving as intake, build_opening_inventory as opening
from scripts import faculty_pack_notices as faculty, prepare_offline_classroom as offline
from scripts import readiness_browser_evidence as lineage
from scripts.check_receipt_runtime_sources import PRIOR_PROOF, encode
from scripts.classroom_maintenance import PORTAL
from scripts.institution_packages import digest, require

RELEASE = intake.PORTAL_RELEASE
CATALOG = intake.catalog(RELEASE)
REFERENCE = Path(__file__).with_name("distribution_inputs") / "browser-lineage.json"
FLAGS = dict(independent_binary_versions_confirmed=False, publisher_verified=False,
             production_approved=False, license_review_complete=False)


def _members(payload, names):
    # Only called after the complete outer file has matched its pinned hash.
    with ZipFile(BytesIO(payload)) as archive:
        members = archive.namelist()
        require(len(set(members)) == len(members) and set(names) <= set(members),
                "브라우저 자료의 필수 파일이 없거나 중복되었습니다.")
        return {name: archive.read(name) for name in names}


def _professor(payload, student):
    names = (faculty.PRACTICE, *faculty.PINS, "Browser-Notices.zip")
    pages = {k.removeprefix("lab/"): v for k, v in
             _members(payload, ["lab/" + name for name in names]).items()}
    require(pages[faculty.STUDENT] == student, "교수자 ZIP 안의 학생 실습 파일과 학생용 원본이 다릅니다.")
    # The .29 cover is new. The three embedded Python pages, editor and
    # notice archive keep their original .28.2 provenance.
    rebuilt = faculty.review(pages, review_points=True, guided=True, workshop=True)
    require(rebuilt == pages["Browser-Notices.zip"], "교수자 실습의 고지 원본을 확인하세요.")
    inventory = json.loads(_members(rebuilt, ["inventory.json"])["inventory.json"])
    require(inventory["release"] == faculty.WORKSHOP_RELEASE and inventory["runtime_match"] is True
            and inventory["status"] == "pending" and all(inventory[k] is False for k in FLAGS),
            "내장 자료의 버전과 검토 상태가 다릅니다.")
    info = dict(sha256=digest(payload), notices_archive_sha256=digest(rebuilt),
                inventory_release=inventory["release"], inventory_paths_from=".", pages=inventory["pages"])
    return inventory, info


def _servers(payload, inventory):
    archives = _members(payload, [f"server/{edition}.tar.gz" for edition in PORTAL])
    records = {}
    for edition, pin in PORTAL.items():
        raw = archives[f"server/{edition}.tar.gz"]
        require(digest(raw) == pin, f"{edition} 서버 원본을 확인하세요.")
        source, items, components = opening._browser(raw, edition)
        notices, _ = opening.browser.notice_files(items)
        require(source["archive_sha256"] == pin and notices == inventory["notices"]
                and components == inventory["components"],
                f"{edition} 서버의 브라우저 자료와 교수자용 실습 자료가 다릅니다.")
        locks = {k: digest(v) for k, v in opening._locks(raw, edition).items()}
        records[edition] = dict(browser=source, locks=locks)
    # The Python dependency locks differ. The two editions must still serve
    # identical pages and ship the same supplement in the same application wheel.
    def common(row):
        return {k: v for k, v in row["browser"].items() if k != "archive_sha256"}
    require(common(records["standard"]) == common(records["google"]),
            "두 서버의 브라우저 화면 또는 고지 파일이 다릅니다.")
    return records


def _sources(student, inventory):
    # Reference is the exact source_review extracted from the pinned distribution
    # review. Compare only immutable source evidence, never its release verdict.
    raw = intake.kit._read(REFERENCE, 32 << 10)
    require(digest(raw) == PRIOR_PROOF, "브라우저 원본 비교 기록의 지문을 확인하세요.")
    reference = json.loads(raw)
    data = opening.browser.block(faculty._student(student), "data")
    tree = lineage.upstream.lab._embedded(data)
    wasm = b64decode(data["assets"]["pyodide.asm.wasm"], validate=True)
    notices = {item["key"]: item for item in inventory["notices"]}
    require(tree == reference["runtime_tree_sha256"] == inventory["upstream"]["tree_sha256"]
            and reference["pyodide_files"] == lineage.upstream.lab.FILES
            and reference["notices_sha256"] == inventory["notices_sha256"]
            and len(notices) == len(inventory["notices"]) == 14 and len(inventory["components"]) == 5,
            "학생 실습의 실행 자료 또는 고지 목록이 비교 원본과 다릅니다.")
    pending = reference["pending"]
    require(set(pending) == set(lineage.SELECTED.values())
            and all(row["notice_sha256"] == notices[k]["sha256"] and row["independent_version"] is None
                    for k, row in pending.items()), "설치 자료에서 버전 확인이 필요한 구성요소를 대조하세요.")
    paths = re.findall(rb"system/lib/compiler-rt/(lib/builtins/[a-z0-9_]+\.(?:c|inc))\x00", wasm)
    require(sorted(p.decode("ascii") for p in paths) == reference["verified_compiler_paths"]
            and len(paths) == wasm.count(b"system/lib/compiler-rt/lib/builtins/") == 14
            and all(wasm.count(marker.encode()) == 1 for marker in lineage.MARKERS.values()),
            "설치 자료의 브라우저 Python 구성 단서가 다릅니다.")
    return reference


def _path(path: Path):
    # Accept ordinary sibling directories such as ../output without following
    # an alias or allowing a link before '..' to change the requested location.
    clean = Path(os.path.abspath(path))
    require(path.resolve() == clean, "실제 폴더 경로를 지정하세요.")
    return offline._location(clean)


def inspect(folder: Path):
    # Snapshot all three originals before parsing anything, including a ZIP
    # embedded in another ZIP. Filenames never come from an input document.
    files = intake.kit.snapshot(_path(folder), CATALOG.packages)
    packages = {role: dict(name=name, bytes=size, sha256=pin, release=RELEASE)
                for name, (role, _, size, pin) in CATALOG.packages.items()}
    student = files[intake.STUDENT]
    inventory, professor = _professor(files[CATALOG.instructor], student)
    servers = _servers(files[intake.UPDATE], inventory)
    reference = _sources(student, inventory)
    return dict(schema="autograde.portal-browser-sources.v1", release=RELEASE,
                scope="교수자 실습·편집기, 학생용 기본 과제와 두 서버의 브라우저 Python 자료 및 고지를 대조했습니다. "
                      "내장 고지와 이전 원본 비교 기록의 버전은 각 자료를 작성한 시점의 버전입니다. "
                      "직접 만든 과제와 설치된 기기는 포함하지 않습니다.",
                packages=packages, professor={RELEASE: professor}, server=servers, server_sha256=dict(PORTAL),
                runtime_components=inventory["components"], runtime_tree_sha256=inventory["upstream"]["tree_sha256"],
                python=inventory["python"], pyodide=inventory["pyodide"], notices=inventory["notices"],
                notice_count=len(inventory["notices"]), notices_sha256=inventory["notices_sha256"],
                source_review=reference, source_review_sha256=PRIOR_PROOF, signed=False, **FLAGS)


def build(folder: Path, output: Path, *, check=False):
    folder = _path(folder)
    output = _path(output)
    require(not output.is_relative_to(folder), "검토 자료는 시연 폴더 밖에 보관하세요.")
    data = encode(inspect(folder))
    if check:
        require(intake.kit._read(output, 64 << 10) == data, "브라우저 자료 검토 기록이 원본과 다릅니다.")
    else:
        with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(data)
    return digest(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        print(build(args.folder, args.output, check=args.check), args.output.name)
    except (OSError, ValueError, BadZipFile, offline.Stop) as error:
        parser.error(str(error))
