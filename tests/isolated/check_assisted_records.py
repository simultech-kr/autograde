"""Replay maintenance evidence without creating a new test installation or VM."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_assisted_update as kit
from scripts.pack_assisted_update import pack
from scripts.portal_update.assisted_diagnostics import CATALOG, failure
from scripts.qa_files import _cli_path, _read, _regular, _require

RECORDS = ROOT / "docs/testing/assets/seat172"


def compare(folder, manifest):
    entries = {}
    for line in _read(manifest, 131072).decode().splitlines():
        digest, name = line.split("  ", 1)
        path = Path(name)
        _require(re.fullmatch("[0-9a-f]{64}", digest) and path.as_posix() == name
                 and not path.is_absolute() and ".." not in path.parts and name not in entries,
                 "기록의 경로나 지문을 확인하세요.")
        with _regular(folder / path) as (stream, size):
            _require(size and file_digest(stream, "sha256").hexdigest() == digest, "저장한 파일과 다릅니다. " + name)
        entries[name] = digest
    _require(entries, "빈 파일 목록입니다.")
    return entries


def read(name):
    return json.loads(_read(RECORDS / name, 65536))


def lesson(edition):
    summary = _read(RECORDS / (edition + ".json"), 65536)
    trial = json.loads(summary)
    support = read(edition + "-support.json")
    baseline = json.loads(_read(RECORDS.parent / "seat170" / (edition + ".json"), 65536))
    _require(trial["operator_zip"] == edition and trial["passed"] and trial["synthetic"]
             and not trial["production_approved"] and trial["updater_sha256"] == kit.PIN
             and trial["bytes"] > 0 and trial["current"] == [60, 100] and trial["previous_best"] == [100, 60]
             and dict(baseline, updater_sha256=kit.PIN, bytes=trial["bytes"]) == trial,
             "모의 수업 또는 갱신 전후 결과가 다릅니다.")
    _require(support["edition"] == edition and support["summary_sha256"] == sha256(summary).hexdigest()
             and support["synthetic"] and not support["production_approved"], "진단 결과와 수업이 다릅니다.")
    for op, row in zip(("upgrade", "rollback"), support["checked_refusals"], strict=True):
        elapsed = row["elapsed_seconds"]
        reference = failure(op, "backup_mismatch · backup_not_latest · synthetic", elapsed=elapsed)
        _require(type(elapsed) is int and row == dict(reference, cpu="arm64", platform="darwin"),
                 "오래된 백업 거부 결과가 다릅니다.")


def replay(media=None):
    proof = compare(RECORDS, RECORDS / "SHA256SUMS")
    sources = compare(ROOT, RECORDS / "source.sha256")
    for edition in ("standard", "google"):
        lesson(edition)
    runs = [read(n) for n in ("verified-tests.json", "supplement.json")]
    _require(all(r["skipped"] == 0 and r["temporary_removed"] and not r["production_approved"]
                 and r["tests"].items() <= sources.items() for r in runs)
             and not runs[0]["tests"].keys() & runs[1]["tests"].keys(), "회귀 시험 목록을 확인하세요.")
    guide = read("guide.json")
    linux = read("linux.json")
    _require(kit.PIN == guide["updater_sha256"] == linux["updater_sha256"] and guide["passed"]
             and guide["layouts"] == 64 and guide["codes_per_page"] == len(CATALOG)
             and guide["direct_code_link"] and guide["external_requests"] == 0
             and len(guide["images"]) == 3 and guide["images"].items() <= proof.items()
             and linux["passed"] and linux["scratch_removed"] and linux["container_removed"]
             and linux["cli"] == ["UPD-ARGUMENT", "UPD-ROOT", "UPD-RECOVER"]
             and linux["simulated"] == ["UPD-WEB-SIGNAL", "UPD-RECEIPT"], "화면 또는 Ubuntu 진단 결과를 확인하세요.")
    if media:
        compare(media, RECORDS / "media.sha256")
        pack(media / kit.FOLDER, check=True)
    return dict(matched=True, sources=len(sources), regression=sum(r["passed"] for r in runs),
                media_checked=bool(media), layouts=guide["layouts"], new_installations=0, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--media", type=_cli_path)
    args = cli.parse_args()
    try:
        print(json.dumps(replay(args.media), sort_keys=True))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        cli.error(str(exc))
