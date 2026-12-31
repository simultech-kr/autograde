"""Cross-check the release, handoff and Ubuntu field evidence without preparing any machines."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(ROOT)]
import check_history_ubuntu as machines
import check_operations_candidate as candidate
from scripts import build_history_desk as desk
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require

ASSETS = ROOT / "docs/testing/assets"
PROOF = ASSETS / "grade190"
CURRENT = "7b63570322812f99396c3fd7fe5160a4fad50a3c5c35c01890b9843c9630c459"
HANDOFF = "9fe175f7267b4462fb832417174fe353d303b6271868370411e661d822ae75ba"
ERROR = "운영 이력판 설치 파일과 기관 인수·Ubuntu 시험 기록의 버전 및 지문을 확인하세요."


def _pinned(path, digest):
    raw = _read(path, 64 << 10)
    _require(sha256(raw).hexdigest() == digest, ERROR)
    return raw


def _same(row, **fields):
    # Python considers 1 == True and 0 == False. Never accept these as equivalent in evidence.
    encode = machines.inputs.base.vm.encode
    _require(type(row) is dict and fields.keys() <= row.keys()
             and encode({k: row[k] for k in fields}) == encode(fields), ERROR)


def _handoff():
    folder = ASSETS / "grade189"
    original = _pinned(folder / "SHA256SUMS", HANDOFF)
    pins = {k: v for v, k in (line.split("  ", 1) for line in original.decode().splitlines())}

    def read(name):
        return json.loads(_pinned(folder / name, pins[name]), object_pairs_hook=_unique)

    receipt = read("desk.json")
    _same(receipt, passed=True, verified=True, release=desk.VERSION, catalog_sha256=desk.supplier.CATALOG,
          layouts=400, production_approved=False, external_requests=0, orders_created=0, installations=0)
    _same(read("site-guide.json"), passed=True, release=desk.VERSION, tasks=receipt["tasks"],
          cli_sha256=desk.site.PIN, replayed_route_flags=machines.inputs.FRESH,
          zip_sha256=desk.KITS["site"][1], external_requests=0)
    for cpu in ("macos", "arm64", "amd64"):
        row = read(f"intake-{cpu}.json")
        _same(row, arch=cpu, passed=True, installed=False, intake_release=desk.VERSION,
              desk_sha256=desk.supplier.SUMS, bundle_sha256=desk.KITS["intake"][1],
              institutional_approval=False, temporary_removed=True, production_approved=False)
        for ed in machines.inputs.EDITIONS:
            _same(row["editions"][ed], server_sha256=machines.inputs.INSTALLERS[ed, 2],
                  updater_sha256=machines.inputs.kit.PIN, overwrite_refused=True, original_unchanged=True)
    return receipt


def _inputs(media, edition):
    src = machines.inputs
    pins = {"old.zip": src.INSTALLERS[edition, 1], "new.zip": src.INSTALLERS[edition, 2],
            "update.pyz": src.kit.PIN, "checker.pyz": src.CHECKER}
    pins.update({k: sha256(v).hexdigest() for k, v in src.payload("arm64", edition).items()})
    if media is not None:
        _require(src.manifest(media, edition) == pins, ERROR)
    return pins


def check(media=None, *, current=False):
    _require(not current or media is not None, "--current 검사에는 --media가 필요합니다.")
    receipt = _handoff()
    saved = json.loads(_pinned(ASSETS / "grade188/current.json", CURRENT), object_pairs_hook=_unique)
    _same(saved, source_commit=machines.inputs.COMMITS[2], previous=machines.inputs.COMMITS[1],
          passed=True, installed_now=False, current_checked=True, production_approved=False)
    if media is not None:
        _, observed = candidate.checked(media, current=current)
        _same(observed, **dict(saved, current_checked=current))
        _same(desk.build(media, media / desk.FOLDER, check=True), verified=True, orders_created=0,
              zip_sha256=receipt["zip_sha256"], reviewed_installers=2, production_approved=False)

    runner = machines.arm64()
    runner.manifest = _inputs
    pair = runner.verify(media, PROOF / "pair")
    _same(pair, release=desk.VERSION, previous=desk.PREVIOUS, disks_removed=True)

    def read(name):
        return json.loads(_read(PROOF / name, 8192), object_pairs_hook=_unique)

    _same(read("reuse.json"), **pair, reused=True)
    _same(read("guide.json"), receipts=pair["receipts"], desk_sha256=receipt["zip_sha256"],
          architecture=pair["architecture"], tasks=receipt["tasks"], release=desk.VERSION,
          replayed={ed: sorted(machines.inputs.field_reference(ed)) for ed in machines.inputs.EDITIONS},
          passed=True, commands_matched=True, wrong_edition_rejected=True, prior_release_blocked=True,
          files_only_locked=True, synthetic_https_failure="api_route", external_requests=0,
          installations=0, temporary_removed=True, production_approved=False)
    return dict(passed=True, release=desk.VERSION, previous=desk.PREVIOUS, current_checked=current,
                media_checked=media is not None, live_installations=0, production_approved=False,
                editions=list(machines.inputs.EDITIONS), desk_sha256=receipt["zip_sha256"],
                ubuntu_arm64=pair["receipts"], ubuntu_amd64="intake_only", vm_disks_removed=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path)
    cli.add_argument("--current", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(check(args.media, current=args.current), sort_keys=True, indent=2))
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        cli.error(str(exc) if type(exc) is ValueError else ERROR)
