"""Prepare the two institution evaluation installers and their one-way migration intake."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_deadlines_update as kit
from scripts.assisted_delivery.profile import bind
from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _require

CATALOG = "a8ac0a3ec87b5d35c6d53c3079e1a3e6da80eb970bb6bca7b7977015294b525b"
SUMS = "ae6c631c02e4582158f978c46c2bceddbc360d7e3867a0540eaa944615a6b2b1"
FILES = {
    kit.NAME: kit.PIN,
    "START.html": "ef315d565bc0b6e3fa87c17419760d8b2f919e654924558213860b66587dbe48",
    "Mac.html": "c1fed2a2886bb662796c7f46d17ac428eb6f3098e1c8a4f880b95950db20230a",
    "SHA256SUMS": "19c20b5f653f163e68ce7e6faf5795d17303cfb7e454a524d8b83dba099c9881",
}


def _notes(page):
    page = replace_once(page, "Ubuntu 24.04 / Apple Silicon Mac",
                        "Apple Silicon Mac · Ubuntu 24.04 ARM64 가상 서버 시험 완료 · 실물 Ubuntu AMD64 검증 대기")
    warning = "갱신 전에 새 백업과 복원 연습이 필요합니다."
    _require(page.count(warning) == 2 and kit.release.REVERSE is None, "학생별 마감판의 갱신 경로를 확인하세요.")
    page = page.replace(warning, """같은 설치판으로만 갱신합니다. 갱신 전에 새 백업과 복원 연습이 필요합니다.
프로그램 교체 직후에는 DB가 28입니다. 학생 접속을 닫고 새 서버를 처음 기동하면 스키마 29로 이전됩니다.
<strong>이전한 DB를 구판 프로그램으로 열 수 없습니다.</strong>
교체 도중 멈췄다면 자동 재시작을 중지하고 갱신 안내서의 <code>recover-upgrade</code> 절차를 확인하세요.""")
    return replace_once(page, "<section><h2>준비 도중 오류가 발생했나요?", """<section>
<h2>첫 기동 후 수업을 확인하세요</h2>
<p>설치·지원 화면에서 설치판과 버전을 확인하세요. 별도로 받은 학생별 마감판의 현장 점검 도구로 파일과 접속을 함께 확인합니다.</p>
<p>교수자는 시험 과제에 두 학생이 제출한 뒤 첫 학생만 마감을 연장합니다.
각 학생의 포털과 IDE에서 본인 마감이 보이고 연장 사유는 보이지 않는지 확인하세요.
재시작 후에는 이전 접수와 재제출, 점수, 미공개 성적표와 보고서 이력을 대조하세요.</p>
</section>
<section><h2>준비 도중 오류가 발생했나요?""")


# The history release and the new receiver must remain usable in the same process.
_profile = bind(kit, counts={"standard": 503, "google": 504}, catalog_pin=CATALOG,
                sums_pin=SUMS, files=FILES, notes=_notes)
_engine = _profile._engine
intake, maintenance = _profile.intake, _profile.maintenance
FOLDER, TOOL, INSTALLERS, ERROR = _profile.FOLDER, _profile.TOOL, _profile.INSTALLERS, _profile.ERROR
_guide, _receiver = _profile._guide, _profile._receiver
catalog, handout = _profile.catalog, _profile.handout
compare, publish, bundle, issue = _engine.compare, _engine.publish, _engine.bundle, _engine.issue


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["--check"]:
        args[0] = "verify"
    return _engine.main(args)


if __name__ == "__main__":
    raise SystemExit(main())
