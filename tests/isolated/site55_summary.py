"""Publish only redacted comparisons of the two recent synthetic Mac installations."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
original = sys.path[:]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
try:
    import check_account_acceptance as acceptance
    import check_classroom55_install as classroom
    import check_start_acceptance as start
    from scripts.build_site55 import build
    from scripts.classroom55 import mac_reference_folder
    from scripts.delivery_signature.verify import _require, _unique
    from scripts.qa_files import _cli_path, _read
    from scripts.site55 import receipt
    from scripts.site55.versions import RELEASES, identify
finally:
    sys.path[:] = original


# Pin the reviewed outer inventory independently of the captured summary.
CLASSROOM_CATALOGS = {
    56: "a3779e8449a491b42484994ef44f29fb26fbf1419332e520ff081aa55cdae75e",
    57: "fdf978c9756c917968194cf939c65e518a13fd0f43323b864f7a55517487fb24",
    58: "75d9e723034c535995d1f8647e8096c6de119c31167024964c7c1719ddfab90b",
    59: "d606d92b3feef15b7210e59f687551b4f3d34b8f2046136809531b66c52195e8",
}


def _integrated(media, output, edition, trial, records, number):
    root = media / f"Autograde-Classroom-R10.49.{number}"
    listing = _read(root / "SHA256SUMS", 4096)
    _require(sha256(listing).hexdigest() == CLASSROOM_CATALOGS[number], "Unexpected classroom catalog")
    pins = {name: digest for digest, name in (r.split() for r in listing.decode("ascii").splitlines())}
    kit = root / f"{root.name}-{edition}-macos-arm64.zip"
    args = SimpleNamespace(release=number, kit=kit, edition=edition, sha256=pins[kit.name])
    # Validate all 18 members with the same independent approvals as a real installation.
    # Nothing is executed and no student or account data is unpacked.
    with TemporaryDirectory(dir=Path("/tmp").resolve(strict=True)) as tmp:
        hashes = classroom._unpack(args, Path(tmp) / "media")
    _require(trial["page_sha256"] == hashes["server/START.html"], "Different classroom setup page")
    commands = {flag[2:]: code for flag, code in classroom.MODES}
    files = {"trial.json": trial, "seat-A.json": records[0], "seat-B.json": records[1]}
    expected = classroom._summary(args, hashes, commands, files)
    raw = _read(output / "summary.json", 64 << 10)
    acceptance.base._exact(json.loads(raw, object_pairs_hook=_unique), expected, "classroom summary")
    return dict(classroom_sha256=args.sha256, summary_sha256=sha256(raw).hexdigest(),
                matched_except_setup_page_and_elapsed_seconds=True)


def _expect(edition, pages, number):
    if number == 55:
        return acceptance._mac(edition, "install", pages)
    if number == 59:
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import check_mac_refresh_receipts
            return check_mac_refresh_receipts.expected(edition, "install", pages, {})
    if number == 58:
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import check_operations_release_receipts
            return check_operations_release_receipts.expected(edition, "install", pages, {})
    if number == 57:
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import check_seat_acceptance
            return check_seat_acceptance.expected(edition, "install", pages, {})
    return start.expected(edition, "install", pages, {})


def review(media, output, edition, *, number=55, integrated=False):
    _require(not integrated or number in CLASSROOM_CATALOGS, "Unknown integrated review")
    release = classroom._release(number).release
    name = f"Autograde-Server-{release.VERSION}-{edition}-macos-arm64.zip"
    installer = _read(media / f"Autograde-Server-{release.VERSION}" / name, 160 << 20)
    _require(sha256(installer).hexdigest() == release.DELIVERIES[name], "Installer mismatch")
    with ZipFile(BytesIO(installer)) as z:
        pages = {name: sha256(z.read("START.html")).hexdigest()}
    del installer
    data = _read(output / "trial.json", 64 << 10)
    row = json.loads(data, object_pairs_hook=_unique)
    server_folder = mac_reference_folder(number)
    reference = _read(ROOT / "docs/testing/assets" / server_folder / "mac-install" / (edition + ".json"), 64 << 10)
    original = json.loads(reference, object_pairs_hook=_unique)
    acceptance.base._exact(original, _expect(edition, pages, number), "reference")
    if integrated:
        # The summary binds the exact serialized trial, not just its parsed fields.
        _require(data == classroom._encode(row), "Different trial encoding")
        # _integrated checks the replacement page against the actual pinned classroom kit.
        pages[name] = row["page_sha256"]
    acceptance.base._exact(row, _expect(edition, pages, number), "installation")
    acceptance.base._exact(row, dict(original, page_sha256=pages[name],
                                     elapsed_seconds=row["elapsed_seconds"]), "regression")
    # The running installation checked both origins and ran the real --compare command.
    # Neither the addresses nor their per-visit pseudonym needs to leave the lab.
    a, b = (receipt.read(output / f"seat-{slot}.json") for slot in "AB")
    fields = json.loads(a, object_pairs_hook=_unique)
    now = int(time.time())
    with patch.object(receipt, "VERSION", release.VERSION):
        records = [receipt.validate(raw, visit=fields["visit"], seat=slot, target=fields["target"], now=now)
                   for raw, slot in ((a, "A"), (b, "B"))]
    _require(records[0]["run"] != records[1]["run"] and all(r["passed"] for r in records)
             and 0 <= records[1]["checked_at"] - records[0]["checked_at"] <= receipt.MAX_AGE, "Mismatch")
    admin = row["account_checks"]["admin"]
    evidence = (_integrated(media, output, edition, row, records, number) if integrated
                else dict(matched_except_elapsed_seconds=True))
    return dict(installer=release.DELIVERIES[name], trial_sha256=sha256(data).hexdigest(),
                reference_sha256=sha256(reference).hexdigest(), **evidence,
                elapsed_seconds=row["elapsed_seconds"], menu_layouts=row["navigation"]["installed_menu"]["layouts"],
                account_layouts=admin["browser"]["layouts"], account_menu_stable=admin["browser"]["stable_menu"],
                score_history=row["portal_and_api_history"], previous_best=row["previous_best"],
                stops=row["clean_stops"], revoked_old_ide=row["previous_ide_session_revoked"],
                faculty_admin_history_status=row["account_checks"]["faculty_history_denied"],
                seat_checks=[dict(phase=phase, checks=record["checks"], receipt_sha256=sha256(raw).hexdigest())
                             for phase, record, raw in zip(("first_start", "after_restore"), records, (a, b), strict=True)])


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", type=int, choices=RELEASES, default=55)
    parser.add_argument("--classroom", action="store_true", help="Review the matching integrated Mac kits")
    for field in ("media", "kit", "results"):
        parser.add_argument("--" + field, type=_cli_path, required=True)
    args = parser.parse_args()
    if args.classroom and args.release not in CLASSROOM_CATALOGS:
        parser.error(f"--classroom requires --release in {tuple(CLASSROOM_CATALOGS)}")
    version, application = identify(args.release)
    bundle = build(args.kit, check=True, release=args.release)
    pin = bundle["files"][application]["sha256"]
    _require(pin == classroom._release(args.release).pin, "Unexpected binary")
    prefix = "mac-" if args.classroom else "install-"
    trials = {key: review(args.media, args.results / (prefix + key), key,
                          number=args.release, integrated=args.classroom)
              for key in ("standard", "google")}
    result = dict(release=version, synthetic=True, loopback=True, platform="macos-arm64",
                  physical_seats=False, cli_sha256=pin, external_google_account_tested=False,
                  production_approved=False, trials=trials)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
