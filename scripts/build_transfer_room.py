"""R10.49.40 offline trial. Reuse verified graders and dependency packs from .39."""
import argparse
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_publication_room as issued, build_performance_room as previous
from scripts import field_briefing, ubuntu_arm_field
from scripts.classroom_transfer_policy import MEASUREMENTS
from scripts.ubuntu_prepare_4927 import offline

KITS = {
    "arm64": "73466782959a31cc285263375bad985d000cd2037e5f988c2bc80f9b87ac773d",
    "amd64": "a58480627fbc2c876c51edd6bb3598351f41340ba7adc14bdeb776520e37802f",
}
PRIOR = "634efbf3341241210051dac959b3c43e3a326bfbd9a0dc9a2ba64f1541072f61"


class TransferRelease(issued.FieldRelease):
    def operator_source(self, source):
        # Inject before hashing the inline style/script. No URL fetches on an offline PC.
        for suffix, marker in (("html", "<footer>"), ("css", "</style>"), ("js", "</script>")):
            if source.count(marker) != 1:
                raise ValueError("현장 점검 화면의 삽입 위치를 확인하세요.")
            extra = (issued.HERE / ("field_desk." + suffix)).read_text(encoding="utf-8")
            source = source.replace(marker, extra.replace("@@version@@", self.version) + marker)
        return (source.replace("준비 도구와 문제 해결</a>",
                               '준비 도구와 문제 해결</a><a href="#field">두 좌석 점검 ↓</a>')
                .replace("20명 모의 수업 결과 보기", "20명 모의 수업 기록 확인"))

    def guide(self, part):
        original = super().guide(part)
        if part != "room":
            return original
        return original + (
            "\n## 5. 현장 점검표 보관\n\n"
            "별도의 시험 분반과 두 좌석을 준비한 뒤 [두 좌석 점검](START.html#field)을 여세요. "
            "전산 담당자는 서버 판과 채점 작업자 수를 먼저 선택하고 교수자와 함께 각 항목을 확인합니다. "
            "Google 연동판에서는 기관에서 선택한 로그인·Classroom 기능과 꺼 둔 기능을 각각 점검합니다. "
            "문제가 있으면 운영을 보류하고 항목 아래에 표시되는 안내에 따라 조치하세요.\n\n"
            "조건을 바꾸거나 페이지를 새로 열면 선택 내용이 사라집니다. "
            "변경 전에 JSON으로 저장하거나 인쇄하세요. 파일에는 선택한 설정, 항목별 상태와 저장 시각이 담깁니다. "
            "현장 점검표는 담당자가 작성한 기록입니다. 모의 시험 결과와 기관 승인 절차는 별도로 보관하세요.\n"
        ).encode()


RELEASE = TransferRelease(40, KITS, PRIOR, previous.NAME, previous.KITS)
NAME = RELEASE.name
VERSION = RELEASE.version


def load_measurements(folders):
    return previous._validated_pairs(folders, target=40, approved=MEASUREMENTS)


def measurement_page(folders, baseline=()):
    if not folders:
        if baseline:
            raise ValueError("비교할 R10.49.40 결과가 필요합니다.")
        page = field_briefing.render(target=40, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES).decode()
        # This top-level ZIP does not ship the standalone prepare.pyz beside the page.
        if page.count('<details id="instructions">') != 1:
            raise ValueError("최초 시험 화면의 안내를 확인하세요.")
        return page.replace('<details id="instructions">', (
            '<p><b>아직 포함된 측정 기록이 없습니다.</b> START.html에서 모의 수업을 실행하고 '
            '결과 폴더의 RESULT.html을 여세요. 아래에서 Ubuntu ARM64의 기록도 확인할 수 있습니다.</p>'
            '<details id="instructions" hidden>')).replace('2. 모의 수업 결과 불러오기', '모의 수업 결과 불러오기').encode()
    records = load_measurements(folders)
    prior = previous.load_measurements(baseline) if baseline else []
    if prior and {field_briefing.identity(x, target=39)[2] for x in prior} != {
            field_briefing.identity(x, target=40)[2] for x in records}:
        raise ValueError("같은 작업자 수로 측정한 두 버전의 기록이 필요합니다.")
    page = field_briefing.render(records, target=40, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES,
                                baseline=prior)
    return previous.describe_vm(page)


def handoff(source, server, output, *, records=(), baseline=()):
    return issued.handoff(source, server, output, release=RELEASE, report=measurement_page(records, baseline))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("source", "server", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--records", type=Path, action="append", default=[],
                        help="Repeat for each approved .40 pair. Omit for an empty trial.")
    parser.add_argument("--baseline", type=Path, action="append", default=[],
                        help="Approved .39 pair for comparison only. Repeat for additional pairs.")
    try:
        print(handoff(**vars(parser.parse_args())), NAME + ".zip")
    except (ValueError, OSError, KeyError, BadZipFile, offline.Stop) as exc:
        parser.exit(1, f"통합판 확인 중단 · {exc}\n")
