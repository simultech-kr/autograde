"""Prepare isolated Ubuntu trials for the gradebook review without retargeting old releases."""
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
import assisted_update_inputs as prior
import gradebook_guest
from scripts import build_gradebook_update as kit
from scripts.delivery_signature.verify import _regular, _unique
from scripts.qa_files import _read, _require

base = _private_module("connection_update_payload")
COMMITS, INSTALLERS = kit.release.COMMITS, kit.release.INSTALLERS
EDITIONS, IMAGE, CHECKER = base.EDITIONS, base.IMAGE, base.CHECKER
ERROR = "성적표 검토판 Ubuntu 시험의 입력과 결과를 대조하세요."
MAC = {
    "standard": "b7ea91563c2623032f9a87dfc0c0662fc83d50bde920974997c318304968c4d6",
    "google": "6de661a9ab10d0e7dafc54fb00bce7f25a065f825f71827c391c031b2fea0f7e",
}
CANDIDATE = "08de10c0aa15965f1fcb8092a6f759c74c8388e0c5c91cfe898ac84d922bfffb"


def reference(edition):
    _require(edition in EDITIONS, ERROR)
    path = ROOT / "docs/testing/assets/grade175" / f"upgrade-{edition}.json"
    raw = _read(path, 64 << 10)
    _require(sha256(raw).hexdigest() == MAC[edition], ERROR)
    row = json.loads(raw, object_pairs_hook=_unique)
    _require(row["source_commit"] == COMMITS[1] and row["archive_sha256"] == INSTALLERS[edition, 1]
             and row["target_sha256"] == INSTALLERS[edition, 2] and row["updater_sha256"] == kit.PIN
             and row["candidate_sha256"] == CANDIDATE and row["mode"] == "upgrade" and row["passed"] is True
             and row["operator_zip"] == edition and row["image"] == IMAGE and row["production_approved"] is False
             and row["pending_draft_refusals"] == ["rollback-plan", "rollback"]
             and row["gradebook_recovery"]["versions"] == [1, 2, 3] and row.pop("launchd_log_simulated") is True, ERROR)
    return row


base.trial.reference = reference


def expected(cpu):
    _require(cpu in ("arm64", "amd64"), ERROR)
    return [dict(row, release=kit.LABEL) for row in prior.expected(cpu)]


def validate(data, edition, retry=False, *, cpu="arm64"):
    """Compare with the Mac classroom and check real failure receipts separately."""
    _require(type(data) is dict, ERROR)
    trial = dict(data)
    observations = trial.pop("diagnostics", None)
    _require(type(observations) is list and len(observations) == len(prior.CASES), ERROR)
    for row, original in zip(observations, expected(cpu), strict=True):
        elapsed = row.get("elapsed_seconds") if type(row) is dict else None
        _require(type(elapsed) is int and elapsed >= 0 and base.vm.encode(row) ==
                 base.vm.encode(dict(original, elapsed_seconds=elapsed)), ERROR)
    base.validate(trial, edition, retry)


def guest(cpu):
    program = prior.guest(cpu)
    if cpu == "amd64":
        # Both editions receive the same failure-only, redacted diagnostics.
        program = prior.diagnostic_guest(program)
    source = program.decode()
    for old, new in (
        (prior.kit.PIN, kit.PIN),
        (repr(prior.expected(cpu)), repr(expected(cpu))),
        ('"installed_google_connection"):', '"installed_google_connection", "installed_gradebook"):'),
        ('("progress_release", "connection_release"):', '("progress_release", "gradebook_release"):'),
    ):
        _require(source.count(old) == 1, ERROR)
        source = source.replace(old, new)
    compile(source, "seat_update_guest.py", "exec")
    return source.encode()


def payload(cpu, edition):
    _require(cpu in ("arm64", "amd64") and edition in EDITIONS, ERROR)
    parts = base.helpers()
    del parts["connection_release.py"]
    parts.update(gradebook_guest.helpers())
    parts["seat_update_guest.py"] = guest(cpu)
    lesson = gradebook_guest.lesson()
    if cpu == "amd64":
        parts["connection_update_ide.py"] = prior.amd.delayed_rollback(parts["connection_update_ide.py"])
        _require(lesson.count(IMAGE.encode()) == 1, ERROR)
        lesson = lesson.replace(IMAGE.encode(), prior.amd.IMAGE.encode())
    else:
        parts["fast_update_trial"] = base.vm.DRIVER.replace(b"login_update_guest.py", b"seat_update_guest.py").replace(
            b"@EDITION@", edition.encode("ascii"))
    parts["seat_lesson.py"] = lesson
    for name, body in parts.items():
        if name.endswith(".py"):
            compile(body, name, "exec")
    return parts


def manifest(media, edition, tar=None, *, retry=False, cpu="arm64"):
    _require(not retry and reference(edition)["operator_zip"] == edition, ERROR)
    kit.pack(media / kit.FOLDER, check=True)
    files = {
        name: (media / ("Autograde-Portal-Review-" + COMMITS[i][:12]) / "candidate/portal"
               / f"Autograde-Portal-{edition}.zip", INSTALLERS[edition, i], 34 << 20)
        for i, name in enumerate(("old.zip", "new.zip"), 1)
    }
    files["update.pyz"] = (media / kit.FOLDER / kit.NAME, kit.PIN, 1 << 20)
    if cpu == "amd64":
        checker = media / ("Autograde-Ubuntu-Check-" + prior.amd.build_retry_field.RELEASE)
        files["checker.pyz"] = (checker / "Autograde-Check-ubuntu-amd64.pyz", prior.amd.CHECKER, 160 << 20)
    else:
        files["checker.pyz"] = (media / "Autograde-Ubuntu-Check-58b007f9d7f6/Autograde-Check.pyz", CHECKER, 160 << 20)
    pins = {}

    def add(name, stream, length):
        if tar is not None:
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = length, 0o600
            tar.addfile(entry, stream)

    for name, (path, pin, limit) in files.items():
        with _regular(path) as (stream, length):
            _require(0 < length <= limit and file_digest(stream, "sha256").hexdigest() == pin, ERROR)
            pins[name] = pin
            stream.seek(0)
            add(name, stream, length)
    for name, data in payload(cpu, edition).items():
        pins[name] = sha256(data).hexdigest()
        add(name, BytesIO(data), len(data))
    listing = base.vm.arm.run.sums(pins)
    add("SHA256SUMS", BytesIO(listing), len(listing))
    return pins
