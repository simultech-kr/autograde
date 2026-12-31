"""Diagnose a repeat interruption during the original, bounded Ubuntu AMD64 trial."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import check_classwork_x86 as baseline
from check_field_trial import _private_module
import grading_guest as observer
from scripts.qa_files import _cli_path, _read, _require

OUTPUT = baseline.OUTPUT
WORK = ROOT / "build/fresh80-amd/builder3"
NODE = ROOT / "build/field82/node-v24.18.0-linux-x64.tar.gz"
ORIGINAL = "work-7b46de1d2760a644"
FIRST = "720b3d35e4a3da37180cdb565e0f081a023eeb5885f7e365da20f587763e1c5a"
ERROR = "AMD64 모의 수업의 원본과 채점 점검 도구, 첫 실패 기록을 확인하세요."
PREVIOUS = {
    "standard": "817291ca89c8d3be73e9c53d918bcd163780519f83f086f47f72655cea32fbdd",
    "google": "9a120849f1cefbf5a3c8d3778d1fed865dad0023c0985cf45ee4953e72fa4172",
}
PROGRAM = "Autograde-Grading-Check-29"
ARCHIVE = "9197c84a2a1b93f944d186b6e25c3aec182efa8d69fb0aed4f37086f1cbc95d3"
OLD_LESSON = "408285bfb8f4f69219fcfe933f57662b5709e5fd1ca91f11d9e6d8618efd7ad8"
LESSON = "seat_lesson.py"
EXTRA = "check_grading.pyz"


def digest(raw):
    return sha256(raw).hexdigest()


def script(source):
    old = b'sid, result = demo["submit"](seat.client, task, bundles, code)'
    new = b'sid, result = _observed_submission(demo, app, course, seat.client, task, bundles, code, index, len(rows))'
    _require(digest(source) == OLD_LESSON and source.count(old) == 1, ERROR)
    body = source.replace(old, new) + b"\n\n" + _read(HERE / "grading_guest.py", 16384)
    compile(body, LESSON, "exec")
    return body


def _program(media):
    archive = _read(media / (PROGRAM + ".zip"), 1 << 20)
    _require(digest(archive) == ARCHIVE, ERROR)
    with ZipFile(BytesIO(archive)) as package:
        body = package.read(PROGRAM + "/" + EXTRA)
    _require(digest(body) == observer.TOOL, ERROR)
    return body


def _prior(edition, pins, host):
    _require(pins.get(EXTRA) == observer.TOOL, ERROR)
    prior = {k: v for k, v in pins.items() if k != EXTRA}
    prior[LESSON] = OLD_LESSON
    _require(digest(host.encode(prior)) == PREVIOUS[edition], ERROR)
    return prior


def _retention(host, media):
    """Keep the original failure folder and marker even after a successful diagnostic run.

    Use an isolated stable_run module. Its normal checks, lock, failure markers, durable
    receipts and successful scratch retirement still run. Only prior deletion is withheld.
    """
    spec = spec_from_file_location("_grading_stable", host.stable_run.__file__)
    guard = module_from_spec(spec)
    spec.loader.exec_module(guard)
    host.stable_run = guard
    folder = OUTPUT / "standard"
    key = host.retry_key("standard", WORK, host.inputs(media, "standard"), host.spec("standard"))
    _require(key == "0ffd4c85627b74967fc2a152bcda471947df89544ec442352a868dc09491d66e", ERROR)
    preserved = {ORIGINAL, guard._marker(ORIGINAL)}

    def original(fd):
        _require(os.path.samestat(os.fstat(fd), folder.lstat()) and folder.resolve(strict=True) == folder, ERROR)
        state = guard._review(folder, fd, media, key, ORIGINAL)
        _require(digest(_read(folder / ORIGINAL / "guest.log", 65536)) == FIRST, ERROR)
        return state

    def retain(output, fd, source, identity, prior, proof, stamp, summary, *, resume=False):
        _require(not resume and output == folder and source == media and identity == key
                 and set(os.listdir(fd)) == host.COMPLETE | preserved and prior == {ORIGINAL: original(fd)}
                 and guard.verified_builds.stamp((folder / "verified.json").lstat()) == stamp
                 and _read(folder / "verified.json", 65536) == proof
                 and _read(folder / "summary.json", 65536) == summary, ERROR)

    def validate_first():
        fd = os.open(folder, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
        try:
            original(fd)
        finally:
            os.close(fd)

    guard._retire_prior = retain
    read, run = host.read, host.run_one

    def checked(path, edition, pins, files, *, pending=False):
        if edition == "standard":
            _require(path == folder and (pending or set(os.listdir(folder)) == host.COMPLETE | preserved), ERROR)
            validate_first()
            # This mode compares both receipts but allows other known entries.
            return read(path, edition, pins, files, pending=True)
        return read(path, edition, pins, files, pending=pending)

    def start(source, edition, path, work, node, pins, files):
        if edition == "standard":
            _require(path == folder, ERROR)
            validate_first()
            if set(os.listdir(path)) == host.COMPLETE | preserved:
                checked(path, edition, pins, files)
                return
        return run(source, edition, path, work, node, pins, files)

    host.read, host.run_one = checked, start
    host.first, host.preserved = validate_first, preserved


def amd64(media):
    source = _private_module("classwork_x86")
    previous = source._instrumented

    def instrument():
        setup = previous()
        create = setup.payload

        def payload(cpu, edition):
            body = create(cpu, edition)
            _require(EXTRA not in body, ERROR)
            return {**body, LESSON: script(body[LESSON]), EXTRA: _program(media)}

        setup.inputs.payload = setup.payload = payload
        return setup

    source._instrumented = instrument
    host = source.amd64()
    retry, collect, inputs = host.retry_key, host.collect, host.inputs

    def key(edition, work, pins, files):
        _require(work == WORK and files == host.spec(edition) and pins == host.inputs(media, edition), ERROR)
        return retry(edition, work, _prior(edition, pins, host), files)

    def verified(source, edition, tar=None):
        _require(source == media, ERROR)
        pins = inputs(source, edition, tar)
        _prior(edition, pins, host)
        return pins

    def observed(stage, edition, pins):
        result = collect(stage, edition, pins)
        log = _read(stage / "guest.log", 2 << 20)
        _require(digest(log) == result[1] and [s for s in log.splitlines() if s.startswith(b"[grade-check]")]
                 == [f"[grade-check] published {n}".encode() for n in range(1, 5)], ERROR)
        return result

    host.inputs, host.retry_key, host.collect = verified, key, observed
    _retention(host, media)
    return host


def execute(media, mode):
    host = amd64(media)
    host.first()
    if mode in ("preflight", "run"):
        host.runner.check_runtime(NODE)
        host.runner.profile.trusted(WORK)
    manifest = baseline.trial.preparation(host, media)
    if mode == "preflight":
        return dict(manifest, first_failure_retained=True, tool_sha256=observer.TOOL)
    verify = mode == "verify"
    _require(verify or mode == "run", ERROR)
    _require({k: v["inputs_sha256"] for k, v in manifest["editions"].items()} == OBSERVED, ERROR)
    host.pair(media, OUTPUT, None if verify else WORK, None if verify else NODE, verify=verify)
    host.first()
    return dict(emulated=True, physical_server=False, production_approved=False,
                previous=baseline.trial.PREVIOUS, release=baseline.trial.RELEASE,
                records={ed: digest(_read(OUTPUT / ed / "summary.json", 65536)) for ed in PREVIOUS},
                first_failure_retained=True, tool_sha256=observer.TOOL)


OBSERVED = {
    "standard": "a3fb59dd8473cf13f6ecd209c283bd3f2e9b002342fe0e4fab7bd1db5c34f4e1",
    "google": "8931aa530561635b165d43abf3cec0ea2ca1b8506552fbe7c126044bcadeaa84",
}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    for name in ("verify", "preflight", "run"):
        modes.add_argument("--" + name, action="store_const", const=name, dest="mode")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    print(json.dumps(execute(args.media, args.mode), sort_keys=True, indent=2))
