"""Match offline portal ZIP, notice and CycloneDX documents for the history edition."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import history_supplier as supplier, match_portal_files as previous
from scripts.build_gradebook_delivery import _private
from scripts.history_components import base, notices, INVENTORY, NOTICE, VERSION
from scripts.qa_files import _require

EVIDENCE = ROOT / "docs/testing/assets/grade192"
INDEX = "6558fe0d7522a1be4900f3c8f1884f47b81b87a38205f97d4117541a316e32d2"
REVIEW = "fa07fe3cd3315ec8c1c92fa331f1d2a8341f2116bff67c72ee4a9a5d813f618f"
ERROR = "운영 이력판의 설치 파일, 공급사 목록과 기종별 고지 검토 자료를 대조하세요."

match = _private(previous, "81f4475213f2d9a1db23a0e3232ecb1a3cdbabc4982a260bbb37aaf274027341")
markers = _private(previous.embedded_markers, "bbbf9372cbcdb81bad169d8574e9baf270068b0034b2151db9a8c2d53d18f8a8")
markers.base, markers.sources, markers.INVENTORY = base, base.dependency_sources, INVENTORY
markers.ERROR = ERROR
match.supplier, match.intake, match.notices = supplier, supplier.intake, notices
match.VERSION, match.FOLDER, match.EDITION = VERSION, base.FOLDER, base.EDITION
match.NAME = "Autograde-File-Match-" + VERSION + ".html"
match.INVENTORY, match.embedded_markers = INVENTORY, markers
match.RECEIPT, match.REVIEW = EVIDENCE / "notices.json", REVIEW
match.ERROR = ERROR
_prepare = match.prepare

_require(VERSION == supplier.VERSION == base.VERSION == base.ref.release.COMMITS[2][:12]
         and base.source is supplier.source and supplier.PREVIOUS == previous.VERSION, ERROR)


def prepare(media):
    _require(notices.digest(match._read(media / supplier.INDEX, 128 << 10)) == INDEX, ERROR)
    proof = match._reference(match.RECEIPT, REVIEW)
    _require(proof["release"] == VERSION and proof["sha256"] == NOTICE, ERROR)
    data = _prepare(media)
    _require(data["release"] == VERSION and data["supplier"] == supplier.INDEX and
             data["handout"] == notices.NAME and len(data["profiles"]) == 6, ERROR)
    return data


match.prepare = prepare

if __name__ == "__main__":
    match.main()
