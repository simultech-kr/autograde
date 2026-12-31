"""Rehearse the reviewed seat update, rollback and interrupted switch in two isolated Ubuntu guests."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from uuid import UUID

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_field_trial import _private_module
from scripts import build_seat_update as kit
from scripts.build_operator_rehearsal import PIN as CHECKER
from scripts.delivery_signature.verify import _regular, _unique
from scripts.portal_installer.rehearsal import IMAGE
from scripts.portal_update.seat_release import COMMITS, INSTALLERS
from scripts.qa_files import _cli_path, _read, _require

# Reuse the original VZ disk lifecycle and console protocol in a private module.
# The earlier release's checker and evidence remain independently reproducible.
vm = _private_module("check_ubuntu_login_update")
EDITIONS = ("standard", "google")
NODE_PIN = "445cbe20f8dd106dabd470c81bcb0f7758684dac81dc2b68dffcb8af6de927b5"
MAC = {
    "standard": "f0000cf4ffaf1f220a8198cc7ae899b9625a37d7ff1a56085dc0303e7f969136",
    "google": "29cd9bc3e1524ccc2ccb05aa3c49d6c94bf72fd9756ebeb430367d8bc5c383f6",
}
ERROR = "Ubuntu 시험 입력, 복구 결과 또는 임시 파일 정리 기록을 확인하세요."


def reference(edition):
    _require(edition in EDITIONS, ERROR)
    data = _read(ROOT / "docs/testing/assets/seat149" / (edition + ".json"), 64 << 10)
    _require(sha256(data).hexdigest() == MAC[edition], ERROR)
    return json.loads(data, object_pairs_hook=_unique)


def lesson():
    # Ship the three identical exercise functions, without the Mac host CLI,
    # Playwright or the macOS sign-and-package dependencies.
    source = _read(HERE.parent / "check_seat_update.py", 64 << 10)
    _require(sha256(source).hexdigest() == "387ae36a1efb08a377250f0e4362424ae82c66bc0d44e6942310d94131080891",
             "두 플랫폼의 공통 수업 시험을 검토하세요.")
    body = source[source.index(b"def fingerprint("):source.index(b"def run(args):")]
    imports = f"""from hashlib import sha256
import runpy
import secrets
from types import SimpleNamespace
import check_progress_upgrade as update
import check_rubric_installation as kit
import institution_capacity as ide
import seat_publications
import seat_transfer_records
from scripts.portal_update import seat_release
IMAGE = {IMAGE!r}
STUDENTS = ("990001", "990002")
"""
    return imports.encode("utf-8") + body


def manifest(media, edition, tar=None, *, retry=False):
    _require(not retry and reference(edition)["image"] == IMAGE, ERROR)
    portal = f"Autograde-Portal-{edition}.zip"
    files = {
        name: (media / ("Autograde-Portal-Review-" + COMMITS[i][:12]) / "candidate/portal" / portal,
               INSTALLERS[edition, i], 34 << 20)
        for i, name in enumerate(("old.zip", "new.zip"), 1)
    }
    files["update.pyz"] = (media / ("Autograde-Portal-Update-" + COMMITS[2][:12]) / kit.NAME, kit.PIN, 1 << 20)
    files["checker.pyz"] = (media / "Autograde-Ubuntu-Check-58b007f9d7f6/Autograde-Check.pyz", CHECKER, 160 << 20)
    pins = {}

    def add(name, stream, size):
        if tar is not None:
            info = tarfile.TarInfo(name)
            info.size, info.mode = size, 0o600
            tar.addfile(info, stream)

    for name, (path, pin, limit) in files.items():
        with _regular(path) as (stream, size):
            _require(0 < size <= limit and file_digest(stream, "sha256").hexdigest() == pin,
                     f"{edition} 설치 원본을 확인하세요. {name}")
            pins[name] = pin
            stream.seek(0)
            add(name, stream, size)
    paths = (HERE / "seat_update_guest.py", HERE.parent / "check_progress_upgrade.py",
             HERE.parent / "seat_publications.py", HERE.parent / "seat_transfer_records.py",
             ROOT / "scripts/portal_update/progress_release.py", ROOT / "scripts/portal_update/seat_release.py")
    payload = {p.name: _read(p, 128 << 10) for p in paths}
    payload["seat_lesson.py"] = lesson()
    payload["fast_update_trial"] = vm.DRIVER.replace(b"login_update_guest.py", b"seat_update_guest.py").replace(
        b"@EDITION@", edition.encode("ascii"))
    for name, data in payload.items():
        pins[name] = sha256(data).hexdigest()
        add(name, BytesIO(data), len(data))
    listing = vm.arm.run.sums(pins)
    add("SHA256SUMS", BytesIO(listing), len(listing))
    return pins


def validate(report, edition, retry=False):
    """Allow only host-dependent measurements to differ from the pinned Mac class."""
    _require(not retry and type(report) is dict and type(report.get("guest")) is dict, ERROR)
    guest = report["guest"]
    boot, python, size = guest.get("boot_id"), guest.get("python"), report.get("bytes")
    _require(type(boot) is str and len(boot) == 36 and UUID(boot).version == 4 and str(UUID(boot)) == boot
             and type(python) is str and re.fullmatch(r"3\.12\.(0|[1-9][0-9]{0,2})", python)
             and type(size) is int and 0 < size < 16 << 30, ERROR)
    expected = reference(edition)
    expected.pop("retained_empty_directories")
    expected.update(platform="ubuntu", bytes=size, scratch_removed=True,
                    guest=dict(ubuntu="24.04", architecture="aarch64", python=python, node="v26.15.1",
                               network_interfaces=["lo"], boot_id=boot, containers_remaining=0, checker_sha256=CHECKER),
                    interruption=dict(after_source_move=True, recovered="previous-restored", repeat_no_pending=True,
                                      same_runtime=True, data_config_unchanged=True, restore_rehearsal=True,
                                      submission_receipts=4, report_revisions=2))
    expected["routes"].append(expected["routes"][0])
    _require(vm.encode(report) == vm.encode(expected), ERROR)


vm.manifest = manifest
vm._check_report = validate


def _entries(folder, names):
    _require(folder.resolve(strict=True) == folder and folder.is_dir()
             and set(os.listdir(folder)) == names, ERROR)


def _clean(folder, *, busy=False, **fields):
    # qa_run can return successfully with busy_scratch=True. Never report
    # that as retired, and never start another VM in a partial result tree.
    raw = _read(folder / "verified.json", 4096)
    record = json.loads(raw, object_pairs_hook=_unique)
    _require(type(record) is dict, ERROR)
    count = record.get("temporary_file_bytes")
    _require(type(count) is int and 16 << 30 < count < 64 << 30, ERROR)
    expected = dict(passed=True, production_approved=False, temporary_file_bytes=count, **fields)
    summary = dict(expected, scratch_removed=not busy)
    if busy:
        summary.update(busy_scratch=True)
    _require(raw == vm.encode(expected) and _read(folder / "summary.json", 4096) == vm.encode(summary), ERROR)
    return count


def _preparation(work, size):
    """Docker Desktop can hold its read-only builder scripts after disk retirement."""
    _require(re.fullmatch(r"work-[a-z0-9_]{8}", work.name), ERROR)
    _entries(work, {"base"})
    base = work / "base"
    pointer = _read(base / "path", 4096)
    sandbox = Path(pointer.decode().rstrip("\n"))
    _require(pointer == (str(sandbox) + "\n").encode() and sandbox.parent == base
             and re.fullmatch(r"autograde-classroom\.[a-zA-Z0-9]{6}", sandbox.name), ERROR)
    _entries(base, {"path", "classroom_vm", "bicycle_vm", sandbox.name})
    _entries(sandbox, set())
    total = len(pointer)
    for directory in ("bicycle_vm", "classroom_vm"):
        names = {Path(f).name for f in vm.plan.BASE_FILES if Path(f).parent == Path(directory)}
        _entries(base / directory, names)
        for name in names:
            if name == "ag-trial":
                expected = vm.arm.run.GUEST.encode()
            else:
                expected = _read(HERE.parent / directory / name, 65536)
            if name == "assemble":
                expected = expected.replace(b"truncate -s 10G root.img", b"truncate -s 16G root.img")
            _require(_read(base / directory / name, 65536) == expected, ERROR)
            total += len(expected)
    _require(total == size, ERROR)


def verify_pair(media, folder, *, portable=False):
    """Read only. Match the independent guest results and both cleanup layers."""
    records = {"summary.json", "verified.json"}
    _require(folder.resolve(strict=True) == folder and folder.is_dir(), ERROR)
    summary = json.loads(_read(folder / "summary.json", 4096), object_pairs_hook=_unique)
    busy = type(summary) is dict and summary.get("busy_scratch") is True
    expected = records | set(EDITIONS)
    extra = set(os.listdir(folder)) - expected
    _require(not extra or busy and len(extra) == 1, ERROR)
    _entries(folder, expected | extra)
    boots, links, clones = set(), {}, 0
    for edition in EDITIONS:
        trial = folder / edition
        _entries(trial, {"update.json", "vm"})
        _entries(trial / "vm", records)
        path = trial / "update.json"
        result = vm.verify(media, edition, path)
        boots.add(result["guest"]["boot_id"])
        raw = _read(path, 96 << 10)
        _require(raw == vm.encode(vm.receipt(manifest(media, edition), result)), ERROR)
        links[edition] = sha256(raw).hexdigest()
        clones += _clean(trial / "vm", receipt_sha256=links[edition])
    before = json.loads(_read(folder / "verified.json", 4096), object_pairs_hook=_unique)
    prep = before.get("preparation_bytes") if type(before) is dict else None
    _require(len(boots) == 2 and type(prep) is int and 0 < prep < 1 << 20, ERROR)
    size = _clean(folder, busy=busy, receipts=links, disks_removed=True, synthetic=True, preparation_bytes=prep)
    _require(16 << 30 < size - clones < 17 << 30, ERROR)
    if busy and (extra or not portable):
        _require(len(extra) == 1, ERROR)
        _preparation(folder / next(iter(extra)), prep)
    _entries(folder, expected | extra)
    return dict(verified=True, scratch_removed=not busy, disks_removed=True, editions=list(EDITIONS),
                temporary_file_bytes=size, preparation_bytes=prep, production_approved=False)


def ensure_pair(media, folder, node):
    """Never expand another pair into an existing output or retry a failed run blindly."""
    with _regular(node) as (stream, size):
        _require(0 < size < 128 << 20 and file_digest(stream, "sha256").hexdigest() == NODE_PIN, ERROR)
    existing = os.path.lexists(folder)
    if not existing:
        vm.run(media, "both", node, folder)
    return dict(verify_pair(media, folder), reused=existing)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--node", type=_cli_path)
    parser.add_argument("--edition", choices=EDITIONS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    if args.verify and args.edition and not args.node:
        vm.verify(args.media, args.edition, args.verify)
        print(args.edition, "verified")
    elif args.verify and not args.node:
        print(json.dumps(verify_pair(args.media, args.verify, portable=True), sort_keys=True))
    elif args.output and args.node and not args.edition:
        print(json.dumps(ensure_pair(args.media, args.output, args.node), sort_keys=True))
    else:
        parser.error("Choose --verify for a pair, --edition with --verify for one receipt, or --node and --output.")


if __name__ == "__main__":
    main()
