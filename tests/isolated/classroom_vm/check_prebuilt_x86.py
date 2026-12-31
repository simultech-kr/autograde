"""Ubuntu amd64 original and replacement with the precompiled classroom web installer."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import first_x86_payload as vm
from scripts.delivery_signature.verify import _regular
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require

NODE_PIN = "1866b4e5a0116e006cdffd40c32980429760613406df18fa5e8900efd0a662cd"
NODE_SIZE = 64_168_271
ERROR = "사전 빌드 도구와 원본·교체 서버 검증 기록을 확인하세요."
CPU = '''    flags = [line.split(":", 1)[1].split() for line in Path("/proc/cpuinfo").read_text().splitlines()
             if line.startswith("flags") and ":" in line]
    assert len(flags) == 2
    for cpu in flags:
        assert {"lm", "cx16", "lahf_lm", "popcnt", "pni", "ssse3", "sse4_1", "sse4_2"} <= set(cpu)
        assert "avx" not in cpu
    assert run(*USER, "/opt/node/bin/npm", "--version") == "11.21.3"
'''


def check_runtime(node):
    with _regular(node) as (stream, size):
        _require(size == NODE_SIZE and file_digest(stream, "sha256").hexdigest() == NODE_PIN, ERROR)


def controller(files, prior, edition):
    parts = vm.controller(files, prior, edition)
    code = vm.change(parts["controller.py"], "v24.18.0", "v26.15.1", 2)
    step = '    assert run("/opt/node/bin/node", "-p", "process.arch") == "x64"'
    parts["controller.py"] = vm.change(code, step, CPU + step)
    _require(len(parts["controller.py"]) <= 65536, ERROR)
    compile(parts["controller.py"], "controller.py", "exec", dont_inherit=True)
    return parts


def fingerprint(paths):
    pins = {}
    for p in paths:
        with _regular(p) as (stream, size):
            _require(p.name not in pins and 0 < size < 300 << 20, ERROR)
            pins[p.name] = file_digest(stream, "sha256").hexdigest()
    return pins


def collect(folder, bundle, step, marker):
    from prebuilt_verify import compact, decode
    log = _read(folder / "guest.log", 2 << 20)
    disk = _read(folder / "report.raw", vm.move.LIMIT)
    data = dict(raw=disk[8192:16384].rstrip(b"\0").decode(), serial=compact(log.decode()))
    row = decode(data, step)
    _require("[field] program-" + sha256(bundle["controller.py"]).hexdigest() in data["serial"].splitlines(), ERROR)
    offset, limit = vm.move.OFFSET, vm.move.LIMIT
    transfer = disk[offset:offset + row.get("length", 0)]
    _require(disk == marker.ljust(8192, b"\0") + data["raw"].encode().ljust(offset - 8192, b"\0")
             + transfer.ljust(limit - offset, b"\0") and (step or sha256(transfer).hexdigest() == row["transfer"]), ERROR)
    return data, row, transfer, sha256(log).hexdigest()


def observe(work, folder, node, bundle, step):
    """Keep just the private console and result disk for failure analysis.

    The original Node archive, tool, classroom media and the first result disk
    already hold the input data. Do not retain another input tarball per boot.
    """
    folder.mkdir(mode=0o700)
    marker = vm.amd.MARK + sha256(bundle["controller.py"]).hexdigest().encode() + b"\n"
    print(("source", "replacement")[step], "Ubuntu AMD64", folder / "guest.log", flush=True)
    with TemporaryDirectory(dir=folder, prefix=".prebuilt-") as stage:
        inputs = Path(stage)
        vm.amd.boot.package(bundle, inputs)
        with (inputs / "report.raw").open("r+b") as stream:
            stream.truncate(vm.move.LIMIT)
        for name, content in vm.machine().items():
            _write(inputs / name, content)
        _write(inputs / "node.tgz", vm.amd.boot.vm.checked(node, NODE_PIN, NODE_SIZE))
        paths = sorted(inputs.iterdir())
        before = fingerprint(paths)
        _require(before.keys() == set(vm.machine()) | {"node.tgz", "input.tar", "report.raw"}
                 and before["node.tgz"] == NODE_PIN, ERROR)
        vm.system(work, folder, paths)
        _require(fingerprint(sorted(inputs.iterdir())) == before, ERROR)
    _require(not os.path.lexists(stage) and set(os.listdir(folder)) == {"report.raw", "guest.log"}, ERROR)
    return collect(folder, bundle, step, marker)


def verified(edition, files, evidence, logs, size):
    from prebuilt_verify import decode, verify
    _require(type(evidence) is list and len(evidence) == 2 and type(logs) is list and len(logs) == 2
             and type(size) is int and 2 * vm.move.LIMIT < size <= 2 * (vm.move.LIMIT + (2 << 20)), ERROR)
    for pin in logs:
        _require(type(pin) is str and len(pin) == 64 and bytes.fromhex(pin).hex() == pin, ERROR)
    prior = decode(evidence[0], 0)
    pins = [vm.move.hashes(controller(files, p, edition)) for p in (None, prior)]
    data = verify(edition, evidence, pins)
    return dict(data, os_builder=vm.move.hashes({**vm.machine(), "dbus-setup": vm.BUS.encode()}),
                node_sha256=NODE_PIN, npm="11.21.3", dbus_package="1.14.10-4ubuntu4.2",
                installer_system_bus=True, cpu="Nehalem-v1", no_avx=True, prebuilt_web=True,
                console_sha256=logs, temporary_file_bytes=size)


def trial():
    """Reuse the pinned lock, cleanup and replay protocol in a private namespace."""
    from prebuilt_guest import materials
    for name, pin in (
        ("check_first_class_x86", "1ea053cbdda742f1eab590b584242f65c36e05893ebf2e451f99176bd28de7f9"),
        ("first_x86_payload", "11d5cd7b8fc718b245943081d7bd4eb97b43a552f6a6e9ec284d294e3d180aff"),
    ):
        _require(sha256(_read(HERE / (name + ".py"), 32768)).hexdigest() == pin, ERROR)
    host = vm.common.field._private_module("check_first_class_x86")
    host.runtime = SimpleNamespace(NODE_PIN=NODE_PIN, check_runtime=check_runtime, profile=vm.runtime.profile)
    host.materials, host.controller, host.observe, host.verified = materials, controller, observe, verified

    def finish(media, output, work, node, edition, fd):
        folder = output / edition
        def pending():
            return (folder / "waiting.json").is_file() or any(folder.glob("pending-*.json"))
        if not pending():
            try:
                return host.run_one(folder, media, work, node, edition)
            except ValueError:
                if not pending():
                    raise
        # The old compactor only accepts Node 24 source inputs. The transient
        # input tree has already been discarded regardless of this outcome.
        host.retire(media, output, work, fd, 300)
        return host.read(folder, edition, materials(media, edition))

    host.finish_edition = finish
    return host


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "output", "work", "node"):
        parser.add_argument("--" + name, type=_cli_path, required=name in ("media", "output"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--cleanup", action="store_true")
    parser.add_argument("--wait", type=int, default=0)
    args = parser.parse_args()
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0, ERROR)
    if not args.verify:
        _require(args.output.is_relative_to(HERE.parents[2] / "build") and args.output.name != "build", ERROR)
    os.umask(0o077)
    trial().run(**vars(args))
