"""Replay the installed Ubuntu classroom receipts without starting a server or extracting a ZIP."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "tests/isolated"
sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE), str(ROOT), str(ROOT / "src")]
from scripts.qa_files import _read, _require
import check_first_start_records as first
import check_first_class_records as mac
import check_first_class_ubuntu as ubuntu

PROOF = first.ASSETS / "seat154"
ERROR = "첫 수업 Ubuntu 검토판의 검사 기록과 지문을 대조하세요."


def history():
    # Only reconstruct the four previously recorded build inputs in the
    # scratch copy. Older checks keep reading their original manifests.
    with TemporaryDirectory() as scratch:
        stage = Path(scratch).resolve(strict=True)
        legacy = first.ASSETS / "seat151"
        sources = [legacy / "source.sha256", first.ASSETS / "seat151-x86/source.sha256",
                   legacy / "previous.sha256", first.PROOF / "source.sha256"]
        for manifest in sources:
            for line in _read(manifest, 1 << 20).decode().splitlines():
                name = line.split("  ")[1]
                _require(name.startswith(("scripts/", "src/autograde/", "tests/", "docs/testing/assets/seat149/"))
                         or name == "docs/operations/first-start.md", ERROR)
                _require(".." not in Path(name).parts, ERROR)
                output = stage / name
                if not output.exists():
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_bytes(_read(ROOT / name, 4 << 20))
        subprocess.run(["git", "apply", "--reverse", "--whitespace=nowarn", "-"],
                       input=_read(PROOF / "previous.diff", 1 << 20), cwd=stage, check=True)
        original = mac.ROOT
        try:
            mac.ROOT = stage
            mac.historical_sources()
        finally:
            mac.ROOT = original
    first.check()
    mac.check()


def suites():
    for name, cases in (("publication", 267), ("recovery", 255), ("handoff", 50), ("guest", 39)):
        row = json.loads(_read(PROOF / (name + ".json"), 8192))
        _require(row["tests"] == cases and row["passed"] is True and row["production_approved"] is False
                 and row["scratch_removed"] is True, ERROR)


def classrooms():
    hosts = PROOF / "hosts"
    _require(sha256(_read(hosts / "result.json", 8192)).hexdigest() ==
             "74d006b9dc4b11510551f6747de0f5820595998d9c3fb459e494b52f4d3c0e9e", ERROR)
    pins = {}
    for edition in ubuntu.EDITIONS:
        folder = hosts / edition
        record = json.loads(_read(folder / "verified.json", 1 << 20))
        summary = _read(folder / "summary.json", 1 << 20)
        _require(summary == ubuntu.move.encode(dict(record, scratch_removed=True))
                 and not ubuntu.pending_work(folder) and record["edition"] == edition
                 and record["release"] == ubuntu.FIRST_CLASS and record["passed"] is True
                 and all(record[key] is False for key in ("production_approved", "physical_server_verified",
                                                          "actual_google_signin", "source_data_transferred")), ERROR)
        a, b = [ubuntu.decode(row, step) for step, row in enumerate(record["evidence"])]
        _require(a["transfer"] == b["transfer"] and all(a[k] != b[k] for k in ("machine", "boot", "cert"))
                 and a["score"] == record["previous_best"] == 100 and b["score"] == record["current"] == 60, ERROR)
        reports = ubuntu.replay_module().reports(record["evidence"], edition)
        _require(record["reports"] == ubuntu.move.hashes({k: ubuntu.encode(v) for k, v in reports.items()}), ERROR)
        pins[edition] = sha256(summary).hexdigest()
    ubuntu.check_result(hosts, pins)


def media():
    archives = set()
    for edition in ubuntu.EDITIONS:
        for arch in ("arm64", "amd64"):
            row = json.loads(_read(PROOF / "media" / f"{edition}-{arch}.json", 8192))
            _require(row["edition"] == edition and row["arch"] == arch and row["release"] == ubuntu.FIRST_CLASS
                     and row["catalog"] == "6e6ffb50e05cf9dc517ffa20b2b1f7c787cc73cd8a5106ee2fa0e9d68c9203f4"
                     and row["themes"] == ["light", "dark"] and row["widths"] == [375, 1366]
                     and row["production_approved"] is False and row["passed"] is row["scratch_removed"] is True, ERROR)
            archives.add(row["archive"])
    _require(len(archives) == 4, ERROR)


if __name__ == "__main__":
    history()
    suites()
    classrooms()
    media()
