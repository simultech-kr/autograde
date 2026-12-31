"""Exercise a sealed reserve without a copy of the source data directory on either replacement."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import check_field_trial as field
import emergency_guest as guest
from scripts import build_ubuntu_emergency as kit
from scripts.portal_installer import emergency
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_boot.reboot_check import encode
from scripts.ubuntu_release import BOARD

# Isolate these substitutions so a receipt from a planned relocation never
# authorizes the no-reference test, even if both suites share this interpreter.
vm = field._private_module("check_board_restore")
move = vm.move
move.EVENTS = guest.EVENTS
material_with_reference, transfer = vm.material, vm.controller
ERROR = "비상 복구 도구, 사전 보관 기록과 교체 장비의 작업 순서를 확인하세요."


def material(media, edition):
    data = material_with_reference(media, edition)
    tool = kit.build()
    _require(kit.NAME == guest.TOOL and _read(media / kit.NAME, len(tool)) == tool, ERROR)
    data[kit.NAME] = tool
    return data


def controller(data, prior, edition):
    inputs = transfer(data, prior, edition)
    inputs["controller.py"] = guest.adapt(inputs["controller.py"], edition)
    return inputs


def reports(evidence, edition):
    def unpack(index, label):
        lines = [line for line in evidence[index]["serial"].splitlines() if line.startswith(label + " ")]
        _require(len(lines) == 1, ERROR)
        pin, raw = lines[0][len(label)+1:].split(" ", 1)
        obj = json.loads(raw)
        _require(encode(obj) == (raw + "\n").encode("ascii") and sha256(encode(obj)).hexdigest() == pin, ERROR)
        return pin, obj

    original = move.decode(evidence[0], 0)
    source_pin, doc = unpack(0, "[report] source")
    _require(source_pin == original["proof"] and type(doc) is dict and type(doc["version"]) is int
             and doc["version"] == 2 and set(doc) == {"version", "transfer", "publications"}
             and set(doc["publications"]) == set(emergency.review.GROUPS)
             and all(map(emergency.pin, doc["publications"].values())), ERROR)
    t = doc["transfer"]
    _require(all(emergency.pin(t[k]) for k in ("content", "machine", "source_check"))
             and set(t["installation"]) == {"configuration", "cpu", "edition", "rubrics", "release"}
             and emergency.pin(t["installation"]["configuration"])
             and type(t["installation"]["rubrics"]) is bool, ERROR)
    emergency.exact(t, dict(schema=1, phase="source", installation=dict(t["installation"], release=BOARD,
                    cpu="arm64", edition=edition), counts=dict(published=1, results=1, receipts=1),
                    production_approved=False, archive=original["archive"], source_check=t["source_check"],
                    machine=t["origin"], origin=t["origin"], content=t["content"]), "source")
    rp, reserve = unpack(0, "[recovery] reserve")
    hp, rehearsal = unpack(1, "[recovery] rehearse")
    restored_pin, restored = unpack(1, "[recovery] restore")
    checked, final = unpack(1, "[recovery] verify")
    snapshot, when = reserve["snapshot_id"], reserve["created_at"]
    _require(re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", snapshot)
             and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", when)
             and datetime.strptime(snapshot[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
                 <= datetime.fromisoformat(when), ERROR)
    origin, target = t["origin"], rehearsal["machine"]
    _require(emergency.pin(reserve["closure_sha256"]) and emergency.pin(target) and origin != target
             and restored_pin == checked and encode(final) == encode(restored), ERROR)
    for phase, record, machine, previous in (("reserve", reserve, origin, source_pin),
                                             ("rehearse", rehearsal, target, rp), ("restore", restored, target, hp)):
        expected = emergency.record(phase, doc, reserve, source_pin, reserve["closure_sha256"], machine, previous)
        _require(encode(record) == encode(expected), ERROR)
    return dict(source=doc, reserve=reserve, rehearse=rehearsal, restore=restored, verify=final)


def verify(files, evidence, edition):
    _require(type(evidence) is list and len(evidence) == 2, ERROR)
    issued = reports(evidence, edition)
    result = vm.suite.verify(files, evidence)
    original = move.decode(evidence[0], 0)
    pins = move.hashes({k: encode(v) for k, v in issued.items()})
    for i, label in enumerate(("source", "target")):
        inputs = move.hashes(controller(files, original if i else None, edition))
        lines = evidence[i]["serial"].splitlines()
        expected = ["[boot] " + item for item in move.EVENTS[i]]

        def before(point, *items):
            at = expected.index("[boot] " + point)
            expected[at:at] = items
        if i == 0:
            before("stopped", "[field] before", "[publication] before-" + result["csv_sha256"])
            before("checked-source", "[field] baseline", "[field] download", "[publication] stale-blocked",
                   "[field] change", "[field] saved")
            stages = [("source", "checked-source"), ("reserve", "sealed")]
        else:
            wait = [s for s in lines if re.fullmatch("Waiting for the offline clock (?:[0-9]{1,2}|1[01][0-9]|120)", s)]
            _require(len(wait) <= 1, ERROR)
            before("blocked-reserve", *wait)
            before("graded-100", "[field] after", "[publication] after-" + result["csv_sha256"])
            before("backed-up", "[field] replacement")
            stages = [("rehearse", "rehearsed"), ("restore", "restored"), ("verify", "verified")]
        for phase, point in stages:
            tag = "[report]" if phase == "source" else "[recovery]"
            before(point, f"{tag} {phase} {pins[phase]} {encode(issued[phase])[:-1].decode()}")
        expected.insert(0, "[field] program-" + inputs["controller.py"])
        expected += ["[boot] proof-" + sha256(evidence[i]["raw"].encode()).hexdigest(), "VZ OK", "STOP"]
        _require(lines == expected, ERROR)
        result[label] = inputs
    result.update(edition=edition, release=BOARD, server_manifest=vm.PROFILE.manifests[edition],
                  reports=pins, offline_restore_setup=True, source_data_transferred=False,
                  separate_ledger=True, review_required=True, simulated_review=True,
                  manual_comparison_automated=False, verified_before_start=True,
                  rehearsal_mismatch_blocked=True, synthetic_google_config=edition == "google",
                  exam_withdrawal=True, content_revisions=3, board_enrolled=2, board_submitted=1, board_accepted=2,
                  board_resubmitted=[0, 0, 1], published_latest=[60, 60, 100], best=[60, 60, 100],
                  scoped_board=True, revoked_teacher_cookie=True, backup_monitor=vm.legacy.FIELDS)
    return result


vm.material, vm.controller, vm.verify = material, controller, verify

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "output"):
        parser.add_argument("--" + name, required=True, type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--verify", action="store_true", dest="check")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user")
    os.umask(0o077)
    vm.run(**vars(parser.parse_args()))
