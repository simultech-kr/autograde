"""One offline Ubuntu 24.04 x86-64 classroom with the authenticated instructor board.

Run with python3.12 -ISB. Use --verify and the saved output folder to check
the receipt without launching a VM, opening a builder or staging a handout.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import check_field_trial as field
from scripts import build_guided_delivery as guided
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import BOARD, resolve


# A private copy lets the previous release keep its original transport,
# edition settings, probe and acceptance criteria in the same interpreter.
transport = field._private_module("check_course_x86")
transport.COURSE = BOARD
transport.PROFILE = resolve(BOARD)
transport.SOURCE = "07e5c5993b917899443f83374889b7691dcf75627f7fe452f6b1f4ec535ad37a"
runner = transport.runner
ERROR = "Review the x86-64 board, installation, readiness, backup and shutdown evidence."
PROBE = "ubuntu_course_preflight.py"


def trial(edition):
    """Require the exact edition and all checks, not merely a zero process exit."""
    _require(edition in transport.kits.EDITIONS, ERROR)
    prefix = transport.TRIAL.split(b"python3.12 -ISB ubuntu_course_preflight.py", 1)[0]
    _require(prefix.endswith(b"echo 'AG-START'\n"), ERROR)
    return prefix + f"""python3.12 -ISB {PROBE} --archive Autograde-Classroom-{BOARD}-{edition}-amd64.zip --json > preflight.json
python3.12 -ISB - <<'CHECK'
import json
from pathlib import Path
r = json.loads(Path("preflight.json").read_bytes())
assert r["schema"] == "autograde.ubuntu-course-preflight.v1" and r["ok"] is True
assert (r["release"], r["edition"], r["arch"]) == ("{BOARD}", "{edition}", "amd64")
assert r["archive_matched"] is True and r["production_approved"] is r["publisher_verified"] is r["grading_verified"] is False
assert {{c["id"] for c in r["checks"]}} == {{"os","cpu","account","python","archive","git","nginx","openssl",
        "node","npm","docker","port_18080","port_18081","port_18082","space","temporary"}}
assert len(r["checks"]) == 16 and all(c["status"] == "pass" for c in r["checks"])
print("AG-READINESS ready")
CHECK
python3.12 -ISB offline_install_guest.py
sync
echo FINISHED
""".encode()


def expected(rows, edition):
    _require(edition in transport.kits.EDITIONS and set(rows) == set(transport.kits.EDITIONS), ERROR)
    proof = transport.expected(rows, edition)
    entry = proof["editions"][edition]
    course = entry["lesson"]
    _require(proof["arch"] == "amd64" and proof["release"] == BOARD
             and list(proof["editions"]) == [edition] and entry["grader_registered"] is True
             and entry["handout_sha256"] == rows[edition]["sha256"]
             and entry["rehearsal"]["counts"] == dict(receipts=2, published=2, results=2)
             and course["board_logout_revoked"] is course["scoped_board"] is True
             and course["published_scores"] == [100, 60] and course["previous_best"] == 100
             and course["board"] == [
                 dict(enrolled=1, accepted=a, submitted=s, resubmitted=r, waiting=0, errors=0, published=s)
                 for a, s, r in ((0, 0, 0), (1, 0, 0), (1, 1, 0), (1, 1, 1))], ERROR)
    return proof


def execute(media, edition, output, work=None, node=None, *, verify=False):
    runner.check_profile()
    rows = transport.catalog(media)
    proof = expected(rows, edition)
    files = {"offline_install_guest.py": transport.guest(edition), PROBE: guided.preflight(media, release=BOARD)}
    spec = {"ag-init": runner.profile.engine.init_script(), "assemble": runner.profile.assemble(),
            "ag-trial": trial(edition)}
    data = dict(passed=True, synthetic=True, production_approved=False, physical_server=False, emulated=True,
                release=BOARD, edition=edition, cpu=runner.profile.CPU, vcpus=2, node="24.18.0",
                node_sha256=runner.NODE_PIN, report=proof, report_sha256=sha256(transport.canonical(proof)).hexdigest(),
                inputs={k: sha256(v).hexdigest() for k, v in {**files, **spec}.items()}, preflight="ready")
    if not verify:
        _require(work and node and not output.is_relative_to(work.resolve(strict=True)), ERROR)
        runner.check_runtime(node)
        identity = runner.profile.trusted(work)
        with stable_run.attempt(output, media) as (scratch, record):
            transport.stage(media, edition, rows[edition], files, scratch / "input.tar")
            blob = _read(node, runner.NODE_SIZE)
            _require(sha256(blob).hexdigest() == runner.NODE_PIN, ERROR)
            paths = [scratch / name for name in (*spec, "node.tgz", "input.tar")]
            for name, raw in {**spec, "node.tgz": blob}.items():
                _write(scratch / name, raw)
            print(f"Booting {edition} · {BOARD} · Ubuntu 24.04 x86-64", flush=True)
            runner.profile.engine.system(work, scratch, paths)
            digest = transport.collect(scratch, edition, rows[edition], files, proof)
            _require(identity == runner.profile.trusted(work) and rows == transport.catalog(media)
                     and files[PROBE] == guided.preflight(media, release=BOARD)
                     and files["offline_install_guest.py"] == transport.guest(edition), ERROR)
            record.update(data, transcript_sha256=digest,
                          temporary_bytes=sum(p.stat().st_size for p in scratch.iterdir()))
    saved = json.loads(_read(output / "verified.json", 32768))
    summary = json.loads(_read(output / "summary.json", 32768))
    size = saved["temporary_bytes"]
    log = saved["transcript_sha256"]
    canonical = transport.canonical
    _require(type(size) is int and size > rows[edition]["size"] + runner.NODE_SIZE and re.fullmatch("[0-9a-f]{64}", log)
             and canonical(saved) == canonical(dict(data, transcript_sha256=log, temporary_bytes=size))
             and canonical(summary) == canonical(dict(saved, scratch_removed=True))
             and {p.name for p in output.iterdir()} == {"verified.json", "summary.json"}, ERROR)
    print(f"{edition} · {BOARD} · x86-64 board verified · scratch removed")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "work", "node"):
        cli.add_argument("--" + key, type=_cli_path, required=key in ("media", "output"))
    cli.add_argument("--edition", choices=transport.kits.EDITIONS, required=True)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as a regular user")
    if (args.verify and (args.work or args.node)) or (not args.verify and not (args.work and args.node)):
        cli.error("Use --verify alone or supply both --work and --node")
    os.umask(0o077)
    execute(**vars(args))
