"""Read the pinned Mac classroom records and optionally the matching portal and VSIX.

Nothing is installed, extracted to disk or started. Signatures and school approval remain separate.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_portal_candidate import verify
from scripts.ide.build_receipt_vsix import FOLDER, NAME, README, VERSION, VSIX_PIN
from scripts.ide.check_macos_progress import _contents
from scripts.qa_files import _cli_path, _read, _require

EVIDENCE = ROOT / "docs/testing/assets/seat143"
RECORDS = "265481acfdffc117f4ce4bc5db177692264509cf252a5f46491d56e0a5423fdb"
CANDIDATE = "bf90555207e2e5a54a251d6ae01c491a0e8e1655c8076cd6344b0c04f2844582"
PORTAL = "Autograde-Portal-Review-4d5bfa436284"


def _records(folder):
    listing = _read(folder / "SHA256SUMS", 8192)
    _require(sha256(listing).hexdigest() == RECORDS, "검증 기록 목록이 다릅니다.")
    rows = {}
    for line in listing.decode().splitlines():
        digest, name = line.split("  ")
        raw = _read(folder / name, 65536)
        _require(sha256(raw).hexdigest() == digest, "검증 기록이 다릅니다. " + name)
        if name.endswith(".json"):
            rows[name] = json.loads(raw)
    guide = _read(ROOT / "docs/guide/vscode-receipt.html", 1 << 20)
    _require(sha256(guide).hexdigest() == rows["guide.json"]["guide_sha256"], "학생용 안내서를 다시 확인하세요.")
    return rows


def _artifacts(media, server):
    folder = media / PORTAL
    verify(folder / "candidate", CANDIDATE)
    _require(json.loads(_read(folder / "summary.json", 4096)) == server, "서버 검증 결과가 다릅니다.")
    archive = media / FOLDER
    package = _read(archive / NAME, 8 << 20)
    _require(sha256(package).hexdigest() == VSIX_PIN, "VSIX 지문이 다릅니다.")
    _require(_read(archive / "README.txt", 8192) == README and
             _read(archive / "SHA256SUMS", 4096) ==
             f"{sha256(README).hexdigest()}  README.txt\n{VSIX_PIN}  {NAME}\n".encode(),
             "VSIX 안내와 지문 목록을 확인하세요.")
    _, files = _contents(BytesIO(package), "extension/", version=VERSION)
    _require(len(files) == 245, "실행 파일 수가 다릅니다.")


def check(media=None, evidence=EVIDENCE):
    data = _records(evidence)
    server = data["server/summary.json"]
    _require(server["candidate_sha256"] == CANDIDATE and server["scratch_removed"], "서버 설치판을 확인하세요.")
    if media is not None:
        _artifacts(media, server)
    removed = data["superseded.json"]["bytes"]
    for name in ("first/cleanup.json", "rebuild/summary.json"):
        build = data[name]
        _require(build["vsix_sha256"] == VSIX_PIN and build["passed"] and build["tests"] == 935
                 and build["scratch_removed"] and not build["production_approved"], "VSIX 빌드 기록을 확인하세요.")
        removed += build["temporary_file_bytes"]
    editions = {}
    for name in ("standard", "google"):
        log = data[name + "/summary.json"]
        download = data["operator.json"][name]
        _require(download["download_verified"] and download["sha256"] == log["archive_sha256"]
                 and download["existing_folder_preserved"], "설치 안내 화면의 다운로드 기록을 확인하세요.")
        _require(log["passed"] and log["synthetic"] and not log["production_approved"]
                 and log["archive_sha256"] == server["installers"][name] and log["vsix_sha256"] == VSIX_PIN
                 and log["unique_receipts"] == 4 and log["other_student_submissions"] == 0
                 and log["same_key_and_payload"] and log["dashboard_matched"] and log["portal_matched"]
                 and [(row["score"], row["previous_best"]) for row in log["scores"]] ==
                 [(60, None), (100, 60), (60, 100), (100, 100)], "과제 접수 결과를 확인하세요.")
        removed += log["bytes"]
        editions[name] = dict(uploads=sum(x["uploads"] for x in log["scenarios"]),
                              receipts=log["unique_receipts"], empty_dirs=log["retained_empty_directories"])
    return dict(verified=True, media_checked=media is not None, version=VERSION, editions=editions,
                temporary_file_bytes=removed, production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=_cli_path, help="두 서버 설치판과 VSIX를 보관한 공통 상위 폴더")
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.media), sort_keys=True))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"대조 실패 · {exc}\n")
