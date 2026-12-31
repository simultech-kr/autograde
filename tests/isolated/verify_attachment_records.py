"""Check archived transfer/restore results without starting a classroom or installing anything."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.classroom_wait_metrics import match, summarize
from scripts.maintenance import portal_freshness as review
from scripts.qa_files import _cli_path, _read, _require
from tests.isolated import check_practice_build as build

U = build.ASSETS
OLD = U.parent / "grade224"
PREVIOUS = "6b3d45cbb89947a48a6fd958c6c510796ae899b7c3c1d3de265d495eec3a76ad"
ERROR = "기존 증빙과 설치본, 수업별 전송 결과를 확인하세요."
HISTORY = {
    221: "a4d8617a25a57d0bb859c544eb3d820766f5663890ac64573fd2ca9da7b3cfb8",
    222: "26722b94b37b9dfe5252cef2c57636ef59dd66c63b9506fe89690b7120725ee4",
    223: "c92b77c3bea1196d0e4a4492667d4df6e57cd89123e716e1fc74dc42de691567",
    224: "2ec636873487d1df87289b699c59142236a46dfc0fecb490fb0ffdac9a82e66b",
}


def digest(data):
    return sha256(data).hexdigest()


def previous(media):
    raw = _read(OLD / "package.json", 8192)
    _require(digest(raw) == PREVIOUS, ERROR)
    frozen = review._load(media, json.loads(raw))["inputs"]["installation"]
    files = ("tests/isolated/check_practice_build.py", "tests/isolated/check_wait_class.py",
             "tests/isolated/check_interruptions_release.py", "tests/unit/test_operations_seats_browser.py",
             "scripts/maintenance/current_portal.py")
    copies = {key: U / "previous" / (Path(key).name + ".txt") for key in files}
    counts = {}
    for number, pin in HISTORY.items():
        contents = _read(U.parent / f"grade{number}/source.sha256", 128 << 10)
        _require(digest(contents) == pin, ERROR)
        lines = contents.decode().splitlines()
        for line in lines:
            expected, name = line.split("  ")
            if name in frozen:
                actual = frozen[name]
            else:
                path = copies.get(name, ROOT / name)
                if number in (221, 222) and name == "scripts/maintenance/current_portal.py":
                    path = OLD / "current_portal-e27cbae6b282.py.txt"
                actual = digest(_read(path, 4 << 20))
            _require(actual == expected, f"기존 자료 {number} · {name} 대조 실패")
        counts[str(number)] = len(lines)
    return counts


def read(name):
    return json.loads(_read(U / "final" / (name + ".json"), 128 << 10), object_pairs_hook=review._unique)


def check_class(row, edition, wheel, package):
    def expect(data, **values):
        match({key: data[key] for key in values}, values)

    expect(wheel, archive_sha256=package["installers"][edition], tests=937,
           source_commit=package["source_commit"], edition=edition)
    expect(row, passed=True, synthetic=True, hardware_seats=0, production_approved=False,
           operator_zip=edition, local_https=True, modified=False, source_commit=wheel["source_commit"],
           archive_sha256=wheel["archive_sha256"], wheel_sha256=wheel["wheel_sha256"],
           live_workers=4, worker_count=4, students=40, ide=20, web=20, published=80,
           submissions=80, verified_backup_receipts=80, replays=8, unresolved=[0, 0], stopped=True,
           gradebook_students=40, gradebook_roundtrip=True, replacement_restore=True, mfa=True,
           google_available=edition == "google", deadline_checks=4, exports=["latest", "best"])
    if edition == "google":
        expect(row["google_connection"], synthetic_provider=True, disconnect=True, installed_wheel=True)
    expect(row["restored"], receipts=80, source_downloads=80, other_downloads_denied=40, totals=40,
           report_revisions=6, exports=["latest", "best"], web_sessions_rejected=40,
           ide_sessions_rejected=20, instructor_session_rejected=True, repeat_backup=True)
    item = row["attachment_check"]
    expect(item, verified_downloads=120, faculty_denied=True, bytes_per_zip=6856049)
    panel = item["panel"]
    expect(panel, polling=True, before=[1, 0, 0], after=[41, 0, 0])
    match(item["totals"], [126, 0, 0])
    for width in ("1366", "390"):
        path = U / "final" / edition / (width + ".png")
        match(digest(_read(path, 1 << 20)), panel["screen_sha256"][width])
    match(len(item["waves"]), 3)
    for wave in item["waves"]:
        expect(wave, complete=40, request_ids=40)
        _require(0 < wave["seconds"]["p95"] <= wave["seconds"]["max"] <= 60, ERROR)
    expect(item["browser"], passed=True, contexts=4, downloads=4, initial_requests=4, automatic_retries=0,
           short_fixture_bytes=16384, recovery_requests=2, recovery_downloads=1, last_id_only=True,
           twice_interrupted_requests=2, notice_cleared=True, partial_downloads=0, zip_bytes=item["bytes_per_zip"],
           claims=0, submissions=0, signed_out=4, external_requests=0)
    return {phase: summarize(row[phase], second=phase == "second")["all"]["visible"]
            for phase in ("first", "second")}


def report(media):
    _, inputs = build.inputs(media)
    package = build._saved("final/package.json", build.PACKAGE)
    web, checks = read("web"), read("editions")
    match({key: web[key] for key in inputs}, inputs)
    match(web["counts"], dict(tests=668, **{"pass": 668}, fail=0, cancelled=0, skipped=0, todo=0))
    for data in (web, checks):
        match([data[k] for k in ("passed", "scratch_removed", "production_approved")], [True, True, False])
        match(data["candidate_sha256"], package["candidate_sha256"])
    match([web["typecheck"], web["next_build"], web["offline"]], [True] * 3)
    match([checks["actual_google_signin"], checks["skipped"]], [False, 0])
    times = {key: check_class(read(key), key, checks["editions"][key], package) for key in inputs["editions"]}
    return dict(verified=True, production_approved=False, source=package["source_commit"],
                previous_checks=previous(media), visible_seconds=times)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    args = parser.parse_args()
    print(json.dumps(report(args.media), sort_keys=True))
