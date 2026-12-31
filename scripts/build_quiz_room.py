"""Reproduce the offline R10.49.44 Ubuntu classroom on ARM64 and x86-64."""
import argparse
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_publication_room as issued, build_performance_room as trials
from scripts import build_draft_room as previous, field_briefing, field_trial_link, ubuntu_arm_field
from scripts.classroom_quiz_policy import MEASUREMENTS
from scripts.ubuntu_prepare_4927 import offline

KITS = {
    "arm64": "ded7822ae92f8e23bbdb5b98dd94332e1fc12a84c8c78a58a291ee153ff3d423",
    "amd64": "7eacb62ef4a36fbbe7f25d399c46b5e850f8ca6eceb429d34905ea865a201c9d",
}
PRIOR = "8249b0dbf198b3a0d7807b814c0716e6f09763e68467e58258e87ec9d4f9aa8e"


class QuizRelease(previous.DraftRelease):
    def operator_source(self, source):
        page = field_briefing.with_draft_desk(source, self.version)
        return field_trial_link.attach(page, target=self.target)

    def guide(self, part):
        original = super().guide(part)
        if part != "room":
            return original
        return original + (
            "\n## 6. Python 첫 수업 점검\n\n"
            "자동 시험을 마치면 임시 서버가 종료됩니다. 두 좌석 점검에는 별도로 설치한 "
            f"기관 평가판 {self.version}와 시험 분반을 사용하세요. 설치 묶음에서 Python-Class.html을 "
            "열면 첫 풀이와 수정 코드가 있습니다. 학생에게 설치 묶음을 전달하지 마세요.\n\n"
            "교수자는 예제에서 ‘최장 연속 통과’ 하나만 고르고 기준을 70점으로 정하세요. "
            "71 72 69 70 70 75 중 다섯 점수가 통과해도 가장 긴 연속 구간은 세 개입니다. "
            "초안 검증 뒤 브라우저 실습과 공식 제출을 허용하고 별도 시험 분반에서 확인하세요. "
            "A의 예시 오답 60점과 수정본 100점, B의 미제출을 구분하세요. "
            "두 학생의 IDE 제출 점검에는 다른 시험 과제를 사용하세요. "
            "자동 모의 수업은 처리 시간과 제출 경로를 측정합니다. 이 수업의 피드백과 실제 좌석 교대는 직접 확인합니다.\n"
        ).encode()


RELEASE = QuizRelease(44, KITS, PRIOR, previous.NAME, previous.KITS)
NAME = RELEASE.name
VERSION = RELEASE.version


def load_measurements(folders):
    return trials._validated_pairs(folders, target=44, approved=MEASUREMENTS)


def measurement_page(folders):
    return render_quiz(folders, target=44, loader=load_measurements)


def render_quiz(folders, *, target, loader):
    if not folders:
        page = field_briefing.render(target=target, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES).decode()
        marker = '<details id="instructions">'
        if page.count(marker) != 1:
            raise ValueError("최초 시험 화면의 안내를 확인하세요.")
        return page.replace(marker, (
            '<p><b>아직 포함된 측정 기록이 없습니다.</b> START.html에서 모의 수업을 실행하고 '
            '결과 폴더의 RESULT.html을 여세요. 아래에서 Ubuntu ARM64의 기록도 확인할 수 있습니다.</p>'
            '<details id="instructions" hidden>')).replace('2. 모의 수업 결과 불러오기', '모의 수업 결과 불러오기').encode()
    records = loader(folders)
    if sorted(field_briefing.identity(r, target=target)[2] for r in records) != [4, 4, 8, 8]:
        raise ValueError("작업자 4개와 8개에 대한 각 판의 측정 기록이 필요합니다.")
    return trials.describe_vm(field_briefing.render(
        records, target=target, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES))


def handoff(source, server, output, *, records=(), bootstrap=False):
    if bootstrap == bool(records):
        raise ValueError("승인된 --records 또는 최초 시험용 --bootstrap 중 하나를 지정하세요.")
    return issued.handoff(source, server, output, release=RELEASE, report=measurement_page(records))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("source", "server", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--bootstrap", action="store_true", help="First rehearsal without any measurements.")
    parser.add_argument("--records", type=Path, action="append", default=[],
                        help="Approved .44 report pair. Repeat for each trial.")
    try:
        print(handoff(**vars(parser.parse_args())), NAME + ".zip")
    except (ValueError, OSError, KeyError, BadZipFile, offline.Stop) as exc:
        parser.exit(1, f"통합판 확인 중단 · {exc}\n")
