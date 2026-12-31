"""Reproduce the R10.49.46 offline Ubuntu rehearsal from verified .45 dependencies."""
from argparse import ArgumentParser
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_recovery_room as previous, build_quiz_room as quiz
from scripts import build_publication_room as issued, build_performance_room as trials
from scripts.ubuntu_prepare_4927 import offline

KITS = {
    "arm64": "bfe9356e07572c832f4208722a88bf40b396b2fedf1cc6079387a01ff04100bd",
    "amd64": "9ac5f8cbc0920cf41ad836faacda8eafb8dbb64ba88b796c1a16ef7196b9b8b8",
}
PRIOR = "3fe85df605c0f68b5873d4c62bf7b4a6350fd7dbb8d6a6e9db0eb497fd47bf37"
MEASUREMENTS: dict[tuple[str, str], int] = {
    ("25fd8f5b90cef876769ed639d84dbfc26890cfda0dff0b85e44c27a486b0b27c",
     "f832cf0902a276292db7edca185c1b8d19df5ce10c40ff987b8f1938a541c839"): 4,
    ("639d9fb93b994564ab3812a0716bcb0cd320d933d56cf630f49b794f28c4e4fa",
     "749cf097f7f200fd20d146b66955522ae88ffd9a7bc8513748d837e639422f30"): 8,
}


class ClassroomRelease(previous.RecoveryRelease):
    def operator_source(self, source):
        # The .46 institution server is the installation archive itself. Keep
        # both recovery checks, without naming a separately issued .45 UI.
        page = super().operator_source(source)
        substitutions = {
            "설치 묶음의 Python-Class.html에 예시 풀이가 있습니다.":
                "교수자 포털의 ‘예제에서 만들기’에서 실습을 선택하세요.",
            "설치 묶음의 BACKUP.html 1~3단계 A를 따르세요. CHECK.html에서 최신 사본과":
                "기관 설치판 README.md의 수업 복원 절차를 확인하세요. 최신 사본과",
            "설치 묶음의 BACKUP.html 4~5단계에서 누락된 기록을 점검하세요.":
                "최신 사본과 대조하여 누락된 기록을 점검하세요.",
        }
        for original, replacement in substitutions.items():
            if page.count(original) != 1:
                raise ValueError("설치판의 수업 준비와 복원 안내를 확인하세요.")
            page = page.replace(original, replacement)
        return page

    def guide(self, part):
        text = super().guide(part).decode()
        if part == "room":
            text = text.replace("설치 묶음에서 Python-Class.html을 열면 첫 풀이와 수정 코드가 있습니다. ",
                                "실습은 교수자 포털에서 선택합니다. ")
            text = text[:text.index("## 7. 수업 기록과 백업 점검")] + (
                "## 7. 수업 기록과 백업 점검\n\n"
                "시험 종료 시 임시 서버의 수업 자료가 삭제됩니다. 별도 설치한 기관 평가판에서 "
                "백업 번호와 최신 사본을 확인하고 빈 대체 서버에서 복원과 성적 대조를 진행하세요. "
                "자세한 순서는 기관 평가판의 README.md를 참조하세요. "
                "수업 보관 및 삭제는 학생 정보를 파기하므로 백업을 대체할 수 없습니다.\n"
            )
        return text.encode()


RELEASE = ClassroomRelease(46, KITS, PRIOR, previous.NAME, previous.KITS)
NAME = RELEASE.name
VERSION = RELEASE.version


def load_measurements(folders):
    return trials._validated_pairs(folders, target=RELEASE.target, approved=MEASUREMENTS)


def measurement_page(folders):
    return quiz.render_quiz(folders, target=RELEASE.target, loader=load_measurements)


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
                        help="Approved .46 report pair. Repeat for each trial.")
    try:
        print(handoff(**vars(parser.parse_args())), NAME + ".zip")
    except (ValueError, OSError, KeyError, BadZipFile, offline.Stop) as exc:
        parser.exit(1, f"통합판 확인 중단 · {exc}\n")
