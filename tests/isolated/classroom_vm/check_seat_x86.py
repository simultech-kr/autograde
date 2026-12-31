"""Verify or run one same-host portal replacement per edition under Ubuntu 24.04 x86-64."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import check_field_trial as field
import fresh_node24 as runner
from seat_x86_inputs import CHECKER, IMAGE, NODE, TRIAL, inputs, seat
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require

ERROR = "Ubuntu x86-64 시험 원본, 종료 기록과 임시 파일 정리 상태를 확인하세요."
canonical = seat.vm._raw
encode = seat.vm.encode


def validate(data, edition):
    """Require the same outcomes as ARM, with only the four CPU-specific inputs replaced."""
    _require(type(data) is dict and type(data.get("guest")) is dict and data.get("image") == IMAGE, ERROR)
    guest = data["guest"]
    _require(guest.get("architecture") == "x86_64" and guest.get("node") == NODE and
             guest.get("checker_sha256") == CHECKER, ERROR)
    seat.validate(dict(data, image=seat.IMAGE,
                       guest=dict(guest, architecture="aarch64", node="v26.15.1", checker_sha256=seat.CHECKER)),
                  edition)


def spec(edition):
    _require(edition in seat.EDITIONS, ERROR)
    return {"ag-init": runner.profile.engine.init_script(), "assemble": runner.profile.assemble(),
            "ag-trial": TRIAL.replace(b"@EDITION@", edition.encode("ascii"))}


def _check_boot(lines):
    """Bind a single ordered emulator, guest kernel, OS and Docker architecture to the trial."""
    boot = [s for s in lines if s.lstrip().startswith(("QEMU emulator", "Linux ", "PRETTY_NAME=", "NAME=", "linux/"))]
    _require(len(boot) in (4, 5) and
             re.fullmatch(r"QEMU emulator version [0-9]+(?:\.[0-9]+)*(?: .+)?", boot[0]) and
             re.fullmatch(r"Linux \S+-generic x86_64", boot[1]) and
             re.fullmatch(r'PRETTY_NAME="Ubuntu 24\.04(?:\.[0-9]+)? LTS"', boot[2]) and
             boot[3:-1] in ([], ['NAME="Ubuntu"']) and boot[-1] == "linux/amd64", ERROR)


def collect(folder, edition, pins):
    log = _read(folder / "guest.log", 2 << 20)
    lines = log.decode().splitlines()
    _check_boot(lines)
    disk = _read(folder / "report.raw", 4 << 20)
    start = 1 << 20
    raw = disk[start:].rstrip(b"\0")
    _require(len(disk) == 4 << 20 and re.fullmatch(rb"\d{10}\n", disk[:11]) and not any(disk[11:start])
             and 0 < len(raw) < 65536, ERROR)
    result = json.loads(raw, object_pairs_hook=_unique)
    validate(result, edition)
    events = ["linux/amd64", NODE, *(name + ": OK" for name in pins), "AG-START " + edition,
              "AG-CACHE verified", "AG-REPORT " + sha256(raw).hexdigest(), "FINISHED",
              "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"]
    _require(raw == canonical(result) and lines and lines[-1].endswith("reboot: Power down") and
             [s for s in lines if s in events or s.endswith(": OK") or
              s.startswith(("AG-", "[VM] trial result", "linux/", "HALT")) or re.fullmatch(r"v\d+\.\d+\.\d+", s)]
             == events and "\nFINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine\n"
             in "\n".join(lines), ERROR)
    return result, sha256(log).hexdigest()


def receipt(edition, pins, files, result, transcript, size):
    validate(result, edition)
    _require(type(size) is int and 200 << 20 < size < 320 << 20
             and type(transcript) is str and re.fullmatch("[0-9a-f]{64}", transcript), ERROR)
    return dict(schema="ubuntu-seat-x86-v1", edition=edition, passed=True, synthetic=True, production_approved=False,
                emulated=True, physical_server=False, cpu=runner.profile.CPU, vcpus=2,
                guest_result=result, report_sha256=sha256(canonical(result)).hexdigest(),
                transcript_sha256=transcript, temporary_file_bytes=size,
                inputs={**pins, "node.tgz": runner.NODE_PIN,
                        **{name: sha256(body).hexdigest() for name, body in files.items()}})


def execute(media, edition, output, work=None, node=None, *, verify=False):
    runner.check_profile()
    files, pins = spec(edition), inputs(media, edition)
    _require(verify == (node is None and work is None), ERROR)
    if not verify:
        _require(node and work and not output.is_relative_to(work.resolve(strict=True)), ERROR)
        runner.check_runtime(node)
        identity = runner.profile.trusted(work)
        with stable_run.attempt(output, media) as (scratch, record):
            with tarfile.open(scratch / "input.tar", "x", format=tarfile.USTAR_FORMAT) as archive:
                _require(inputs(media, edition, archive) == pins, ERROR)
            blob = _read(node, runner.NODE_SIZE)
            _require(sha256(blob).hexdigest() == runner.NODE_PIN, ERROR)
            for name, body in {**files, "node.tgz": blob}.items():
                _write(scratch / name, body)
            paths = [scratch / name for name in (*files, "node.tgz", "input.tar")]
            staged = {p: sha256(_read(p, 200 << 20)).digest() for p in paths}
            print(f"Ubuntu 24.04 x86-64 · {edition} · {scratch}/guest.log", flush=True)
            runner.profile.engine.system(work, scratch, paths)
            result, log = collect(scratch, edition, pins)
            _require(set(scratch.iterdir()) == {*paths, scratch / "guest.log", scratch / "report.raw"}
                     and identity == runner.profile.trusted(work) and files == spec(edition)
                     and pins == inputs(media, edition) and collect(scratch, edition, pins) == (result, log)
                     and all(sha256(_read(p, 200 << 20)).digest() == digest for p, digest in staged.items()), ERROR)
            runner.check_runtime(node)
            size = sum(p.stat().st_size for p in scratch.iterdir())
            record.update(receipt(edition, pins, files, result, log, size))
    _require(output.resolve(strict=True) == output and set(os.listdir(output)) == {"verified.json", "summary.json"}, ERROR)
    saved = _read(output / "verified.json", 65536)
    result = json.loads(saved, object_pairs_hook=_unique)
    _require(type(result) is dict, ERROR)
    expected = receipt(edition, pins, files, result.get("guest_result"), result.get("transcript_sha256"),
                       result.get("temporary_file_bytes"))
    _require(saved == encode(expected) and _read(output / "summary.json", 65536)
             == encode(dict(expected, scratch_removed=True)), ERROR)
    print(f"{edition} · x86-64 · verified · temporary files removed", flush=True)
    return expected


def pair(media, output, work=None, node=None, *, verify=False):
    client = field._private_module("check_board_pair")
    results = {}

    def check(*args, **kwargs):
        result = execute(*args, **kwargs)
        results[result["edition"]] = result["guest_result"]["guest"]["boot_id"]

    client.execute = check
    client.pair(media, output, work, node, verify=verify)
    _require(set(results) == set(seat.EDITIONS) and len(set(results.values())) == 2, ERROR)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "work", "node"):
        parser.add_argument("--" + key, type=_cli_path, required=key in ("media", "output"))
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    pair(**vars(args))
