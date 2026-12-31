"""R10.49.39 field kit. Reuse only verified .38 graders and the frozen offline caches."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_publication_room as issued, field_briefing, ubuntu_arm_field
from scripts.classroom_performance_policy import BASELINES, MEASUREMENTS
from scripts.ubuntu_prepare_4927 import location, offline

KITS = {
    "arm64": "e7c7b1da0712ebee6dea2eac1733986f1a82d1a52203c3afb4094adac32bda46",
    "amd64": "3f375e3b4804bcccf24baa6982fa0df9623a823fcad912a639dc898069f11d0a",
}
PRIOR = "33a4181ea5376fef30a575846dd2a002071213d9fb9e61f15781ad6a13470931"
RELEASE = issued.FieldRelease(39, KITS, PRIOR, issued.NAME, issued.KITS)
NAME = RELEASE.name
VERSION = RELEASE.version


def _validated_pairs(folders, *, target, approved):
    """Validate exact bytes before parsing. Never mix editions or worker counts between runs."""
    checked, seen = [], set()
    for folder in folders:
        editions = ("standard", "google")
        raw = [offline.local(location(folder / edition / "report.json"), 65536) for edition in editions]
        pair = tuple(sha256(blob).hexdigest() for blob in raw)
        workers = approved.get(pair)
        if workers not in (4, 8) or pair in seen:
            raise ValueError("승인된 두 판의 측정 기록 한 쌍을 회차별로 한 번씩만 지정하세요.")
        seen.add(pair)
        for edition, blob in zip(editions, raw, strict=True):
            record = json.loads(blob)
            if field_briefing.identity(record, target=target) != (edition, "aarch64", workers):
                raise ValueError("측정 파일의 서버 판, CPU와 채점 작업자 수를 확인하세요.")
            checked.append(record)
    if not checked:
        raise ValueError("Ubuntu 시험 결과가 필요합니다.")
    return checked


def load_measurements(folders):
    return _validated_pairs(folders, target=39, approved=MEASUREMENTS)


def baseline_records(folders=()):
    records = issued.load_records()
    if folders:
        records.extend(_validated_pairs(folders, target=38, approved=BASELINES))
    return records


def measurement_page(folders, baseline=()):
    if not folders:
        if baseline:
            raise ValueError("이전 버전과 비교할 새 버전의 측정 기록이 필요합니다.")
        # The initial trial ZIP must be runnable before any .39 reports exist.
        page = issued.measurement_page(issued.load_records())
        marker = b"<main>"
        if page.count(marker) != 1:
            raise ValueError("이전 시험 기록 안내 위치를 확인하세요.")
        return page.replace(marker, marker + (
            "<p><strong>이전 버전 R10.49.38의 참고 기록입니다.</strong> "
            "R10.49.39로 직접 측정한 결과는 시험을 마친 후 터미널에 표시된 RESULT.html에서 확인하세요.</p>"
        ).encode())
    records = load_measurements(folders)
    prior = baseline_records(baseline)
    workers = {field_briefing.identity(record, target=39)[2] for record in records}
    extras = prior[len(issued.MEASUREMENTS):]
    if any(field_briefing.identity(record, target=38)[2] not in workers for record in extras):
        raise ValueError("추가 비교 자료와 같은 작업자 수로 시험한 새 기록이 필요합니다.")
    page = field_briefing.render(records, target=39, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES,
                                 baseline=prior)
    return describe_vm(page)


def describe_vm(page):
    marker = b'<p class="meta" id="meta"></p>'
    if page.count(marker) != 1:
        raise ValueError("시험 환경 안내 위치를 확인하세요.")
    return page.replace(marker, marker + (
        "<p>개발팀 측정 · Ubuntu 24.04 ARM64 가상 머신 · 8 vCPU · 8 GiB · 모의 학생 20명</p>"
        "<p>웹 제출 요청부터 학생 포털에서 점수를 조회할 때까지 측정했습니다. "
        "교내망과 브라우저 화면 표시 시간은 제외했습니다.</p>"
    ).encode())


def handoff(source, server, output, *, records=(), baseline=()):
    return issued.handoff(source, server, output, release=RELEASE, report=measurement_page(records, baseline))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("source", "server", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--records", type=Path, action="append", default=[],
                        help="Approved VM trial folder containing standard/report.json and google/report.json. "
                             "Repeat for additional pairs. Omit only for the initial trial with historical results.")
    parser.add_argument("--baseline", type=Path, action="append", default=[],
                        help="Additional approved .38 VM trial folders, alongside issued .38 references.")
    try:
        print(handoff(**vars(parser.parse_args())), NAME + ".zip")
    except (ValueError, OSError, KeyError, BadZipFile, offline.Stop) as exc:
        parser.exit(1, f"통합판 확인 중단 · {exc}\n")
