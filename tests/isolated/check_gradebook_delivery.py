"""Replay the institutional intake, site checks and Ubuntu records without installing or starting anything."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(ROOT)]
import check_gradebook_records as mac
import check_gradebook_ubuntu as machines
from scripts import build_gradebook_delivery as delivery
from scripts import build_gradebook_site as site
from scripts import check_gradebook_site as client
from scripts.delivery_signature.verify import _unique
from scripts.maintenance.stable_run import _encoded
from scripts.qa_files import _cli_path, _read, _require

PROOF = ROOT / "docs/testing/assets/grade176"
EDITIONS = mac.release.EDITIONS
ARCH = {"macos": "arm64", "arm64": "aarch64", "amd64": "x86_64"}
INTAKE = "55bf23b99ae00d48772cfae08d0d90b42487a5a34140a8772e943245064e6950"
SITE = "e8ffc22ad2beb7728a4ffcfdc1fc6b42df24703dd5df7ca3653f06b85cc95460"
INITIAL = {"standard": "735533223bf93212c19e6e44f4509ff55292cb038b335df1759e80eeb356f685",
           "google": "aa714c1c00307ae203a5d1f2281ab47a38b65267454c6b91e1256509b25ee916"}
ERROR = "기관 인수, 현장 점검과 설치·정리 기록이 같은 판인지 확인하세요."


def _reject(_):
    raise ValueError(ERROR)


def read(name):
    return json.loads(_read(PROOF / (name + ".json"), 65536), object_pairs_hook=_unique, parse_constant=_reject)


def match(row, **expected):
    """Compare selected fields strictly, including true vs 1 and false vs 0."""
    def canonical(data):
        return json.dumps(data, allow_nan=False, sort_keys=True)
    _require(type(row) is dict and expected.keys() <= row.keys()
             and canonical({key: row[key] for key in expected}) == canonical(expected), ERROR)


def intake(row, arch):
    match(row, passed=True, arch=arch, machine=ARCH[arch], installed=False, institutional_approval=False,
          publisher_verified=False, production_approved=False, synthetic=True, temporary_removed=True,
          intake_release=site.VERSION, desk_sha256=delivery.SUMS, bundle_sha256=INTAKE)
    _require(row["python"].startswith("3.12.") and (arch == "macos" or row["release"] == "24.04")
             and set(row["editions"]) == set(EDITIONS), ERROR)
    for edition in EDITIONS:
        match(row["editions"][edition], guide_commands=True, initial_files=499 + (edition == "google"),
              initial_manifest=INITIAL[edition], original_unchanged=True, overwrite_refused=True,
              prepared_files=5, server_sha256=delivery.INSTALLERS[edition, 2],
              updater_sha256=delivery.kit.PIN, wrong_fingerprint_refused=True)


def guides():
    common = dict(passed=True, production_approved=False, external_requests=0, layouts=64)
    match(read("intake-guide"), **common, javascript=False, keyboard=True, print_selection=True,
          intake_release=site.VERSION, sha256sums=delivery.SUMS, bundle_sha256=INTAKE)
    pictures = {name: sha256(_read(PROOF / "guide" / name, 1 << 20)).hexdigest()
                for name in ("site-1366.png", "site-390.png")}
    match(read("site-guide"), **common, keyboard_links=4, print_checked=True, temporary_removed=True,
          live_and_stopped=True, rejected_cases_per_edition=10, zip_sha256=SITE, images=pictures)


def field(row, edition, upgrade):
    # Cross-check the actual source, wheel, installer and engine against the prior classroom.
    base = mac._load(("upgrade-" if upgrade else "replace-") + edition)
    names = ("release_id", "image", "source_commit", "source_files", "wheel_sha256", "archive_sha256")
    match(row, **{k: base[k] for k in names}, platform="macos", passed=True, synthetic=True, stopped=True,
          production_approved=False, operator_zip=edition, google_available=edition == "google", worker_count=2,
          modified=False, scratch_removed=True, active_unchanged=True, trial="update" if upgrade else "install")
    match(row["kit"], verified=True, release=site.VERSION, cli_sha256=site.PIN, production_approved=False,
          zip_sha256=SITE, sums_sha256=sha256(site.files()["SHA256SUMS"]).hexdigest())
    for key in ("trial_sha256", "result_sha256"):
        _require(re.fullmatch("[a-f0-9]{64}", row[key]), ERROR)
    payload = {k: v for k, v in row.items() if k not in ("scratch_removed", "result_sha256")}
    _require(row["result_sha256"] == sha256(_encoded(payload)).hexdigest(), ERROR)
    cycle = {side: dict.fromkeys(client.ROUTES, True) for side in ("internal", "https")}
    live = dict(edition=edition, release=site.VERSION, installation="verified", ok=True,
                production_approved=False, routes="passed", internal=[], https=[])
    match(row, routes=[cycle] * (3 if upgrade else 1), report_live=live)
    failed = dict(live, routes="failed", ok=False)
    if upgrade:
        match(row, previous_rejected=True, proxy_unchanged=True, backup_rehearsals=2, https_api_status=503,
              partial_advice=True, route_exit=2, target_sha256=base["target_sha256"], updater_sha256=delivery.kit.PIN,
              target_commit=delivery.kit.release.COMMITS[2], report_recovered=live,
              report_previous=dict(failed, installation="release", routes="not_checked", internal=None, https=None),
              report_partial=dict(failed, https=["api_route"]))
        match(row["upgrade"], status="upgraded", configuration_and_databases_unchanged=True,
              runtime_verified=True, backup_checks=2, receipts=0)
    else:
        match(row, wrong_edition_rejected=True, local_files_only=True,
              report_stopped=dict(failed, internal=list(client.ROUTES), https=list(client.ROUTES)))
    size = row["temporary_file_bytes"]
    _require(type(size) is int and size > 0, ERROR)
    return size


def _pins(cpu, edition):
    """Recreate the immutable VM input list from source, without a local catalog or node archive."""
    inputs = machines.inputs
    pins = {"old.zip": inputs.INSTALLERS[edition, 1], "new.zip": inputs.INSTALLERS[edition, 2],
            "update.pyz": inputs.kit.PIN,
            "checker.pyz": inputs.CHECKER if cpu == "arm64" else inputs.prior.amd.CHECKER}
    return dict(pins, **{name: sha256(data).hexdigest() for name, data in inputs.payload(cpu, edition).items()})


def linux(cpu, media=None):
    folder = PROOF / ("pair" if cpu == "arm64" else "x86")
    host = getattr(machines, cpu)()
    results = {}
    for edition in EDITIONS:
        pins = _pins(cpu, edition)
        if media is not None:
            _require(machines.inputs.manifest(media, edition, cpu=cpu) == pins, ERROR)
        if cpu == "arm64":
            results[edition] = host.record(folder / edition, edition, pins)
        else:
            row = host.read(folder / edition, edition, pins, host.spec(edition))
            results[edition] = (row["report_sha256"], row["guest_result"]["guest"]["boot_id"],
                                row["temporary_file_bytes"])
    _require(len({row[1] for row in results.values()}) == len(EDITIONS), ERROR)
    if cpu == "arm64":
        result = read("pair/result")
        expected = host.summary(results, result["base_bytes"])
        match(result, **expected)
        match(read("arm64-reuse"), **expected, reused=True)
        return result["temporary_file_bytes"]
    return sum(row[2] for row in results.values())


def check(media=None):
    baseline = mac.check(media)
    if media is not None:
        desk = media / delivery.FOLDER
        match(delivery.publish(media, desk, verify=True), ok=True, production_approved=False, orders_created=0,
              sha256sums=delivery.SUMS, manifest_sha256=delivery.CATALOG)
        # Do not call bundle(), which could write a missing file.
        _require(sha256(_read(desk.with_suffix(".zip"), 1 << 20)).hexdigest() == INTAKE, ERROR)
        match(site.build(media / site.FOLDER, check=True), zip_sha256=SITE, production_approved=False)
    guides()
    for arch in ARCH:
        intake(read("intake-" + arch), arch)
    sizes = [field(read(prefix + edition), edition, upgrade) for edition in EDITIONS
             for prefix, upgrade in (("site-", False), ("change-", True))]
    ubuntu = {cpu: linux(cpu, media) for cpu in ("arm64", "amd64")}
    return dict(passed=True, release=site.VERSION, production_approved=False, publisher_verified=False,
                live_installations=0, media_checked=media is not None, intake_paths=2 * len(EDITIONS) * len(ARCH),
                reviewed_classrooms=baseline["reviewed_installations"], site_scenarios=len(sizes),
                ubuntu_trials=len(ubuntu) * len(EDITIONS), site_logical_bytes=sum(sizes), ubuntu_logical_bytes=ubuntu)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -ISB as a regular user.")
    try:
        print(json.dumps(check(parser.parse_args().media), sort_keys=True, indent=2))
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        parser.error(ERROR)
