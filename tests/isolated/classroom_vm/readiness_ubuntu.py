"""Build offline Ubuntu classroom inputs from both independently exercised Mac scenarios."""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_field_trial import _private_module
from scripts import build_readiness_update as kit
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _read, _require

# Use private instances. Old receipts must continue to select their own input
# generators and compatibility policies, including the incompatible draft guard.
inputs = _private_module("gradebook_ubuntu_inputs")
source = _private_module("gradebook_guest")
COMMITS, INSTALLERS = kit.release.COMMITS, kit.release.INSTALLERS
EDITIONS, IMAGE, CHECKER = inputs.EDITIONS, inputs.IMAGE, inputs.CHECKER
ERROR = "수업 준비 점검판의 Ubuntu 설치·갱신·복귀 기록과 배포 파일을 확인하세요."
MAC = {
    "standard": "43dcb0dc2cd12b0afca909aa1e3c8844e86a0f6a3d3869ecd2a8b8ee28247dfa",
    "google": "d6f236e2b9900a2d6f57d6a9804334c78d289d8e555453267932e2cebacaf84c",
}
FRESH = {
    "standard": "fa222e89c60ad4a1084845aa7596bea7f07c3323a75643027af432dd52d43cde",
    "google": "d900d3eaa73bd0c4d0e947ea239e847d49f470ed66d22c97c1a6b45d4673d677",
}
ZIP = "6446e9d92a2cfb0766ed8b5a6f32edcc7ae7fc0e66b34ec345153af9c9348e95"
source.PINS.update({
    "check_course_readiness_update.py": "2b59c94a59030aa9d78f556f59f7811f70e538363c334a118b2a51a72ea8fdbc",
    "check_course_readiness_install.py": "048d6a7e95e725378ed576fe8041f15dbd96a1d64329389c0a8eb02f89dfc6f7",
    "relocation_class.py": "0b611e5ad4d57b32a6a112a35bc80e73540dad1b48660a8ad9137c1e60370d33",
    "recovered_python_class.py": "ca2ddd7dd1639449458b888d477dbcef9e235af99aaa00fa372e2dba27b91887",
    "readiness_release.py": "6ea27b0e03333a79ffcdaf58d57f64d2864e3d9e175b5d118acc2ae0116573ef",
})


def _mac(edition, fresh):
    _require(edition in EDITIONS, ERROR)
    tag, pins, index = ("grade178", FRESH, 2) if fresh else ("grade179", MAC, 1)
    raw = _read(ROOT / "docs/testing/assets" / tag / f"{edition}.json", 64 << 10)
    _require(sha256(raw).hexdigest() == pins[edition], ERROR)
    row = json.loads(raw, object_pairs_hook=_unique)
    _require(row["source_commit"] == COMMITS[index] and row["archive_sha256"] == INSTALLERS[edition, index]
             and row["operator_zip"] == edition and row["image"] == IMAGE and row["production_approved"] is False
             and row["teacher_scoped"] is row["passed"] is row["synthetic"] is row["local_https"] is True, ERROR)
    return row


def reference(edition):
    row = _mac(edition, False)
    _require(row["target_commit"] == COMMITS[2] and row["maintenance_sha256"] == ZIP
             and row["target_sha256"] == INSTALLERS[edition, 2] and row["updater_sha256"] == kit.PIN
             and row["draft_identical_both_switches"] is True, ERROR)
    return row


def fresh_reference(edition, cpu):
    _require(cpu in ("arm64", "amd64"), ERROR)
    expected = _mac(edition, True)
    # The enclosing VM verifies and records cleanup and scratch sizes for
    # both roots together, after the two installations have stopped.
    for key in ("bytes", "retained_empty_directories", "scratch_removed", "local_https",
                "passed", "synthetic", "production_approved"):
        del expected[key]
    return dict(expected, platform="ubuntu", image=IMAGE if cpu == "arm64" else inputs.prior.amd.IMAGE)


def validate(data, edition, retry=False, *, cpu="arm64"):
    _require(type(data) is dict, ERROR)
    main = dict(data)
    fresh = main.pop("fresh_install", None)
    _require(inputs.base.vm.encode(fresh) == inputs.base.vm.encode(fresh_reference(edition, cpu)), ERROR)
    inputs.validate(main, edition, retry, cpu=cpu)


def lesson():
    imports = f'''from contextlib import closing
from datetime import date
from hashlib import sha256
import json, os, re, runpy, secrets, sqlite3, subprocess, sys, time
from types import SimpleNamespace
import check_progress_upgrade as update
import check_rubric_installation as kit
import connection_update_ide as device
import installed_google_connection
import installed_gradebook as grades
import institution_capacity as ide
import seat_publications
import seat_transfer_records as records
from scripts.portal_update import readiness_release as connection_release

tool = SimpleNamespace(release=connection_release)
ROOT, STUDENTS, IMAGE = kit.ROOT, grades.STUDENTS, {IMAGE!r}
_course, totp = update._course, kit.totp
STATUS = "/instructor/operations/readiness"
'''
    get = source._functions
    parts = [
        imports,
        get("check_seat_update.py", "fingerprint", "transition"),
        get("check_gradebook_install.py", "_private_snapshot"),
        get("relocation_class.py", "_owner_enrollment"),
        get("recovered_python_class.py", "_teacher"),
        get("check_course_readiness_install.py", "_section", "_notice", "_check", "_lesson"),
        "readiness = SimpleNamespace(_check=_check)",
        get("check_course_readiness_update.py", "exercise"),
    ]
    return "\n\n".join(parts).encode()


# A separate empty root exercises the actual new installer rather than inferring
# new installation behavior from an in-place program switch.
_FRESH = '''
        log.update(target_commit=lesson.connection_release.COMMITS[2], maintenance_sha256=@ZIP@)
        clean = work / "ag-setup-readiness"
        clean.mkdir(mode=0o700)
        fresh_args = SimpleNamespace(**dict(vars(args), archive=args.target, sha256=expected[args.target]))
        fresh = lesson.kit.Installation(clean, fresh_args, {})
        assert fresh.root != app.root and not os.path.lexists(fresh.root)
        lesson._lesson(fresh)
        assert fresh.log["stopped"] and not fresh.invoke("status")["running"]
        assert fresh.log["source_commit"] == log["target_commit"] and fresh.log["backup_receipts"] == 2
        log["fresh_install"] = fresh.log
        print("new installation, resubmission and backup verified", flush=True)
'''.replace("@ZIP@", repr(ZIP))


def payload(cpu, edition):
    _require(cpu in ("arm64", "amd64") and edition in EDITIONS, ERROR)
    parts = inputs.base.helpers()
    del parts["connection_release.py"]
    for path in (HERE.parent / "installed_gradebook.py", ROOT / "scripts/portal_update/readiness_release.py"):
        parts[path.name] = source._source(path)
    guest = inputs.guest(cpu).decode()
    for before, after in [
        ('"progress_release", "gradebook_release"', '"progress_release", "readiness_release"'),
        ("        check_ports()\n        assert log", _FRESH + "        check_ports()\n        assert log"),
    ]:
        _require(guest.count(before) == 1, ERROR)
        guest = guest.replace(before, after)
    parts["seat_update_guest.py"] = guest.encode()
    test = lesson()
    if cpu == "amd64":
        parts["connection_update_ide.py"] = inputs.prior.amd.delayed_rollback(parts["connection_update_ide.py"])
        _require(test.count(IMAGE.encode()) == test.count(b"time.monotonic() + 100") == 1, ERROR)
        test = test.replace(IMAGE.encode(), inputs.prior.amd.IMAGE.encode())
        test = test.replace(b"time.monotonic() + 100", b"time.monotonic() + 600")
        # The one-off grant uses a separate CLI process under CPU emulation.
        # Keep all application deadlines and the readiness window unchanged.
        _require(test.count(b"timeout=30)") == 1, ERROR)
        test = test.replace(b"timeout=30)", b"timeout=120)")
    else:
        parts["fast_update_trial"] = inputs.base.vm.DRIVER.replace(
            b"login_update_guest.py", b"seat_update_guest.py").replace(b"@EDITION@", edition.encode("ascii"))
    parts["seat_lesson.py"] = test
    for name, data in parts.items():
        if name.endswith(".py"):
            compile(data, name, "exec")
    return parts


inputs.kit, inputs.COMMITS, inputs.INSTALLERS = kit, COMMITS, INSTALLERS
inputs.MAC, inputs.reference, inputs.base.trial.reference = MAC, reference, reference
inputs.payload, inputs.ERROR = payload, ERROR
base, manifest, prior = inputs.base, inputs.manifest, inputs.prior
