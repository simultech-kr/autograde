"""Cross-check .56 Mac installation and upgrade receipts against delivered archives without running them."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
try:
    import check_account_acceptance as account
    from scripts.delivery_signature.verify import _require
    from scripts.portal_update import account_release as prior, start_release as current
    from scripts.qa_files import _cli_path
finally:
    del sys.path[:2]

base, fit = account.base, account.fit
WIDTHS = [320, 375, 600, 601, 768, 800, 801, 1100, 1101, 1366]


def startup(spec):
    # Both releases ship the same deployment script and split cookie policy.
    return dict(release=spec.VERSION, deploy_sha256=account.vm.DEPLOY[prior.VERSION],
                wheel_sha256=spec.WHEEL, installed_sources_matched=True,
                cookie=dict(path="/instructor/login", split=True, strict=True, secure=True, http_only=True))


def expected(edition, mode, pages, tools):
    upgrade = mode == "update"
    kits = base._compact(current)
    if upgrade:
        name = f"Autograde-Compact-{edition}-macos-arm64.zip"
        cache = base._compact(prior)
        ready = dict(code="ready", routes_per_scope=8)
        before = dict(ready, release=prior.VERSION, kit_sha256=cache[name], operations_sha256=prior.OPERATIONS_PIN)
        after = dict(ready, release=current.VERSION, kit_sha256=kits[name], operations_sha256=current.OPERATIONS_PIN,
                     rejected_kit_sha256=cache[name], rejected_code="integrity")
        result = base._upgrade(edition, True, tools, {prior.VERSION: cache},
                               {"cache_release": prior.VERSION}, prior, current)
        result["operator_status"] = dict(upgraded=after, rolled_back=before)
        starts = (prior, prior, current, prior)
        flow = dict(old_overview_restored=True, scoped_results=[100, 60])
    else:
        result = base._fresh(edition, True, kits, pages, current)
        result["checked_files"] = {"standard": 13813, "google": 14181}[edition]
        starts = (current, current)
        flow = dict(receipts=[0, 1, 1], scoped_results=[60, 100],
                    onboarding=dict(connected=1, individual_activation=True, invitation=True,
                                    pending=["발급 대기 1명", "입력 대기 1명"]))
    flow.update(widths=WIDTHS, after_restore_or_upgrade=1)
    nav = fit._navigation(True, upgrade)
    browser = dict(chrome=nav["installed_menu"]["chrome"], widths=account.WIDTHS, layouts=30, stable_menu=True,
                   reauth_error=401, selected_fields_preserved=True, secrets_cleared=True, history_filtered=True,
                   login_tab_preserved=True)
    accounts = dict(starts=[startup(spec) for spec in starts], faculty_history_denied=403,
                    admin=dict(grant_from_backup=True, local_time_verified=True, browser=browser))
    endpoints = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                               "student_bootstrap", "student_portal", "web"), True)
    result.update(ok=True, synthetic=True, edition=edition, platform="darwin", loopback=True, docker=True,
                  admin_readiness_checked=True, external_google_account_tested=False, production_approved=False,
                  previous_best=100, elapsed_seconds=base._elapsed, clean_stops=len(starts), account_checks=accounts,
                  routes=[dict(https=endpoints, internal=endpoints)] * len(starts), navigation=nav, course_start=flow)
    return result


def check(evidence, server, update):
    _require(current.VERSION == "R10.49.56" and prior.VERSION == "R10.49.55"
             and current.WHEEL != prior.WHEEL and current.OPERATIONS_PIN != prior.OPERATIONS_PIN,
             "Wrong release pair")
    pages, tools = base._read_media(server, update, current)
    fingerprints, layouts = {}, set()
    for mode in ("install", "update"):
        for edition in base.EDITIONS:
            name = f"mac-{mode}/{edition}.json"
            raw = base._read(evidence / name)
            report = fit._object(raw)
            base._exact(report, expected(edition, mode, pages, tools), name)
            fingerprints[name] = sha256(raw).hexdigest()
            menu = report["navigation"]["installed_menu"]
            _require(menu["chrome"] == report["account_checks"]["admin"]["browser"]["chrome"],
                     "Different browsers in account and course menus")
            layouts.add((menu["chrome"], menu["teacher_layout_sha256"], menu["access"]["geometry_sha256"]))
    _require(len(layouts) == 1, "Mac browser or navigation geometry changed")
    return dict(ok=True, release=current.VERSION, transition=current.TRANSITION, rollback=current.REVERSE,
                synthetic=True, production_approved=False, redistribution_approved=False,
                external_google_account_tested=False, external_network_tested=False,
                evidence_sha256=fingerprints, artifacts_sha256=current.DELIVERIES, installed_targets=["macos-arm64"],
                fresh_installs=2, verified_restores=2, upgrades=2, program_rollbacks=2, interruption_recovery_trials=2,
                missing_css_recovery_trials=2, portal_and_api_history=[60, 100, 60], previous_best=100,
                first_course_receipts=[0, 1, 1], first_course_widths=WIDTHS, faculty_history_denied=403,
                account_history_restored=True, mac_browser_trials=4, chrome=next(iter(layouts))[0])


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
