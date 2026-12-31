"""Reconcile the two real ZIP identities and synthetic test results without running a school server."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]

import check_deadlines_lab_intake as handoff
import check_deadlines_network as network
from scripts import build_deadlines_lab as lab
from scripts.delivery_signature.verify import _require, _unique
from scripts.qa_files import _cli_path, _read

PROOF = ROOT / "docs/testing/assets/grade213"
ORIGINAL = "ac54191d7175ea0894411ffcfafb53975a0acff8fc8454666ee907fcf7a89330"
CURRENT = "077bdcec6a38a16b5b3c46bc3f901dd9bbd0e1c351b09c85919741663a1f29c8"
MISMATCH = "실습실 점검 도구와 시험 기록이 일치하지 않습니다."


def data(path):
    return json.loads(_read(path, 64 << 10), object_pairs_hook=_unique)


def same(left, right):
    _require(json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False),
             MISMATCH)


def compare(media, proof):
    complete = media / lab.ZIP
    kit = lab.build(media, complete, check=True)
    same(kit, data(proof / "kit.json"))
    _require(kit["zip_sha256"] == CURRENT and kit["intake_sha256"] == lab.intake.PIN, MISMATCH)
    first = data(proof / "kit-initial.json")
    same(first, dict(kit, zip_sha256=ORIGINAL, zip_bytes=412244))
    change = data(proof / "revision.json")
    with ZipFile(BytesIO(_read(complete, 1 << 20))) as z:
        actual = {name: sha256(z.read(name)).hexdigest() for name in z.namelist()}
    before = change["previous_files"]
    _require(before.keys() == actual.keys() and len(actual) == 6, MISMATCH)
    diff = sorted(name for name in actual if actual[name] != before[name])
    same(diff, ["tool/SHA256SUMS", "tool/lab/START.html"])
    same(change, dict(previous=ORIGINAL, current=CURRENT, changed=diff, previous_files=before, current_files=actual,
                      reused_executables=True, production_approved=False))
    return dict(first, tool_sha256=first["intake_sha256"], guide_sha256=actual["tool/START.html"])


def check_intake(baseline, record, archive, target):
    expected = data(baseline / ("school-" + target + ".json"))
    expected.update(archive=archive, guest_sha256=sha256(handoff.trial_bytes()).hexdigest())
    same(sorted(expected["profiles"]), ["google", "standard"])
    for edition, profile in expected["profiles"].items():
        _require(profile["passed"] and profile["signatures"] == 4 and profile["verified_files"] == 11
                 and profile["target"] == target and profile["edition"] == edition
                 and profile["digest_tool"] == lab.intake.PIN and profile["cli_runs"] == 14, MISMATCH)
        profile.update(lab_preserved=True, digest_guide=archive["guide_sha256"], digest_zip=ORIGINAL)
    same(record, expected)
    return sum(row["cli_runs"] for row in record["profiles"].values())


def check_browser(proof):
    ui = data(proof / "browser.json")
    _require(ui["zip_sha256"] == CURRENT and ui["release"] == lab.RELEASE
             and ui["passed"] is True and ui["synthetic"] is True and ui["physical_seats"] is False
             and ui["production_approved"] is False and ui["client_storage_empty"] is True
             and ui["offline"] is True and ui["browser_errors"] == ui["external_requests"] == 0
             and ui["worksheet_rejections"] == 90 and ui["worksheet_resume_simulated_minutes"] == 46, MISMATCH)
    same(sorted(ui["editions"]), ["google", "standard"])
    same(sorted(ui["targets"]), sorted(lab.intake.order.offline.TARGETS))
    same(ui["tested_widths"], [320, 390, 680, 681, 1024, 1366])
    same(ui["themes"], ["light", "dark"])
    for key in ("complete_flows", "worksheet_resumed", "worksheet_merged", "old_report_rejections",
                "prior_ticket_rejected", "unfinished_step_warnings", "incomplete_blocked"):
        same(ui[key], 6)
    same(ui["screenshots"], {name: sha256(_read(proof / (name + ".png"), 1 << 20)).hexdigest()
                             for name in ("lesson", "seats")})
    same(ui["layouts"], 504)
    return ui["layouts"]


def verify(media):
    archive = compare(media, PROOF)
    commands = sum(check_intake(PROOF.parent / "grade212", data(PROOF / ("intake-" + target + ".json")), archive, target)
                   for target in lab.intake.order.offline.TARGETS)
    _require(commands == 84, MISMATCH)
    desktop = check_browser(PROOF)
    net = network.verify(media, media / lab.ZIP, PROOF / "network.json")
    _require(net["executables_match"] and net["records_verified"] and net["tested_zip_sha256"] == ORIGINAL
             and net["current_zip_sha256"] == CURRENT and net["same_archive"] is False, MISMATCH)
    mac = json.loads(subprocess.check_output([sys.executable, "-ISB", HERE / "check_deadlines_lab_class.py",
                                              "--media", media, "--verify", PROOF / "class.json"], timeout=90))
    _require(mac["verified_record"] and mac["zip_sha256"] == CURRENT and not mac["physical_seats"], MISMATCH)
    return dict(release=lab.RELEASE, records_verified=True, current_zip_sha256=CURRENT, current_mac_class=True,
                current_browser_layouts=desktop, intake_and_ubuntu_trial_zip=ORIGINAL, intake_processes=commands,
                executables_identical=True, synthetic=True, physical_seats=False, live_test=False,
                production_approved=False, redistribution_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    args = cli.parse_args()
    lab.intake.order.intake.environment()
    print(json.dumps(verify(args.media), sort_keys=True, indent=2))
