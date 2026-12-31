"""Rehearse or verify the IDE disconnect update on two offline, emulated Ubuntu AMD64 systems."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from check_field_trial import _private_module
from connection_x86_inputs import inputs, seat
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require

# Preserve the earlier pair's comparator while retaining all its CPU, firmware,
# console, report-disk and power-off checks for this update.
host = _private_module("check_seat_x86")
host.seat = seat
runner, spec, collect, validate, encode = host.runner, host.spec, host.collect, host.validate, host.encode
ERROR = "Ubuntu AMD64 갱신 시험의 입력, 종료 기록과 임시 파일 정리 상태를 확인하세요."
SCHEMA = "ubuntu-connection-x86-v1"
COMPLETE = {"verified.json", "summary.json"}


def receipt(edition, pins, files, result, transcript, size):
    base = host.receipt(edition, pins, files, result, transcript, size)
    return dict(base, schema=SCHEMA, mac_reference_sha256=seat.MAC[edition])


def read(folder, edition, pins, files, *, pending=False):
    _require(folder.resolve(strict=True) == folder and (pending or set(os.listdir(folder)) == COMPLETE), ERROR)
    raw = _read(folder / "verified.json", 65536)
    row = json.loads(raw, object_pairs_hook=_unique)
    _require(type(row) is dict, ERROR)
    expected = receipt(edition, pins, files, row.get("guest_result"), row.get("transcript_sha256"),
                       row.get("temporary_file_bytes"))
    _require(raw == encode(expected), ERROR)
    if not pending or not os.path.lexists(folder / "waiting.json"):
        _require(_read(folder / "summary.json", 65536) == encode(dict(expected, scratch_removed=True)), ERROR)
    return expected


def retry_key(edition, work, pins, files):
    # The only compatible retry changes are a failure-only diagnostic and
    # accounting for the expiry of a previously denied device authorization.
    # The receipt still binds every actual input. The key only associates
    # matching failed scratch with its eventual successful replacement.
    if pins.get("seat_update_guest.py") == "608bd2f53f32a5d0e3e24e9139bab4b4b833e275bf1039fb6c4d2d09d039818a":
        pins = {**pins, "seat_update_guest.py": "a5655d690a3aab49778f49d5c0be5d62fda45ac3efc34be0cdd71a383e98bbcb"}
    if pins.get("connection_update_ide.py") == "f0a50fab5b09f5099564e131f1477e8abd7c2c904984aba14b441485493ba28a":
        pins = {**pins, "connection_update_ide.py": "6eea8d57b334f093a6680d51f25dc970d95d3234184bdf9a08f038c2291e0757"}
    scripts = {name: sha256(body).hexdigest() for name, body in files.items()}
    return sha256(encode([SCHEMA, edition, seat.MAC[edition], pins, scripts, runner.NODE_PIN, str(work)])).hexdigest()


def run_one(media, edition, folder, work, node, pins, files):
    runner.check_runtime(node)
    identity = runner.profile.trusted(work)
    if os.path.lexists(folder / "verified.json"):
        # Validate the edition and the class before resuming deferred retirement.
        read(folder, edition, pins, files, pending=True)
    key = retry_key(edition, work, pins, files)
    with stable_run.attempt(folder, media, retry_key=key) as (scratch, proof):
        if scratch is None:
            return
        with tarfile.open(scratch / "input.tar", "x", format=tarfile.USTAR_FORMAT) as archive:
            _require(inputs(media, edition, archive) == pins, ERROR)
        blob = _read(node, runner.NODE_SIZE)
        _require(sha256(blob).hexdigest() == runner.NODE_PIN, ERROR)
        for name, body in {**files, "node.tgz": blob}.items():
            _write(scratch / name, body)
        paths = [scratch / name for name in (*files, "node.tgz", "input.tar")]
        staged = {p: sha256(_read(p, 200 << 20)).digest() for p in paths}
        print(f"Ubuntu 24.04 AMD64 · QEMU · {edition} · {scratch}/guest.log", flush=True)
        runner.profile.engine.system(work, scratch, paths)
        result, log = collect(scratch, edition, pins)
        _require(set(scratch.iterdir()) == {*paths, scratch / "guest.log", scratch / "report.raw"}
                 and identity == runner.profile.trusted(work) and files == spec(edition)
                 and pins == inputs(media, edition) and collect(scratch, edition, pins) == (result, log)
                 and all(sha256(_read(p, 200 << 20)).digest() == digest for p, digest in staged.items()), ERROR)
        runner.check_runtime(node)
        size = sum(p.stat().st_size for p in scratch.iterdir())
        proof.update(receipt(edition, pins, files, result, log, size))


def pair(media, output, work=None, node=None, *, verify=False):
    """Hold the pair lock for both trials. Verification never starts a trial or deletes files."""
    runner.check_profile()
    client = _private_module("check_board_pair")
    boots = {}

    def check(source, edition, target, *args, **kwargs):
        files, pins = spec(edition), inputs(source, edition)
        if not verify and (not os.path.lexists(target) or set(os.listdir(target)) != COMPLETE):
            run_one(source, edition, target, work, node, pins, files)
        record = read(target, edition, pins, files)
        boots[edition] = record["guest_result"]["guest"]["boot_id"]
        if kwargs.get("verify"):
            print(edition, "AMD64 · QEMU · verified · temporary files removed", flush=True)

    client.execute = check
    client.pair(media, output, work, node, verify=verify)
    _require(set(boots) == set(seat.EDITIONS) and len(set(boots.values())) == 2, ERROR)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "work", "node"):
        cli.add_argument("--" + key, type=_cli_path, required=key in ("media", "output"))
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    pair(**vars(args))
