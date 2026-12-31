"""Reconcile the readiness intake, field and Ubuntu records without running a trial or writing files."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(ROOT)]

import check_gradebook_delivery as previous
import check_readiness_ubuntu as machines
import check_readiness_update_records as updates
from scripts import build_readiness_delivery as delivery, build_readiness_site as site
from scripts.build_gradebook_delivery import _private
from scripts.qa_files import _cli_path, _read, _require

PROOF = ROOT / "docs/testing/assets/grade180"
INTAKE = "77155c4bc42ef3919dbbdf8b72490961180c18e69bde420146071779b5f17540"
SITE = "737379f0400cd299c7a04933bb3f3a55176e2d90b3059e21688fba1bf39d6363"
INITIAL = {"standard": "f431ba755ca6a6a4f99119d0707404946478aafc950b8f82d35d2fd7035e384d",
           "google": "5e8b30335802dfe9e79bf8bef0681d070b6d1a092059cdd8aa17124c304aa903"}
IMAGE = "ubuntu@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2"
ERROR = "수업 준비 점검판의 인수·현장·Ubuntu 기록을 빠짐없이 대조하세요."


def _baseline(name):
    action, edition = name.split("-", 1)
    _require(edition in EDITIONS and action in ("replace", "upgrade"), ERROR)
    # Verify the immutable grade178/179 source bytes, not just the release label.
    if action == "upgrade":
        return machines.inputs.reference(edition)
    return machines.inputs._mac(edition, True)


# Keep historical receipts independently verifiable even in the same Python process.
engine = _private(previous, "c813f300ef50efb5192b754db49a2472031c814c45ef2aa9930e6a0ffd39f030")
engine.PROOF, engine.INTAKE, engine.SITE, engine.INITIAL = PROOF, INTAKE, SITE, INITIAL
engine.delivery, engine.site, engine.mac = delivery, site, SimpleNamespace(_load=_baseline)
engine.machines = machines
ARCH, EDITIONS = engine.ARCH, engine.EDITIONS
match, read, field, linux = engine.match, engine.read, engine.field, engine.linux


def intake(row, arch):
    engine.intake(row, arch)
    if arch != "macos":
        match(row, ubuntu_image=IMAGE, host_mounts=False, intake_network=False,
              preparation_network=True, temporary_image_removed=True)


def guides():
    common = dict(passed=True, production_approved=False, external_requests=0, layouts=64)
    match(read("intake-guide"), **common, javascript=False, keyboard=True, print_selection=True,
          images={}, intake_release=site.VERSION, sha256sums=delivery.SUMS, bundle_sha256=INTAKE)
    match(read("site-guide"), **common, verified=True, keyboard_links=4, print_checked=True,
          synthetic_reports=True, script_syntax_checked=4, rejected_cases_per_edition=10,
          classroom_items={"standard": 9, "google": 10}, manual_readiness_steps=2,
          widths=[320, 390, 640, 641, 760, 761, 1024, 1366], release=site.VERSION,
          cli_sha256=site.PIN, zip_sha256=SITE, sums_sha256=sha256(site.files()["SHA256SUMS"]).hexdigest())


def verify_media(media):
    desk = media / delivery.FOLDER
    match(delivery.publish(media, desk, verify=True), ok=True, production_approved=False, orders_created=0,
          sha256sums=delivery.SUMS, manifest_sha256=delivery.CATALOG)
    # bundle() would create a missing archive. Verification must fail instead.
    _require(sha256(_read(desk.with_suffix(".zip"), 1 << 20)).hexdigest() == INTAKE, ERROR)
    match(site.build(media / site.FOLDER, check=True), zip_sha256=SITE, production_approved=False)


def check(media=None, *, include_amd64=False):
    match(updates.check(media), passed=True, production_approved=False, target=site.VERSION,
          previous=delivery.kit.release.COMMITS[1][:12], mac_upgrade_and_rollback=2)
    if media is not None:
        verify_media(media)
    guides()
    # The AMD64 intake is always required. Only its distinct full VM pair is optional.
    for arch in ARCH:
        intake(read("intake-" + arch), arch)
    sizes = [field(read(prefix + edition), edition, upgrade) for edition in EDITIONS
             for prefix, upgrade in (("site-", False), ("change-", True))]
    cpus = ("arm64", "amd64") if include_amd64 else ("arm64",)
    ubuntu = {cpu: linux(cpu, media) for cpu in cpus}
    return dict(passed=True, release=site.VERSION, production_approved=False, publisher_verified=False,
                live_installations=0, media_checked=media is not None, intake_paths=2 * len(EDITIONS) * len(ARCH),
                reviewed_classrooms=2 * len(EDITIONS), site_scenarios=len(sizes), amd64_included=include_amd64,
                ubuntu_trials=len(ubuntu) * len(EDITIONS), site_logical_bytes=sum(sizes), ubuntu_logical_bytes=ubuntu)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path)
    cli.add_argument("--include-amd64", action="store_true", help="Require both additional x86_64 VM receipts.")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as a regular user.")
    try:
        print(json.dumps(check(**vars(cli.parse_args())), sort_keys=True, indent=2))
    except FileNotFoundError as exc:
        path = Path(exc.filename or "")
        if path.is_relative_to(PROOF.parent):
            cli.error(f"검증 기록이 없습니다. {path.relative_to(ROOT)}")
        cli.error("원본 배포 매체의 위치와 필수 파일을 확인하세요.")
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        cli.error(ERROR)
