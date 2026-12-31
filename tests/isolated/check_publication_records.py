"""Cross-check archived browser, terminal and guest receipts without staging any delivery ZIP."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts import build_publication_handoff as kit, ubuntu_choice
from scripts.qa_files import _cli_path, _read, _require

ERROR = "설치 묶음, 서명 시험, CPU별 결과와 정리 기록을 확인하세요."


def read(path):
    return json.loads(_read(path, 65536))


def passed(folder):
    verified = read(folder / "verified.json")
    summary = read(folder / "summary.json")
    _require(verified["production_approved"] is False and verified["passed"] is True
             and "scratch_removed" not in verified and summary.get("scratch_removed") is True
             and summary == dict(verified, scratch_removed=True)
             and not list(folder.glob("work-*")), ERROR)
    return summary


def course_checks(profile, edition, arch, actual):
    paths = dict.fromkeys(("api", "api_route", "web", "instructor_login", "student_bootstrap",
                           "next", "instructor_portal", "student_portal"), True)
    if arch == "amd64":
        _require(actual["launcher"]["release"] == profile.release and actual["component_http"] == paths
                 and actual["full_service_started"] is False and actual["startup_denied"] == "runner_image_runtime_unavailable"
                 and actual["servers_stopped"] is True and actual["temporary_runtime_removed"] is True
                 and actual["synthetic_google_config"] is (edition == "google"), ERROR)
        return
    lesson = actual["lesson"]
    _require(actual["source_manifest_sha256"] == profile.manifests[edition]
             and actual["archive_sha256"] == profile.archives[edition]
             and actual["installer_sha256"] == profile.installer
             and actual["grade_tested"] is True and actual["https"] == actual["checks"] == paths
             and lesson["overview"] == [[0, 0], [1, 0], [1, 1], [1, 1]]
             and lesson["official_counts"] == [0, 1, 1] and lesson["published_scores"] == [100, 60]
             and lesson["previous_best"] == lesson["best_csv"] == 100 and lesson["latest_csv"] == 60
             and all(lesson[k] is True for k in ("admin_mfa", "api_revoked", "portal_and_api_agree",
                                                "student_logged_out", "instructor_logged_out", "distinct_sources"))
             and actual["rehearsal"] == dict(archive_verified=True, wrong_pin_rejected=True, restored=False,
                     offline_checks_passed=True, identity_compared=True, counts=dict(receipts=2, results=2, published=2)),
             ERROR)


def choice_checks(profile, catalog, evidence, raw):
    selected = read(evidence / "choice/summary.json")
    page = ubuntu_choice.render(catalog, profile.release)
    _require(_read(evidence / "choose.html", 32768) == page and selected == dict(
        passed=True, synthetic=True, production_approved=False, external_requests=0, release=profile.release,
        page_sha256=sha256(page).hexdigest(), catalog_sha256=sha256(raw).hexdigest(),
        copy_mocked=True, print_mocked=True, selection_fallback=True, reset=True,
        themes=["light", "dark"], widths=[320, 375, 768, 1024, 1280], selections=40), ERROR)
    _require(read(evidence / "guide/summary.json") == dict(passed=True, synthetic=True, production_approved=False,
             handouts=4, external_requests=0, release=profile.release, themes=["light", "dark"],
             widths=[320, 375, 560, 561, 780, 781, 1280]), ERROR)


def confirm(catalog, evidence, *, release=kit.RELEASE):
    profile = kit.resolve(release)
    raw = _read(catalog / "delivery.json", 65536)
    kit.shared._verify_catalog(catalog, kit._approved_files(raw, profile))
    arm = evidence / "arm64"
    vm, disk = passed(arm / "vm"), passed(arm)
    _require(vm["receipt_sha256"] == disk["receipt_sha256"] == sha256(_read(arm / "update.json", 65536)).hexdigest()
             and disk["base_disks_removed"] is True and disk["release"] == release
             and disk["temporary_file_bytes"] > vm["temporary_file_bytes"] > 0, ERROR)
    install = read(arm / "update.json")["guest_result"]
    build = read(evidence / "amd64.json")
    for result in (install, build):
        _require(result["passed"] is True and result["production_approved"] is False, ERROR)
    _require(install["actual_google_signin"] is False and install["interfaces"] == ["lo"]
             and build["temporary_resources_removed"] is True and build["grading_tested"] is False, ERROR)
    if release != kit.RELEASE:
        _require(install["release"] == release and build["archive_sha256"] == profile.archives
                 and build["installer_sha256"] == profile.installer and build["real_workstations"] is False
                 and build["install_network"] is False and install["offline"] is True, ERROR)
        choice_checks(profile, catalog, evidence, raw)
    sizes = []
    for arch in kit.ARCHES:
        for edition in kit.EDITIONS:
            name = kit.filename(edition, arch, release=release)
            entry = kit.trust._select(raw, name, "institution")
            browser = passed(evidence / "signed" / f"{edition}-{arch}")
            actual = install["editions"][edition] if arch == "arm64" else build["editions"][edition]
            if release != kit.RELEASE:
                course_checks(profile, edition, arch, actual)
            if arch == "arm64":
                digest = actual["handout_sha256"]
                _require(actual["python_probe"] == dict(negative_score=0, solution_score=100, tests_per_answer=5)
                         and actual["stopped"] is True and actual["restarted"] is True, ERROR)
            else:
                digest = build["handoff_sha256"][edition]
                _require(actual["launcher"]["installed"] is False and actual["launcher"]["ready"] is True
                         and actual["corrupted_archive_rejected"] is True
                         and actual["corrupted_runtime_rejected"] is True, ERROR)
            _require(browser["sha256"] == entry["sha256"] == digest and browser["size"] == entry["size"]
                     and browser["archive"] == name and browser["release"] == entry["release"] == release
                     and browser["external_requests"] == 0
                     and all(browser[k] is True for k in ("last_byte_change_rejected", "wrong_fingerprint_rejected",
                                                           "synthetic", "browser", "terminal", "visitor_reset")), ERROR)
            sizes.append(entry["size"])
    return dict(archives=len(sizes), temporary_zip_bytes=sum(sizes), largest_single_zip_bytes=max(sizes),
                temporary_vm_bytes=disk["temporary_file_bytes"], catalog_bytes=sum(
                    (catalog / file).stat().st_size for file in kit.shared.VERIFY_FILES),
                synthetic_signer=True, passed=True, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--release", choices=kit.PROFILES, default=kit.RELEASE)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--evidence", type=_cli_path, required=True)
    args = cli.parse_args()
    print(json.dumps(confirm(args.media / kit.resolve(args.release).catalog, args.evidence, release=args.release), sort_keys=True, indent=2))
