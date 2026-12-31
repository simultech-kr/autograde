"""Read the two first-start checks without expanding an installation or modifying the worktree."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from autograde.instructor_trial_pack import KIT, build_bundle
from scripts.qa_files import _read, _require
from scripts.ubuntu_release import SEAT, resolve


ASSETS = ROOT / "docs/testing/assets"
PROOF = ASSETS / "seat152"
ERROR = "모의 수업 자료와 실행 기록의 일치 여부를 확인하세요."


def digest(data):
    return sha256(data).hexdigest()


def record(name):
    saved = json.loads(_read(PROOF / (name + ".json"), 128 << 10))
    _require(saved["passed"] is True and saved["production_approved"] is False, ERROR)
    return saved


def previous():
    # Reconstruct both earlier QA source lists in an isolated directory. Do
    # not import any reconstructed modules or change signed delivery inputs.
    legacy = ASSETS / "seat151"
    with TemporaryDirectory() as base:
        root = Path(base).resolve(strict=True)
        for index, (manifests, delta) in enumerate((
            ((legacy / "source.sha256", ASSETS / "seat151-x86/source.sha256"), PROOF / "previous.diff"),
            ((legacy / "previous.sha256",), legacy / "previous.diff"),
        )):
            expected = {}
            for file in manifests:
                for row in _read(file, 1 << 20).decode().splitlines():
                    pin, name = row.split("  ")
                    _require(name.startswith(("scripts/", "tests/", "docs/testing/assets/seat149/"))
                             and ".." not in Path(name).parts and expected.setdefault(name, pin) == pin, ERROR)
            patch = _read(delta, 1 << 20)
            for name in expected:
                dest = root / name
                if not dest.exists():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(_read(ROOT / name, 4 << 20))
            subprocess.run(["git", "apply", "--reverse", "--whitespace=nowarn", "-"],
                           input=patch, cwd=root, check=True)
            for name, pin in expected.items():
                _require(digest(_read(root / name, 4 << 20)) == pin, f"이전 소스 지문을 확인하세요. {name}")
            print("Earlier QA source lists", index + 1, len(expected))


def check():
    bundle = build_bundle()
    lesson = record("lesson")
    _require(bundle == _read(PROOF / KIT, 128 << 10) and digest(bundle) == lesson["sha256"][KIT]
             and lesson["views"] == 20 and lesson["external_requests"] == 0
             and lesson["headers_verified"] and lesson["portal_downloads"] == 4
             and lesson["offline_downloads"] == 3 and lesson["scratch_removed"], ERROR)
    with ZipFile(BytesIO(bundle)) as z:
        expected = {"START.html", "roster.csv", "grades.xlsx", "materials.zip"}
        _require(sorted(z.namelist()) == sorted(expected), ERROR)
        for name in expected:
            data = z.read(name)
            _require(data == _read(PROOF / name, 128 << 10)
                     and (name == "START.html" or digest(data) == lesson["sha256"][name]), ERROR)
    installs = []
    for edition in ("standard", "google"):
        data = record(edition)
        profile = resolve(SEAT)
        _require(data["archive_sha256"] == profile.archives[edition]
                 and data["candidate_sha256"] == profile.candidate and data["source_commit"] == profile.revision
                 and data["kit_sha256"][KIT] == digest(bundle) and data["assignment"] == "python-addition"
                 and data["first_admin"] == ["review", "review", "create", "resume", "ready", "service-active", "ready"]
                 and data["local_https"] and data["mfa_verified"] and data["submissions"] == 2
                 and data["current"] == 60 and data["prior_best"] == 100 and data["second_student_no_submission"]
                 and data["retained_empty_directories"] == 4 and data["google_available"] == (edition == "google")
                 and data["routes"] and all(len(status) >= 8 and all(status.values())
                                            for row in data["routes"] for status in (row["https"], row["internal"])), ERROR)
        installs.append(data)
    _require(installs[0]["kit_sha256"] == installs[1]["kit_sha256"], ERROR)
    for name, count in (("installer", 571), ("http", 31), ("platform", 27), ("final-storage", 263)):
        result = record(name)
        _require(result["tests"] == count and result["scratch_removed"], ERROR)
    extra, retired = record("extra"), record("retired")
    _require(extra["tests"] == retired["tests"] == 541 and extra["busy_scratch"]
             and not extra["scratch_removed"] and retired["scratch_removed"] and retired["bytes"] > 0, ERROR)
    print("First class and both synthetic installation records OK", sum(i["bytes"] for i in installs))


if __name__ == "__main__":
    previous()
    check()
