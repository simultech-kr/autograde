"""Prepare the signed-order intake kit for the operations history and report release."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_operations_history_update as kit
from scripts.assisted_delivery.profile import bind
from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _require

CATALOG = "71128edd9972541e0ee99c6ffc018c13866a5f9b2d0178a31eb58db96e6f2094"
SUMS = "338e06822d6081fa6d63f3f30ef161be1eee431892251d8b854a9d127ecbf1ce"
FILES = {
    kit.NAME: kit.PIN,
    "START.html": "18ad8332d52fd7ea5d1690e09caf05889601fa7d736555f4c9a1f3271403d099",
    "Mac.html": "7c84706cf40827752d6c096aa1f76731d8df05fd52cd79d951166566343e5c54",
    "SHA256SUMS": "4da86b2ec36faa37ab1d944775accc8ce825c0371984d5ff7905e17e41513f99",
}


def _notes(page):
    warning = "갱신 전에 새 백업과 복원 연습이 필요합니다."
    _require(page.count(warning) == 2, "갱신 전 안내를 확인하세요.")
    page = page.replace(warning, warning +
        " 이 두 버전 사이에서 갱신하거나 복귀할 때 성적표 복원 초안을 공개하거나 삭제할 필요가 없습니다.")
    page = replace_once(page, "Ubuntu 24.04 / Apple Silicon Mac",
                        "Apple Silicon Mac 시험용 · Ubuntu 24.04 설치 검증 대기")
    return replace_once(page, "<section><h2>준비 도중 오류가 발생했나요?", """<section>
<h2>설치 후에는 무엇을 확인하나요?</h2>
<p><b>개인 관리자</b> · 서버·실습실 운영 → 수업 준비에서 준비 상태를 점검하세요.
점검 이력에서 완료 시각과 항목별 결과를 확인하세요. 재시작 전에 필요한 기록을 TXT로 저장하세요.</p>
<p><b>교수자</b> · 실습 보고서 관리에서 학생별 보고서 저장과 코드 제출을 따로 확인하세요.
보고서를 저장해도 코드가 자동으로 제출되지는 않습니다.</p>
</section>
<section><h2>준비 도중 오류가 발생했나요?""")


kit._check_pair()
_profile = bind(kit, counts={"standard": 501, "google": 502}, catalog_pin=CATALOG,
                sums_pin=SUMS, files=FILES, notes=_notes)
_engine = _profile._engine
intake, maintenance = _profile.intake, _profile.maintenance
FOLDER, TOOL, INSTALLERS, ERROR = _profile.FOLDER, _profile.TOOL, _profile.INSTALLERS, _profile.ERROR
_guide, _receiver = _profile._guide, _profile._receiver
catalog, handout = _profile.catalog, _profile.handout
compare, publish, bundle, issue = _engine.compare, _engine.publish, _engine.bundle, _engine.issue
main = _engine.main


if __name__ == "__main__":
    raise SystemExit(main())
