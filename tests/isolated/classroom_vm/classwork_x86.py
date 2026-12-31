"""Two offline Ubuntu 24.04 AMD64 classwork trials using the retained x86 builder."""
import ast
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from check_field_trial import _private_module
from check_readiness_serial import serial
import classwork_ubuntu as lesson
import connection_x86_inputs as amd
from scripts.qa_files import _require

ERROR = "과제·보고서 보호판의 AMD64 시험 버전, 수업 입력과 기종을 확인하세요."
PREVIOUS, RELEASE = "3d1ca87cd4ba", "7e38d1d20d87"
SCHEMA = "ubuntu-classwork-x86-v1"
_require(lesson.COMMITS[1][:12] == PREVIOUS and lesson.COMMITS[2][:12] == lesson.kit.LABEL == RELEASE, ERROR)


def _digest(data):
    return sha256(data).hexdigest()


def _profile(files):
    return {name: _digest(raw) for name, raw in files.items()}


def _validate(result, edition):
    """Check the original AMD64 report, without casting its guest metadata to ARM64."""
    _require(type(result) is dict and type(result.get("guest")) is dict, ERROR)
    guest = result["guest"]
    _require(result.get("image") == amd.IMAGE and guest.get("architecture") == "x86_64"
             and guest.get("node") == amd.NODE and guest.get("checker_sha256") == amd.CHECKER, ERROR)
    lesson.validate(result, edition, cpu="amd64")


def _observed_program(script):
    """Classify the failing build step, never output command lines, paths or the log."""
    from check_history_x86 import STAGES

    marker = b'                if verb == "check" and proc.returncode == 2:'
    _require(script.count(marker) == 1 and script.index(b'"[deploy] category"') < script.index(marker), ERROR)
    observation = (f'                for phase, token in {STAGES!r}.items():\n'
                   '                    if token in proc.stderr or token in proc.stdout:\n'
                   '                        print("[deploy] observed", phase, flush=True)\n')
    # Only the test client's failure branch inside the isolated guest changes.
    branch, = [node.value for node in ast.walk(ast.parse(script)) if isinstance(node, ast.Constant)
               and isinstance(node.value, bytes) and marker in node.value]
    observed = branch.replace(marker, observation.encode() + marker)
    _require(script.count(repr(branch).encode()) == 1, ERROR)
    new = script.replace(repr(branch).encode(), repr(observed).encode())
    compile(new, "seat_update_guest.py", "exec")
    return new


def _instrumented():
    source = _private_module("classwork_ubuntu")
    body = source.payload

    def payload(cpu, edition):
        _require(cpu == "amd64", ERROR)
        packet = body(cpu, edition)
        name = "seat_update_guest.py"
        return {**packet, name: _observed_program(packet[name])}

    source.inputs.payload = source.payload = payload
    return source


def amd64():
    """Keep all boot, CPU, shutdown, failure limits and per-edition locking in the shared runner."""
    host = _private_module("check_gradebook_ubuntu")
    host.inputs = _instrumented()
    runner = host.amd64()
    runner.SCHEMA = SCHEMA
    runner.host.validate = runner.validate = _validate
    original, manifest, receipt = runner.spec, runner.inputs, runner.receipt

    def files(edition):
        _require(edition in lesson.EDITIONS, ERROR)
        body = serial(original(edition))
        init = runner.runner.profile.init()
        _require(_digest(init) == runner.runner.profile.INIT, ERROR)
        return {**body, "ag-init": init}

    def inputs(media, edition, tar=None):
        pins = manifest(media, edition, tar)
        _require(pins["old.zip"] == lesson.INSTALLERS[edition, 1]
                 and pins["new.zip"] == lesson.INSTALLERS[edition, 2]
                 and pins["update.pyz"] == lesson.kit.PIN and pins["checker.pyz"] == amd.CHECKER
                 and "fast_update_trial" not in pins, ERROR)
        return pins

    def record(edition, pins, scripts, result, transcript, size):
        _require(scripts == files(edition), ERROR)
        return dict(receipt(edition, pins, scripts, result, transcript, size),
                    tcg_thread="single", previous=PREVIOUS, release=RELEASE)

    runner.spec, runner.inputs, runner.receipt = files, inputs, record
    return runner


def preparation(host, media):
    """Rebuild both input lists from pinned source files, without Docker or a trial directory."""
    host.runner.check_profile()
    cases = {}
    for edition in lesson.EDITIONS:
        pins = host.inputs(media, edition)
        scripts = _profile(host.spec(edition))
        _require(not (pins.keys() & scripts.keys()) and "node.tgz" not in pins, ERROR)
        cases[edition] = dict(inputs_sha256=_digest(host.encode(pins)), boot_files=scripts,
                              previous_zip=pins["old.zip"], new_zip=pins["new.zip"],
                              mac_reference_sha256=lesson.MAC[edition])
    return dict(schema=SCHEMA, previous=PREVIOUS, release=RELEASE, ubuntu="24.04", architecture="x86_64",
                cpu=host.runner.profile.CPU, vcpus=2, tcg_thread="single", image=amd.IMAGE,
                checker_sha256=amd.CHECKER, node=amd.NODE, node_sha256=host.runner.NODE_PIN,
                updater_sha256=lesson.kit.PIN, editions=cases, guest_started=False,
                installation_verified=False, physical_server=False, production_approved=False)
