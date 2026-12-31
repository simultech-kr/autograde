"""Check installed Mac operations and menu trials against .57 and .58 media without executing the packages."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
saved = sys.path[:]
sys.path[:0] = [str(HERE.parents[1]), str(HERE), str(HERE / "classroom_vm")]
try:
    import check_start_acceptance as first
    import first_class_verify as vm
    from scripts.delivery_signature.verify import _regular, _require
    from scripts.qa_files import _cli_path
finally:
    sys.path[:] = saved

base, fit = first.base, first.fit
prior, current = vm.pair(58)


def expected(edition, mode, pages, tools):
    return _mac_expected(edition, mode, pages, tools, release=58)


def _mac_expected(edition, mode, pages, tools, *, release):
    # Keep the Linux and Mac claims about server inputs, HTTP checks,
    # preservation and rollback identical. The Mac also drives the UI.
    _require(release in (58, 59), "Unknown Mac rehearsal")
    prior, current = vm.pair(release)
    result = vm.expected(edition, mode, release)
    upgrade = mode == "update"
    nav = fit._navigation(True, upgrade)
    result.update(platform="darwin", navigation=nav)
    chrome = nav["installed_menu"]["chrome"]
    result["account_checks"]["admin"]["browser"] = dict(
        chrome=chrome, widths=first.account.WIDTHS, layouts=30, stable_menu=True,
        reauth_error=401, selected_fields_preserved=True, secrets_cleared=True,
        history_filtered=True, login_tab_preserved=True)
    result["faculty_seat"]["browser"] = dict(
        chrome=chrome, pages=["results", "classroom", "students", "account"],
        focus="Chrome foreground transitions with focus emulation disabled",
        delayed_status_returns=4, hidden_under_curtain=True, paused_results=True,
        classroom_dialog=True, roster_filter=True, login_control_desktop_and_phone=True,
        repeated_escape_covered=True, shielded_page_titles=True, offline_retry=True,
        online_recovery=True, logout_from_html=True, logout_from_next=True,
        same_account_new_scope_refused=True, history_after_logout=True,
        widths=[375, 1366], themes=["dark", "light"])
    result["operations_board"]["browser"] = dict(
        widths=[1366, 1100, 768, 375, 320], admin_layouts=5, student_layouts=15,
        same_student_menu=True, scheduled_refresh=True)
    name = f"Autograde-Compact-{edition}-macos-arm64.zip"
    kit = base._compact(current)[name]
    flow = result["course_start"]
    flow.update(widths=first.WIDTHS, scoped_results=[100, 60] if upgrade else [60, 100])
    if upgrade:
        _require(tools == {58: vm.BOARD_TOOLS, 59: vm.REFRESH_TOOLS}[release],
                 "Mismatched maintenance scripts")
        previous = base._compact(prior)[name]
        result["offline_sha256"] = previous
        status = result["operator_status"]
        status["upgraded"].update(kit_sha256=kit, rejected_kit_sha256=previous)
        status["rolled_back"]["kit_sha256"] = previous
    else:
        page = pages[f"Autograde-Server-{current.VERSION}-{edition}-macos-arm64.zip"]
        result.update(target="macos-arm64", kit_sha256=kit, page_sha256=page)
        flow.update(receipts=[0, 1, 1], onboarding=dict(connected=1, individual_activation=True,
                                                        invitation=True, pending=["발급 대기 1명", "입력 대기 1명"]))
    return result


def previous_installers(server, prior=prior):
    """The update starts on each actual Mac archive from the previous release."""
    folder = server.parent / f"Autograde-Server-{prior.VERSION}"
    result = {}
    for edition in base.EDITIONS:
        name = f"Autograde-Server-{prior.VERSION}-{edition}-macos-arm64.zip"
        with _regular(folder / name) as (stream, _):
            digest = file_digest(stream, "sha256").hexdigest()
        _require(digest == prior.DELIVERIES[name], "Previous Mac installer mismatch")
        result[name] = digest
    return result


def check(evidence, server, update):
    result = _mac_check(evidence, server, update, previous_installers(server), current, expected)
    return dict(result, restored_previous_boards=2)


def _mac_check(evidence, server, update, previous, current, expected):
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
            _require(menu["chrome"] == report["account_checks"]["admin"]["browser"]["chrome"]
                     == report["faculty_seat"]["browser"]["chrome"], "Inconsistent browser")
            layouts.add((menu["chrome"], menu["teacher_layout_sha256"], menu["access"]["geometry_sha256"]))
    _require(len(layouts) == 1, "Mac browser or navigation geometry changed")
    return dict(ok=True, release=current.VERSION, transition=current.TRANSITION, rollback=current.REVERSE,
                synthetic=True, production_approved=False, redistribution_approved=False, physical_seats=False,
                external_google_account_tested=False, external_network_tested=False, local_nginx_https=True,
                evidence_sha256=fingerprints, artifacts_sha256=current.DELIVERIES, previous_installers_sha256=previous,
                installed_targets=["macos-arm64"],
                fresh_installs=2, verified_restores=2, upgrades=2, program_rollbacks=2, interruption_recovery_trials=2,
                missing_css_recovery_trials=2, portal_and_api_history=[60, 100, 60], previous_best=100,
                first_course_receipts=[0, 1, 1], first_course_widths=first.WIDTHS, faculty_history_denied=403,
                account_history_restored=True, mac_browser_trials=4, chrome=next(iter(layouts))[0],
                html_logout_trials=4, next_logout_trials=4, rejected_prior_scope_trials=4,
                offline_classroom_recoveries=4, nonrenewing_dashboard_trials=4,
                operations_status=dict(anonymous=401, teacher=403, administrator=200, logged_out=401),
                operations_scheduled_refreshes=4, operations_read_only_trials=4,
                operations_widths=[1366, 1100, 768, 375, 320], operations_layouts=20, student_layouts=60)


def main(validator=check, description=__doc__):
    parser = ArgumentParser(description=description, allow_abbrev=False)
    for key in ("evidence", "server", "update", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    args = parser.parse_args()
    try:
        report = validator(args.evidence, args.server, args.update)
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(report, f, indent=2, sort_keys=True)
            f.write("\n")
    except (OSError, ValueError, KeyError, BadZipFile, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    os.umask(0o077)
    main()
