"""Run both operator ZIPs for one release offline in Ubuntu ARM64, or verify its two exported reports."""
from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import ide_rehearsal as plan
from check_relocation import release_disks
from scripts import build_field_check as build
from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _cli_path, _read, _require
from tests.isolated.field_profiles import profile, select_release


def _private_module(name):
    # Keep the earlier release and its pins usable in this interpreter.
    spec = spec_from_file_location("_field_" + name, HERE / (name + ".py"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def protocol(kit=build):
    client = _private_module("check_operator")
    transport = _private_module("operator_arm64")
    field_report = kit.app.report
    transport.PINS = field_report.PINS
    transport.CHECKER_PIN = kit.PINS["arm64"]
    transport.rehearsal_report = field_report
    transport.validate = lambda result, edition, pin: field_report.validate(result, edition, "arm64", pin)
    client.guest = transport
    return client


def inputs(media, delivery, *, kit=build):
    return media / kit.FOLDER, delivery / kit.app.PACKAGE.format("arm64")


def _finish_trial(client, folder, checker, receipt, record, work, identities):
    """Retry only this run's four evidence files if a GUI helper opened them at shutdown."""
    out, home = work.parent, work / "guest"
    summary = _read(out / "summary.json", 4096)
    complete = dict(record, scratch_removed=True)
    _require(client.verify(folder, checker, out / "reports") == receipt
             and _read(out / "verified.json", 4096) == client._encode(record), "Review both operator reports")
    if summary == client._encode(complete):
        _require(not os.path.lexists(work), "Unexpected remaining trial folder")
        return
    _require(summary == client._encode(dict(record, scratch_removed=False, busy_scratch=True))
             and record["passed"] is True and record["production_approved"] is False
             and work.name.startswith("work-") and not os.path.lexists(out / "cleanup.json"),
             "Review the trial cleanup receipt")

    def same_trial():
        _require(all(p.resolve(strict=True) == p and qa_run._identity(p.lstat()) == identity
                     and identity[2] == os.getuid() for p, identity in zip((out, work, home), identities, strict=True))
                 and list(work.iterdir()) == [home]
                 and {p.name for p in home.iterdir()} == {"staged.json", "staged.sha256", "guest.log", "report.raw"},
                 "Trial folder changed, keeping it")

    same_trial()
    verified_builds.wait_idle(work)
    client.guest.recover(home)
    client._check_guest(home, client.guest.manifest(folder, checker), receipt)
    _require(all(record[key] == value for key, value in client._evidence(home, receipt).items())
             and _read(out / "summary.json", 4096) == summary
             and _read(out / "verified.json", 4096) == client._encode(record)
             and client.verify(folder, checker, out / "reports") == receipt, "Trial evidence changed, keeping it")
    complete["cleanup_retried"] = True
    parent = os.open(out, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        same_trial()
        _require(qa_run._identity(os.fstat(parent)) == identities[0], "Trial parent changed")
        verified_builds.idle(work)
        qa_run._discard(parent, work.name, identities[1])
        qa_run._record(parent, "cleanup.json", complete)
    finally:
        os.close(parent)
    _require(not os.path.lexists(work) and _read(out / "cleanup.json", 4096) == client._encode(complete),
             "Review deferred trial cleanup")


def exercise(scratch, before, size, media, delivery, out, *, kit=build):
    client = protocol(kit)
    folder, checker = inputs(media, delivery, kit=kit)
    guest = client.guest
    listing = guest.manifest(folder, checker)
    _require(plan.inventory(scratch) == (before, size), "Review the original blank image")
    with qa_run.attempt(out, media, preserve_busy=True) as (work, record):
        home = work / "guest"
        original = tuple(qa_run._identity(p.lstat()) for p in (out, work))
        guest.boot(scratch / "base", home, folder, checker)
        identities = (*original, qa_run._identity(home.lstat()))
        receipt = client.save(home, folder, checker, out / "reports")
        client._check_guest(home, listing, receipt)
        evidence = client._evidence(home, receipt)
        verified_builds.wait_idle(home)
        _require(client.verify(folder, checker, out / "reports") == receipt
                 and plan.inventory(scratch) == (before, size), "Inputs or published reports changed")
        released = guest.cleanup(home)
        record.update(evidence, passed=True, production_approved=False, temporary_file_bytes=released)
    _finish_trial(client, folder, checker, receipt, record, work, identities)
    return receipt, released


def verify(media, delivery, reports, *, kit=build):
    return protocol(kit).verify(*inputs(media, delivery, kit=kit), reports)


def run(media, delivery, output, node, *, kit=build):
    _require(sys.platform == "darwin" and os.uname().machine == "arm64" and node.is_file()
             and node.resolve(strict=True) == node, "Use Apple Silicon and Linux ARM64 Node 26.15.1")
    kit.check(media, delivery)
    with qa_run.attempt(output, media, preserve_busy=True) as (scratch, summary):
        base = scratch / "base"
        plan._command("practice/prepare.py", "arm64", base, "--node", node)
        before, size = plan.inventory(scratch)
        receipt, count = exercise(scratch, before, size, media, delivery, output / "trial", kit=kit)
        _require(plan.inventory(scratch) == (before, size)
                 and verify(media, delivery, output / "trial/reports", kit=kit) == receipt, "Review the field trial")
        disks = release_disks(base, before)
        summary.update(passed=True, synthetic=True, production_approved=False, disks_removed=True,
                       temporary_file_bytes=disks + count, preparation_bytes=size - disks,
                       kit_sha256=receipt["kit_sha256"])
    return receipt


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    select_release(parser)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--delivery", type=_cli_path, required=True)
    parser.add_argument("--node", type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0 and bool(args.node) == bool(args.output)):
        parser.error("Use python3.12 -ISB as a normal user. Supply --node only with --output.")
    os.umask(0o077)
    kit = profile(args.release)
    receipt = (verify(args.media, args.delivery, args.verify, kit=kit) if args.verify else
               run(args.media, args.delivery, args.output, args.node, kit=kit))
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
