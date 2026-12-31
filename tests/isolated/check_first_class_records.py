"""Verify first-class release evidence offline without extracting any installation."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_first_start_records as earlier
from scripts.qa_files import _read, _require


ROOT = earlier.ROOT
PROOF = earlier.ASSETS / "seat153"
PIN = "4747ec622bb756fcd5391c8da16613780ce51394ad47582c83a13c3fb13a619b"
ERROR = "첫 수업 설치 검토판의 지문과 검증 기록을 확인하세요."


def record(name):
    data = json.loads(_read(PROOF / (name + ".json"), 128 << 10))
    _require(data["passed"] is True and data["production_approved"] is False, ERROR)
    return data


def historical_sources():
    # Apply successive reverse deltas to private copies only. No reconstructed
    # code is imported. Each layer must match the original recorded hashes.
    legacy = earlier.ASSETS / "seat151"
    layers = (
        (PROOF / "previous.diff", [earlier.PROOF / "source.sha256"]),
        (earlier.PROOF / "previous.diff", [legacy / "source.sha256",
                                           earlier.ASSETS / "seat151-x86/source.sha256"]),
        (legacy / "previous.diff", [legacy / "previous.sha256"]),
    )
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve(strict=True)
        levels = []
        for delta, manifests in layers:
            expected = {}
            for manifest in manifests:
                for line in _read(manifest, 1 << 20).decode().splitlines():
                    pin, name = line.split("  ")
                    _require(name.startswith(("scripts/", "tests/", "src/autograde/", "docs/testing/assets/seat149/"))
                             or name == "docs/operations/first-start.md", ERROR)
                    _require(".." not in Path(name).parts and expected.setdefault(name, pin) == pin, ERROR)
                    dest = root / name
                    if not dest.exists():
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(_read(ROOT / name, 4 << 20))
            levels.append((delta, expected))
        for delta, expected in levels:
            subprocess.run(["git", "apply", "--reverse", "--whitespace=nowarn", "-"],
                           input=_read(delta, 1 << 20), cwd=root, check=True)
            for name, pin in expected.items():
                _require(sha256(_read(root / name, 4 << 20)).hexdigest() == pin,
                         f"이전 검증 파일의 지문을 확인하세요. {name}")
            print("Earlier QA source list", len(expected))


def check():
    candidate, browser = record("candidate"), record("landing")
    _require(candidate["candidate_sha256"] == PIN and candidate["scratch_removed"]
             and candidate["inputs_sha256"] == "b77b4417ca17935cc5e96a830cc9c1f0e282c9e73f09a6cd43a0ae22fd6d4ea8"
             and candidate["source_commit"] == browser["source_commit"] == "7b9bba1fb0d4bc338b3d550fa9dc98d0f45dd409"
             and browser["external_requests"] == 0 and browser["downloads"] == browser["views"] == 16
             and browser["keyboard"] and browser["purposes"] == ["fresh", "replacement"]
             and browser["widths"] == [375, 1366] and browser["themes"] == ["light", "dark"], ERROR)
    kit = sha256(earlier.build_bundle()).hexdigest()
    removed = 0
    for edition in ("standard", "google"):
        info = record(edition)
        _require(candidate["installers"][edition] == info["archive_sha256"] == info["installer_sha256"]
                 == browser["sha256"]["Autograde-Portal-" + edition + ".zip"]
                 and info["candidate_sha256"] == PIN and info["source_commit"] == candidate["source_commit"]
                 and info["operator_zip"] == edition and info["google_available"] == (edition == "google")
                 and info["first_admin"] == ["create", "create", "resume", "ready", "service-active", "ready"]
                 and info["trial_downloads"] == 4 and info["trial_kit_sha256"] == kit
                 and info["roster_activated"] == info["distinct_pdfs"] == info["distinct_marks"] == 2
                 and info["assignment"] == "python-addition" and info["submissions"] == 2
                 and info["current"] == 60 and info["prior_best"] == 100
                 and info["routes"] and all(len(group) >= 8 and all(group.values())
                     for row in info["routes"] for group in (row["https"], row["internal"]))
                 and all(info[key] is True for key in ("launchd_log_simulated", "no_spurious_lock",
                         "premature_start_blocked", "duplicate_prevented", "local_https", "synthetic",
                         "mfa_verified", "second_student_no_submission", "drafts_hidden", "private_column_hidden"))
                 and not info["modified"] and info["retained_empty_directories"] == 4
                 and info["bytes"] > 0, ERROR)
        removed += info["bytes"]
    for name, count in (("regression", 547), ("kit", 390), ("compatibility", 239)):
        item = record(name)
        _require(item["scratch_removed"] and item["tests"] == count, ERROR)
    print("Verified first-class installers and local HTTPS sessions. Temporary bytes removed", removed)


if __name__ == "__main__":
    historical_sources()
    earlier.check()
    check()
