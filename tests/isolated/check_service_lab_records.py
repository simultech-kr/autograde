"""Compare retained Mac classroom checks without running a service or opening an institution file."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]

import check_attachment_update as archived
from scripts import build_service_lab_tools as lab
from scripts.classroom_accept.seat import LABELS
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require

PROOF = ROOT / "docs/testing/assets/grade227/live"
TRIAL = "7092c3e9332a637b9f242488dc938b56f4cc9345155327e5facf678c6ff91594"
PINS = {
    "standard": "cbd46a0932069257452c03a50adc9195ace164dbe03d688a8ea73ce047f39e5a",
    "google": "866ee43ec7513b2f71ee76d018014c8b18820ca56bccbf2c5071fa873b868cdb",
}
ERROR = "신규 설치 리허설의 도구와 보관한 합성 수업 기록을 확인하세요."


def digest(blob):
    return sha256(blob).hexdigest()


def checked(edition, folder=PROOF):
    # The pinned test input is the full, normalized JSON, including all
    # sample strings and field types. Never accept additional live data.
    raw = _read(folder / (edition + ".json"), 64 << 10)
    _require(digest(raw) == PINS[edition], ERROR)
    row = json.loads(raw, object_pairs_hook=_unique)
    _require(row["edition"] == edition and row["release"] == lab.RELEASE and row["target"] == "macos-arm64"
             and row["trial_sha256"] == TRIAL and row["lab_sha256"] == lab.LAB_PIN
             and row["seat_sha256"] == lab.SEAT_PIN and row["archive_sha256"] == lab.release.INSTALLERS[edition, 2]
             and row["verified_backups"] == 2 and row["python_validation"] == [100, 0]
             and row["readiness_passed"] == 7 and row["latest"] == 60 and row["previous_best"] == 100
             and row["report_versions"] == 3 and row["retained_empty_directories"] == 4
             and type(row["bytes"]) is int and 0 < row["bytes"] < 1 << 34, ERROR)
    yes = ("passed", "stopped", "synthetic", "fixtures_normalized", "local_docker", "local_https", "mfa",
           "seat_folders_removed", "wrong_digest_refused", "distinct_seat_runs", "tls_failure_and_recovery",
           "privileged_diagnostics_denied", "peer_isolated")
    no = ("physical_seats", "external_provider", "production_approved", "scratch_removed")
    _require(all(row[key] is True for key in yes) and all(row[key] is False for key in no), ERROR)
    samples = row["fixtures"]
    report = samples["report"]
    _require(report["edition"] == edition and report["release"] == lab.RELEASE and report["ok"] is True
             and report["scope"] == "live" and report["installation"] == report["packages"] == "verified"
             and report["present"] == {"standard": 79, "google": 87}[edition]
             and report["tools"] == 1 and report["optional"] == 32
             and report["routes"] == "passed" and report["notices"] == 5 and len(LABELS) == 8, ERROR)
    for seat, state in (("A", "ok"), ("tls", "tls"), ("B", "ok")):
        result = samples[seat]
        _require(result["room"] == report["room"] and result["seat"] == ("A" if seat == "A" else "B")
                 and result["ok"] is (state == "ok") and result["checks"] == dict.fromkeys(LABELS, state), ERROR)
    ops = samples["operations"]
    _require(ops["installation"]["fingerprint"] == lab.MANIFESTS[edition][:16]
             and ops["readiness"]["state"] == "ready" and ops["readiness"]["python_available"] is True, ERROR)
    cards = {r["id"]: r for r in ops["readiness"]["checks"]}
    _require(len(cards) == 7 and all(card["state"] == "ok" for card in cards.values())
             and cards["validation"]["reasons"] == ["python_passed"], ERROR)
    return row


def verify(media, *, compare=True):
    _require(digest(_read(HERE / "check_service_lab_live.py", 64 << 10)) == TRIAL, ERROR)
    _, _, release = archived.material(media)
    _require(release["target_commit"] == lab.release.COMMITS[2]
             and tuple(map(digest, lab.tools(media))) == (lab.LAB_PIN, lab.SEAT_PIN), ERROR)
    rows = {key: checked(key) for key in PINS}
    total = dict(release=lab.RELEASE, target="macos-arm64", installations=len(rows),
                 installed_boms={key: row["installed_bom_sha256"] for key, row in rows.items()},
                 local_seats_checked=2 * len(rows), tls_recoveries=len(rows), teacher_diagnostics_denied=len(rows),
                 ready_cards=sum(r["readiness_passed"] for r in rows.values()),
                 submission_pairs=len(rows), verified_backups=sum(r["verified_backups"] for r in rows.values()),
                 temporary_file_bytes=sum(r["bytes"] for r in rows.values()),
                 retained_empty_directories=sum(r["retained_empty_directories"] for r in rows.values()),
                 lab_sha256=lab.LAB_PIN, seat_sha256=lab.SEAT_PIN, physical_seats=False, external_provider=False,
                 synthetic=True, local_https=True, verified=True, production_approved=False)
    if compare:
        _require(_read(PROOF / "summary.json", 65536) == (json.dumps(total, sort_keys=True, indent=2) + "\n").encode(),
                 ERROR)
    return total


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--verify", action="store_true", help="Also match the retained summary")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        cli.error("Use Python 3.12 -ISB with assertions enabled")
    print(json.dumps(verify(args.media, compare=args.verify), sort_keys=True, indent=2))
