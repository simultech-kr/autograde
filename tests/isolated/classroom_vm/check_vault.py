"""Exercise a real systemd timer with two removable test volumes, then replace the classroom."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import check_field_trial as field
import vault_guest as guest
from scripts import build_ubuntu_vault as kit
from scripts.qa_files import _cli_path, _require
from scripts.ubuntu_boot.reboot_check import encode

trial = field._private_module("check_emergency")
vm, move = trial.vm, trial.move
move.EVENTS = guest.EVENTS
ERROR = "예약 백업·분리 저장·서비스 재시작과 교체 서버 기록을 확인하세요."


def material(media, edition):
    files = trial.material(media, edition)
    _require(kit.NAME == guest.TOOL, ERROR)
    files[kit.NAME] = kit.build()
    return files


def controller(files, prior, edition):
    inputs = trial.controller(files, prior, edition)
    inputs["controller.py"] = guest.adapt(inputs["controller.py"], edition)
    return inputs


def verify(files, evidence, edition):
    _require(type(evidence) is list and len(evidence) == 2 and files[kit.NAME] == kit.build(), ERROR)
    records = trial.reports(evidence, edition)
    result = vm.suite.verify(files, evidence)
    original = move.decode(evidence[0], 0)
    pins = move.hashes({key: encode(obj) for key, obj in records.items()})
    for i, label in enumerate(("source", "target")):
        inputs = move.hashes(controller(files, original if i else None, edition))
        lines = evidence[i]["serial"].splitlines()
        expected = ["[boot] " + event for event in move.EVENTS[i]]

        def before(point, *items):
            at = expected.index("[boot] " + point)
            expected[at:at] = items
        if i == 0:
            before("stopped", "[field] before", "[publication] before-" + result["csv_sha256"])
            before("vault-live", "[field] baseline", "[field] download", "[publication] stale-blocked",
                   "[field] change", "[field] saved")
            # PID 1 can report the intentionally failed start on the guest's
            # 80-column terminal. Do not discard arbitrary diagnostic lines.
            failure = ("[\x1b[0;1;31mFAILED\x1b[0m] Failed to start \x1b[0;1;39m"
                       "autograde-vault@ub…\x1b[0mcheduled offline backup for ubuntu.")
            if failure in lines:
                before("blocked-storage", failure, "")
            stages = [("source", "checked-source"), ("reserve", "sealed")]
        else:
            waiting = [s for s in lines if re.fullmatch("Waiting for the offline clock (?:[0-9]{1,2}|1[01][0-9]|120)", s)]
            _require(len(waiting) <= 1, ERROR)
            before("blocked-reserve", *waiting)
            before("graded-100", "[field] after", "[publication] after-" + result["csv_sha256"])
            before("backed-up", "[field] replacement")
            stages = [("rehearse", "rehearsed"), ("restore", "restored"), ("verify", "verified")]
        for phase, point in stages:
            tag = "[report]" if phase == "source" else "[recovery]"
            before(point, f"{tag} {phase} {pins[phase]} {encode(records[phase])[:-1].decode()}")
        expected.insert(0, "[field] program-" + inputs["controller.py"])
        expected.extend(["[boot] proof-" + sha256(evidence[i]["raw"].encode()).hexdigest(), "VZ OK", "STOP"])
        _require(lines == expected, ERROR)
        result[label] = inputs
    result.update(edition=edition, release=kit.kit.BOARD, server_manifest=vm.PROFILE.manifests[edition],
                  reports=pins, source_data_transferred=False, storage="two_tmpfs", daily_utc_calendar=True,
                  missing_mount_same_pid=True, portal_restarted=True, healthy_after_backup=True,
                  ledger_pins_checked=4, invalid_reserve_pin_refused=True, pending_removed=True,
                  simulated_review=True, verified_before_start=True, synthetic_google_config=edition == "google",
                  board_enrolled=2, board_resubmitted=[0, 0, 1], published_latest=[60, 60, 100], best=[60, 60, 100])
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
