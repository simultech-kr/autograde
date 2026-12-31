"""Check the actual .62 Ubuntu x86-64 standard classroom ZIP and detached restore.

Run with Python 3.12 -ISB --media ORIGINALS and one of --check-inputs,
--node X64_LINUX_TGZ --fresh-builder --work NEW_BUILDER --output NEW_RUN, or
--verify --output RUN. Only the blank OS builder downloads packages. The
guest uses the classroom's own offline grader and never joins the network.
Use --reuse-builder --work PRIVATE_BUILDER for a retained pair of immutable
images. This starts a blank guest without deleting the builder.
A successful retry after a failed first restored start is evidence only.
The trial and --verify both exit 2 and preserve the staged inputs and images.
"""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
_saved = sys.path[:]
sys.path[:0] = [str(HERE), str(ROOT)]
try:
    import fresh_arm64 as fresh
    from scripts.qa_files import _cli_path, _read, _require
    # Reuse the single-slot VM transport in its own module. Archived .61 upgrade
    # pins and other tests using that module must not be changed.
    _spec = spec_from_file_location("_fresh_x86_transport", HERE / "receipt_amd64.py")
    transport = module_from_spec(_spec)
    _spec.loader.exec_module(transport)
finally:
    sys.path[:] = _saved

TARGET = "ubuntu-amd64"
EDITION = "standard"
PIN = "673cce9fd986d43e87f86d2cc2ac4d514bc570672a16d98b8d72144e8efa5696"
host = transport.host
build = fresh.build
SERIAL = "TCG single · 1 vCPU"


def assembler():
    # The product, Linux CPU model and deployment time limits are unchanged.
    # Avoid MTTCG scheduling as a variable on the Apple Silicon host.
    raw = _read(HERE / "x86_assemble", 16384)
    _require(sha256(raw).hexdigest() == "b0fe456268d2a38fa677a17cb64053e6a7534742f117b12bd0f935066ea65750",
             "Review the x86 VM before using single-thread mode")
    cmd = fresh._replace(raw.decode(), "truncate -s 12G system.raw", "truncate -s 16G system.raw")
    cmd = fresh._replace(cmd, "tcg,thread=multi", "tcg,thread=single")
    return fresh._replace(cmd, "-cpu max -smp 4", "-cpu max -smp 1").encode()


def boot_serial(work, home, node):
    engine = host.run.x86_host
    payload = _read(node, 96 << 20)
    _require(sha256(payload).hexdigest() == engine.NODE["amd64"], "Use the x64 Linux Node archive")
    files = {"ag-init": engine.init_script(), "ag-trial": host.run.GUEST.encode(),
             "node.tgz": payload, "assemble": assembler()}
    with TemporaryDirectory(dir=home) as tmp:
        root = Path(tmp)
        for name, data in files.items():
            (root / name).write_bytes(data)
        engine.system(work, home, [*(root / name for name in files), home / "input.tar"])


def package():
    raw = fresh.arm.checked(build.DELIVERY, build.DELIVERY_PIN, 16 << 10)
    return build.base.delivery._select(raw, build.filename(TARGET, EDITION), "institution")


def driver():
    template = host.guest("final", 61).decode()
    first = template.index("# The field bundle")
    last = template.index('checks/bin/python -IB "$exercise" --help')
    # The previous field archive supplies only test dependencies. The service
    # is always installed from the new ZIP, including the Docker image.
    body = template[:first] + '''unzip -q "media/''' + package()["name"] + '''" -d media/standard
python3.12 -IB -m venv checks
checks/bin/python -IB -m pip install -q --no-index --no-deps --disable-pip-version-check qa-cache/wheels/*.whl
unzip -p media/standard/server/Autograde-Compact-standard-ubuntu-amd64.zip server.tar.gz |
    tar -xzf - --strip-components=2 Autograde-Institution-Python/source/src
exercise=tests/isolated/fresh_amd64_guest.py
''' + template[last:]
    body = fresh._replace(body, "for edition in standard google", "for edition in standard")
    body = fresh._replace(body, "uname -smr", f"uname -smr\ngrep -qx 0 /sys/devices/system/cpu/online\necho '{SERIAL}'")
    marker = "-name 'ag-setup-*'"
    return fresh._replace(body, marker, marker + " -o -name 'ag-final-*' -o -name 'ag62-*'").encode()


def fixtures():
    for name, blob in fresh._fixtures():
        if name == "fast_update_trial":
            blob = driver()
        elif name.endswith("/fresh_arm64_guest.py"):
            name = "tests/isolated/fresh_amd64_guest.py"
            text = fresh._replace(blob.decode(), "aarch64", "x86_64")
            text = fresh._replace(text, 'assert args.mode == "install"',
                                  'assert args.mode == "install" and args.edition == "standard" and account.upgrade.tcg_guest()')
            blob = text.replace("arm64", "amd64").replace("ARM64", "x86-64 TCG").encode()
        elif name.endswith("/ide_vm_install.py"):
            blob = fresh._replace(blob.decode(), "assert target == 'ubuntu-arm64'",
                                  "assert target == 'ubuntu-amd64' and upgrade.tcg_guest()").encode()
        elif name.endswith("/ide_update_payload.py"):
            blob = host.adapt(name, blob)
        elif name.endswith("/check_setup_first_class.py"):
            # Do not export child stderr or credentials from the guest.
            marker = '            # Do not log raw subprocess output, profiles, account IDs or credentials.'
            probe = '''            from receipt_amd64_probe import build_state, classify_setup, explain, readiness_failed, StartupFailure
            if action == "start" and readiness_failed(child):
                raise StartupFailure("readiness")
            detail = explain(child, root)
            detail["setup_errors"] = classify_setup(child.stdout)
            detail.update(build_state(root))
            print("Setup failure", json.dumps(detail), flush=True)'''
            text = fresh._replace(blob.decode(), marker, probe)
            text = fresh._replace(text, '''        try:
            assert all(run("start")["checks"].values())''', '''        from receipt_amd64_probe import service_trial
        with service_trial(run, check_ports, bool(routes), root):''')
            text = fresh._replace(text, '''        finally:
            assert run("stop")["portal_shutdown"] == "clean"
            assert not run("status")["running"]''', "")
            for command, stage in (('operations.status("https")', 'internal-status'),
                                   ('with _proxy(root, config, env, web):', 'proxy'),
                                   ('operations.status("ready")', 'external-status'),
                                   ('health = run("check")', 'health'),
                                   ('routes.append({scope: health[scope] for scope in ("internal", "https")})', 'ready')):
                pos = text.index(command)
                indent = text[text.rindex("\n", 0, pos) + 1:pos]
                text = fresh._replace(text, command, f'print("QA stage {stage}", flush=True)\n{indent}{command}')
            blob = text.encode()
        if name.endswith(".py"):
            compile(blob, name, "exec")
        yield name, blob
    probe = _read(HERE.parent / "receipt_amd64_probe.py", 16 << 10)
    probe += b"\n" + _read(HERE / "fresh_amd64_diagnostics.py", 4096)
    probe += b"\n" + _read(HERE / "fresh_amd64_runtime.py", 8192)
    compile(probe, "receipt_amd64_probe.py", "exec")
    yield "tests/isolated/receipt_amd64_probe.py", probe


def inventory(media, edition):
    _require(edition == EDITION and build.VERSION == "R10.49.62", "Use the .62 standard classroom")
    row = package()
    kit = fresh.arm.checked(media / build.BASENAME / row["name"], row["sha256"], 200 << 20)
    _require(len(kit) == row["size"], "Use the issued unmodified classroom ZIP")
    yield "media/" + row["name"], kit
    del kit
    raw = fresh.arm.checked(media / fresh.CONTINUITY / (fresh.CONTINUITY + ".zip"), fresh.ZIP_PIN, 1 << 20)
    with ZipFile(BytesIO(raw)) as bundle:
        tool = bundle.read("Autograde-Continuity.pyz")
    _require(sha256(tool).hexdigest() == fresh.TOOL_PIN, "Unexpected backup tool")
    yield "media/Autograde-Continuity.pyz", tool
    deps = {}
    transport.x86.field_inputs(media, deps.__setitem__)
    with ZipFile(BytesIO(deps["deps.zip"])) as wheelhouse:
        for name in wheelhouse.namelist():
            if name.startswith("wheels/") and name.endswith(".whl"):
                yield "qa-cache/" + name, wheelhouse.read(name)
    deps.clear()
    index = "docs/testing/assets/compact62/SHA256SUMS"
    yield index, fresh.arm.checked(ROOT / index, build.release.SUMS_PIN, 4096)
    yield from fixtures()


def expected(edition):
    _require(edition == EDITION, "Only the standard edition is staged")
    row = fresh.expected(edition)
    key = f"Autograde-Compact-{edition}-{TARGET}.zip"
    row.update(target=TARGET, tcg=True, grader=build.image_for(TARGET),
               kit_sha256=host.base._compact(build.release)[key])
    row["classroom"].update(sha256=package()["sha256"], grader_sha256=build.GRADERS["amd64"])
    return row


def negative(actual, edition):
    schema = expected(edition)
    host.base._exact(actual, schema, edition)
    altered = {**fresh.ALTERATIONS, "target": fresh.CPU, "tcg": False,
               "grader": build.image_for(fresh.CPU), "kit_sha256": fresh.expected(edition)["kit_sha256"]}
    for key, wrong in altered.items():
        sample = deepcopy(actual)
        obj = sample
        fields = [int(p) if p.isdecimal() else p for p in key.split(".")]
        for part in fields[:-1]:
            obj = obj[part]
        obj[fields[-1]] = wrong
        try:
            host.base._exact(sample, schema, edition)
        except ValueError:
            continue
        raise ValueError("Invalid fresh classroom receipt accepted at " + key)
    return len(altered)


_read_disk = transport.collect


def collect(home, listing, edition):
    # The underlying transport checks the complete log, disk, edition, and
    # freshly bound expected schema before we emit a fresh-restore record.
    outputs = _read_disk(home, listing, edition)
    metadata = json.loads(outputs["verified.json"])
    lines = _read(home / "guest.log", 1 << 20).decode().splitlines()
    _require(lines.count(SERIAL) == 1, "Check the serial x86 guest")
    retried = lifecycle(lines)
    metadata.update(ok=not retried, completed=True, restored_start_retried=retried, first_start_passed=not retried)
    metadata.update(tcg_thread="single", vcpu=1, assembler_sha256=sha256(assembler()).hexdigest())
    actual = host.first.fit._object(outputs[edition + ".json"])
    metadata.update(mode="fresh-final", classroom_sha256=package()["sha256"],
                    malformed_reports_rejected=negative(actual, edition))
    outputs["verified.json"] = (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode()
    return outputs


def lifecycle(lines):
    witness = [line for line in lines if line.startswith(("QA start", "QA retry", "QA stopped", "QA stage",
                                                          "Service failure", "QA observed", "Setup failure"))]
    retried = "QA retry restored stopped ports-free" in witness
    sequence = []
    for phase in ("initial", "restored"):
        sequence.append("QA start " + phase)
        if phase == "restored" and retried:
            sequence.extend(("Service failure restored StartupFailure", "QA observed stopped",
                             "QA retry restored stopped ports-free"))
        sequence.append("QA started " + phase)
        sequence.extend("QA stage " + stage for stage in ("internal-status", "proxy", "external-status", "health", "ready"))
        sequence.append("QA stopped " + phase)
    _require(witness == sequence, "Unexpected guest service lifecycle, preserve and examine the original evidence")
    return retried


class RestoredStartRetried(RuntimeError):
    """A complete guest receipt is insufficient when its first restored start failed."""


def confirm(home, listing, edition):
    # The transport calls this after writing both reports and BEFORE retiring
    # the tar or disposable images. Use the validated guest copy for the verdict.
    reports = collect(home, listing, edition)
    for name, raw in reports.items():
        _require(_read(home / name, host.run.PAYLOAD_LIMIT) == raw, "Stored evidence differs from guest")
    if json.loads(reports["verified.json"])["ok"] is not True:
        raise RestoredStartRetried()


transport.PINS = {EDITION: PIN}
transport.run = SimpleNamespace(**vars(host.run))
transport.run.boot_x86 = boot_serial
transport.inventory = inventory
transport.expected = expected
transport.collect = collect
transport.confirm = confirm


def main(argv=None):
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    cli.add_argument("--work", type=_cli_path)
    builder = cli.add_mutually_exclusive_group()
    builder.add_argument("--fresh-builder", action="store_true")
    builder.add_argument("--reuse-builder", action="store_true")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--check-inputs", action="store_true")
    args = cli.parse_args(argv)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as a regular user")
    if not (args.media.is_dir() and args.media.resolve(strict=True) == args.media
            and bool(args.work) == bool(args.node) == (args.fresh_builder or args.reuse_builder)):
        cli.error("Use physical paths and supply the builder option and --work only for a new boot")
    if args.check_inputs:
        if args.output:
            cli.error("No output is created by --check-inputs")
        transport.manifest(args.media, EDITION)
        print(json.dumps(dict(guest_started=False, inputs_sha256=PIN, production_approved=False)))
        return
    home = args.output
    if not (home and home.resolve() == home and not home.is_relative_to(args.media)):
        cli.error("Choose a separate physical trial directory")
    try:
        execute(args)
    except RestoredStartRetried:
        cli.exit(2, "Restored service needed one retry. First start failed. Trial evidence preserved.\n")
    print("Verified Ubuntu x86-64 standard .62 new installation and detached restore")


def execute(args):
    home = args.output
    if args.verify:
        transport.confirm(home, transport.manifest(args.media, EDITION), EDITION)
    elif args.reuse_builder:
        _require(not os.path.lexists(home) and not args.media.is_relative_to(args.work)
                 and not args.work.is_relative_to(home), "Keep the builder separate from media and new output")
        identity = host.builder_identity(args.work)
        transport.manifest(args.media, EDITION)
        transport.rehearse(home, args.media, EDITION, args.work, args.node)
        _require(identity == host.builder_identity(args.work), "Review changes to the retained QA builder")
        transport.confirm(home, transport.manifest(args.media, EDITION), EDITION)
    else:
        transport.disposable(home, args.media, EDITION, args.work, args.node)


if __name__ == "__main__":
    os.umask(0o077)
    main()
