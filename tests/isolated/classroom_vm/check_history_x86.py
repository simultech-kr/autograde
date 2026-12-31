"""Check or run the two Ubuntu 24.04 AMD64 history edition installations in series."""
from argparse import ArgumentParser
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import history_x86 as inputs
from check_field_trial import _private_module
from check_readiness_serial import serial
from scripts.qa_files import _cli_path, _require


OUTPUT = HERE.parents[2] / "build/grade192/x86"
ERROR = "운영 이력판의 AMD64 시험 입력과 전용 작업 경로를 확인하세요."
PINS = {
    "standard": "0bbb2907494c5c0938968928645509021aec684411f9f415367c460134888df5",
    "google": "5e373ad4d5e02931c0a0d822b06d6e1b03bc3501c7bd040ba7ca240dcb65640f",
}


# Only the test client's existing failure branch, never the installation files.
STAGES = {
    "npm_ci": b"npm ci ",
    "next_build": b"next build",
    "next_compile": b"Creating an optimized production build",
    "next_worker": b"Next.js build worker exited",
    "next_types": b"Running TypeScript",
    "next_data": b"Collecting page data",
    "next_pages": b"Generating static pages",
    "next_finalize": b"Finalizing page optimization",
}
GUEST = "seat_update_guest.py"


def observed_input():
    adapter = _private_module("history_x86")
    source = adapter.payload

    def payload(cpu, edition):
        parts = source(cpu, edition)
        script = parts[GUEST]
        anchor = b'                if verb == "check" and proc.returncode == 2:'
        _require(script.count(anchor) == 1 and script.index(b'"[deploy] category"') < script.index(anchor), ERROR)
        insert = (f'                for name, token in {STAGES!r}.items():\n'
                  '                    if token in proc.stderr or token in proc.stdout:\n'
                  '                        print("[deploy] observed", name, flush=True)\n')
        # The client branch is embedded as a bytes literal in the guest installer.
        branch, = [node.value for node in ast.walk(ast.parse(script))
                   if isinstance(node, ast.Constant) and isinstance(node.value, bytes) and anchor in node.value]
        changed = branch.replace(anchor, insert.encode() + anchor)
        _require(script.count(repr(branch).encode()) == 1, ERROR)
        code = script.replace(repr(branch).encode(), repr(changed).encode())
        compile(code, GUEST, "exec")
        return {**parts, GUEST: code}

    adapter.inputs.payload = adapter.payload = payload
    return adapter


OBSERVED = {
    "standard": "fa191d83a1a56468db60d1235d9a04d98ff8ca4f5b92c31dae5fa2f266c2a708",
    "google": "39c0b46de00a05fd03984c8a6d396803ddefa76049793b108ef232b87597f7b8",
}


def amd64(*, baseline=False):
    host = _private_module("check_gradebook_ubuntu")
    host.inputs = inputs if baseline else observed_input()
    expected = PINS if baseline else OBSERVED
    runner = host.amd64()
    runner.SCHEMA = "ubuntu-history-x86-v1"
    original, receipt, manifest = runner.spec, runner.receipt, runner.inputs

    def files(edition):
        body = serial(original(edition))
        if baseline:
            return body
        init = runner.runner.profile.init()
        _require(sha256(init).hexdigest() == runner.runner.profile.INIT, ERROR)
        return {**body, "ag-init": init}

    key = runner.retry_key

    def association(edition, work, pins, scripts):
        # Stable cleanup may retire the original attempt only after the same
        # product and lesson pass. Its identity excludes just the two observers.
        _require(scripts == files(edition) and sha256(runner.encode(pins)).hexdigest() == OBSERVED[edition], ERROR)
        prior = {**pins, GUEST: sha256(inputs.payload("amd64", edition)[GUEST]).hexdigest()}
        _require(sha256(runner.encode(prior)).hexdigest() == PINS[edition], ERROR)
        return key(edition, work, prior, serial(original(edition)))

    def pinned(media, edition, tar=None):
        pins = manifest(media, edition, tar)
        _require(sha256(runner.encode(pins)).hexdigest() == expected[edition], ERROR)
        return pins

    def record(edition, pins, scripts, result, transcript, size):
        _require(scripts == files(edition) and sha256(runner.encode(pins)).hexdigest() == expected[edition], ERROR)
        return dict(receipt(edition, pins, scripts, result, transcript, size), tcg_thread="single",
                    release=inputs.RELEASE, previous=inputs.history.COMMITS[1][:12])

    if not baseline:
        runner.retry_key = association
    runner.spec, runner.receipt, runner.inputs = files, record, pinned
    return runner


def preflight(host, media, work, node):
    """Read the two complete input maps before starting either emulator."""
    host.runner.check_profile()
    host.runner.check_runtime(node)
    host.runner.profile.trusted(work)
    for edition in inputs.EDITIONS:
        host.spec(edition)
        host.inputs(media, edition)
    return dict(ready_to_test=True, release=inputs.RELEASE, guest_started=False, inputs=OBSERVED,
                kernel_summary=True, deployment_stages=True,
                node_sha256=host.runner.NODE_PIN, checker_sha256=inputs.amd.CHECKER,
                physical_server=False, production_approved=False)


def check(media, output=None, work=None, node=None, *, verify=False, prepare=False):
    host = amd64()
    if verify:
        _require(not prepare and output and work is None and node is None, ERROR)
    else:
        _require(work and node and (output is None if prepare else output == OUTPUT), ERROR)
        report = preflight(host, media, work, node)
        if prepare:
            return report
    host.pair(media, output, work, node, verify=verify)
    return dict(passed=True, release=inputs.RELEASE, previous=inputs.history.COMMITS[1][:12],
                editions=list(inputs.EDITIONS), emulated=True, architecture="x86_64", vcpus=2,
                tcg_thread="single", physical_server=False, production_approved=False,
                records={ed: sha256((output / ed / "summary.json").read_bytes()).hexdigest()
                         for ed in inputs.EDITIONS})


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "work", "node"):
        cli.add_argument("--" + key, type=_cli_path, required=key == "media")
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--verify", action="store_true", help="두 설치판의 완료 기록만 확인")
    modes.add_argument("--preflight", action="store_true", dest="prepare", help="입력 파일과 시험 환경만 확인")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    print(json.dumps(check(**vars(cli.parse_args())), sort_keys=True, indent=2))
