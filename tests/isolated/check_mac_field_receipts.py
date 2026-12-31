"""Verify .60 Mac installation, upgrade and rollback observations offline.

No executable from the release media is imported or run. The .59 acceptance
report remains independently verifiable with its original checker.
"""
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
try:
    import check_operations_release_receipts as shared
    from scripts.delivery_signature.verify import _require
    from scripts.portal_update import field_release as current, refresh_release as prior
finally:
    del sys.path[:2]

base, fit, first = shared.base, shared.fit, shared.first
DEPLOY = "fb7799e89461b545b0d449eb745c9fb985b8f1f6775c40c01b7ecf7b11f8ccca"
TOOLS = {
    "classroom": "452d3840523abecd5727cc9fea44228b7b77a34576e7aea1b4d0e8ffba142001",
    "maintain": "3a97d13280bb9cd8acce2ce6a491891584b2e9da3ace0e582032a4386dfe1f8b",
}
WIDTHS = [1366, 1100, 768, 375, 320]


def _switch(edition, kits, tools):
    _require(tools == TOOLS, "Mismatched .60 maintenance scripts")
    old = base._compact(prior)
    name = f"Autograde-Compact-{edition}-macos-arm64.zip"
    result = base._upgrade(edition, True, tools, {prior.VERSION: old}, {"cache_release": prior.VERSION},
                           prior, current)

    def operator(spec, pin):
        return dict(release=spec.VERSION, kit_sha256=pin, operations_sha256=spec.OPERATIONS_PIN,
                    code="ready", routes_per_scope=8)

    after = operator(current, kits[name])
    after.update(rejected_code="integrity", rejected_kit_sha256=old[name])
    result["operator_status"] = dict(upgraded=after, rolled_back=operator(prior, old[name]))
    return result


def expected(edition, mode, pages, tools):
    _require(edition in base.EDITIONS and mode in ("install", "update"), "Unknown Mac scenario")
    _require(prior.VERSION == "R10.49.59" and current.VERSION == "R10.49.60"
             and current.TRANSITION == "portal-r10.49.59-r10.49.60"
             and current.REVERSE == "portal-r10.49.60-r10.49.59"
             and current.WHEEL != prior.WHEEL, "Unexpected Mac release pair")
    kits = base._compact(current)
    upgrade = mode == "update"
    new_start = dict(shared.vm.startup(current), deploy_sha256=DEPLOY)
    flow = dict(widths=first.WIDTHS, after_restore_or_upgrade=1)
    if upgrade:
        result = _switch(edition, kits, tools)
        old_start = shared.vm.startup(prior)
        starts = [old_start, old_start, new_start, old_start]
        flow.update(prior_faculty_menu_restored=True, scoped_results=[100, 60])
    else:
        result = base._fresh(edition, True, kits, pages, current)
        # Three new recovery modules, each present in source and installed wheel.
        result["checked_files"] = {"standard": 13828, "google": 14196}[edition]
        starts = [new_start, new_start]
        flow.update(scoped_results=[60, 100], receipts=[0, 1, 1],
                    onboarding=dict(connected=1, individual_activation=True, invitation=True,
                                    pending=["발급 대기 1명", "입력 대기 1명"]))
    nav = fit._navigation(True, upgrade)
    chrome = nav["installed_menu"]["chrome"]
    admin = dict(chrome=chrome, widths=first.account.WIDTHS, layouts=30, stable_menu=True,
                 reauth_error=401, selected_fields_preserved=True, secrets_cleared=True,
                 history_filtered=True, login_tab_preserved=True)
    seat = dict(chrome=chrome, pages=["results", "classroom", "students", "account"],
                focus="Chrome foreground transitions with focus emulation disabled",
                delayed_status_returns=4, hidden_under_curtain=True, paused_results=True,
                classroom_dialog=True, roster_filter=True, login_control_desktop_and_phone=True,
                repeated_escape_covered=True, shielded_page_titles=True, offline_retry=True,
                online_recovery=True, logout_from_html=True, logout_from_next=True,
                same_account_new_scope_refused=True, history_after_logout=True,
                widths=[375, 1366], themes=["dark", "light"])
    browser = dict(widths=WIDTHS, admin_layouts=5, student_layouts=15, same_student_menu=True,
                   scheduled_refresh=True, grouped_controls=True, score_refresh=True, flow_status=True)
    endpoints = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                               "student_bootstrap", "student_portal", "web"), True)
    result.update(ok=True, synthetic=True, edition=edition, platform="darwin", loopback=True, docker=True,
                  admin_readiness_checked=True, external_google_account_tested=False, production_approved=False,
                  previous_best=100, elapsed_seconds=base._elapsed, clean_stops=len(starts),
                  routes=[dict(https=endpoints, internal=endpoints)] * len(starts),
                  navigation=nav, course_start=flow,
                  account_checks=dict(starts=starts, faculty_history_denied=403,
                                      admin=dict(grant_from_backup=True, local_time_verified=True, browser=admin)),
                  faculty_seat=dict(installed_guard_matched=True, anonymous_status=401, authenticated_status=200,
                                    no_store=True, nonrenewing_reads=True, renewal_csrf_required=True,
                                    stale_session=401, bootstrap_scope_matched=True, old_scope_rejected=True,
                                    browser=seat),
                  operations_board=dict(anonymous=401, teacher=403, administrator=200, logged_out=401, no_store=True,
                                        read_only=True, session_scope=True, nonrenewing=True, student_navigation=True,
                                        student_scores=flow["scoped_results"], browser=browser,
                                        faculty_caption=True, verified_backup_baseline=True))
    return result


def check(evidence, server, update):
    old = shared.previous_installers(server, prior)
    report = shared._mac_check(evidence, server, update, old, current, expected)
    return dict(report, restored_prior_faculty_menus=2, grouped_control_layouts=20,
                score_refresh_trials=4, flow_status_trials=4, faculty_caption_trials=4,
                verified_backup_baselines=4)


if __name__ == "__main__":
    os.umask(0o077)
    shared.main(check, __doc__)
