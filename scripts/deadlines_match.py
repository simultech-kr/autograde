"""Verify installer, notice and CycloneDX records for all six student-deadline targets."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import deadlines_supplier as supplier, deadlines_components as kit, history_match as previous
from scripts.build_gradebook_delivery import _private
from scripts.portal_components import installed_reference as legacy_reference, vips_inventory as legacy_vips
from scripts.qa_files import _require

EVIDENCE = ROOT / "docs/testing/assets/grade212"
INDEX = "fb3f62e4fc16efca092abff437e53f2642463f025c91b9ca9e0dc15166d39f33"
REVIEW = "5b8a21d97a7015b9a5ea643cf153919e6ac12cec2e88037489b26540ba881fe4"
ERROR = "학생별 마감판의 설치 파일, 공급사 목록과 기종별 고지 검토 자료를 대조하세요."
VERSION, INVENTORY, NOTICE, base, notices = kit.VERSION, kit.INVENTORY, kit.NOTICE, kit.base, kit.notices

_profile = _private(previous, "c72b11fd39603ecfcf6e50b68697b59530ba59eeae96b80f6822c8b4d35362b4")
_profile.VERSION, _profile.INDEX, _profile.REVIEW = VERSION, INDEX, REVIEW
_profile.supplier, _profile.notices, _profile.NOTICE, _profile.ERROR = supplier, notices, NOTICE, ERROR
match, markers = _profile.match, _profile.markers
markers.base, markers.sources, markers.INVENTORY = base, base.dependency_sources, INVENTORY
match.supplier, match.intake, match.notices = supplier, supplier.intake, notices
match.VERSION, match.FOLDER, match.EDITION = VERSION, base.FOLDER, base.EDITION
match.NAME = "Autograde-File-Match-" + VERSION + ".html"
match.INVENTORY, match.RECEIPT, match.REVIEW = INVENTORY, EVIDENCE / "notices.json", REVIEW
match.ERROR = markers.ERROR = ERROR
prepare = match.prepare

# The marker, native-library and expected installed-package readers each bind
# to their own installer inventory. Never derive a manifest from a student's PC.
vips_inventory = _private(legacy_vips, "c7efce0c601c2f75f8e6109874e9b4d4f151807835fd21af5796fd51556d1a0b")
vips_inventory.base, vips_inventory.history_components = base, kit
installed_reference = _private(legacy_reference, "6d31894738c538d94ee35609ea146566c837a710f73f662e100af2ab2913c67b")
installed_reference.history = kit
_require(VERSION == supplier.VERSION == base.VERSION == base.ref.release.COMMITS[2][:12]
         and base.source is supplier.source and supplier.PREVIOUS == previous.VERSION, ERROR)

if __name__ == "__main__":
    match.main()
