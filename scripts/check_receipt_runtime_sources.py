"""Recheck browser runtimes in the selected professor demos and both R10.49.28 server archives offline."""
from __future__ import annotations

import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import check_classroom_runtime_sources as previous
from scripts import faculty_pack_notices as faculty
from scripts.build_receipt_comparison import RELEASE, SERVERS
from scripts.institution_packages import digest, require
from scripts.institution_browser_provenance import _read

PRIOR_PROOF = "8da5d6e73dbaf1380745ee99682e560a8694ab4ac5e833dc06a61102389f5556"
DEMO = "26424c942daff8b94a65f7d1c9396b721ac5bf9511a159c888fdc12728600a76"
GUIDED = "fd0458b8dd8034259ece624fd256b1e527eaf008d8393a92f09b709deb26bc5d"


def encode(record):
    return (json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def demo_inventory(path, *, guided, workshop=False):
    pin = GUIDED if guided else DEMO
    expected = faculty.GUIDED_RELEASE if guided else previous.RELEASE
    if workshop:
        from scripts.build_classroom_receiving import AUTHOR_PIN, AUTHOR_RELEASE
        require(guided and AUTHOR_RELEASE == faculty.WORKSHOP_RELEASE, "편집기 배포 버전을 확인하세요.")
        pin, expected = AUTHOR_PIN[1], AUTHOR_RELEASE
    raw = _read(path, pin, 50 << 20)
    with ZipFile(BytesIO(raw)) as packed:
        pages = {name: packed.read("lab/" + name) for name in
                 (faculty.PRACTICE, *faculty.PINS, "Browser-Notices.zip")}
    notices = faculty.review(pages, review_points=True, guided=guided, workshop=workshop)
    require(notices == pages["Browser-Notices.zip"], "교수자 실습과 실제 제공한 고지 파일이 다릅니다.")
    with ZipFile(BytesIO(notices)) as archive:
        report = json.loads(archive.read("inventory.json"))
    require(report["release"] == expected
            and report["runtime_match"] is True and report["status"] == "pending"
            and all(report[k] is False for k in ("license_review_complete", "production_approved",
                                                 "independent_binary_versions_confirmed", "publisher_verified")),
            "실습 자료의 검토 상태를 확인하세요.")
    return report, {"sha256": pin, "notices_archive_sha256": digest(notices),
                    "inventory_release": report["release"], "inventory_paths_from": "." if guided else "lab",
                    "pages": report["pages"]}


def compare_runtime(current, reference):
    for key in ("components", "notices", "notices_sha256", "upstream"):
        require(current[key] == reference[key], f"브라우저 실습 자료를 대조하세요. {key}")
    require(len(current["components"]) == 5 and len(current["notices"]) == 14,
            "실습 환경의 구성 요소와 고지 목록을 확인하세요.")


def inspect(prior, reference, server, demo, guided, workshop=None):
    # Rebuild the original comparison against the local source trees. Only
    # carry evidence forward for the exact same runtime, notices and lockfiles.
    proof = previous.inspect(prior, reference)
    require(digest(encode(proof)) == PRIOR_PROOF, "이전 검토 자료의 원본을 확인하세요.")
    comparison = json.loads(_read(prior / "runtime-comparison.json", previous.REPORT_PIN, 16 << 10))
    original = previous._faculty(prior)
    demos = {}
    for key, path, guide in ((RELEASE, demo, False), ("R10.49.28.1", guided, True)):
        inventory, demos[key] = demo_inventory(path, guided=guide)
        compare_runtime(inventory, original)
    if workshop is not None:
        inventory, demos[faculty.WORKSHOP_RELEASE] = demo_inventory(workshop, guided=True, workshop=True)
        compare_runtime(inventory, original)
    records = {}
    for edition, pin in SERVERS.items():
        raw = _read(server / (edition + ".tar.gz"), pin, 16 << 20)
        source, items, assets = previous.evidence.opening._browser(raw, edition)
        notices, _ = previous.browser.notice_files(items)
        locks = previous.evidence.opening._locks(raw, edition)
        hashes = {name: digest(value) for name, value in locks.items()}
        baseline = comparison["server"][edition]
        require(source["archive_sha256"] == pin and assets == original["components"]
                and notices == original["notices"] and hashes == baseline["locks"]
                and source["page_sha256"] == baseline["browser"]["page_sha256"],
                f"{edition} 서버에서 제공하는 실습 자료, 고지와 잠금 파일을 대조하세요.")
        records[edition] = {"browser": source, "locks": hashes}
    return {
        "schema": "autograde.receipt-runtime-sources.v1", "release": RELEASE,
        "scope": ("교수자 시연 두 판" if workshop is None else "교수자 시연 세 판") +
                 "의 실습·편집기·학생 화면과 서버 두 판의 브라우저 Python 자료 및 고지",
        "professor": demos, "server": records, "server_sha256": SERVERS,
        "runtime_components": original["components"], "notice_count": len(original["notices"]),
        "runtime_tree_sha256": proof["runtime_tree_sha256"], "notices_sha256": proof["notices_sha256"],
        "source_review": proof, "source_review_sha256": PRIOR_PROOF,
        "independent_binary_versions_confirmed": False, "publisher_verified": False,
        "license_review_complete": False, "production_approved": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("prior", "reference", "server", "demo", "guided", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--workshop", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        payload = encode(inspect(args.prior, args.reference, args.server, args.demo, args.guided, args.workshop))
        path = previous.browser.kit.regular_path(args.output)
        if args.check:
            require(_read(path, digest(payload), 64 << 10) == payload, "실습 환경 검토 결과가 다릅니다.")
        else:
            require(not any(path.is_relative_to(p.resolve()) for p in (args.prior, args.reference, args.server)),
                    "실습 자료와 검토 결과는 다른 위치에 저장하세요.")
            with path.open("xb") as out:
                out.write(payload)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(digest(payload), path.name)
