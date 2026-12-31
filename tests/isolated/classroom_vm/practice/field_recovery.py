"""Exercise two approved Ubuntu portals through an outage and an in-flight worker loss."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[3]), str(HERE.parent)]
from practice import field_engine as system
from scripts import build_field_queue as build
from scripts.qa_files import _cli_path, _read, _require

GUEST = "a00d418302b4e66c8fe86aa7049507eae22b986c7d6733b1c31908c0b4aebc4a"
BOOT = "field_recovery_boot.py"
SESSION = "field_recovery_session.py"
PAYLOAD = {
    BOOT: "8ef0336560a07f45b073a36e4121069ca25c25bdf3123abced8ced1fa4eb5c9a",
    SESSION: "e99edd432b56dfa0077ccc65e8e3fc6f588cf86541a6d11e15c53a4a70a27a60",
    build.TOOL: "a2f0df31f021e0551a509dfb61252700796e9ae16a0a5bac5de25e8eb8c9ebd8",
}
CHECK = "Review the isolated recovery exercise, tool and evidence before releasing any images"


def sources():
    files = system.sources()
    extras = {BOOT: _read(HERE / BOOT, 32 << 10), SESSION: _read(HERE.parents[1] / SESSION, 32 << 10),
              build.TOOL: build.program()}
    _require(system.digests(extras) == PAYLOAD, CHECK)
    name = "field_recovery_guest.py"
    guest = system.vm.checked(HERE / name, GUEST)
    _require(guest.count(b"PAYLOAD = None") == 1, CHECK)
    files[name] = guest.replace(b"PAYLOAD = None", b"PAYLOAD = " + repr(PAYLOAD).encode())
    files.update(extras)
    old = b"install -m 644 /helpers/engine-unit83.py root/opt/engine-unit83.py"
    new = (b"install -m 644 /helpers/engine-unit83.py root/opt/field_engine_guest.py\n"
           b"install -m 644 " + b" ".join(b"/helpers/" + k.encode() for k in (name, *extras)) + b" root/opt/")
    for key, before, after in (("assemble", old, new),
                                ("engine-unit83.service", b"/opt/engine-unit83.py", b"/opt/" + name.encode())):
        _require(files[key].count(before) == 1, CHECK)
        files[key] = files[key].replace(before, after)
    return files


def expected():
    ready = ["needs_grader", "installed", "passed", "ready"]
    events = ["isolated", "started", *ready]
    for edition in ("standard", "google"):
        events.append(edition + " baseline")
        for mode in ("offline", "running"):
            label = edition + " " + mode
            events.append(label + "-ready")
            if mode == "offline":
                events.extend(("stopped", "unavailable", label + "-accepted"))
            else:
                events.extend((label + "-accepted", "managed-running", "killed", "unavailable"))
            events.extend((label + "-interrupted", label + " engine offline", "started", *ready,
                           label + " interrupted ready", label + "-recovered", label + " resolved ready"))
        events.append(edition + " clean")
    events.extend(("stopped", "unavailable"))
    return dict(inputs=system.PINS, extras=PAYLOAD, docker="29.1.3", systemd=255, signals=events,
                statuses=[*ready, "unavailable"] * 5, synthetic=True, production_approved=False)


def evidence():
    body = expected()
    return dict(passed=True, release=build.VERSION, synthetic=True, production_approved=False,
                target="ubuntu-arm64", physical_hardware_verified=False, virtual_machine=True,
                guest=body, receipt_sha256=sha256(system.compact(body)).hexdigest(),
                scripts=system.digests(sources()))


def collect(disk, serial, destination):
    proof = evidence()
    raw = _read(disk, system.SIZE)
    lines = _read(serial, 256 << 10).decode().splitlines()
    labels = [line.removeprefix("[FIELD] ") for line in lines if "[FIELD]" in line]
    payload = system.compact(proof["guest"])
    _require(raw == (system.HEADER.ljust(512, b"\0") + payload).ljust(system.SIZE, b"\0")
             and labels == proof["guest"]["signals"] + ["receipt " + proof["receipt_sha256"]]
             and lines[-2:] == ["VZ OK", "STOP"] and not any("HALT" in line for line in lines), CHECK)
    destination.mkdir(mode=0o700)
    system._write(destination / "host.json", system.build.app.trial._encode(proof))
    return verify(destination)


def verify(destination):
    proof = evidence()
    _require(_read(destination / "host.json", 64 << 10) == system.build.app.trial._encode(proof), CHECK)
    return proof


def release_report(directory, fd, reports, receipt, identity):
    _require(receipt == verify(reports), CHECK)
    return system.retire_transport(directory, fd, system.compact(receipt["guest"]), identity)


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--media", type=_cli_path, required=True, help="Parent directory of the four field packages")
    parser.add_argument("--node", type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0 and bool(args.node) == bool(args.output)):
        parser.error("Use Python 3.12 -ISB as a regular user and pass --node only with --output")
    os.umask(0o077)
    build.publish(args.media, check=True)
    if args.output:
        system.launch(args.output, args.media, args.media, args.node, scenario=sys.modules[__name__])
        folder = args.output / "reports"
    else:
        system.stage(args.media, args.media)
        folder = args.verify
    print(json.dumps(dict(verified=True, receipt_sha256=verify(folder)["receipt_sha256"],
                          production_approved=False), sort_keys=True))


if __name__ == "__main__":
    main()
