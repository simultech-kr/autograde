"""Cross-check .55 install, restore, upgrade and rollback receipts without running delivered code."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
saved = sys.path[:]
sys.path[:0] = [str(ROOT), str(HERE / "classroom_vm")]
try:
    import accounts_verify as vm
    from scripts.delivery_signature.verify import _require
    from scripts.qa_files import _cli_path
finally:
    sys.path[:] = saved

base, fit = vm.base, vm.fit
current, prior = vm.current, vm.prior
WIDTHS = [1366, 1101, 1100, 768, 390, 320]


def _mac(edition, mode, pages):
    # Share the sequence of actual installed sources, cookies, backup and grade
    # assertions with the VM. Chrome and platform identifiers are Mac-specific.
    result = vm.expected(edition, mode)
    navigation = fit._navigation(True, mode == "update")
    result.update(platform="darwin", navigation=navigation)
    result["account_checks"]["admin"]["browser"] = dict(
        chrome=navigation["installed_menu"]["chrome"], widths=WIDTHS, layouts=30, stable_menu=True,
        reauth_error=401, selected_fields_preserved=True, secrets_cleared=True, history_filtered=True,
        login_tab_preserved=True)
    name = f"Autograde-Compact-{edition}-macos-arm64.zip"
    kits = base._compact(current)
    if mode == "install":
        page = pages[f"Autograde-Server-{current.VERSION}-{edition}-macos-arm64.zip"]
        result.update(target="macos-arm64", kit_sha256=kits[name], page_sha256=page)
    else:
        previous = base._compact(prior)[name]
        result["offline_sha256"] = previous
        result["operator_status"]["upgraded"].update(kit_sha256=kits[name], rejected_kit_sha256=previous)
        result["operator_status"]["rolled_back"]["kit_sha256"] = previous
    return result


def _build(arch):
    kits = base._compact(current)
    expected = fit._linux(arch, kits)
    expected["release"] = current.VERSION
    for ed, row in expected["editions"].items():
        row.update(release=current.VERSION, account_history=True, account_tabs=5, login_cookie_checked=True,
                   wheel_sha256=current.WHEEL, server_sha256=current.ARCHIVES[ed],
                   source_files=434, checked_files=vm.expected(ed, "install")["checked_files"])
    return expected


def _guest(mode, receipts):
    return dict(ok=True, mode=mode, release=current.VERSION, target="ubuntu-arm64", synthetic=True,
                virtual_machine=True, browser_tested=False, production_approved=False,
                external_google_account_tested=False, interruption_recovery_tested=mode == "update",
                inputs_sha256=vm.INPUTS[mode], guest_log_sha256=base._digest, receipts=receipts)


def check(evidence, server, update):
    _require(current.VERSION == "R10.49.55" and prior.VERSION == "R10.49.54"
             and current.WHEEL != prior.WHEEL and current.OPERATIONS_PIN != prior.OPERATIONS_PIN,
             "Wrong release pair")
    pages, tools = base._read_media(server, update, current)
    _require(tools == vm.TOOLS, "Mismatched maintenance scripts")
    fingerprints, layouts = {}, set()

    def verify(name, expected):
        raw = base._read(evidence / name)
        report = fit._object(raw)
        base._exact(report, expected, name)
        fingerprints[name] = sha256(raw).hexdigest()
        return report

    for arch in ("amd64", "arm64"):
        verify(f"compact-linux/{arch}.json", _build(arch))
    for mode in ("install", "update"):
        receipts = {}
        for edition in base.EDITIONS:
            filename = edition + ".json"
            report = verify(f"mac-{mode}/{filename}", _mac(edition, mode, pages))
            menu = report["navigation"]["installed_menu"]
            _require(menu["chrome"] == report["account_checks"]["admin"]["browser"]["chrome"],
                     "Different browser in account and course menus")
            layouts.add((menu["teacher_layout_sha256"], menu["access"]["geometry_sha256"]))
            name = f"ubuntu-{mode}/{filename}"
            verify(name, vm.expected(edition, mode))
            receipts[filename] = fingerprints[name]
        verify(f"ubuntu-{mode}/verified.json", _guest(mode, receipts))
    _require(len(layouts) == 1, "Mac navigation geometry changed")
    return dict(ok=True, release=current.VERSION, transition=current.TRANSITION, rollback=current.REVERSE,
                synthetic=True, production_approved=False, redistribution_approved=False,
                external_google_account_tested=False, external_network_tested=False,
                evidence_sha256=fingerprints, artifacts_sha256=current.DELIVERIES,
                installed_targets=["macos-arm64", "ubuntu-arm64"], ubuntu_vm_browser_tested=False,
                compact_builds=4, compact_services_started=False, compact_install_network=False,
                compact_targets=["ubuntu-amd64", "ubuntu-arm64"], fresh_installs=4, verified_restores=4,
                upgrades=4, program_rollbacks=4, interruption_recovery_trials=4, missing_css_recovery_trials=4,
                portal_and_api_history=[60, 100, 60], previous_best=100, faculty_history_denied=403,
                account_history_restored=True, cookie_transition_verified=True,
                mac_browser_trials=4, account_layouts_per_trial=30, account_widths=WIDTHS,
                course_layouts_per_trial=36, student_layouts_per_trial=60, access_transitions_per_trial=24)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("evidence", "server", "update", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    args = parser.parse_args()
    try:
        report = check(args.evidence, args.server, args.update)
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(report, f, indent=2, sort_keys=True)
            f.write("\n")
    except (OSError, ValueError, KeyError, BadZipFile, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    os.umask(0o077)
    main()
