"""Compare the saved Mac grading drills with their actual delivery bytes. No installation."""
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

from scripts import build_grading_check as kit
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import classwork_release as release
from scripts.qa_files import _cli_path, _read

RECORDS = ROOT / "docs/testing/assets/grade220"
IMAGE = ("docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:"
         "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")
ROUTES = ("api", "api_route", "instructor_login", "instructor_portal", "next",
          "student_bootstrap", "student_portal", "web")


def _require(ok):
    if not ok:
        raise ValueError("채점 점검기의 보관 기록과 원본이 일치하지 않습니다.")


def _record(path):
    raw = _read(path, 1 << 16)
    data = json.loads(raw)
    _require(type(data) is dict and raw == (json.dumps(data, sort_keys=True, indent=2) + "\n").encode())
    return data


def _expected(media, tool, edition, number):
    commit = release.COMMITS[number]
    folder = media / ("Autograde-Portal-Review-" + commit[:12]) / "candidate/portal"
    raw = _read(folder / f"Autograde-Portal-{edition}.zip", 34 << 20)
    pin = sha256(raw).hexdigest()
    _require(pin == release.INSTALLERS[edition, number])
    with ZipFile(BytesIO(raw)) as archive:
        payload = sha256(archive.read(edition + ".tar.gz")).hexdigest()
    files = verified_server(BytesIO(raw), edition, payload)
    info = json.loads(files["RELEASE.json"])
    manifest = json.loads(files["source/.autograde-source-manifest.json"])
    prefix = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    wheel, = [sha256(data).hexdigest() for key, data in files.items() if key.endswith(".whl")]
    _require(info["source_commit"] == commit and info["modified"] is False and wheel == info["wheel_sha256"])
    routes = {kind: dict.fromkeys(ROUTES, True) for kind in ("internal", "https")}
    recovery = dict(phase="sandbox_execution_failed", sandbox_unavailable=True, earlier_score_absent=True,
                    same_receipt=True, duplicate_denied=True, instructor_confirmed=True,
                    receipt_location_verified=True, interrupted_exit=1, duplicate_status=409)
    probes = [dict(scope=scope, published=int(scope == "receipt"), status="clear")
              for scope in ("institution", "course", "receipt")]
    return dict(tool_sha256=tool, source_commit=commit, modified=False, source_files=len(manifest),
                release_id="classroom-" + prefix, archive_sha256=pin, wheel_sha256=wheel, operator_zip=edition,
                google_available=edition == "google", platform="macos", image=IMAGE, worker_count=2,
                routes=[routes], recovery=recovery, probes=probes, grading_rows_unchanged=True,
                schema=29, receipts=1, published=1, retries=1, synthetic_result=100, student_result_verified=True,
                stopped=True, integrity_checked=True, passed=True, synthetic=True, local_https=True,
                production_approved=False)


def compare(record, expected):
    amount = record.get("bytes")
    _require(type(amount) is int and 0 < amount < 2**32)
    cleanup = (dict(scratch_removed=True) if record.get("scratch_removed") is True
               else dict(scratch_removed=False, retained_empty_directories=4))
    # JSON booleans and numbers must remain distinct.
    _require(json.dumps(record, sort_keys=True) == json.dumps(dict(expected, bytes=amount, **cleanup), sort_keys=True))
    return amount


def verify(media):
    package = kit.build(media / (kit.NAME + ".zip"), check=True)
    _require(json.dumps(_record(RECORDS / "package.json"), sort_keys=True) == json.dumps(package, sort_keys=True))
    cases = {}
    for edition, number in release.INSTALLERS:
        spec = f"{release.COMMITS[number][:12]}-{edition}"
        expected = _expected(media, package["tool_sha256"], edition, number)
        cases[spec] = compare(_record(RECORDS / (spec + ".json")), expected)
    _require(len(cases) == 4)
    return dict(verified=True, synthetic=True, production_approved=False, installed_now=False,
                originals=len(cases), mac_drills=len(cases), temporary_file_bytes=sum(cases.values()),
                tool_sha256=package["tool_sha256"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", default=ROOT.parent / "output", type=_cli_path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.media), sort_keys=True, indent=2))
    except (ValueError, OSError, KeyError, TypeError, RuntimeError):
        parser.error("점검기 ZIP, 두 판의 설치 파일과 합성 수업 기록을 대조하세요.")
