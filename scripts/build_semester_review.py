"""Create a role-separated, unsigned institutional evaluation package offline."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_instructor_release_review as writer
from delivery_ides import inspect_instructor_mac
import instructor_release_handoff as handoff
from instructor_release_report import _component, combine, read_checked, require
import semester_delivery as source
from semester_delivery import APP, PACK, PREVIEW, RELEASE, STUDENTS
from semester_release_checks import checked_tests, RECEIPT, RECEIPT_19, RECEIPT_20
from semester_release_classroom import classroom
import semester_release_payload as mac

PREFIX = "Autograde-Class-Mac-Review-"
ROOT = PREFIX + RELEASE
REVIEW = ROOT + ".zip"
INDEX = HERE / "semester_release_review.html"


def _audiences(release):
    return {**dict.fromkeys(source.instructor_pins(release), "instructor"), **dict.fromkeys(STUDENTS, "student"),
            PREFIX + release + ".zip": "institution"}


AUDIENCES = _audiences(RELEASE)


def render(report):
    release = report["release"]
    require(release in source.RELEASES, "검토 버전을 확인하세요.")
    template = INDEX
    if release in (source.NEXT, source.LOCAL):
        from semester_review_screen import index
        template = index(release)
    return writer.render(report, index=template, release=release, extra_keys=("artifacts", "verified_tests"))


def verifier_files(artifacts, *, release=RELEASE):
    """Regenerate all 15 entries. The embedded 14-file manifest cannot refer to its own review ZIP."""
    audiences = _audiences(release)
    require(artifacts.keys() == audiences.keys(), "기관용 검토 자료를 포함한 배포 파일 15개를 확인하세요.")
    rows = []
    for name, role in audiences.items():
        audience, path = artifacts[name]
        require(audience == role, "배포 파일과 수령 대상이 다릅니다.")
        rows.append(handoff._entry(name, role, path, release=release))
    expected = {RELEASE: RECEIPT, source.NEXT: RECEIPT_19, source.LOCAL: RECEIPT_20}[release]
    require(sha256(handoff._encode_manifest(rows[:-1])).hexdigest() == expected,
            "원본 14개와 설치 검토용 묶음의 파일이 다릅니다.")
    raw = handoff._encode_manifest(rows)
    page = handoff._page(raw, release=release,
                         student="교수자가 전달한 해당 회차의 학생용 연습 ZIP 한 개를 선택하세요.",
                         instructor="교수자 HTML, Mac 앱 ZIP, START.html 또는 학기 ZIP을 선택하세요. "
                                    "정답이 담긴 교수자 자료는 학생에게 공유하지 마세요.",
                         institution=f"{release} 기관 검토 ZIP을 선택하세요. 검토 후 압축을 풀고 REVIEW.html을 여세요.")
    return {"delivery.json": raw, "VERIFY.html": page, "Autograde-Verify.pyz": handoff.delivery._terminal(raw, False)}


def _stage(origin, package, *, release):
    source.stage(origin, origin / "verification", check=True, release=release)
    media, expected = {RELEASE: (mac, RECEIPT), source.NEXT: (mac.R1019, RECEIPT_19),
                       source.LOCAL: (mac.R1020, RECEIPT_20)}[release]
    receipt = read_checked(origin / "verification/delivery.json", expected, 1 << 20)
    payload = media.validate_delivery(origin)
    audiences = _audiences(release)
    artifacts = []
    for item in json.loads(receipt)["artifacts"]:
        name, role = item["name"], item["audience"]
        require(role == audiences[name] and role in ("instructor", "student") and item["release"] == release,
                "배포 목록의 수령 대상 또는 버전이 다릅니다.")
        if role == "student":
            folder = origin / "semester/student"
        elif name == PREVIEW:
            folder = origin
        else:
            folder = origin / ("semester" if name == PACK else "mac")
        with source.regular(folder / name) as (stream, size):
            require(size == item["size"], "파일 크기가 달라졌습니다.")
            writer._copy(stream, package / role / name, size, item["sha256"])
        artifacts.append({k: v for k, v in item.items() if k != "chunks"})
    return payload, receipt, artifacts


def _assemble(package, scratch, previous, catalog, results, seat, staged, *, release, live, batch):
    payload, receipt, artifacts = staged
    app = package / "instructor" / APP
    media = {RELEASE: mac, source.NEXT: mac.R1019, source.LOCAL: mac.R1020}[release]
    scores, checks = checked_tests(package, receipt, results, seat, release=release, live=live, batch=batch)
    teacher, cdx, evidence = classroom(app, previous, release=release)
    path = media.RESOURCES + "IDE.zip"
    nested = scratch / "IDE.zip"
    with ZipFile(app) as archive, archive.open(path) as stream:
        writer._copy(stream, nested, payload["members"][path]["bytes"], media.IDE)
    ide, notices = inspect_instructor_mac(nested, catalog, release=release)
    files = {**evidence, **notices, **checks}
    require(len(files) == len(evidence) + len(notices) + len(checks), "검증 기록의 경로가 겹칩니다.")
    hashes = {name: sha256(data).hexdigest() for name, data in checks.items()}
    report, bom = combine(payload, (teacher, cdx), ide, files, scores, media=media, verified_tests=hashes)
    report["baseline_classroom_evidence_sha256"] = report.pop("teacher_review_sha256")
    report.update(schema="autograde.semester-review.v1", artifacts=artifacts, teacher_files=teacher["teacher_files"])
    # START and student ZIPs already have file rows inside the app. Keep the two
    # independent artifacts separate rather than suggesting they are installed in it.
    for name in (PREVIEW, PACK):
        entry = _component(name, "handoff:file:" + name, source.instructor_pins(release)[name])
        entry["properties"] = [{"name": "autograde:scope", "value": "separate instructor handout"}]
        bom["components"].append(entry)
    report["component_count"] = len(bom["components"])
    root = PREFIX + release
    digest = writer.write_review(package / "institution" / (root + ".zip"), report, bom, files, root=root, renderer=render)
    return digest, report


def build(origin, previous, catalog, results, seat, out, *, release=RELEASE, live=None, batch=None):
    require(out.is_absolute() and out.parent.resolve(strict=True) == out.parent
            and not os.path.lexists(out), "기존 폴더 안에 새 출력 경로를 지정하세요.")
    audiences = _audiences(release)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".semester-review-") as temp:
        scratch = Path(temp)
        package = scratch / "handoff"
        package.mkdir(mode=0o700)
        for role in {*audiences.values(), "verification"}:
            (package / role).mkdir(mode=0o700)
        staged = _stage(origin, package, release=release)
        digest, report = _assemble(package, scratch, previous, catalog, results, seat, staged,
                                   release=release, live=live, batch=batch)
        files = verifier_files({n: (role, package / role / n) for n, role in audiences.items()}, release=release)
        receipt = files["delivery.json"]
        require(json.loads(receipt)["artifacts"][-1]["sha256"] == digest, "검토 자료의 해시가 다릅니다.")
        for name, data in files.items():
            dest = package / "verification" / name
            with dest.open("xb") as output:
                output.write(data)
            dest.chmod(0o600)
            read_checked(dest, sha256(data).hexdigest(), len(data))
        require(not os.path.lexists(out), "출력 위치에 기존 파일이 생겼습니다.")
        package.rename(out)
    return dict(release=release, rows=len(report["rows"]), priority=report["priority_count"],
                notices=report["notice_count"], components=report["component_count"], review_sha256=digest,
                manifest_sha256=sha256(receipt).hexdigest(), production_approved=False, publisher_signed=False,
                license_review_complete=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=source.RELEASES, default=RELEASE)
    for name in ("source", "class-review", "ide-catalog", "results", "out", "seat", "live", "batch"):
        parser.add_argument("--" + name, type=lambda p: Path(p).absolute(), required=name not in ("seat", "live", "batch"))
    args = vars(parser.parse_args())
    if args["release"] == RELEASE:
        if not args["seat"] or args["batch"] or args["live"]:
            parser.error("R10.18 시험 자료는 --seat로 지정하세요.")
    elif args["seat"] or not args["batch"] or not args["live"]:
        parser.error(f"{args['release']} 시험 자료는 --batch와 --live로 지정하세요.")
    try:
        result = build(args.pop("source"), args.pop("class_review"), args.pop("ide_catalog"), **args)
    except (OSError, BadZipFile, RuntimeError, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.error(str(exc) if isinstance(exc, ValueError) else "검증한 배포 원본과 새 출력 위치를 확인하세요.")
    print(json.dumps(result, sort_keys=True))
