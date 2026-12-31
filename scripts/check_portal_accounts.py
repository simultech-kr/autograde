"""Compare sealed classroom trial records without reinstalling or executing the portal."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.check_portal_snapshot import REVIEW, check
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _read, _require


RECORDS = ROOT / "docs/testing/assets/seat169"
PINS = {
    "candidate": "8ad6d3428cb816235ac4e0196ca51818feff5d4b239af18e0ffa01b85f6b8810",
    "standard": "d193e810fdc6642930e77ba2b44d2bd9397fc51e6413f29715f4c951839d070f",
    "google": "3c2725b9714fda53a58e10fcce9bee32937d3192a28c8fb3c439efdd3395695a",
    "landing": "ca23b9edcf46bcbb62d549ef5cfd9ec9d967fd5c5ef3bbfb8bfe54b27aa41f52",
}
ERROR = "설치 시험 기록과 6927bcf50145 검토판을 확인하세요. 기존 파일은 유지됩니다."


def _record(name):
    raw = _read(RECORDS / (name + ".json"), 65536)
    _require(sha256(raw).hexdigest() == PINS[name], ERROR)
    data = json.loads(raw, object_pairs_hook=_unique)
    _require(data["source_commit"] == REVIEW.revision and data["passed"] is True
             and data["production_approved"] is False, ERROR)
    return data


def compare(candidate=None):
    """Only sealed records are trusted. Never count an arbitrary local summary as a pass."""
    build, landing = _record("candidate"), _record("landing")
    _require(build["candidate_sha256"] == REVIEW.candidate and build["inputs_sha256"] == REVIEW.inputs_sha256
             and build["scratch_removed"] and landing["external_requests"] == 0, ERROR)
    receipts = {}
    for edition in ("standard", "google"):
        trial = _record(edition)
        pin = build["installers"][edition]
        _require(pin == landing["sha256"][f"Autograde-Portal-{edition}.zip"] == trial["installer_sha256"]
                 and trial["operator_zip"] == edition and trial["candidate_sha256"] == REVIEW.candidate
                 and trial["results_after_disconnect"] and trial["ide_disconnect_http"] == 401, ERROR)
        receipts[edition] = dict(zip_sha256=pin, current=trial["current"], prior_best=trial["prior_best"])
    if candidate is not None:
        check(candidate, release=REVIEW.revision[:12])
    return dict(records_match=True, candidate_checked=candidate is not None, source_commit=REVIEW.revision,
                prior_installations=receipts, installed_now=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description="설치 없이 이전 모의 수업 기록을 확인합니다.", allow_abbrev=False)
    parser.add_argument("--candidate", action="append", type=Path, help="소스와 두 설치판이 든 candidate 절대 경로")
    paths = parser.parse_args().candidate or []
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and (not paths or len(paths) == 1 and paths[0].is_absolute())):
        parser.error("python3.12 -ISB scripts/check_portal_accounts.py [--candidate /absolute/path/candidate]")
    os.umask(0o077)
    try:
        print(json.dumps(compare(paths[0] if paths else None), sort_keys=True))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        raise SystemExit(ERROR) from None
