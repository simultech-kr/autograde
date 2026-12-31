"""Prepare independently verifiable intake for the submission-readiness review pair."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_gradebook_delivery as original, build_readiness_update as kit
from scripts.qa_files import _require

# The historical supplier and receipt use independent module globals. Its
# private copy also loads a private receiver and a private publication engine.
_profile = original._private(original, "463917be4e7f5a4338f36727974d9380a496fa0f3df57efd5b5b0565f9207c5f")
_engine = _profile._engine
intake = _profile.intake
maintenance = _profile.maintenance
FOLDER = "Autograde-Portal-Intake-" + kit.LABEL
TOOL = _profile.TOOL
INSTALLERS = kit.release.INSTALLERS
CATALOG = "aec7d8654af5fc36fcad4dbc9cee9ec167cff05874a1782d92b9d262c7bea39e"
SUMS = "b9b80f8c9e51f6f3e8c6876e9ee4530a19e6c4a7cff87a05816414bfdc01569f"
FILES = {
    kit.NAME: kit.PIN,
    "START.html": "4046be02b2ea1f3e092d04f24e2b192b6040c9604e89903e6fa6c9a10b5aa5b0",
    "Mac.html": "d94b2cbed324d94a2350bc75d6edd02ad6ff8dbfe97db65ecda47a77f6f44821",
    "SHA256SUMS": "9ebbc76e9f60e01bda8d2dd9f19e94b96726f27c15b475bf218e7549b3e9ffb4",
}
ERROR = original.ERROR
_require(original.kit.release.COMMITS[2] == kit.release.COMMITS[1]
         and all(original.INSTALLERS[ed, 2] == INSTALLERS[ed, 1] for ed in intake.EDITIONS), ERROR)

intake.RELEASE = kit.LABEL
intake.REVIEW = "Autograde-Portal-Review-" + kit.LABEL
intake.PORTAL = Path(intake.REVIEW, "candidate", "portal")
intake.MAINTENANCE = kit.FOLDER
intake.ARCHIVE = kit.FOLDER + ".zip"
intake.SERVER_PINS = dict(kit.release.ARCHIVES)
intake.CATALOG = _profile.CATALOG = CATALOG
intake.FILES = dict(FILES)
_profile.FILES = FILES
_profile.SUMS = SUMS
_profile.kit = maintenance.kit = kit
maintenance.pack = kit.pack
_profile.INSTALLERS = _engine.INSTALLERS = INSTALLERS
_profile.FOLDER = _engine.FOLDER = FOLDER


def _guide(tool_pin, manifest_pin):
    page = kit._labels(_profile.guide.render(tool_pin, manifest_pin))
    warning = "갱신 전에 새 백업과 복원 연습이 필요합니다."
    _require(page.count(warning) == 2 and page.count(intake.ARCHIVE) == 4, ERROR)
    page = page.replace(warning, warning +
        " 이 두 버전 사이에서 갱신하거나 복귀할 때 성적표 복원 초안을 공개하거나 삭제할 필요가 없습니다. "
        "작업 후 교수자는 수업 서버 상태와 비공개 초안을 확인하고, 시험 학생 계정으로 공개 점수를 대조하세요.")
    return page.encode()


_profile._guide = _guide
_receiver = _profile._receiver
handout = _profile.handout
catalog = _engine.catalog
compare = _engine.compare
publish = _engine.publish
bundle = _engine.bundle
issue = _engine.issue
main = _engine.main

if __name__ == "__main__":
    raise SystemExit(main())
