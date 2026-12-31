"""Check or rehearse a clean Ubuntu 24.04 ARM64 classroom with the reviewed offline sidecar."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
from check_field_trial import _private_module
from scripts import build_portal_offline
from scripts.delivery_signature.verify import _regular, _unique
from scripts.qa_files import _cli_path, _read, _require

history = _private_module("history_ubuntu")
PROFILES = ROOT / "docs/testing/assets/grade196/profiles.json"
PIN = "4c6b3094ac0ed06628c3c32af260eaf65a48473efc62d5b912e4bfbbbbf568b6"
ERROR = "오프라인 설치 도구와 Ubuntu ARM64 모의 수업 기록을 대조하세요."
KIT = "Portal-Offline.pyz"
TARGET = "ubuntu-arm64"


def profile(edition):
    raw = _read(PROFILES, 16 << 10)
    _require(edition in history.EDITIONS and sha256(raw).hexdigest() == PIN, ERROR)
    row = json.loads(raw, object_pairs_hook=_unique)["profiles"][edition + "-" + TARGET]
    _require(row.pop("wrong_cpu_rejected") is True and row["release"] == history.kit.LABEL
             and row["installer_sha256"] == history.INSTALLERS[edition, 2], ERROR)
    return row


def payload(edition):
    details = profile(edition)
    parts = history.base.helpers()
    del parts["connection_release.py"]
    parts.update(history.history_guest.helpers())
    parts["seat_lesson.py"] = history.history_guest.lesson()
    source = _read(HERE / "portal_kit_guest.py", 32 << 10)
    _require(source.count(b"@SHA256@") == 1, ERROR)
    parts["portal_kit_guest.py"] = source.replace(b"@SHA256@", details["sha256"].encode("ascii"))
    parts["fast_update_trial"] = history.base.vm.DRIVER.replace(
        b"login_update_guest.py", b"portal_kit_guest.py").replace(b"@EDITION@", edition.encode("ascii"))
    for name, body in parts.items():
        if name.endswith(".py"):
            compile(body, name, "exec")
    return parts


def pins(edition):
    """Rebuild the input list without regenerating any binary or allocating a guest disk."""
    row = profile(edition)
    return {"new.zip": row["installer_sha256"], "checker.pyz": history.CHECKER, KIT: row["sha256"],
            **{name: sha256(data).hexdigest() for name, data in payload(edition).items()}}


def manifest(media, edition, tar=None, *, retry=False):
    _require(not retry, ERROR)
    row = profile(edition)
    listing = pins(edition)
    portal = media / ("Autograde-Portal-Review-" + history.kit.LABEL) / "candidate/portal"

    def add(name, stream, size):
        if tar is not None:
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = size, 0o600
            tar.addfile(entry, stream)

    def copy(name, source, limit):
        with _regular(source) as (stream, size):
            _require(0 < size <= limit and file_digest(stream, "sha256").hexdigest() == listing[name], ERROR)
            stream.seek(0)
            add(name, stream, size)

    copy("new.zip", portal / f"Autograde-Portal-{edition}.zip", 16 << 20)
    copy("checker.pyz", media / "Autograde-Ubuntu-Check-58b007f9d7f6/Autograde-Check.pyz", 160 << 20)
    if tar is not None:
        with TemporaryDirectory(prefix="ag-ubuntu-offline-") as tmp:
            path = Path(tmp).resolve(strict=True) / KIT
            _require(build_portal_offline.build(media, edition, TARGET, path) == row, ERROR)
            copy(KIT, path, row["bytes"])
        for name, data in payload(edition).items():
            _require(sha256(data).hexdigest() == listing[name], ERROR)
            add(name, BytesIO(data), len(data))
        sums = history.base.vm.arm.run.sums(listing)
        add("SHA256SUMS", BytesIO(sums), len(sums))
    return listing


def validate(data, edition, retry=False):
    """Match every lesson result against the independently verified clean install."""
    _require(not retry and type(data) is dict and type(data.get("guest")) is dict, ERROR)
    guest, size = data["guest"], data.get("bytes")
    boot, version = guest.get("boot_id"), guest.get("python")
    _require(isinstance(boot, str) and re.fullmatch("[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}", boot)
             and isinstance(version, str) and re.fullmatch(r"3\.12\.[0-9]{1,3}", version)
             and type(size) is int and 0 < size < 16 << 30, ERROR)
    row = profile(edition)
    expected = dict(history.fresh_reference(edition), bytes=size, scratch_removed=True, passed=True,
                    synthetic=True, production_approved=False, local_https=True,
                    guest=dict(architecture="aarch64", boot_id=boot, python=version, ubuntu="24.04",
                               network_interfaces=["lo"], node="v26.15.1", containers_remaining=0,
                               checker_sha256=history.CHECKER),
                    offline=dict(sha256=row["sha256"], python=row["python"], npm=row["npm"],
                                 statuses=["verified", "checked", "installed", "already-installed"],
                                 changed_profile=False, temporary_removed=True, installed_stopped=True,
                                 repeated_install_unchanged=True, cold_home=True, default_profile=True))
    _require(history.base.vm.encode(data) == history.base.vm.encode(expected), ERROR)


def arm64(*, saved=False):
    driver = _private_module("check_gradebook_ubuntu")
    driver.inputs = SimpleNamespace(COMMITS=history.COMMITS, kit=history.kit, base=history.base,
                                    manifest=manifest, validate=validate)
    host = driver.arm64()
    original = host.summary

    def summary(results, base_size):
        row = original(results, base_size)
        del row["previous"]
        return dict(row, method="offline-clean-install", real_google_checked=False)

    host.summary = summary
    if saved:
        host.manifest = lambda _, edition: pins(edition)
    return host


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--output", type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--resume", metavar="BLANK_SHA256")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    if args.media is None:
        if not args.verify:
            parser.error("A new rehearsal requires --media.")
        result = arm64(saved=True).verify(None, args.output)
    else:
        result = arm64().run(args.media, args.output, node=args.node, resume=args.resume, check=args.verify)
    print(json.dumps(dict(result, media_checked=args.media is not None), sort_keys=True))


if __name__ == "__main__":
    main()
