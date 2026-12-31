"""Verify .56–.63 Ubuntu ARM64 receipts against separate, pinned input manifests."""
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

from practice import run
from accounts import BOARD_DEPLOY, FIELD_DEPLOY, IDE_DEPLOY, SESSION_DEPLOY
from scripts.delivery_signature.verify import _unique
from scripts.portal_update import start_release as current, account_release as prior
from scripts.qa_files import _read, _require

fit = run.station.fit
base = fit.base
# Pin the exact offline inputs including QA scripts, independent of guest checks.
INPUTS = {
    "install": "913ac4053456b0d17fa279ac443d221ef40f7a138c8ded0230435c5901b2ec48",
    "update": "377d9683183e735e0f9ba3897f92a4c1eb8bcf44c658ed487bda84b482e37467",
}
TOOLS = {
    "classroom": "148814d2efef17b4a8d5432f479952109da02d85624bdc9acd2b01ed00f0f43e",
    "maintain": "03f1a2fdcde306fac44764bfa1ac00a87dd58a37d41a3aaa63718ed87fa825cd",
}
SEAT_INPUTS = {
    "install": "42afc161e5c311b0062ea199ed75005d6c743716d2d3478eccc027be96875827",
    "update": "379d5a066d72fcf122c6b79bacdff3dd502a73320fc26cd97fc5c8c18ba3aae4",
}
SEAT_TOOLS = {
    "classroom": "84202c454ffa4a956020ca1d94777bda97845a9b8134b8f216a5bd9e291c75f3",
    "maintain": "b8ae51fc97c17981b9ff7e8cb3a9b37cce8aa6b908a6a2f169fecb28b251d684",
}
CLASS_SIZES = {"capacity": 20, "capacity40": 40}
BOARD_INPUTS = {
    "capacity40": "9d288a6e46932362b1fb568a39d1815eebf79aa4b73fde4b998e74c3ee7ac2e7",
    "capacity": "2c418bd95b455926e53e0264a8ab60de97c0e47915c852417613df9019203b54",
    "install": "53ef552308e8db4361e1d715664b8fb87387dc4526a53d05a27febc65a45ab1c",
    "update": "b971356b6d18349b14832e651eff71acd34d9274126461b03759270a6f6f6bf0",
}
BOARD_TOOLS = {
    "classroom": "37cb030e5ea099135f0ba6a2e61f372e1c3b43a775fce7512662a55d2d963129",
    "maintain": "e5f265e6459f960eeeef074995aff942e44fc886784d6d293ccc3073dfc1d483",
}


REFRESH_INPUTS = {
    "capacity40": "a62846ea7c6e2a788fb352825ea02b7ed6264d782e906b1174052aac964eea3e",
    "install": "502aaac0473ed1a19ded8e3a2d7054df2745ee701c5f7add5ecf2811018b3a91",
    "update": "ee34e9bc8726ebd13108d93dd42bf2d40190f9dd0a70359cb7321c0b36ab2f91",
}
REFRESH_TOOLS = {
    "classroom": "94876c207e7631c7cffd7a1f03be3c46a3592f41e7316ea123ecbed8ccd99815",
    "maintain": "b6a45ba4be1f69ff4ff3db1077942701480dd9737949ca38da920d8927f3b399",
}


FIELD_INPUTS = {
    "capacity40": "5a4faaffd807fc2dc1d60bbfb2a360196f403fe59651673b3096f6de1e060290",
    "install": "d36093f5e96290c47b433638ca6cb9d5e935e1bfeb8ecbd30e8ddf8b297e3adb",
    "update": "7ac1dd363a9ae757d5322ffaddab5ab20306355514603a946760b089d0914bf9",
}
FIELD_TOOLS = {
    "classroom": "452d3840523abecd5727cc9fea44228b7b77a34576e7aea1b4d0e8ffba142001",
    "maintain": "3a97d13280bb9cd8acce2ce6a491891584b2e9da3ace0e582032a4386dfe1f8b",
}


IDE_INPUTS = {
    "install": "c53a72dd0e359392e5af3074c5da5ad495ca21e6531efd54941b70a38fdc51b0",
    "update": "bde27f921c7b87c23e0dd5ca5a8088700085bcc081643fd745c629ea4e694688",
    "capacity40": "ec3ded5c6531eb91d5a61d1064dd5bf7a182eeee63b011cb8ebaba84e88a0b77",
}
IDE_TOOLS = {
    "classroom": "0a91d8456c7bc085d21fa4724354f3222c33cfd15c40d9e17e7a4fad3ed1a484",
    "maintain": "c629f0e0d1390b66fdf8ed7372d6a81b1be386bca973dcf131c281cb1236ae3b",
}
FINAL_INPUT = "ff069a109e95f4b0a4e3467f1740b6b43be7a92d0e291afc6cea71f0a3d28fe0"
FINAL_TOOL = "69fd2418acaf92c5f145ee4d7db39c8a18ef81af181fd98d25be13788aab34b4"
FINAL_DENIALS = ("bad_archive_digest", "later_file", "record_reuse", "bad_record_digest",
                 "changed_closures", "wrong_confirmation", "second_restore")


def _ide_evidence(upgrade, *, final=False):
    """Compare the counts to an independent contract, not the guest code."""
    history = dict(learning_checkpoints=2, ide_extension_releases=1, ide_extensions_published=1,
                   checkpoint_history_compared=True, extension_history_compared=True)
    result = dict(ide_backup_status=dict(checkpoints="same", extensions="same"))
    if upgrade:
        # Require the older reader to reopen the archive after the new
        # submission. The .60 reader does not report IDE archive counts.
        readers = ((60, 2), (61, 2), (61, 2), (61, 3), (60, 3), (60, 3))
        result.update(restore_readers=[dict(reader=f"R10.49.{n}", submission_receipts=count,
                                            **(history if n == 61 else {})) for n, count in readers],
                      ide_files_preserved=dict(versions=2, published_vsix=1, verified_after_both_switches=True),
                      student_latest_and_previous_best=[[100, 60], [60, 100]])
    else:
        roster = dict(platform_enrollments=1, platform_students=1, student_accounts=1,
                      student_course_eligibility=1, student_course_registrations=1)
        official = dict(receipts=2, results=2, published=2)
        actions = ("rehearse", "rehearse") if final else ("rehearse", "restore", "rehearse")
        result.update(original_installation_isolated=True, ide_files_verified_after_reopening=True,
                      ide_history=[dict(action=action, official=official, roster=roster, **history)
                                   for action in actions],
                      student_pdf_and_download_history=True, content_commit_preserved=True,
                      student_latest_and_previous_best=[60, 100])
        if final:
            # The detached tool has no access to the former installation. Only
            # the two online rehearsals may claim a source-history comparison.
            counts = dict(official=official, roster_counts=roster,
                          ide_history={k: v for k, v in history.items() if type(v) is int},
                          history_counts=dict(assignments=3, submission_receipts=2,
                                              material_objects=1, reference_closures=0))
            result.update(restore_history_verified=False, detached=dict(
                original_unreadable_during_recovery=True, latest_data_compared=False,
                proof_and_closure_hashes_checked=True, access_review_required=True,
                synthetic_confirmation=True, rehearse_passed=True,
                seal_counts=counts, rejected=list(FINAL_DENIALS), tool_sha256=FINAL_TOOL))
    return result


def pair(release):
    _require(type(release) is int and release in (56, 57, 58, 59, 60, 61, 62, 63), "Unsupported Ubuntu trial")
    if release == 63:
        from scripts.portal_update import receipt_install, lookup_release
        versions = receipt_install, lookup_release
    elif release == 62:
        from scripts.portal_update import receipt_release
        versions = receipt_release.previous, receipt_release
    elif release == 61:
        from scripts.portal_update import ide_release
        versions = ide_release.previous, ide_release
    elif release == 60:
        from scripts.portal_update import field_release, refresh_release
        versions = refresh_release, field_release
    elif release == 59:
        from scripts.portal_update import board_release, refresh_release
        versions = board_release, refresh_release
    elif release == 58:
        from scripts.portal_update import board_release, session_release
        versions = session_release, board_release
    elif release == 57:
        from scripts.portal_update import session_release
        versions = current, session_release
    else:
        versions = prior, current
    _require([spec.VERSION for spec in versions] == [f"R10.49.{release - 1}", f"R10.49.{release}"]
             and versions[0].WHEEL != versions[1].WHEEL, "Unexpected release pair")
    return versions


def input_pin(release, mode):
    pair(release)
    if release == 63:
        from lookup_verify import INPUT_PIN
        _require(mode == "update", "Only the .63 upgrade is issued")
        return INPUT_PIN
    if release == 62:
        from receipt_verify import INPUTS as receipt_inputs
        _require(mode in receipt_inputs, "Unknown web submission trial")
        return receipt_inputs[mode]
    if release == 61 and mode == "final":
        return FINAL_INPUT
    inputs = {56: INPUTS, 57: SEAT_INPUTS, 58: BOARD_INPUTS, 59: REFRESH_INPUTS, 60: FIELD_INPUTS,
              61: IDE_INPUTS}[release]
    _require(mode in inputs, "Unknown trial")
    return inputs[mode]


def startup(spec):
    deploy = {"R10.49.57": SESSION_DEPLOY, "R10.49.58": BOARD_DEPLOY, "R10.49.59": BOARD_DEPLOY,
              "R10.49.60": FIELD_DEPLOY, "R10.49.61": IDE_DEPLOY, "R10.49.62": IDE_DEPLOY}.get(
        spec.VERSION, "4f616245aae07e7772bc79092f5ae5cb22b739549f3d73006d3790d40c790225")
    return dict(release=spec.VERSION, deploy_sha256=deploy,
                wheel_sha256=spec.WHEEL, installed_sources_matched=True,
                cookie=dict(path="/instructor/login", split=True, strict=True, secure=True, http_only=True))


def expected(edition, mode, release=56):
    prior, current = pair(release)
    if release == 63:
        from lookup_verify import expected as lookup_expected
        _require(mode == "update", "No .63 standalone kit")
        return lookup_expected(edition)
    if release == 62:
        from receipt_verify import expected as receipt_expected
        _require(mode == "update", "No .62 standalone kit")
        return receipt_expected(edition)
    final = release == 61 and mode == "final"
    _require((mode in ("install", "update") or final) and edition in run.EDITION, "Unknown VM scenario")
    upgrade = mode == "update"
    stops = 4 if upgrade else 2
    kits = base._compact(current)
    if upgrade:
        name = f"Autograde-Compact-{edition}-ubuntu-arm64.zip"
        previous = base._compact(prior)[name]
        before = dict(release=prior.VERSION, kit_sha256=previous, operations_sha256=prior.OPERATIONS_PIN,
                      code="ready", routes_per_scope=8)
        after = dict(release=current.VERSION, kit_sha256=kits[name], operations_sha256=current.OPERATIONS_PIN,
                     code="ready", routes_per_scope=8, rejected_kit_sha256=previous, rejected_code="integrity")
        tools = {56: TOOLS, 57: SEAT_TOOLS, 58: BOARD_TOOLS, 59: REFRESH_TOOLS, 60: FIELD_TOOLS,
                 61: IDE_TOOLS}[release]
        result = base._upgrade(edition, False, tools, {}, {}, prior, current)
        result.update(cache_release=prior.VERSION, update_sha256=current.DELIVERIES[current.UPDATE],
                      offline_sha256=previous, interruption_recovery=True, missing_css_recovery=True,
                      operator_status=dict(upgraded=after, rolled_back=before))
        starts = (prior, prior, current, prior)
    else:
        result = base._fresh(edition, False, kits, {}, current)
        # .57 adds the guard to the wheel and source, plus the web adapter, declaration and test.
        count = {"standard": 13813, "google": 14181}[edition]
        # Both original sources and the installed wheel gain the two board modules.
        # .60 adds three recovery modules, .61 adds four more modules to each tree.
        result.update(checked_files=count + {56: 0, 57: 5, 58: 9, 59: 9, 60: 15, 61: 23}[release])
        starts = (current, current)
    flow = dict(after_restore_or_upgrade=1)
    if upgrade:
        if release >= 60:
            flow.update(prior_faculty_menu_restored=True)
        elif release == 59:
            flow.update(old_score_controls_restored=True)
        elif release == 58:
            flow.update(old_board_behavior_restored=True)
        elif release == 57:
            flow.update(old_session_behavior_restored=True)
        else:
            flow.update(old_overview_restored=True)
    if release >= 57:
        result.update(faculty_seat=dict(installed_guard_matched=True, anonymous_status=401,
                                        authenticated_status=200, no_store=True, nonrenewing_reads=True,
                                        renewal_csrf_required=True, stale_session=401,
                                        bootstrap_scope_matched=True, old_scope_rejected=True, browser=None))
    if release >= 58:
        result.update(operations_board=dict(anonymous=401, teacher=403, administrator=200, logged_out=401,
                                            no_store=True, read_only=True, session_scope=True,
                                            nonrenewing=True, student_navigation=True,
                                            student_scores=[100, 60] if upgrade else [60, 100], browser=None))
    if release >= 60:
        result["operations_board"].update(verified_backup_baseline=True, faculty_caption=True)
    if release == 61:
        result.update(_ide_evidence(upgrade, final=final))
    accounts = dict(starts=[startup(spec) for spec in starts], faculty_history_denied=403,
                    admin=dict(grant_from_backup=True, local_time_verified=True))
    endpoints = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                               "student_bootstrap", "student_portal", "web"), True)
    result.update(ok=True, synthetic=True, edition=edition, platform="linux", loopback=True, docker=True,
                  admin_readiness_checked=True, external_google_account_tested=False, production_approved=False,
                  previous_best=100, elapsed_seconds=base._elapsed, clean_stops=stops, account_checks=accounts, course_start=flow,
                  routes=[dict(https=endpoints, internal=endpoints)] * stops,
                  navigation=fit._navigation(False, upgrade))
    return result


def _validate_refresh(refresh, run, rules):
    samples = 2 * run["students"]
    rules.exact(refresh, {"timer_checks": 72, "samples": samples}, (
        "pauses", "pauses_after_minute", "published_after_minute",
        "publication_to_visible_seconds", "late_publication_to_visible_seconds",
    ))
    waits, later = refresh["pauses"], refresh["pauses_after_minute"]
    rules.require(isinstance(waits, dict) and isinstance(later, dict)
                  and set(later) <= set(waits) <= {"1", "3", "15"})
    rules.require(all(0 < rules.count(value) <= waits[key] for key, value in later.items()))
    rules.require(all(rules.count(v) > 0 for v in waits.values()))
    rules.require(sum(waits.values()) + samples == run["portal_reads"]["requests"])
    lag = refresh["publication_to_visible_seconds"]
    rules.pair(lag)
    rules.require(lag["max"] <= max(run["metrics"][f"{wave}_visible_seconds"]["max"] for wave in rules.STAGES))
    delayed = rules.count(refresh["published_after_minute"])
    late_lag = refresh["late_publication_to_visible_seconds"]
    rules.require(delayed <= samples and (late_lag is None) == (delayed == 0))
    # The guest compares raw timestamps, the per-wave maxima are rounded.
    # A displayed 60.000 may fall just to either side of the minute.
    maxima = [run["waves"][key]["receipt_to_publication_seconds"]["max"] for key in rules.STAGES]
    rules.require(sum(value > 60 for value in maxima) <= delayed
                  <= run["students"] * sum(value >= 60 for value in maxima))
    if delayed:
        rules.pair(late_lag)
        rules.require(late_lag["max"] <= lag["max"])


def validate_capacity(row, edition, mode="capacity", release=58):
    saved = sys.path[:]
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        import capacity_report as rules
    finally:
        sys.path[:] = saved
    input_pin(release, mode)
    _require(mode in CLASS_SIZES and isinstance(row, dict) and row.get("edition") == edition
             and row.get("students") == CLASS_SIZES[mode],
             "Unexpected classroom size or edition")
    try:
        common = dict(row)
        refresh = common.pop("refresh") if release >= 59 else None
        if release == 62:
            from receipt_verify import validate_load
            validate_load(common, edition, rules)
        else:
            rules.validate_installation(common, pair(release)[1], "ubuntu-arm64", expected(edition, "install", release))
        if release >= 59:
            _validate_refresh(refresh, common, rules)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("Malformed classroom report") from exc


def collect(home, mode, listing, release=56):
    _require(sha256(listing).hexdigest() == input_pin(release, mode) and
             _read(home / "staged.sha256", 16384) == listing, "VM inputs changed")
    log = _read(home / "guest.log", 256 << 10)
    lines = log.decode("utf-8").splitlines()
    _require(any(line.startswith('PRETTY_NAME="Ubuntu 24.04') for line in lines)
             and any(line.startswith("Linux ") and line.endswith(" aarch64") for line in lines)
             and "v26.15.1" in lines and any(line.startswith("Python 3.12.") for line in lines)
             and "VZ OK" in lines and lines[-1] == "STOP" and "HALT" not in lines
             and "FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines),
             "Check offline guest, service cleanup and VM shutdown")
    disk = _read(home / "report.raw", run.DISK_SIZE)
    _require(len(disk) == run.DISK_SIZE and re.fullmatch(rb"\d{10}", disk[:10]), "Result disk")
    events = [path + ": OK" for path in base._sums(listing)]
    result = {}
    previous = 10
    for offset, edition in enumerate(run.EDITION, 1):
        position = offset << 20
        payload = disk[position:position + run.PAYLOAD_LIMIT].rstrip(b"\0")
        _require(not any(disk[previous:position]) and 0 < len(payload) < run.PAYLOAD_LIMIT, "Receipt slot")
        previous = position + len(payload)
        name = edition + ".json"
        events.extend(["START " + edition, sha256(payload).hexdigest() + "  " + name, "CLEAN " + edition])
        row = json.loads(payload, object_pairs_hook=_unique)
        if mode in CLASS_SIZES:
            validate_capacity(row, edition, mode, release)
        else:
            base._exact(row, expected(edition, mode, release), name)
        result[name] = payload
    events.extend(["FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"])
    _require(not any(disk[previous:]) and events == [
        line for line in lines if line in events or line.startswith(("START ", "CLEAN ", "[VM] trial result "))
        or line.endswith((": OK", "  standard.json", "  google.json"))
    ], "Guest checksum, edition order or stop")
    summary = dict(ok=True, mode=mode, release=pair(release)[1].VERSION, target="ubuntu-arm64", synthetic=True,
                   virtual_machine=True, browser_tested=False, production_approved=False,
                   external_google_account_tested=False, interruption_recovery_tested=mode == "update",
                   inputs_sha256=sha256(listing).hexdigest(), guest_log_sha256=sha256(log).hexdigest(),
                   receipts={key: sha256(value).hexdigest() for key, value in result.items()})
    if mode in CLASS_SIZES:
        summary.update(students_per_edition=CLASS_SIZES[mode], waves_per_edition=2, physical_seats=False)
    elif release in (61, 62, 63):
        # The historical old_scope_rejected field covers only the logged-out
        # cookie here. Switching tabs between two logins needs a browser.
        summary.update(logged_out_session_status=401, session_scope_as_csrf_status=403,
                       cross_login_browser_scope_tested=False)
    result["verified.json"] = (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode()
    return result


def verify(home, mode, listing, recheck, release=56, *, recover=False):
    _require(not (recover and recheck), "Verification must remain read-only")
    result = collect(home, mode, listing, release)
    missing = {}
    for name, raw in result.items():
        path = home / name
        if recheck or (recover and (path.exists() or path.is_symlink())):
            _require(_read(home / name, run.PAYLOAD_LIMIT) == raw, name + " differs from VM")
        else:
            missing[path] = raw
    # Only after validating the full guest output and checking every surviving
    # report. Neither a changed nor a concurrently-created report is overwritten.
    for path, raw in missing.items():
        with path.open("xb") as stream:
            stream.write(raw)
    print(f"Verified both Ubuntu ARM64 {mode} receipts in {home}")
