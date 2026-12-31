"""Build R10.49.21–24 institutional evaluation bundles from verified local kits.

Run from the repository root with python3.12 -IB scripts/build_python_opening_update.py.
The report summaries cover the fresh-install exercises only. A release is never signed
or authorized for production by this tool.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from scripts import prepare_python_feedback_update as update
from scripts import prepare_python_readiness_update as readiness_update

EDITIONS = ("standard", "google")
RUNNER = "7ae078c38662417cde3c5da5fc9e14a40b7ee51e12814c59b046236c4443fb10"
GUIDE = ROOT / "docs/operations/python-opening-1049-21.md"
READINESS_GUIDE = ROOT / "docs/operations/python-readiness-1049-22.md"
COHORT_GUIDE = ROOT / "docs/operations/python-cohort-1049-24.md"
BULK_GUIDE = ROOT / "docs/operations/python-institution-1049-25.md"
DELIVERY_GUIDE = ROOT / "docs/operations/python-delivery-1049-23.md"
REQUIRED = frozenset({"backup", "mfa", "scores", "tls_portal", "access_review", "portal_practice",
                      "web_submission", "web_capacity", "student_attempts", "worker_count", "receipt_feedback"})


def _sha(payload):
    return hashlib.sha256(payload).hexdigest()


def _summary(report, edition, *, readiness=False):
    expected_kit = (readiness_update.READINESS if readiness else update.OPENING)[edition]
    return verified_summary(report, edition, expected_kit)


def verified_summary(report, edition, expected_kit):
    """Verify one installation against a digest pinned by the calling release tool."""
    if not (report.get("schema") == "autograde.institution-rehearsal.v1"
            and report.get("synthetic") is True and report.get("production_approved") is False
            and report.get("passed") is True and report.get("kit_sha256") == expected_kit
            and report.get("runner_sha256") == RUNNER and report.get("os") == "Darwin"
            and report.get("arch") == "arm64" and report.get("image_platform") == "linux/arm64"):
        raise ValueError("신규 설치 검증 기록과 선택한 판이 다릅니다.")
    run, = report["runs"]
    if not (run["scenario"] == "fresh" and run["passed"] is True and REQUIRED.issubset(run["checks"])
            and all(flag is True for flag in run["checks"].values())):
        raise ValueError("신규 설치와 백업 검증 결과를 확인하세요.")
    cap = run["web_capacity"]
    expected = {"students": 20, "workers": 8, "web_submissions": 40, "portal_results": 40,
                "previous_verified": 20, "verified_logouts": 20, "improved": 10, "regressed": 10,
                "practice_downloads": 20, "ide_claims": 0, "cross_student_denials": 1}
    for group, counts in ((cap, expected),
                          (cap["restore"], {"verified_latest": 20, "stale_denied": 1, "other_student_denied": 1}),
                          (cap["guidance"], {"acknowledged": 20, "retained": 20, "other_student_denied": 1})):
        if any(type(group.get(key)) is not int or group[key] != value for key, value in counts.items()):
            raise ValueError("합성 학생 시험 또는 답안 복원 기록이 불완전합니다.")
    timings = [cap[f"{phase}_visible_seconds"]["p95"] for phase in ("first", "final")]
    if not all(type(t) in (float, int) and math.isfinite(t) and t > 0 for t in timings):
        raise ValueError("학생 포털 점수 확인 시간 기록을 확인하세요.")
    # Never distribute raw harness logs, paths, tokens or instructor-entered text.
    return {"edition": edition, "kit_sha256": expected_kit, "runner_sha256": RUNNER,
            "scenario": "fresh", "synthetic": True, "production_approved": False, "os": "macOS arm64",
            "google_external_auth_tested": False, **expected, "latest_answers_restored": 20,
            "first_visible_p95_seconds": timings[0], "resubmission_visible_p95_seconds": timings[1]}


def files(directory, *, readiness=False, delivery=False, cohort=False, bulk=False):
    if sum((readiness, delivery, cohort, bulk)) > 1:
        raise ValueError("기관 평가판 한 개만 선택하세요.")
    if bulk:
        pins, guide = readiness_update.BULK, BULK_GUIDE
    elif cohort:
        pins, guide = readiness_update.COHORT, COHORT_GUIDE
    elif delivery:
        pins, guide = readiness_update.DELIVERY, DELIVERY_GUIDE
    else:
        pins, guide = (readiness_update.READINESS, READINESS_GUIDE) if readiness else (update.OPENING, GUIDE)
    prepare = (readiness_update.source(delivery=delivery, cohort=cohort, bulk=bulk)
               if readiness or delivery or cohort or bulk else update._read(Path(update.__file__), 1 << 20))
    result = {"README.md": update._read(guide, 1 << 20), "prepare.py": prepare}
    summaries = []
    for edition in EDITIONS:
        payload = update._read(directory / f"{edition}.tar.gz", 16 << 20)
        if _sha(payload) != pins[edition]:
            raise ValueError(f"{edition} 설치 파일의 SHA-256을 확인하세요.")
        result[f"{edition}/{update.KIT}.tar.gz"] = payload
        report = json.loads(update._read(directory / f"verify-{edition}.json", 64 << 10))
        summaries.append(verified_summary(report, edition, pins[edition]))
    result["fresh-install.json"] = (json.dumps(summaries, sort_keys=True, indent=2) + "\n").encode()
    result["SHA256SUMS"] = "".join(f"{_sha(data)}  {name}\n" for name, data in sorted(result.items())).encode()
    return result


def build(directory, output, *, check=False, readiness=False, delivery=False, cohort=False, bulk=False):
    entries = files(directory, readiness=readiness, delivery=delivery, cohort=cohort, bulk=bulk)
    if output.suffix != ".zip" or output.parent.resolve(strict=True) != output.parent or output.is_symlink():
        raise ValueError("실제 디렉터리와 ZIP 경로를 확인하세요.")
    if not check:
        with output.open("xb") as stream:
            with ZipFile(stream, "w") as bundle:
                for name, data in sorted(entries.items()):
                    record = ZipInfo(name)
                    record.create_system = 3
                    record.external_attr = 0o100600 << 16
                    bundle.writestr(record, data, compress_type=ZIP_STORED if name.endswith(".gz") else ZIP_DEFLATED)
    with ZipFile(output) as bundle:
        if (bundle.namelist() != sorted(entries)
                or any(bundle.getinfo(k).file_size != len(v) or bundle.read(k) != v for k, v in entries.items())):
            raise ValueError("배포 파일이 원본과 일치하지 않습니다.")
    return _sha(output.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--readiness", action="store_true", help="Build or validate R10.49.22")
    selection.add_argument("--delivery", action="store_true", help="Build or validate R10.49.23")
    selection.add_argument("--cohort", action="store_true", help="Build or validate R10.49.24")
    selection.add_argument("--bulk", action="store_true", help="Build or validate R10.49.25")
    args = parser.parse_args()
    os.umask(0o077)
    print(build(args.inputs.absolute(), args.output.absolute(), check=args.check,
                readiness=args.readiness, delivery=args.delivery, cohort=args.cohort, bulk=args.bulk))
