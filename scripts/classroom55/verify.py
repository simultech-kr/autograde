"""Rebuild the offline kit comparisons and reconcile them with redacted test records.

Read-only. This never installs the software, executes an extracted file, connects
to a school network, issues a signature or promotes a release.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom55 as kit
from scripts import build_classroom55_receipt as receiver
from scripts import build_portal_trial as trial
from scripts import build_site55 as seats
from scripts import check_classroom55_components as components
from scripts.classroom55 import mac_reference_folder
from scripts.delivery_signature.verify import _digest, _require, _unique
from scripts.qa_files import _cli_path, _read
from scripts.site55.catalog import LABELS

RECEIVERS = {
    57: "97ac43c44743cf97b0c88f12bc9a2bedd0986faeeafb36ec3763faeaa1b8e16c",
    58: "e2f525eec6df7e9f57ad9257e5cce7306b68e0cea50a289fd217c6ddcecce543",
    59: "8b901f6fffef5246bcf56c24bc7abed9ed1a8f162c4c2c6a347eb76ab862fdb5",
}


class ReviewError(ValueError):
    """Identify the offending product area without printing an untrusted path or payload."""


@contextmanager
def _checking(step):
    try:
        yield
    except (OSError, RuntimeError, KeyError, TypeError, ValueError, BadZipFile, AttributeError) as exc:
        raise ReviewError(step) from exc


def _match(actual, expected, item):
    # A numeric flag (0/1) or an omitted field must not stand in for a boolean.
    _require(json.dumps(actual, sort_keys=True, allow_nan=False) ==
             json.dumps(expected, sort_keys=True, allow_nan=False), f"{item} 기록이 일치하지 않습니다.")


def _fields(record, item, **expected):
    _match({k: record[k] for k in expected}, expected, item)


def _record(path):
    return json.loads(_read(path, 512 << 10), object_pairs_hook=_unique)


def _transfers(path, version, targets, receipt):
    """Cross-check the independent CLI, browser and two Ubuntu runs against the actual tools."""
    files = receipt["files"]
    common = dict(release=version, manifest_sha256=receipt["manifests"],
                  publisher_verified=False, production_approved=False)
    mac = _record(path / "mac.json")
    _fields(mac, "Mac 수령", **common, files=targets, passed=True, synthetic_signer=True,
            artifacts=13, verified_copies=13, failures_cleaned=True, receiver_sha256=files[receiver.TERMINAL])
    browser = _record(path / "browser/summary.json")
    _fields(browser, "브라우저 수령", **common, archives_verified=sorted(targets), offline=True,
            external_requests=0, verifier_sha256=files["VERIFY.html"])
    checked = {}
    for arch in ("amd64", "arm64"):
        item = f"Ubuntu {arch}"
        row = _record(path / f"ubuntu-{arch}.json")
        _fields(row, item, **common, architecture=arch, ok=True, synthetic_signer=True,
                intake_network=False, private_key_in_guest=False, host_mounts=False,
                receipt_zip_sha256=files[f"Autograde-Receipt-{version}.zip"],
                cli_sha256=files[receiver.TERMINAL], rebuild_sha256=files["Autograde-Rebuild.pyz"])
        observed = row["cases"]
        expected = {f"{group.lower()}-{edition}": f"Autograde-{group}-{version}-{edition}-ubuntu-{arch}.zip"
                    for edition in kit.guide.EDITIONS for group in ("Server", "Classroom")}
        expected["update"] = f"Autograde-Portal-Update-{version}.zip"
        _match({k: v["archive"] for k, v in observed.items()}, expected, item)
        for key, name in expected.items():
            _fields(observed[key], item, sha256=targets[name], copy_reverified=True,
                    same_size_change_refused=True, wrong_fingerprint_refused=True)
        checked["ubuntu_" + arch] = len(observed)
        for edition in kit.guide.EDITIONS:
            _fields(row["reconstruction"][edition], item, classroom_bytes_matched=True,
                    server_bytes_matched=True, original_inputs_unchanged=True, overwrite_refused=True)
    return dict(mac=len(mac["files"]), chrome=len(browser["archives_verified"]),
                **checked, publisher_verified=False)


def _installations(assets, release, packages, comparison, seat_pin):
    version = kit.selected(release).release.VERSION
    _fields(comparison, "좌석", cli_sha256=seat_pin, release=version, production_approved=False,
            physical_seats=False, synthetic=True, external_google_account_tested=False, loopback=True)
    results = {}
    for ed in kit.guide.EDITIONS:
        archive = packages[f"Autograde-Classroom-{version}-{ed}-macos-arm64.zip"]
        raw = _read(assets / f"classroom{release}/mac-{ed}.json", 64 << 10)
        run = json.loads(raw, object_pairs_hook=_unique)
        server_folder = mac_reference_folder(release)
        reference = _read(assets / server_folder / f"mac-install/{ed}.json", 64 << 10)
        server = json.loads(reference, object_pairs_hook=_unique)
        cleanup = _record(assets / f"classroom{release}/cleanup-{ed}.json")
        _fields(cleanup, ed, ok=True, release=version, edition=ed, physical_seats=False, synthetic=True,
                temporary_installation_removed=True, loopback_listeners_released=5,
                summary_sha256=kit.digest(raw), production_approved=False)
        # The dedicated Mac runner checks both trials field for field. A
        # combined kit substitutes only the setup page and the wall clock.
        combined = dict(server, page_sha256=run["page_sha256"], elapsed_seconds=run["elapsed_seconds"])
        expected = (json.dumps(combined, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("ascii")
        _match(run["trial_sha256"], kit.digest(expected), ed)
        matched = comparison["trials"][ed]
        _fields(matched, ed, classroom_sha256=archive["zip_sha256"], summary_sha256=kit.digest(raw),
                installer=archive["source_server_sha256"], matched_except_setup_page_and_elapsed_seconds=True,
                reference_sha256=kit.digest(reference), trial_sha256=run["trial_sha256"],
                seat_checks=run["seat_checks"], previous_best=100, score_history=[60, 100, 60])
        _fields(run, ed, production_approved=False, external_google_account_tested=False, synthetic=True,
                loopback=True, physical_seats=False, release=version, edition=ed, ok=True,
                kit_sha256=archive["zip_sha256"], seat_tool_sha256=seat_pin,
                check_sha256=archive["files"]["check.py"], page_sha256=archive["files"]["server/START.html"],
                compact_sha256=server["kit_sha256"], faculty_seat=server["faculty_seat"],
                restored=True, score_history=[60, 100, 60], previous_best=100, previous_ide_session_revoked=True)
        _fields(run["faculty_seat"], ed, installed_guard_matched=True, nonrenewing_reads=True, stale_session=401)
        _fields(run["faculty_seat"]["browser"], ed, logout_from_html=True, logout_from_next=True,
                same_account_new_scope_refused=True, offline_retry=True, history_after_logout=True)
        if release >= 58:
            _fields(run, ed, operations_board=server["operations_board"])
            _fields(run["operations_board"], ed, anonymous=401, teacher=403, administrator=200,
                    logged_out=401, no_store=True, read_only=True, session_scope=True,
                    nonrenewing=True, student_navigation=True, student_scores=[60, 100])
            _fields(run["operations_board"]["browser"], ed, widths=[1366, 1100, 768, 375, 320],
                    admin_layouts=5, student_layouts=15, same_student_menu=True, scheduled_refresh=True)
            if release >= 59:
                _fields(run["operations_board"]["browser"], ed, grouped_controls=True,
                        score_refresh=True, flow_status=True)
        _match([entry["phase"] for entry in run["seat_checks"]], ["first_start", "after_restore"], ed)
        fingerprints = [seat["receipt_sha256"] for seat in run["seat_checks"]]
        _require(all(map(_digest, fingerprints)) and len(set(fingerprints)) == 2,
                 "좌석 점검 기록이 누락되었거나 중복됩니다.")
        for seat in run["seat_checks"]:
            _match(seat["checks"], dict.fromkeys(LABELS, "ok"), ed)
        results[ed] = matched["summary_sha256"]
    return results


def _seat_clients(station, version, pin):
    """Tie both address layouts and failed-login checks to this exact copy of the seat tool."""
    for client, platform, ports in (
        ("mac", "darwin", ("ephemeral", "ephemeral")),
        ("linux", "linux", ([443, 443], [20010, 20000])),
    ):
        report = _record(station / f"client-{client}.json")
        _fields(report, client, release=version, platform=platform, local_container=client == "linux",
                sha256=pin, synthetic=True, physical_seats=False, production_approved=False)
        checks = report["exercises"]
        _require(isinstance(checks, list) and len(checks) == 2, "좌석 주소 조합을 확인하세요.")
        for check, layout, addresses in zip(checks, ("two-hosts", "two-ports"), ports, strict=True):
            _fields(check, client, topology=layout, ports=addresses, exercise_passed=True,
                    host_headers_verified=True, missing_cookie_rejected=True, no_cookie_replay=True,
                    duplicate_refused=True, same_origin_refused_before_requests=True,
                    wrong_ide_route_rejected=True, checked_after_shutdown=True)


def _guides(assets, release, report, tool):
    """Bind observed screens to the HTML actually delivered for each platform and edition."""
    folder = assets / f"classroom{release}"
    station = assets / f"site{release}"
    version = report["release"]
    seat_guide = tool["files"]["START.html"]["sha256"]
    pin = tool["files"][f"Autograde-Seats-{version}.pyz"]["sha256"]
    pages = {}
    for name, pkg in report["packages"].items():
        files = pkg["files"]
        pages[name.removeprefix(f"Autograde-Classroom-{version}-").removesuffix(".zip")] = files["START.html"]
        _match(files["seats/START.html"], seat_guide, name)
        _match(files[f"seats/Autograde-Seats-{version}.pyz"], pin, name)
    _fields(_record(folder / "flow/flow.json"), "설치 화면", release=version,
            sums_sha256=report["sums_sha256"], update_pair_checks=6, navigation_shifts=0, console_errors=0,
            role_only_exports=True, student_has_no_operator_links=True)
    geometry = dict(release=version, errors=0, menu_shifts=0, clipped_labels=0, horizontal_overflow=0,
                    production_approved=False, external_requests=0)
    _fields(_record(folder / "layout/guide-layout.json"), "설치 안내", **geometry,
            start_sha256=pages, views=1344, guides=6)
    _fields(_record(station / "browser/guide-layout.json"), "좌석 안내", **geometry,
            cli_sha256=pin, guide_sha256=seat_guide, views=672)
    _fields(_record(station / "journey.json"), "좌석 명령", release=version,
            cli_sha256=pin, guide_sha256=seat_guide, cookie_fault_detected=True,
            corrected_pair_verified=True, external_requests=0, synthetic=True, physical_seats=False)
    if release >= 59:
        _seat_clients(station, version, pin)
    return pin


def verify(media, release):
    _require(type(release) is int and release in RECEIVERS, "검토한 판 번호를 지정하세요.")
    media = _cli_path(media)
    assets = ROOT / "docs/testing/assets"
    with _checking("서버 설치와 갱신"):
        spec = kit.selected(release).release
        server = trial.check(media, number=release)
    with _checking("실습실 점검 도구와 수령 파일"):
        tool = seats.build(trial.folder(media, "Seats", release), check=True, release=release)
        receipt = receiver.prepare(media, trial.folder(media, "Receipt", release), check=True, release=release)
        _match(receipt["files"][f"Autograde-Receipt-{spec.VERSION}.zip"], RECEIVERS[release], "수령 도구")
    with _checking("통합 ZIP과 채점기"):
        folder = trial.folder(media, "Classroom", release)
        report = components.examine(media, folder, receiver.INDEXES[release], release)
        _match(_record(assets / f"classroom{release}/components.json"), report, "설치본과 채점기")
    with _checking("설치·좌석 안내 화면"):
        pin = _guides(assets, release, report, tool)
    with _checking("파일 수령 시험"):
        targets = {name: pkg["zip_sha256"] for name, pkg in report["packages"].items()}
        targets.update(spec.DELIVERIES)
        transfers = _transfers(assets / f"receipt{release}", spec.VERSION, targets, receipt)
    with _checking("Mac 설치와 복원 기록"):
        site = _record(assets / f"site{release}/comparison.json")
        installs = _installations(assets, release, report["packages"], site, pin)
    return dict(release=spec.VERSION, verified_artifacts=targets, receipt_checks=transfers, mac_installations=installs,
                components_pending=server["review_pending"], active_network_checks=False,
                physical_seats=False, external_google_account_tested=False,
                production_approved=False, redistribution_approved=False, signed=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--release", required=True, type=int, choices=tuple(RECEIVERS))
    try:
        print(json.dumps(verify(**vars(parser.parse_args())), indent=2, sort_keys=True))
    except ReviewError as exc:
        parser.exit(1, f"‘{exc}’ 단계에서 대조를 중단했습니다. 같은 판의 원본과 시험 기록을 확인하세요.\n")
