"""Retest the identical two-vCPU Ubuntu guest under single-threaded TCG after the npm fault."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
import check_readiness_ubuntu as baseline
from scripts.qa_files import _cli_path, _require

MULTI = "180569baa23edb349723bc4b5ae3e50ba9c867cc2942ac1c19d9232740d95c8a"
SINGLE = "34ffe9fea14e3e01a06e1ed45f6d04343f9cdde6cc8b66eee5fd84e2fc35722a"
ERROR = "Ubuntu AMD64 에뮬레이션의 CPU와 스레드 설정, 배포판, 결과 기록을 확인하세요."


def serial(files):
    source = files["assemble"]
    _require(sha256(source).hexdigest() == MULTI, ERROR)
    body = source.replace(b"tcg,thread=multi", b"tcg,thread=single")
    _require(sha256(body).hexdigest() == SINGLE, ERROR)
    return dict(files, assemble=body)


def amd64():
    # Private runner. Keep earlier inputs and the default verifier independent.
    runner = baseline.amd64()
    previous = runner.spec
    base_key = runner.retry_key
    receipt = runner.receipt

    def association(edition, work, pins, files):
        # Only the association used to retire a matching failed copy is shared.
        # The actual VM, input list and verified evidence all bind the new bytes.
        first = previous(edition)
        _require(files == serial(first), ERROR)
        return base_key(edition, work, pins, first)

    def record(edition, pins, files, result, transcript, size):
        _require(files == serial(previous(edition)), ERROR)
        return dict(receipt(edition, pins, files, result, transcript, size), tcg_thread="single")

    runner.spec = lambda edition: serial(previous(edition))
    runner.receipt = record
    runner.retry_key = association
    return runner


def check(media, output, work=None, node=None, *, verify=True):
    _require((work is None and node is None) if verify else (work is not None and node is not None), ERROR)
    trial = amd64()
    trial.pair(media, output, work, node, verify=verify)
    return dict(passed=True, architecture="x86_64", emulated=True, vcpus=2, tcg_thread="single",
                release=baseline.inputs.COMMITS[2][:12], physical_server=False, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "work", "node"):
        cli.add_argument("--" + key, type=_cli_path, required=key in ("media", "output"))
    cli.add_argument("--verify", action="store_true")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    print(json.dumps(check(**vars(cli.parse_args())), sort_keys=True))
