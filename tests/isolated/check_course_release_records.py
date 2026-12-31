"""Recheck retained classroom evidence against both portal ZIPs, without building or installing."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_first_release as portal
from scripts.qa_files import _read, _require


def data(path):
    return json.loads(_read(path, 131072))


def digest(path):
    return sha256(_read(path, 2 << 20)).hexdigest()


def confirm(media, proof):
    root = media / "Autograde-Portal-Review-ac34029ae9c2"
    build = data(proof / "build.json")
    _require(build == data(root / "summary.json") and build["scratch_removed"] is True
             and build["passed"] is True and build["production_approved"] is False, "Review build receipt")
    previous = media / "Autograde-Portal-Review-43753621c90a/candidate/source/inputs.json"
    current = data(root / "candidate/source/inputs.json")
    old = data(previous)["inputs"]
    new = current["inputs"]
    _require(current["inputs_sha256"] == build["inputs_sha256"] and new["build"] == old["build"]
             and new["installation"].keys() == old["installation"].keys(), "Review inputs")
    changes = sorted(k for k, v in new["installation"].items() if old["installation"][k] != v)
    _require(len(changes) == 10 and all(k.startswith("src/autograde/") for k in changes), "Review changes")

    for ed in ("standard", "google"):
        folder = proof / ed
        archive = root / "candidate/portal" / f"Autograde-Portal-{ed}.zip"
        files, receipt = portal.read_archive(archive, build["installers"][ed])
        source, size = portal.packaged_files(files, receipt["wheel_sha256"])
        _require(all(sha256(source[k]).hexdigest() == new["installation"][k] for k in changes),
                 "Review wheel contents")
        expected = dict(receipt, synthetic=True, production_approved=False, passed=True, start_flow=True,
                        wheel_entries=size, next_build=True, local_https=True, google_signin=False,
                        checks=list(portal.CHECKS), scores=[60, 100], previous_best=60,
                        harness_sha256={k: digest(portal.ROOT / k) for k in portal.HARNESS},
                        images={k: digest(folder / k) for k in portal.IMAGES})
        _require(receipt["source_commit"] == build["source_commit"] and data(folder / "verified.json") == expected,
                 "Review packaged lesson, harness and screenshots")
        summary = data(folder / "summary.json")
        if ed == "standard":
            _require(summary == dict(expected, scratch_removed=False, retained_empty_directories=2),
                     "Review standard cleanup")
            _require(data(proof / "ide.json") == dict(receipt, synthetic=True, passed=True, wheel_entries=size,
                     production_approved=False, current_opened=True, numbered_titles=2, desktop_ui=False,
                     prior_requires_new_code=True, scratch_removed=True), "Review IDE catalog")
        else:
            _require(summary == dict(expected, scratch_removed=False, busy_scratch=True)
                     and data(folder / "cleanup.json") == dict(archive_sha256=receipt["archive_sha256"],
                     cleanup_retried=True, files_remaining=0, retained_empty_directories=2,
                     verified_sha256=digest(folder / "verified.json")), "Review delayed cleanup")

    for name, key, number in (("storage", "tests", 91), ("regression", "unique_tests", 697)):
        record = data(proof / (name + ".json"))
        _require(record[key] == number and record["skipped"] == 0 and record["passed"] is True
                 and record["production_approved"] is False and record["scratch_removed"] is True,
                 "Review test results")
    browser = data(proof / "overview/summary.json")
    _require(browser == dict(passed=True, synthetic=True, widths=[320, 375, 600, 768, 1024, 1121, 1280, 1440],
                             themes=["light", "dark"], visible=5, open=23, next_redirects=5, management_pages=5,
                             external_requests=0, production_approved=False), "Review course overview")
    return changes


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=Path)
    cli.add_argument("--evidence", required=True, type=Path)
    args = cli.parse_args()
    for changed in confirm(args.media.resolve(strict=True), args.evidence.resolve(strict=True)):
        print(changed)
