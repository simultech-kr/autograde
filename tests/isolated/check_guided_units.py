"""Run the recipient regression suite in one private scratch directory."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.maintenance import qa_run, stable_run
from scripts.ubuntu_release import BOARD, COURSE, SEAT, resolve
from scripts.qa_files import _cli_path, _read, _require

MODULES = ["guided_delivery", "guided_handout", "installed_check", "operations_identity",
           "publication_handoff", "publication_handout", "ubuntu_course_preflight",
           "ubuntu_release", "stable_run", "institution_receiving", "install_assist_bundle"]


BOARD_EXTRA = ["board_guided_delivery", "qa_run", "publication_install", "publication_operations",
               "publication_lesson", "publication_amd64", "install_assist", "install_assist_storage"]


SEAT_EXTRA = ["seat_guided_delivery", "seat_x86_update", "guided_units_retry", "seat_intake"]


def run(media, output, release=COURSE):
    modules = MODULES + BOARD_EXTRA if release in (BOARD, SEAT) else MODULES
    if release == SEAT:
        modules += SEAT_EXTRA
    os.umask(0o077)
    # A correction may change the test implementation. Never adopt another release,
    # different medium, suite, path or a modified failed tree as this suite's scratch.
    profile = resolve(release)
    basis = ["guided-units-v1", profile.revision, profile.verification, modules]
    retry_key = sha256(json.dumps(basis, separators=(",", ":")).encode()).hexdigest()
    with stable_run.attempt(output, media, retry_key=retry_key) as (scratch, proof):
        if scratch is None:
            print("이전 통과 기록을 확인하고 보류된 임시 사본을 정리했습니다. 시험은 다시 실행하지 않았습니다.")
            return
        total = qa_run.run_tests(ROOT, media, scratch, modules)
        proof.update(passed=True, production_approved=False, modules=modules,
                     tests=total, skipped=0, failed=0, errors=0)
    _require(set(os.listdir(output)) == {"verified.json", "summary.json"}
             and json.loads(_read(output / "summary.json", 8192)) == dict(proof, scratch_removed=True),
             "임시 자료가 사용 중입니다. 정리 기록을 확인하세요.")
    print(f"{total} tests passed. Temporary files removed.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("media", "output"):
        parser.add_argument("--" + flag, type=_cli_path, required=True)
    parser.add_argument("--release", choices=(BOARD, COURSE, SEAT), default=COURSE)
    run(**vars(parser.parse_args()))
