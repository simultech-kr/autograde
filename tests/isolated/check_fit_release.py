"""Check the .54 release media, eight HTTPS trials and four offline Ubuntu builds.

The inputs are local files. Delivered software is never executed here. The
output is a cross-check of synthetic observations, not approval for shipment.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from zipfile import BadZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]
try:
    import check_access_release as base
    from prepare_installed_ubuntu50 import BASE, NODE
    from scripts.qa_files import _cli_path
    from scripts.delivery_signature.verify import _require, _unique
    from scripts.portal_update import access_release as prior, fit_release as release
finally:
    del sys.path[:2]


COMPACT = ROOT / "docs/testing/assets/compact54"
TOKEN_SHA = "ae488f5bf97eca0cd51850d1aa7e807c871a4f3334a14f92d18d6f6cb88ebbb6"
VM_CHECKER_SHA = "f6547f57a2994a757e7ba5b699bae84093e532d2365d764dad773dd7ed076c50"
COURSE_WIDTHS = [320, 640, 641, 660, 680, 701, 768, 830, 1101, 1366]
FIT_ASSETS = dict(routes=3, python_menu=True, compact_css=True, instructor_js=True,
                  student_breadcrumb=True, materials_visit=True)


def _object(raw):
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _require(isinstance(data, dict), "JSON object expected")
    return data


def _catalog():
    _require(prior.VERSION == "R10.49.53" and release.VERSION == "R10.49.54"
             and release.TRANSITION == "portal-r10.49.53-r10.49.54"
             and release.REVERSE == "portal-r10.49.54-r10.49.53"
             and release.WHEEL != prior.WHEEL, "release pair")
    server = base._sums(base._read(COMPACT / "delivery.sha256"), release.DELIVERY_PIN)
    _require(server.pop("START.html", None) and {**server, release.UPDATE: release.DELIVERIES[release.UPDATE]}
             == release.DELIVERIES, "delivery catalog")
    kits = base._sums(base._read(COMPACT / "SHA256SUMS"), release.SUMS_PIN)
    for filename, tool, pin in (("setup.json", "Autograde-Setup.pyz", release.SETUP_PIN),
                                ("operations.json", "Autograde-Operate.pyz", release.OPERATIONS_PIN)):
        data = _object(base._read(COMPACT / filename))
        _require(data["release"] == release.VERSION and data["sha256"][tool] == pin
                 and data["signed"] is False and data["production_approved"] is False, filename)
        if filename == "operations.json":
            _require(data["sha256"][f"Autograde-Server-Operations-{release.VERSION}.zip"]
                     == release.OPERATOR_ZIP_PIN, "operations ZIP")
    build = _object(base._read(COMPACT / "build.json"))
    _require(build["release"] == release.VERSION and build["checksums_sha256"] == release.SUMS_PIN
             and build["trial"] is True and all(build[key] is False for key in (
                 "production_approved", "redistribution_approved", "signed", "full_sbom", "license_review_complete"
             )), "compact build scope")
    files = {f"Autograde-Compact-{ed}-{target}.zip": (ed, target)
             for ed in base.EDITIONS for target in base.TARGETS}
    _require(files.keys() == build["results"].keys() and kits.keys() == files.keys() | {"START.html"}
             and kits["START.html"] == build["start_sha256"], "compact inventory")
    for name, (ed, target) in files.items():
        row = build["results"][name]
        _require(row["edition"] == ed and row["target"] == target and row["release"] == release.VERSION
                 and row["checked_files"] == base.INVENTORY[ed][0] and row["sha256"] == kits[name], name)
    return kits


def _navigation(mac, upgrade):
    expected = base._navigation(mac, upgrade)
    expected["fit_assets"] = FIT_ASSETS
    if mac:
        expected["installed_menu"].update(
            faculty_fit=dict(settings_sizes=[[1366, 768], [1101, 640], [1280, 720]], settings_checks=6,
                             results_heights=[340, 320], current_visible=True, page_scroll_px=0,
                             manual_scroll_retained=True),
            student_fit=dict(widths=COURSE_WIDTHS, display_names=2, simulated_labels=True, layouts=60, shifted=0))
    return expected


def _operator(ed, mac, upgrade, report, caches):
    # --operator-status runs the actual operator tool on both sides of the
    # switch. A regular switch must not be counted as a tool status trial.
    if not (mac and upgrade and "operator_status" in report):
        return {}
    name = f"Autograde-Compact-{ed}-macos-arm64.zip"

    def status(source):
        return dict(release=source.VERSION, kit_sha256=caches[source.VERSION][name],
                    operations_sha256=source.OPERATIONS_PIN, code="ready", routes_per_scope=8)

    after = status(release)
    after.update(rejected_code="integrity", rejected_kit_sha256=caches[prior.VERSION][name])
    return dict(operator_status=dict(upgraded=after, rolled_back=status(prior)))


def _vm(staged, transcript):
    pins = base._sums(staged)
    _require(pins.get("tests/isolated/check_menu_fit_assets.py") == VM_CHECKER_SHA
             and base._digest(pins.get("scripts/portal_update/fit_release.py")), "Ubuntu .54 trial inputs")
    lines = transcript.decode("utf-8").splitlines()
    _require(any(line.startswith('PRETTY_NAME="Ubuntu 24.04') for line in lines)
             and "v26.15.1" in lines and any(line.startswith("Python 3.12.") for line in lines),
             "Ubuntu .54 runtime")


def _linux(arch, kits):
    machine = {"arm64": "aarch64", "amd64": "x86_64"}[arch]
    editions = {}
    for ed in base.EDITIONS:
        editions[ed] = dict(ok=True, edition=ed, release=release.VERSION, ubuntu="24.04",
                            machine=machine, python=lambda v: isinstance(v, str) and re.fullmatch(r"3\.12\.\d+", v),
                            node="v26.15.1", npm_packages=66, qa_packages=0, wasm_fallbacks=0,
                            native_imports=True, pip_check=True, source_files=433, checked_files=base.INVENTORY[ed][0],
                            menu_css_checked=True, menu_grid=True, permission_slots_checked=True, fit_assets=FIT_ASSETS,
                            kit_sha256=kits[f"Autograde-Compact-{ed}-ubuntu-{arch}.zip"],
                            wheel_sha256=release.WHEEL, server_sha256=release.ARCHIVES[ed], token_sha256=TOKEN_SHA,
                            inspect_sha256=base._digest, web_runtime_sha256=base._digest)
    return dict(ok=True, release=release.VERSION, architecture=arch, ubuntu_image=BASE, node_sha256=NODE[arch],
                apt_network=True, install_network=False, started=False, production_approved=False, editions=editions)


def linux_install(data, edition, target, *, tcg=False):
    """Verify one fresh .54 classroom and its same-path restore, bound to its CPU."""
    _require(edition in base.EDITIONS and target in {"ubuntu-arm64", "ubuntu-amd64"}
             and type(tcg) is bool and (not tcg or target == "ubuntu-amd64"), "Linux classroom target")
    kits = _catalog()
    expected = base._fresh(edition, False, kits, {}, release)
    endpoints = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                               "student_bootstrap", "student_portal", "web"), True)
    expected.update(ok=True, synthetic=True, edition=edition, platform="linux", target=target,
                    kit_sha256=kits[f"Autograde-Compact-{edition}-{target}.zip"], loopback=True, docker=True,
                    admin_readiness_checked=True, external_google_account_tested=False, production_approved=False,
                    previous_best=100, elapsed_seconds=base._elapsed, clean_stops=2,
                    routes=[dict(https=endpoints, internal=endpoints)] * 2, navigation=_navigation(False, False))
    if target == "ubuntu-amd64":
        pin = "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab"
        expected["grader"] = f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}"
    if tcg:
        expected["tcg"] = True
    base._exact(data, expected, "classroom")


def check(evidence, server, update):
    kits = _catalog()
    pages, tools = base._read_media(server, update, release)
    report = base._matrix(evidence, pages, tools, prior, release, _navigation, extra_checks=_operator, vm_checks=_vm)
    for arch in ("arm64", "amd64"):
        name = f"compact-linux/{arch}.json"
        raw = base._read(evidence / name)
        base._exact(_object(raw), _linux(arch, kits), name)
        report["evidence_sha256"][name] = sha256(raw).hexdigest()
    # AMD64 has native-module/build evidence but no live classroom trial.
    del report["hash_only_targets"]
    report.update(compact_builds=4, compact_targets=["ubuntu-arm64", "ubuntu-amd64"],
                  compact_services_started=False, compact_install_network=False, fit_assets_verified=12,
                  short_settings_checks_per_trial=6, short_results_heights=[340, 320],
                  student_layouts_per_trial=60, student_widths=COURSE_WIDTHS, simulated_course_names=True,
                  max_student_menu_shift_px=0, max_page_scroll_px=0, manual_scroll_retained=True,
                  actual_student_data_used=False, license_review_complete=False, signed=False)
    return report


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
    except (OSError, ValueError, BadZipFile, KeyError, TypeError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    os.umask(0o077)
    main()
