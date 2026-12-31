"""Ubuntu update trial inputs and strict comparison with the independent Mac installations."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_field_trial import _private_module
from scripts import build_connection_update as kit
from scripts.build_operator_rehearsal import PIN as CHECKER
from scripts.delivery_signature.verify import _regular, _unique
from scripts.portal_installer.rehearsal import IMAGE
from scripts.portal_update.connection_release import COMMITS, INSTALLERS
from scripts.qa_files import _read, _require

# Isolate both the report comparator and VZ callbacks from the older update.
trial = _private_module("check_ubuntu_seat_update")
vm = trial.vm
EDITIONS = trial.EDITIONS
NODE_PIN = trial.NODE_PIN
ERROR = "Ubuntu 수업 서버의 판, 갱신 도구, 재제출과 IDE 연결 해제 기록을 확인하세요."
MAC = {
    "standard": "40e90b6e4295f98a09dcf05b34fe56897921919ba042b258c1a64f0c3af04b99",
    "google": "f1274757614b7578af57e6798e66ba30906fbcfc5de33d6eea6721c279da631c",
}
SOURCES = {
    "seat_update_guest.py": "0b66b8694585eda0f4e33b7dde887f6ba18f6661c682291a1fa094cdc96c673f",
    "check_connection_update.py": "c26bef5559544e8968b2516bb941dad50b0021f3c2d67d041aed125027b32641",
    "check_progress_upgrade.py": "1ec4e6ad95cf7c56a792b079f729b2b3bdfd72ba31478903a7c05b98e6b25116",
    "seat_publications.py": "1ad6380aa12daef8307792eb473de1ab9c8a5a23ced3250b47398a7f06a30f7a",
    "seat_transfer_records.py": "50e6615fce068b0f2d60ebbb85c06236ca9f641511a6b49423898e2209ec3b99",
    "installed_google_connection.py": "9c8c4ac0362c5f735fce180dce69b1aebee4f41a4f95fc1fe0c9ef4bb202ea95",
    "connection_update_ide.py": "6eea8d57b334f093a6680d51f25dc970d95d3234184bdf9a08f038c2291e0757",
    "progress_release.py": "912888a5e3b779c59210d60689a0944ff22a951e13277282dda212d71f7ae412",
    "connection_release.py": "fb3154b93db3bbb13d04afe40a9ce7c0ea4850124a9f0243e0c0f54413885cf9",
}


def _source(path):
    raw = _read(path, 128 << 10)
    _require(sha256(raw).hexdigest() == SOURCES[path.name], ERROR)
    return raw


def reference(edition):
    _require(edition in EDITIONS, ERROR)
    raw = _read(ROOT / "docs/testing/assets/seat170" / (edition + ".json"), 64 << 10)
    _require(sha256(raw).hexdigest() == MAC[edition], ERROR)
    result = json.loads(raw, object_pairs_hook=_unique)
    _require(result["image"] == IMAGE and result["operator_zip"] == edition
             and result["archive_sha256"] == INSTALLERS[edition, 1]
             and result["target_sha256"] == INSTALLERS[edition, 2]
             and result["updater_sha256"] == kit.PIN, ERROR)
    return result


def lesson():
    """Reuse the Mac assertions without GUI imports, user secrets or a Mac CLI."""
    base = trial.lesson().split(b"def exercise(", 1)[0]
    base = base.replace(b"from scripts.portal_update import seat_release",
                        b"from scripts.portal_update import connection_release\n"
                        b"import os\nimport connection_update_ide as device\nimport installed_google_connection")
    source = _source(HERE.parent / "check_connection_update.py")
    return base + source[source.index(b"def exercise("):source.index(b"def run(args):")]


def guest():
    """Keep the same interruption point, report disk, restart and offline checks."""
    script = _source(HERE / "seat_update_guest.py")
    return (script.replace(trial.kit.PIN.encode(), kit.PIN.encode())
            .replace(b'"seat_transfer_records")', b'"seat_transfer_records", "connection_update_ide", '
                     b'"installed_google_connection")')
            .replace(b"seat_release", b"connection_release"))


def helpers():
    return {p.name: _source(p) for p in [
        *(HERE.parent / (name + ".py") for name in ("check_progress_upgrade", "seat_publications",
            "seat_transfer_records", "connection_update_ide", "installed_google_connection")),
        *(ROOT / "scripts/portal_update" / (name + ".py") for name in ("progress_release", "connection_release")),
    ]}


def manifest(media, edition, tar=None, *, retry=False):
    _require(not retry and reference(edition)["source_commit"] == COMMITS[1], ERROR)
    files = {
        name: (media / ("Autograde-Portal-Review-" + COMMITS[i][:12]) / "candidate/portal"
               / f"Autograde-Portal-{edition}.zip", INSTALLERS[edition, i], 34 << 20)
        for i, name in enumerate(("old.zip", "new.zip"), 1)
    }
    files["update.pyz"] = (media / ("Autograde-Portal-Update-" + COMMITS[2][:12]) / kit.NAME, kit.PIN, 1 << 20)
    files["checker.pyz"] = (media / "Autograde-Ubuntu-Check-58b007f9d7f6/Autograde-Check.pyz", CHECKER, 160 << 20)
    pins = {}

    def add(name, stream, length):
        if tar is not None:
            member = tarfile.TarInfo(name)
            member.size, member.mode = length, 0o600
            tar.addfile(member, stream)

    for name, (path, pin, limit) in files.items():
        with _regular(path) as (stream, length):
            _require(0 < length <= limit and file_digest(stream, "sha256").hexdigest() == pin, ERROR)
            pins[name] = pin
            stream.seek(0)
            add(name, stream, length)
    payload = helpers()
    payload["seat_update_guest.py"] = guest()
    payload["seat_lesson.py"] = lesson()
    payload["fast_update_trial"] = vm.DRIVER.replace(b"login_update_guest.py", b"seat_update_guest.py").replace(
        b"@EDITION@", edition.encode("ascii"))
    for name, data in payload.items():
        pins[name] = sha256(data).hexdigest()
        add(name, BytesIO(data), len(data))
    listing = vm.arm.run.sums(pins)
    add("SHA256SUMS", BytesIO(listing), len(listing))
    return pins


trial.reference = reference
validate = trial.validate
vm.manifest = manifest
vm._check_report = validate
