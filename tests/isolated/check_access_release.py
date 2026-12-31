"""Verify the R10.49.53 institutional trial, without running any delivered code.

The binaries are pinned independently of the transfer. Trial receipts are
cross-checked observations, not signatures or production approval. Ubuntu VM
trials exercise HTTPS and restore/rollback, not the Mac-only browser/fault runs.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import math
import os
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.qa_files import _cli_path
from scripts.delivery_signature.verify import _regular, _require, _unique
from scripts.faculty_live import IMAGE
from scripts.portal_update import access_release as release, menu_release as prior


EDITIONS = ("standard", "google")
TARGETS = ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64")
WIDTHS = [1366, 1101, 1100, 768, 375, 320]
# Audited file and component counts for both the .53 and .54 compact packages.
INVENTORY = {"standard": (13811, 81), "google": (14179, 89)}


def _read(path):
    with _regular(path) as (stream, size):
        _require(0 < size <= 65536, path.name)
        data = stream.read(size + 1)
        _require(len(data) == size, path.name)
        return data


def _sums(raw, expected=None):
    if expected is not None:
        _require(sha256(raw).hexdigest() == expected, "checksum index")
    pairs = []
    for line in raw.decode("ascii").splitlines():
        digest, _, name = line.partition("  ")
        _require(re.fullmatch("[a-f0-9]{64}", digest) and name, "checksum entry")
        pairs.append((name, digest))
    return _unique(pairs)


def _compact(version):
    index = ROOT / "docs/testing/assets" / ("compact" + version.VERSION.rsplit(".", 1)[1]) / "SHA256SUMS"
    return _sums(_read(index), version.SUMS_PIN)


def _media(server, update):
    _require(release.VERSION == "R10.49.53" and prior.VERSION == "R10.49.52", "release pair")
    return _read_media(server, update, release)


def _read_media(server, update, release):
    """Hash every outer file before reading any inner file from that archive."""
    installers = {f"Autograde-Server-{release.VERSION}-{ed}-{target}.zip"
                  for ed in EDITIONS for target in TARGETS}
    _require(set(release.DELIVERIES) == installers | {release.UPDATE}, "release catalog")
    for directory, names in ((server, installers), (update, {release.UPDATE})):
        _require({p.name for p in directory.iterdir() if p.suffix.lower() == ".zip"} == names,
                 "unexpected or missing ZIP")
    index = _sums(_read(server / "SHA256SUMS"), release.DELIVERY_PIN)
    expected = {name: release.DELIVERIES[name] for name in installers}
    expected["START.html"] = sha256(_read(server / "START.html")).hexdigest()
    _require(index == expected, "server catalog")
    pages = {}
    for name, expected in release.DELIVERIES.items():
        path = (update if name == release.UPDATE else server) / name
        with _regular(path) as (stream, _):
            _require(file_digest(stream, "sha256").hexdigest() == expected, name)
            with ZipFile(stream) as archive:
                if name == release.UPDATE:
                    tools = {s: sha256(archive.read(s + ".py")).hexdigest() for s in ("maintain", "classroom")}
                else:
                    pages[name] = sha256(archive.read("START.html")).hexdigest()
    return pages, tools


def _exact(actual, expected, field):
    """Require all observations, reject extras and distinguish True from 1."""
    if callable(expected):
        _require(expected(actual), field)
    elif type(actual) is not type(expected):
        raise ValueError(field)
    elif isinstance(expected, dict):
        _require(actual.keys() == expected.keys(), field + " (missing or unexpected keys)")
        for key, value in expected.items():
            _exact(actual[key], value, field + "." + key)
    elif isinstance(expected, list):
        _require(len(actual) == len(expected), field)
        for i, value in enumerate(expected):
            _exact(actual[i], value, f"{field}[{i}]")
    else:
        _require(actual == expected, field)


def _elapsed(value):
    return type(value) in (float, int) and 0 < value < math.inf


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) and len(set(value)) > 1


def _navigation(mac, upgrade):
    checks = dict(task_count=15, same_course_menu=True, source_parent_verified=True, catalog_served=True,
                  next_pages_verified=2, grade_filters_retained=True, readiness_restricted=True, student_return_served=True)
    if upgrade:
        checks["existing_proxy_preserved"] = True
    if mac:
        checks["installed_menu"] = dict(
            chrome=lambda s: isinstance(s, str) and re.fullmatch(r"\d+(\.\d+){3}", s),
            synthetic=True, widths=WIDTHS, task_count=15, screens=6, layouts=36, menu_keyboard=True,
            student_tabs=True, fixed_grid=True, teacher_layout_sha256=_digest, scores=[60, 100],
            access=dict(screens=["results", "classroom"], widths=WIDTHS, transitions=24,
                        delayed_live_success=True, simulated_denial=403, restricted_links_hidden=True,
                        max_heading_movement_px=0, max_main_movement_px=0, geometry_sha256=_digest))
    return checks


def _fresh(ed, mac, kits, pages, release):
    target = TARGETS[0 if mac else 1]
    files, components = INVENTORY[ed]
    return dict(
        release=release.VERSION, target=target, kit_sha256=kits[f"Autograde-Compact-{ed}-{target}.zip"],
        page_sha256=pages[f"Autograde-Server-{release.VERSION}-{ed}-{target}.zip"] if mac else None,
        server_sha256=release.ARCHIVES[ed], tool_sha256=release.SETUP_PIN, operations_sha256=release.OPERATIONS_PIN,
        wheel_sha256=release.WHEEL, installed=True, inspected=True, check_root_absent=True,
        checked_files=files, checked_components=components, web_build_verified=True, build_change_refused=True,
        reinstall_refused=True, mfa_login=True, google_local_check=ed == "google", csv_zip_verified=True,
        portal_and_api_history=[60, 100, 60], backup_rehearsed=True, replacement_backup_verified=True,
        wrong_confirmation_rejected=True, bad_digest_rejected=True, same_path_fresh_install=True,
        restored=True, second_restore_rejected=True, restore_history_verified=True, restored_course_count=1,
        previous_ide_session_revoked=True, status_sequence=["stopped", "https", "ready"] * 2)


def _upgrade(ed, mac, tools, caches, report, prior, release):
    checks = dict(
        transition=release.TRANSITION, before=prior.ARCHIVES[ed], after=release.ARCHIVES[ed],
        classroom_sha256=tools["classroom"], maintenance_sha256=tools["maintain"], guided=True,
        grader=IMAGE, account_mfa=["admin", "instructor"], scoped_instructor_403=["accounts", "admin/plugins"],
        local_google_config_checked=ed == "google", backup_checks=2, post_submission_backup_receipts=3,
        private_material_and_history_verified=True, instructor_semester_csv_preserved=True,
        student_private_source_restored=True, lock_named_material_preserved=True, content_commit_preserved=True,
        prior_grades=[60, 100], resubmission=60, submission_sources_verified=3, stale_account_backup_rejected=True,
        idempotent_update=True, wrong_sha_rejected=True, short_lived_certificate_warnings=2,
        interruption_recovery=mac, missing_css_recovery=mac,
        schema=dict(verified=True, data_changed=False, from_schema=28, to_schema=28),
        preservation=dict(assignment_history_compared=True, assignments=3, closure_history_compared=True,
                          closure_history_source="installation", external_digest_checked=True,
                          identity_history_compared=True, material_objects=1, reference_closures=0,
                          seat_history_compared=True, submission_history_compared=True, submission_receipts=2),
        rollback=dict(transition=release.REVERSE, backup_checks=2, configured_files_and_databases_equal=True,
                      draft_materials_and_mfa_verified=True, latest_and_best_exports_verified=True,
                      latest_score=60, previous_best=100, new_backup_verified=True, program_only=True,
                      resubmission_preserved=True, stale_backup_blocked=True, submission_sources_verified=3))
    if mac:
        version = report.get("cache_release")
        _require(isinstance(version, str) and version in caches, "cache_release")
        checks.update(cache_release=version, update_sha256=release.DELIVERIES[release.UPDATE],
                      offline_sha256=caches[version][f"Autograde-Compact-{ed}-macos-arm64.zip"])
    return checks


def _vm_receipts(upgrade, receipts, kits, tools, staged, transcript, prior, release):
    """The guest emits the update ZIP digest in its staging log, not its JSON."""
    if upgrade:
        update = release.DELIVERIES[release.UPDATE]
        header = ["Update SHA-256 " + update]
        pair = "".join(f"{prior.ARCHIVES[ed]}  before/{ed}.tar.gz\n"
                       f"{release.ARCHIVES[ed]}  maintenance/server/{ed}.tar.gz\n" for ed in EDITIONS)
        pair += "".join(f"{tools[name]}  maintenance/{name}.py\n" for name in ("classroom", "maintain"))
        required = {"update.zip": update, "portal-pair.sha256": sha256(pair.encode()).hexdigest(),
                    "portal-update.sha256": sha256((update + "  update.zip\n").encode()).hexdigest(),
                    **{f"before/{ed}.tar.gz": prior.ARCHIVES[ed] for ed in EDITIONS}}
    else:
        header = ["Setup tool SHA-256 " + release.SETUP_PIN]
        header.extend(f"{ed} compact ZIP SHA-256 " + kits[f"Autograde-Compact-{ed}-ubuntu-arm64.zip"]
                      for ed in EDITIONS)
        header.append("Operations tool SHA-256 " + release.OPERATIONS_PIN)
        required = {"kits/SHA256SUMS": release.SUMS_PIN, "kits/START.html": kits["START.html"],
                    f"docs/testing/assets/compact{release.VERSION.rsplit('.', 1)[1]}/SHA256SUMS": release.SUMS_PIN,
                    "setup.sha256": sha256((release.SETUP_PIN + "\n").encode()).hexdigest(),
                    "operations.sha256": sha256((release.OPERATIONS_PIN + "\n").encode()).hexdigest(),
                    "Autograde-Setup.pyz": release.SETUP_PIN,
                    "Autograde-Operate.pyz": release.OPERATIONS_PIN,
                    **{"kits/" + n: h for n, h in kits.items() if n.endswith("-ubuntu-arm64.zip")}}
    _require(required.items() <= _sums(staged).items(), "Ubuntu staged.sha256")
    lines = transcript.decode("utf-8").splitlines()
    _require(lines[:len(header)] == header and any(s.startswith('PRETTY_NAME="Ubuntu ') for s in lines)
             and any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines), "Ubuntu trial scope")
    _require(lines[-3:] == ["FINISHED", "[VM] trial result 0", "STOP"]
             and sum(s.startswith("[VM] trial result") for s in lines) == 1, "Ubuntu completion")
    for ed, pin in receipts.items():
        _require([s for s in lines if s.endswith(f"  {ed}.json")] == [f"{pin}  {ed}.json"], "Ubuntu " + ed)


def check(evidence, server, update):
    pages, tools = _media(server, update)
    return _matrix(evidence, pages, tools, prior, release, _navigation)


def _matrix(evidence, pages, tools, prior, release, navigation, *, extra_checks=None, vm_checks=None):
    """Check every trial against the independently selected pair and its UI contract."""
    caches = {src.VERSION: _compact(src) for src in (prior, release)}
    kits = caches[release.VERSION]
    fingerprints, geometry, cache_versions = {}, set(), set()
    routes = dict(api=True, api_route=True, instructor_login=True, instructor_portal=True, next=True,
                  student_bootstrap=True, student_portal=True, web=True)
    for host in ("mac", "ubuntu"):
        mac = host == "mac"
        for upgrade in (False, True):
            folder = host + ("-update" if upgrade else "-new")
            receipts = {}
            for ed in EDITIONS:
                name = f"{folder}/{ed}.json"
                raw = _read(evidence / name)
                report = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
                _require(isinstance(report, dict), name)
                count = 4 if upgrade else 2
                expected = dict(ok=True, synthetic=True, edition=ed, platform="darwin" if mac else "linux",
                                loopback=True, docker=True, admin_readiness_checked=True,
                                external_google_account_tested=False, production_approved=False,
                                previous_best=100, elapsed_seconds=_elapsed, clean_stops=count,
                                routes=[dict(https=routes, internal=routes)] * count,
                                navigation=navigation(mac, upgrade))
                expected.update(_upgrade(ed, mac, tools, caches, report, prior, release) if upgrade
                                else _fresh(ed, mac, kits, pages, release))
                if extra_checks:
                    expected.update(extra_checks(ed, mac, upgrade, report, caches))
                _exact(report, expected, name)
                fingerprints[name] = receipts[ed] = sha256(raw).hexdigest()
                if mac:
                    menu = report["navigation"]["installed_menu"]
                    geometry.add((menu["teacher_layout_sha256"], menu["access"]["geometry_sha256"]))
                    if upgrade:
                        cache_versions.add(report["cache_release"])
            if not mac:
                staged = _read(evidence / folder / "staged.sha256")
                transcript = _read(evidence / folder / "vm.txt")
                _vm_receipts(upgrade, receipts, kits, tools, staged, transcript, prior, release)
                if vm_checks:
                    vm_checks(staged, transcript)
                fingerprints[folder + "/staged.sha256"] = sha256(staged).hexdigest()
                fingerprints[folder + "/vm.txt"] = sha256(transcript).hexdigest()
    _require(len(geometry) == 1, "inconsistent Mac layout or access digests")
    _require(cache_versions == set(caches), "both Mac dependency caches must be exercised")
    return dict(ok=True, release=release.VERSION, transition=release.TRANSITION, rollback=release.REVERSE,
                synthetic=True, production_approved=False, redistribution_approved=False,
                external_google_account_tested=False, artifacts_sha256=release.DELIVERIES,
                evidence_sha256=fingerprints, fresh_installs=4, verified_restores=4, upgrades=4, program_rollbacks=4,
                portal_and_api_history=[60, 100, 60], previous_best=100, tested_targets=list(TARGETS[:2]),
                hash_only_targets=[TARGETS[2]], mac_browser_trials=4, layouts_per_trial=36,
                access_transitions_per_trial=24, widths=WIDTHS, mac_fault_recovery_trials=2,
                ubuntu_vm_browser_tested=False, ubuntu_vm_fault_injection=False)


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("evidence", "server", "update", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    args = parser.parse_args(argv)
    try:
        result = check(args.evidence, args.server, args.update)
        with args.output.open("x", encoding="utf-8") as target:
            json.dump(result, target, indent=2, sort_keys=True)
            target.write("\n")
    except (OSError, ValueError, BadZipFile, KeyError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    os.umask(0o077)
    main()
