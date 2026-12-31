"""Check signed new/update intake using ephemeral test keys or exercise its offline browser UI."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import signal
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from scripts import build_gradebook_delivery as publisher
from scripts.qa_files import _cli_path, _read, _require

PINS = {
    "check_assisted_handoff": "d088202405b774025fadb21d769dafbac34d369df97e2db50747567a69db3534",
    "check_assisted_intake_guide": "88462319451a0fe059eb418dbfc82dde783f360c238c29b0815533a61fbf0d93",
    "assisted_intake_guest": "a72c855d384f4575ea19d5f103cf285915d765bf967af0cf4b46763023f94a46",
}
ERROR = "기관용 검토판 인수 절차와 시험 프로그램을 대조하세요."


def template(name):
    source = _read(HERE / (name + ".py"), 16384)
    _require(sha256(source).hexdigest() == PINS[name], ERROR)
    return source


def harness(name):
    path = HERE / (name + ".py")
    isolated = module_from_spec(spec_from_file_location("_gradebook_" + name, path))
    exec(compile(template(name), str(path), "exec"), vars(isolated))
    return isolated


def guest():
    source = template("assisted_intake_guest")
    old = publisher.kit.release.COMMITS[1][:12].encode()
    _require(source.count(old) == 3, ERROR)
    client = source.replace(old, publisher.kit.LABEL.encode())
    compile(client, "trial.py", "exec")
    return client


def check(media, desk, arch):
    _require(arch in ("guide", "macos", "arm64", "amd64"), ERROR)
    _require(desk.with_suffix(".zip").is_file(), ERROR)
    archive = publisher.bundle(media, desk)
    _require(archive["reused"] and archive["sha256sums"] == publisher.SUMS, ERROR)
    if arch == "guide":
        guide = harness("check_assisted_intake_guide")
        guide.kit = publisher
        result = guide.check(media, desk)
    else:
        flow = harness("check_assisted_handoff")
        flow.publisher, flow.intake, flow.SUMS = publisher, publisher.intake, publisher.SUMS

        def read(path, limit):
            if path == HERE / "assisted_intake_guest.py":
                source = guest()
                _require(len(source) <= limit, ERROR)
                return source
            return _read(path, limit)

        flow._read = read
        result = flow.rehearse(media, desk, arch)
    _require(publisher.bundle(media, desk) == archive, ERROR)
    return dict(result, intake_release=publisher.kit.LABEL, bundle_sha256=archive["archive_sha256"])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "desk"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    cli.add_argument("--arch", required=True, choices=("guide", "macos", "arm64", "amd64"))
    args = cli.parse_args()
    if args.arch != "guide":
        publisher.intake.environment()
    elif not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB for the guide.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(**vars(args)), sort_keys=True, indent=2))
