"""Validate the R10.20 local rehearsals and preserve the observed results, without authorizing release."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import semester_release_checks as checks
from semester_delivery import LOCAL, PREVIEW, STUDENTS, instructor_pins, regular, stage


def collect(source, qa):
    hashes = stage(source, source / "verification", check=True, release=LOCAL)
    if hashes["delivery.json"] != checks.RECEIPT_20:
        raise ValueError("수업 원본과 배포 목록을 대조하세요.")
    media = checks.mac.R1020
    media.validate_delivery(source)
    preview = checks.read_checked(source / PREVIEW, instructor_pins(LOCAL)[PREVIEW], 20 << 20)
    titles = {r["key"]: r["title"] for r in checks._data(preview)["lessons"]}

    def trial(name):
        with regular(qa / (name + ".json")) as (stream, size):
            raw = stream.read(8193)
        if not 0 < size == len(raw) <= 8192:
            raise ValueError("시험 결과 크기를 확인하세요.")
        return json.loads(raw)

    evidence = {key: trial(key) for key in ("faculty", "teacher", "student", "seat")}
    evidence["interruption"] = trial("seat-interruption")
    record = dict(release=LOCAL, delivery_manifest_sha256=hashes["delivery.json"], app_sha256=media.SHA256,
                  synthetic_only=True, approved_for_production=False, results=evidence)
    scores = checks._semester_results(record, trial("batch"), trial("live"), titles, release=LOCAL)
    if len(scores) != len(STUDENTS):
        raise ValueError("10회 실습을 모두 점검하세요.")
    raw = (json.dumps(record, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    if len(raw) > 8192:
        raise ValueError("시험 결과 크기를 확인하세요.")
    with (qa / "results.json").open("xb") as out:
        out.write(raw)
    for name in ("results", "batch", "live"):
        print(sha256((qa / (name + ".json")).read_bytes()).hexdigest(), name + ".json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path)
    parser.add_argument("qa", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    collect(args.source.absolute(), args.qa.absolute())
