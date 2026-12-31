"""Prepare or recheck the small Ubuntu shared-seat review set without issuing an order."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_guided_delivery as guided
from scripts import build_publication_handoff as classroom
from scripts import ubuntu_course_review as review, ubuntu_handover as handover
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import SEAT, resolve

ERROR = "기존 자료와 검토한 판이 다릅니다. 원본과 수령 자료를 보존하고 지문을 확인하세요."


def _check(path, read_only):
    present = os.path.lexists(path)
    _require(present or not read_only, f"{path.name} 파일 또는 폴더가 없습니다.")
    _require(not path.is_symlink(), ERROR)
    return present


def _component(path, raw, read_only):
    if not _check(path, read_only):
        _write(path, raw)
    _require(_read(path, len(raw)) == raw, ERROR)
    return sha256(raw).hexdigest()


def prepare(media, *, check=False):
    """Validate prior steps in order. Never overwrite a path or materialize the four orders."""
    classroom.shared._folder(media)
    profile = resolve(SEAT)
    operations = media / (profile.kit + ".zip")
    base = media / profile.catalog
    intake = media / ("Autograde-Ubuntu-Intake-" + SEAT)
    result = dict(release=SEAT, production_approved=False, orders_created=0)
    result["operations"] = classroom.ops.publish(media, operations, _check(operations, check), release=SEAT)
    result["classroom_manifest"] = classroom.catalog(media, base, check=_check(base, check), release=SEAT)
    result["delivery_manifest"] = guided.catalog(media, intake, check=_check(intake, check), release=SEAT)
    result["intake_sha256"] = sha256(_read(intake / "SHA256SUMS", 4096)).hexdigest()
    _require(result["intake_sha256"] == guided.SEAT_CATALOG_PIN, ERROR)
    probe = guided.preflight(media, release=SEAT)
    _require(sha256(probe).hexdigest() == guided.SEAT_PINS["ubuntu_course_preflight.py"], ERROR)
    result["preflight"] = _component(media / f"Autograde-Ubuntu-Preflight-{SEAT}.py", probe, check)
    result["readiness"] = _component(media / f"Autograde-Ubuntu-Readiness-{SEAT}.html",
                                     review.render(base, release=SEAT), check)
    result["handover"] = _component(media / f"Autograde-Ubuntu-Handover-{SEAT}.html",
                                    handover.render(media, intake, release=SEAT), check)
    return result


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--check", action="store_true", help="파일 생성 없이 전체 결과만 확인")
    options = cli.parse_args()
    os.umask(0o077)
    try:
        result = prepare(options.media, check=options.check)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
