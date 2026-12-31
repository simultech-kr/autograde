"""Reproduce the offline R10.49.45 Ubuntu classroom for ARM64 and x86-64."""
from argparse import ArgumentParser
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_quiz_room as previous
from scripts import build_publication_room as issued, build_performance_room as trials
from scripts.classroom_recovery_policy import MEASUREMENTS
from scripts.ubuntu_prepare_4927 import offline

KITS = {
    "arm64": "dcb6bef32dc3f3a8a3afb96a4b2ca33eea394da9337a38775d8286ab3c6ba4ea",
    "amd64": "1a3c8e920736762ed63182d0ead56f5eb0cd2a6c279ee14929aa3e329508de85",
}
PRIOR = "29a48c8896144e63144aef2b849523b59fa9b47114fd9f3dc17a542c623cf397"


class RecoveryRelease(previous.QuizRelease):
    def operator_source(self, source):
        page = super().operator_source(source)
        anchor = "시험용 PC 한 대에서 모의 학생 20명의 제출과 재제출을 확인합니다."
        if page.count(anchor) != 1:
            raise ValueError("시험용 서버 안내 위치를 확인하세요.")
        return page.replace(anchor, (
            "모의 학생 20명의 제출과 재제출을 확인합니다.<br>"
            "<strong>시험 후 임시 서버와 모의 계정이 삭제됩니다.</strong> "
            "실제 수업에는 별도 기관 설치판을 사용하세요."
        )).replace('<label class="option-label" for="edition">수업 서버</label>',
                   '<label class="option-label" for="edition">시험할 서버 판</label>'
                   ).replace('일반 계정으로 실행하세요. 장비의 CPU를 자동으로 구분합니다.',
                             '처음에는 표준판을 권장합니다. Ubuntu 일반 계정에서 실행하면 CPU를 자동으로 구분합니다.')

    def guide(self, part):
        original = super().guide(part)
        if part != "room":
            return original
        return original + (
            "\n## 7. 수업 기록과 백업 점검\n\n"
            "이 시험 도구는 종료 시 임시 수업 자료를 삭제합니다. 실제 수업은 별도 서버에 설치하세요. "
            "기관 평가판 R10.49.45의 설치 묶음에서 BACKUP.html을 열어 수업 백업과 복원 연습을 진행하고 "
            "CHECK.html에서 결과를 확인하세요. 수업 보관과 삭제는 개인정보를 파기하며 백업을 대체하지 않습니다. "
            "모의 수업의 처리 시간과 기관의 백업 복구 점검은 따로 기록합니다.\n"
        ).encode()


RELEASE = RecoveryRelease(45, KITS, PRIOR, previous.NAME, previous.KITS)
NAME = RELEASE.name
VERSION = RELEASE.version


def load_measurements(folders):
    return trials._validated_pairs(folders, target=RELEASE.target, approved=MEASUREMENTS)


def measurement_page(folders):
    return previous.render_quiz(folders, target=RELEASE.target, loader=load_measurements)


def handoff(source, server, output, *, records=(), bootstrap=False):
    if bootstrap == bool(records):
        raise ValueError("승인된 --records 또는 최초 시험용 --bootstrap 중 하나를 지정하세요.")
    return issued.handoff(source, server, output, release=RELEASE, report=measurement_page(records))


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("source", "server", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--bootstrap", action="store_true", help="First run, without measurements.")
    parser.add_argument("--records", type=Path, action="append", default=[],
                        help="Approved .45 report pair. Repeat for each trial.")
    try:
        print(handoff(**vars(parser.parse_args())), NAME + ".zip")
    except (ValueError, OSError, KeyError, BadZipFile, offline.Stop) as exc:
        parser.exit(1, f"통합판 확인 중단 · {exc}\n")
