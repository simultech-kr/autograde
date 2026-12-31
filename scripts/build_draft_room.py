"""Reproduce the offline R10.49.41 Ubuntu classroom on ARM64 and x86-64."""
import argparse
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_publication_room as issued, build_performance_room as trials
from scripts import build_transfer_room as previous, field_briefing, field_trial_link, ubuntu_arm_field
from scripts.classroom_draft_policy import MEASUREMENTS
from scripts.ubuntu_prepare_4927 import offline

KITS = {
    "arm64": "c79a188bc7f41c886bf121c2197f27abd285519d5a95b9f17a4cd4a62fd3f939",
    "amd64": "9c147bdc050a3f602864fd304cf7c0bf6193370ae25be79f5ea21f182603e830",
}
PRIOR = "035622861d4b1a0e8fa385a2a79000b626cf557704271efb002800ef5ae9d50c"


class DraftRelease(issued.FieldRelease):
    def operator_source(self, source):
        return field_trial_link.attach(field_briefing.with_draft_desk(source, self.version))

    def guide(self, part):
        original = super().guide(part)
        if part != "room":
            return original
        return original + (
            "\n## 5. 실습실에서 두 좌석 점검하기\n\n"
            "START.html의 ‘모의 수업 결과 열기’에서 시험 결과 폴더의 report.json을 선택하세요. "
            "시험한 버전·판·작업자 수와 점수 조회 시간을 확인할 수 있습니다. "
            "같은 장비에서 작업자 수만 바꿔 시험했다면 ‘기록과 비교’에서 다른 결과를 여세요. "
            "처음 선택한 작업자 수를 바꾸지 않고 4개와 8개의 최장 대기시간을 대조할 수 있습니다. "
            "모의 수업과 현장 점검은 따로 기록됩니다.\n\n"
            "별도 시험 분반과 합성 학생 두 명을 준비합니다. [두 좌석 점검](START.html#field)에서 "
            "서버 판과 채점 작업자 수를 먼저 정하세요. 각 항목을 확인한 뒤 상태를 선택합니다. "
            "첫 학생이 브라우저 실습의 ‘서버 임시본 → 자동 저장 켜기’를 누르고 코드를 고친 뒤 "
            "‘저장됨’과 시각을 확인합니다. 임시 저장은 점수나 제출 횟수를 바꾸지 않아야 합니다. "
            "로그아웃하고 IDE를 종료한 뒤 두 학생이 자리를 바꿉니다. "
            "학생 본인은 ‘서버 임시본 → 임시본 불러오기’에서 미제출 코드를 복원할 수 있고 "
            "다른 학생은 이전 사용자의 코드나 계정을 볼 수 없어야 합니다. "
            "공용 PC에 직접 내보낸 파일은 별도로 정리하세요. "
            "Google 연동판은 기관에서 허용한 로그인과 Classroom 기능, 꺼 둔 기능을 각각 확인합니다.\n\n"
            "문제가 있으면 운영을 보류하고 해당 항목의 안내에 따라 조치합니다. "
            "설정을 바꾸거나 창을 닫기 전에 결과를 JSON으로 저장하거나 인쇄하세요. "
            "‘점검표 열기’에서 버전·서버 판·작업자 수가 모두 같은 JSON만 불러올 수 있습니다. "
            "불러온 값은 이전 점검 기록입니다. 각 항목을 다시 확인하고 기록하세요. "
            "학생의 실제 학번이나 코드는 입력하지 않습니다. "
            "이 점검표로 운영을 승인할 수 없습니다. 기관의 운영 승인은 별도로 받으세요.\n"
        ).encode()


RELEASE = DraftRelease(41, KITS, PRIOR, previous.NAME, previous.KITS)
NAME = RELEASE.name
VERSION = RELEASE.version


def load_measurements(folders):
    return trials._validated_pairs(folders, target=41, approved=MEASUREMENTS)


def measurement_page(folders, baseline=()):
    if not folders:
        if baseline:
            raise ValueError("비교할 R10.49.41 결과가 필요합니다.")
        page = field_briefing.render(target=41, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES).decode()
        marker = '<details id="instructions">'
        if page.count(marker) != 1:
            raise ValueError("최초 시험 화면의 안내를 확인하세요.")
        return page.replace(marker, (
            '<p><b>아직 포함된 측정 기록이 없습니다.</b> START.html에서 모의 수업을 실행하고 '
            '결과 폴더의 RESULT.html을 여세요. 아래에서 Ubuntu ARM64의 기록도 확인할 수 있습니다.</p>'
            '<details id="instructions" hidden>')).replace('2. 모의 수업 결과 불러오기', '모의 수업 결과 불러오기').encode()
    records = load_measurements(folders)
    prior = previous.load_measurements(baseline) if baseline else []
    if prior and {field_briefing.identity(x, target=40)[2] for x in prior} != {
            field_briefing.identity(x, target=41)[2] for x in records}:
        raise ValueError("같은 작업자 수로 측정한 두 버전의 기록이 필요합니다.")
    page = field_briefing.render(records, target=41, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES,
                                baseline=prior)
    return trials.describe_vm(page)


def handoff(source, server, output, *, records=(), baseline=(), bootstrap=False):
    if bootstrap and (records or baseline):
        raise ValueError("최초 시험에는 --records 또는 --baseline을 함께 사용할 수 없습니다.")
    if not bootstrap and not records:
        raise ValueError("승인된 --records를 지정하세요. 최초 시험에는 --bootstrap을 사용하세요.")
    return issued.handoff(source, server, output, release=RELEASE, report=measurement_page(records, baseline))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("source", "server", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--bootstrap", action="store_true", help="First rehearsal without any measurements.")
    parser.add_argument("--records", type=Path, action="append", default=[],
                        help="Approved .41 report pair. Repeat for each trial.")
    parser.add_argument("--baseline", type=Path, action="append", default=[],
                        help="Approved .40 pair for comparison only. Repeat for each trial.")
    try:
        print(handoff(**vars(parser.parse_args())), NAME + ".zip")
    except (ValueError, OSError, KeyError, BadZipFile, offline.Stop) as exc:
        parser.exit(1, f"통합판 확인 중단 · {exc}\n")
