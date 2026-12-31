"""Bundle the reviewed first-install receiver and two-seat classroom check without issuing an order."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_service_lab as field
from scripts.build_publication_install import _bundle
from scripts.build_web_maintenance import replace_once
from scripts.classroom_accept.package import read_pack
from scripts.qa_files import _cli_path, _require
from scripts.school_ledger.gate import publish
from scripts.service_school import distribution as intake, lab_page

RELEASE = intake.RELEASE
ZIP = f"Autograde-School-Lab-{RELEASE}.zip"
SCHOOL = intake.school.FOLDER + ".zip"
MANIFESTS = field.MANIFESTS
PINS = {name: field.PINS[name] for name in ("Lab.pyz", "Seat.pyz")}
ERROR = "학교 수령 ZIP과 설치 안내 ZIP, 보관한 실습실 안내 원본과 출력 위치를 확인하세요."
digest = intake.digest

STEP = """      <section>
        <span class="num" aria-hidden="true">4</span>
        <div>
          <h2>설치한 서버와 학생 좌석 두 곳 확인</h2>
          <p>설치와 서버 기동을 마친 뒤 전산 담당자와 교수자가 시험 계정으로 진행하세요.
          같은 요청 폴더의 <code>verified/status.json</code>과
          <code>verified/classroom/receipt.json</code>이 필요합니다.</p>
          <p><a class="clock" id="open-lab" href="lab/START.html">실습실 인수 점검 열기 →</a></p>
        </div>
      </section>
"""


def _contents(media, index):
    # Read the two reviewed archives directly. Neither an extracted copy nor a
    # rebuilt receiver can stand in for the executable bound to a shipment.
    _require(index["release"] == RELEASE == field.RELEASE == "81c570880dc0"
             and index["profile"]["school"]["sha256"] == intake.school.ARCHIVE, ERROR)
    original = read_pack(media / intake.ZIP, index["zip_sha256"])
    school = read_pack(media / SCHOOL, intake.school.ARCHIVE)
    receiver = original["tool/" + intake.TOOL]
    guide = original["tool/START.html"]
    _require(digest(receiver) == intake.PIN == index["tool_sha256"]
             and digest(guide) == index["guide_sha256"] and intake.PIN.encode() in guide, ERROR)

    # Only add markup, preserving the intake commands and original style CSP.
    marker = "    </div>\n    <aside"
    page = lab_page.render(media)
    _require(RELEASE.encode() in page and intake.PIN.encode() in page, ERROR)
    files = {"tool/" + intake.TOOL: receiver,
             "tool/START.html": replace_once(guide.decode(), marker, STEP + marker).encode(),
             "tool/lab/START.html": page}
    for name, pin in PINS.items():
        body = school[intake.school.FOLDER + "/" + name]
        _require(digest(body) == pin == index["profile"]["entries"][name] and pin.encode() in page, ERROR)
        files["tool/lab/" + name] = body
    files["tool/SHA256SUMS"] = "".join(
        f"{digest(body)}  {path.removeprefix('tool/')}\n" for path, body in sorted(files.items())).encode()
    return files


def build(media: Path, output: Path, *, check=False):
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir()
             and output.is_absolute() and output.resolve() == output and output.suffix == ".zip"
             and not media.is_relative_to(output) and (not output.is_relative_to(media) or output == media / ZIP)
             and (check or not os.path.lexists(output)), ERROR)
    index = intake._engine._index()
    files = _contents(media, index)
    raw = _bundle(files)
    _require(0 < len(raw) <= 1 << 20, ERROR)
    if not check:
        publish(output, raw)
    _require(read_pack(output, digest(raw)) == files, ERROR)
    return dict(ok=True, release=RELEASE, zip_sha256=digest(raw), zip_bytes=len(raw),
                intake_zip_sha256=index["zip_sha256"], school_zip_sha256=intake.school.ARCHIVE,
                intake_sha256=intake.PIN, lab_sha256=PINS["Lab.pyz"], seat_sha256=PINS["Seat.pyz"],
                guide_sha256=digest(files["tool/START.html"]), page_sha256=digest(files["tool/lab/START.html"]),
                includes_order=False, includes_ledger=False, orders_created=0,
                production_approved=False, redistribution_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        intake.order.intake.environment()
        result = build(args.media, args.output or args.media / ZIP, check=args.check)
    except (OSError, RuntimeError, KeyError, ValueError, BadZipFile):
        cli.error(ERROR)
    print(json.dumps(result, sort_keys=True, indent=2))
