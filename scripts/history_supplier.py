"""Verify the two history installers and the offline supplier page without issuing an order."""
from argparse import ArgumentParser
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_history_delivery as source, build_history_desk as desk, check_portal_supplier as prior
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.portal_components import readiness_inventory
from scripts.portal_update import operations_history_release as release
from scripts.qa_files import _cli_path, _read, _require

VERSION = "3405e7cc80d5"
PREVIOUS = "e0d6c0c18db4"
INDEX = "00-Autograde-" + VERSION + ".html"
DESK_ZIP = "3bc4da7be1553831a0ef920849d322ea86767a3716020b1ac2d75465229202f1"
DESK_SUMS = "27c74c4937f64809547fd40fa14150d595feaa0c4ef04fcbce672234b6fe5614"
TEMPLATES = {
    "supplier.html": "158ac81a119ba5276a82194f73f48c3b8e36719810deb7c22782b879b3bd72dc",
    "supplier.css": "0bcab8e538b33e5a4a65014934b12f0459b0865f0dbe1317aa75fa9e6dc1c069",
    "desk.css": "d2826ebf5482b18efe4d0c6693c291d0bdb44d2b00753e38e8215df17a717782",
}
ERROR = "운영 이력판의 설치·갱신 ZIP과 인수 목록, 설치 도우미를 다시 확인하세요."
intake = source.intake
_require(VERSION == release.COMMITS[2][:12] == desk.VERSION == intake.RELEASE
         and PREVIOUS == release.COMMITS[1][:12] == desk.PREVIOUS == prior.desk.VERSION
         and source.kit.release is release, ERROR)

# Reuse both verifiers in separate namespaces. The prior supplier must still
# validate its own desk and installers when imported in the same interpreter.
ref = _private(readiness_inventory, "adf4a906c76e47618bdf5678c23c249a7ba6d255c4d20eeeb467c6d73e440ed4")
ref.release = release
_engine = _private(prior, "a1cac78e8150d7cf8b1c9a920257b3a19ae3d5ee5757d18e028e5c32f67ae3d8")
_engine.desk = SimpleNamespace(VERSION=VERSION, FOLDER=desk.FOLDER, ASSETS=desk.desk.ASSETS, build=desk.build)
_engine.supplier, _engine.inventory = source, ref.inventory
_engine.INDEX, _engine.DESK_ZIP, _engine.DESK_SUMS = INDEX, DESK_ZIP, DESK_SUMS
_engine.ERROR = ERROR
data, digest = _engine.data, _engine.digest


def _template(path, limit):
    raw = _read(path, limit)
    if path.parent != _engine.desk.ASSETS:
        return raw
    _require(digest(raw) == TEMPLATES.get(path.name), ERROR)
    if path.name != "supplier.html":
        return raw
    text = replace_once(raw.decode(), "<code>abc69d6ee0b9</code>", f"<code>{PREVIOUS}</code>")
    text = replace_once(text, "scripts/check_portal_supplier.py --media ../output --check-index",
                        "scripts/history_supplier.py --media ../output --check")
    text = replace_once(text, "두 설치판에 같은 도구를 사용합니다. 설치·갱신 자료 준비와 중단 점검, 현장 점검을 안내합니다.",
                        "표준판과 Google 연동판에 같은 도구를 사용합니다. 설치 후 관리자는 점검 이력을, "
                        "교수자는 학생별 보고서 저장과 코드 제출을 확인하세요.")
    # The review tools have their own checks. Keep these links separate from the four verified seat guides.
    heading = '<h2><span class="index">3</span>구성 요소와 고지 검토</h2>'
    text = replace_once(text, heading, heading + """
        <p>설치판과 기종을 선택해 고지 검토본과 CycloneDX 파일을 받으세요.
        설치 ZIP과 함께 세 파일을 대조하고, 원문 확인이 필요한 항목을 검토하세요.</p>
        <nav aria-label="공급사 검토 도구">
          <a href="Autograde-Notice-Review-{version}.html">기종별 고지 검토본</a>
          <a href="Autograde-File-Match-{version}.html">설치 파일 대조</a>
        </nav>
        <a class="download" href="Autograde-Components-{version}/index.html">구성 요소와 원문 목록 보기</a>""")
    page = text.encode()
    _require(len(page) <= limit, ERROR)
    return page


_engine._read = _template
inspect, seats, render = _engine.inspect, _engine.seats, _engine.render


def verify(media, *, index=None, edition=None):
    if index == "create" and os.path.lexists(media / INDEX):
        raise ValueError("공급사 화면이 이미 있습니다. --check로 기존 파일을 대조하세요.")
    return _engine.verify(media, index=index, edition=edition)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--inventory", choices=_engine.EDITIONS)
    for action in ("create", "check"):
        mode.add_argument("--" + action, dest="index", action="store_const", const=action)
    args = cli.parse_args()
    os.umask(0o077)
    try:
        sys.stdout.buffer.write(data(verify(args.media, index=args.index, edition=args.inventory)))
    except (OSError, ValueError, KeyError, RuntimeError, BadZipFile) as exc:
        cli.error(str(exc) if type(exc) is ValueError else ERROR)
