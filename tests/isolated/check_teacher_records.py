"""Check only saved records and optional media. No server, install, or other writes."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_portal_candidate import verify
from scripts.ide.build_vscode_candidate import NAME, README
from scripts.qa_files import _cli_path, _read, _require

EVIDENCE = ROOT / "docs/testing/assets/seat144"
RECORDS = "ddbdebc20032cef06655dba45cf538ad00c60d290ad2d32896c2c2f3f2a76c82"
OUTCOMES = ["student_declined", "submission_unconfirmed", "cancelled",
            "submission_received", "submission_unconfirmed", "submission_unconfirmed"]


def check(media=None, evidence=EVIDENCE):
    manifest = _read(evidence / "SHA256SUMS", 8192)
    _require(sha256(manifest).hexdigest() == RECORDS, "검증 기록 목록이 다릅니다.")
    records = {}
    for entry in manifest.decode().splitlines():
        digest, name = entry.split("  ")
        raw = _read(evidence / name, 65536)
        _require(sha256(raw).hexdigest() == digest, "검증 기록이 다릅니다. " + name)
        if name.endswith(".json"):
            records[name] = json.loads(raw)
    guide = _read(ROOT / "docs/guide/teacher-submit.html", 1 << 20)
    _require(sha256(guide).hexdigest() == records["handout.json"]["guide_sha256"], "학생 안내서를 확인하세요.")

    def trial(name):
        saved = records[name + "/summary.json"]
        checked = records[name + "/verified.json"]
        clean = saved == dict(checked, scratch_removed=True)
        empty = (name in ("standard", "google", "pilot")
                 and saved == dict(checked, scratch_removed=False, retained_empty_directories=4))
        _require(saved["passed"] and not saved["production_approved"] and (clean or empty),
                 "검사와 정리 결과를 확인하세요. " + name)
        return saved

    portal = trial("server")
    first, repeat = trial("first"), trial("rebuild")
    pin = first["vsix_sha256"]
    _require(pin == repeat["vsix_sha256"] == repeat["expected_vsix_sha256"]
             and first["tested_js_sha256"] == repeat["tested_js_sha256"], "VSIX 재빌드가 일치하지 않습니다.")
    logical = first["temporary_file_bytes"] + repeat["temporary_file_bytes"] + trial("pilot")["bytes"]
    logical += sum(row["bytes"] for key in ("superseded.json", "retired.json") for row in records[key])
    for edition, archive in portal["installers"].items():
        session = trial(edition)
        _require(session["archive_sha256"] == archive == records["operator.json"][edition]["sha256"]
                 and session["vsix_sha256"] == pin and session["source_commit"] == portal["source_commit"]
                 and session["operator_zip"] == edition and session["unique_receipts"] == 4
                 and session["other_student_submissions"] == 0 and session["reopened_scores"] == [60, 100]
                 and session["dashboard_matched"] and session["portal_matched"]
                 and [(s["score"], s["previous_best"]) for s in session["scores"]]
                 == [(60, None), (100, 60), (60, 100), (100, 100)], "점수 또는 설치판을 확인하세요.")
        _require([(c["result_code"], c["receipt_matched"]) for c in session["commands"]]
                 == [(outcome, outcome == "submission_received") for outcome in OUTCOMES],
                 "교수자 요청과 접수 기록이 다릅니다.")
        logical += session["bytes"]
    if media is not None:
        folder = media / ("Autograde-Portal-Review-" + portal["source_commit"][:12])
        verify(folder / "candidate", portal["candidate_sha256"])
        _require(json.loads(_read(folder / "summary.json", 4096)) == portal, "포털 설치판이 다릅니다.")
        package = media / first["retained"]
        _require(package.name == NAME and sha256(_read(package, 8 << 20)).hexdigest() == pin
                 and _read(package.parent / "README.txt", 8192) == README
                 and _read(package.parent / "SHA256SUMS", 4096)
                 == f"{sha256(README).hexdigest()}  README.txt\n{pin}  {NAME}\n".encode(),
                 "VSIX와 안내서를 확인하세요.")
    return dict(passed=True, media_checked=media is not None, extension=first["version"],
                server=portal["source_commit"][:12], retired_file_bytes=logical, production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=_cli_path)
    print(json.dumps(check(parser.parse_args().media), sort_keys=True))
