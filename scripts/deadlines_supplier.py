"""Verify the current institutional installation materials and create the supplier's offline index."""
from argparse import ArgumentParser
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import deadlines_components as kit, build_deadlines_desk as desk, history_supplier as prior
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _cli_path, _require

VERSION, PREVIOUS = kit.VERSION, prior.VERSION
INDEX = "00-Autograde-" + VERSION + ".html"
DESK_ZIP, DESK_SUMS = desk.ARCHIVE, "0f7a4925dc392afc04609adcc92ea9ef8ffc154234e958dcc445a9560ea283d0"
source, intake, ref = kit.source, kit.source.intake, kit.ref
ERROR = "학생별 마감판 설치·갱신 파일과 도우미, 발급 목록을 확인하세요."
_require(VERSION == desk.VERSION and PREVIOUS == desk.PREVIOUS and source is desk.supplier, ERROR)
_profile = _private(prior, "2ca39988ba9321a272908783e2329c1bddc3299df6e4785f2db0a5cf21d0fff1")
_profile.PREVIOUS, _profile.INDEX = PREVIOUS, INDEX
_engine = _profile._engine
_engine.desk = SimpleNamespace(VERSION=VERSION, FOLDER=desk.FOLDER, ASSETS=desk.desk.ASSETS, build=desk.build)
_engine.supplier, _engine.inventory = source, ref.inventory
_engine.INDEX, _engine.DESK_ZIP, _engine.DESK_SUMS = INDEX, DESK_ZIP, DESK_SUMS
_engine.ERROR = ERROR


def _template(path, limit):
    raw = _profile._template(path, limit)
    if path != desk.desk.ASSETS / "supplier.html":
        return raw
    page = replace_once(raw.decode(), "scripts/history_supplier.py", "scripts/deadlines_supplier.py")
    page = replace_once(page, "설치 후 관리자는 점검 이력을, 교수자는 학생별 보고서 저장과 코드 제출을 확인하세요.",
                        "갱신 전 새 백업과 복원 연습을 마치세요. 첫 기동으로 DB를 29로 이전하면 구판으로 열 수 없습니다.")
    page = replace_once(page, "기관별 전달 폴더", "포털 설치 자료 전달 폴더")
    page = replace_once(page, "기관이 신청한 설치판 하나를 정하세요.",
                        "학교별 주문과 채점기는 별도 확인 절차가 필요합니다. 여기서는 포털 설치판 하나를 선택하세요.")
    _require(len(page.encode()) <= limit, ERROR)
    return page.encode()


_engine._read = _template
verify, inspect, render = _profile.verify, _engine.inspect, _engine.render
seats, digest, data = _engine.seats, _engine.digest, _engine.data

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
    except (OSError, ValueError, KeyError, RuntimeError, BadZipFile):
        cli.error(ERROR)
