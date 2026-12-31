"""Verify six archived installers and both recorded recovery drills without reinstalling."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_operations_check as kit
from scripts.maintenance.grading_records import IMAGE, ROUTES, _record, _require, compare
from scripts.operations_check import profile
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read

RECORDS = ROOT / "docs/testing/assets/grade222"


def _expected(media, tool, edition, number):
    commit = profile.COMMITS[number]
    folder = media / ("Autograde-Portal-Review-" + commit[:12]) / "candidate/portal"
    raw = _read(folder / f"Autograde-Portal-{edition}.zip", 34 << 20)
    pin = sha256(raw).hexdigest()
    _require(pin == profile.INSTALLERS[edition, number])
    with ZipFile(BytesIO(raw)) as archive:
        payload = sha256(archive.read(edition + ".tar.gz")).hexdigest()
    files = verified_server(BytesIO(raw), edition, payload)
    info = json.loads(files["RELEASE.json"])
    manifest = json.loads(files["source/.autograde-source-manifest.json"])
    compact = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    _require(profile.RELEASES[compact] == (edition, number))
    for module in profile.MODULES:
        name = f"src/autograde/{module}.py"
        _require(sha256(files["source/" + name]).hexdigest() == manifest[name])
    prefix = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    wheel, = [sha256(data).hexdigest() for key, data in files.items() if key.endswith(".whl")]
    _require(info["source_commit"] == commit and info["modified"] is False and wheel == info["wheel_sha256"])
    # Archived editions are compatibility inputs, never new live test results.
    if number != 3:
        return None
    routes = {kind: dict.fromkeys(ROUTES, True) for kind in ("internal", "https")}
    recovery = dict(phase="runner_image_missing", interrupted_exit=1, html_verified=True, earlier_score_absent=True,
                    same_receipt=True, teacher_denied=403, duplicate_status=409, instructor_confirmed=True)
    probes = [dict(scope=scope, published=int(scope == "receipt"), status="clear")
              for scope in ("institution", "course", "receipt")]
    return dict(tool_sha256=tool, source_commit=commit, modified=False, source_files=len(manifest),
                release_id="classroom-" + prefix, archive_sha256=pin, wheel_sha256=wheel, operator_zip=edition,
                google_available=edition == "google", platform="macos", image=IMAGE, worker_count=2,
                routes=[routes], recovery=recovery, probes=probes, grading_rows_unchanged=True,
                unresolved=[1, 0], comparisons=[dict(receipts=1, offline_match=True, restored=False,
                                                   report_assigned=False)],
                schema=29, receipts=1, published=1, retries=1, synthetic_result=100, student_result_verified=True,
                stopped=True, integrity_checked=True, passed=True, synthetic=True, local_https=True,
                production_approved=False)


def verify(media):
    package = kit.build(media / (kit.NAME + ".zip"), check=True)
    _require(json.dumps(_record(RECORDS / "package.json"), sort_keys=True) == json.dumps(package, sort_keys=True))
    _require(set(profile.INSTALLERS) == {(k, n) for k in ("standard", "google") for n in (1, 2, 3)})
    cases = {}
    for edition, number in profile.INSTALLERS:
        expected = _expected(media, package["tool_sha256"], edition, number)
        if number == 3:
            cases[edition] = compare(_record(RECORDS / (edition + ".json")), expected)
    return dict(verified=True, synthetic=True, production_approved=False, installed_now=False,
                originals=len(profile.INSTALLERS), mac_drills=len(cases), temporary_file_bytes=sum(cases.values()),
                tool_sha256=package["tool_sha256"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", default=ROOT.parent / "output", type=_cli_path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.media), sort_keys=True, indent=2))
    except (ValueError, OSError, KeyError, TypeError, RuntimeError):
        parser.error("점검기 2판 ZIP, 포털 설치 파일 여섯 개와 최신판 합성 수업 기록을 대조하세요.")
