"""Exercise report consistency checks on in-memory variations of the saved JSON only."""
from argparse import ArgumentParser
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_guided_records as records
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _require


def run(media, catalog, root, output, release=records.kit.COURSE):
    baseline = records.verify(media, catalog, root, release=release)
    read = records._read
    checks = [
        ("delivery/google-arm64", "rejected", [], True),
        ("delivery/standard-amd64", "scratch_removed", False, False),
        ("delivery/google-amd64", "signature_verified", False, True),
        ("delivery/standard-arm64", "production_approved", True, True),
        ("linux/google-amd64", "network", "host", True),
        ("linux/standard-amd64", "installed", {}, True),
        ("tests", "modules", ["guided_delivery", "guided_handout", "installed_check"], True),
        ("tests", "tests", 1, True),
        ("tests", "errors", False, True),
        ("pages", "unexpected_requests", 1, False),
        ("pages", "starts", {}, False),
    ]
    with stable_run.attempt(output, media) as (_, report):
        for group, field, replacement, both in checks:
            def altered(path, limit):
                raw = read(path, limit)
                if path.parent == root / group and (both or path.name == "summary.json"):
                    row = json.loads(raw)
                    row[field] = deepcopy(replacement)
                    return json.dumps(row).encode()
                return raw

            with patch.object(records, "_read", altered):
                try:
                    records.verify(media, catalog, root, release=release)
                except ValueError:
                    continue
                raise ValueError(f"검사에서 놓친 항목 {group} {field}")
        _require(baseline == records.verify(media, catalog, root, release=release), "원래 기록이 변경되었습니다.")
        report.update(passed=True, production_approved=False, rejected=len(checks),
                      fields=[f"{group}/{field}" for group, field, _, _ in checks])
    _require(json.loads(read(output / "summary.json", 8192)) == dict(report, scratch_removed=True),
             "시험 종료 후 작업 공간을 확인하세요.")
    print(len(checks), "inconsistent reports rejected")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("media", "catalog", "records", "output"):
        parser.add_argument("--" + flag, type=_cli_path, required=True)
    parser.add_argument("--release", choices=records.kit.assistant.RELEASES, default=records.kit.COURSE)
    opts = parser.parse_args()
    run(opts.media, opts.catalog, opts.records, opts.output, opts.release)
