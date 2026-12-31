"""Isolated .61 → .62 → .61 upgrade on Ubuntu amd64 TCG. One edition per boot.

Use python3.12 -ISB. Prepare an empty builder with x86_host.py prepare --work
NEW_BUILDER. Supply --media OUTPUT_ROOT --edition standard|google and one of
--check-inputs, --output RUN --work BUILDER --node NODE_X64, or --output RUN
--verify. The test leaves an existing shared builder intact. To use a new,
disposable builder, add --fresh-builder to --node and supply a new --work path.
Only blank OS build containers have network access to install prerequisites.
The guest has no external network or service credentials.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile


VM = Path(__file__).resolve().parent
ROOT = VM.parents[2]
_paths = sys.path[:]
sys.path[:0] = [str(VM), str(ROOT)]
try:
    import account_x86 as host
    import receipt_verify
    from scripts.portal_update import receipt_release as current
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = _paths

run, x86 = host.run, host.x86
PINS = {
    "standard": "bd7c101e6fea1108d09e2a0d61cbd4a74e7d18ea1c105339e318807b1acecfd3",
    "google": "634386190b8ee665a01c95fd413d03c3ebd000effe06e38791384f84d0769869",
}


def guest(edition):
    _require(edition in run.EDITION, "Unknown edition")
    script = host.guest("update", 59).decode()
    for name, new in (
        ("R10.49.59", current.previous.VERSION),
        ("check_mac_refresh_release.py", "receipt_vm_update.py"),
        ("$base-standard-ubuntu-amd64.zip", f"$base-{edition}-ubuntu-amd64.zip"),
        ("Autograde-Compact-standard-ubuntu-amd64.zip", f"Autograde-Compact-{edition}-ubuntu-amd64.zip"),
        ("for edition in standard google", f"for edition in {edition}"),
    ):
        _require(script.count(name) == 1, "Review x86 guest bootstrap")
        script = script.replace(name, new)
    return script.encode()


def diagnostics(blob):
    """Observe failed CLI replies in the synthetic test harness without changing deployed code."""
    marker = b'        lines = (child.stderr if child.returncode else child.stdout).splitlines()'
    _require(sha256(blob).hexdigest() == "47f0c9690f78199648e94e485f6b534f51da31afcd5b511b7e8688ad50bef69d"
             and blob.count(marker) == 1, "Check the exact QA driver before adapting diagnostics")
    probe = b"""        if child.returncode and not reject:
            from receipt_amd64_probe import explain
            print('QA CLI stage', json.dumps(explain(child, root)), flush=True)
"""
    result = blob.replace(marker, probe + marker)
    compile(result, "check_fast_classroom_upgrade.py", "exec")
    return result


def inventory(media, edition):
    _require(edition in run.EDITION and current.previous.VERSION == "R10.49.61"
             and current.VERSION == "R10.49.62", "Wrong upgrade pair")
    field = {}
    x86.field_inputs(media, field.__setitem__)
    yield from field.items()
    field.clear()
    old = current.previous
    name = "docs/testing/assets/compact61/SHA256SUMS"
    yield name, host.accounts.checked(ROOT / name, old.SUMS_PIN, 4096)
    folder = f"Autograde-Server-{old.VERSION}"
    name = f"{folder}-{edition}-{x86.TARGET}.zip"
    yield f"media/{folder}/{name}", host.accounts.checked(media / folder / name, old.DELIVERIES[name], 160 << 20)
    update = f"{Path(current.UPDATE).stem}/{current.UPDATE}"
    yield f"media/{update}", host.accounts.checked(media / update, current.DELIVERIES[current.UPDATE], 24 << 20)
    for name, blob in host.accounts.qa_sources(61, arm64=True, mode="update"):
        if name.endswith("/check_ubuntu_ide_release.py"):
            continue
        # Only adjust the timeout of the IDE history probe in the QA parent.
        if name.endswith("/ide_update_payload.py"):
            blob = host.adapt(name, blob)
        if name.endswith("/check_fast_classroom_upgrade.py"):
            blob = diagnostics(blob)
        yield name, blob
    for name in ("tests/isolated/receipt_installed_files.py", "tests/isolated/receipt_vm_update.py",
                 "tests/isolated/receipt_amd64_probe.py",
                 "scripts/portal_update/receipt_release.py"):
        yield name, _read(ROOT / name, 1 << 20)
    yield "fast_update_trial", guest(edition)


def manifest(media, edition, tar=None):
    def add(name, blob):
        if tar is not None:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(blob), 0o600
            tar.addfile(info, BytesIO(blob))

    pins = {}
    for name, blob in inventory(media, edition):
        _require(name not in pins and name != "SHA256SUMS" and not Path(name).is_absolute()
                 and ".." not in Path(name).parts, "Unsafe trial path")
        pins[name] = sha256(blob).hexdigest()
        add(name, blob)
    listing = run.sums(pins)
    _require(sha256(listing).hexdigest() == PINS[edition], "Review the amd64 trial inventory")
    add("SHA256SUMS", listing)
    return listing


def expected(edition):
    result = receipt_verify.expected(edition)
    kit = f"Autograde-Compact-{edition}-{x86.TARGET}.zip"
    result.update(target=x86.TARGET, tcg=True, interruption_recovery=False, missing_css_recovery=False,
                  offline_sha256=host.base._compact(current.previous)[kit],
                  grader=f"docker.io/library/autograde-kit-python-312-{x86.GRADER[:16]}@sha256:{x86.GRADER}")
    return result


def collect(home, listing, edition):
    """Reject wrong releases, incomplete shutdown, other architectures and extra payloads."""
    run.x86_host.private(home)
    _require(sha256(listing).hexdigest() == PINS[edition] and _read(home / "staged.sha256", 16384) == listing,
             "Unexpected VM inputs")
    log = _read(home / "guest.log", 256 << 10)
    lines = log.decode().splitlines()
    _require(any(line.startswith('PRETTY_NAME="Ubuntu 24.04') for line in lines)
             and any(re.fullmatch(r"Linux \S+-generic x86_64", line) for line in lines)
             and any(line.startswith("QEMU emulator version ") for line in lines)
             and any(line.startswith("Python 3.12.") for line in lines)
             and any(line.startswith("Docker version ") for line in lines)
             and lines[-1].endswith("reboot: Power down")
             and "FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines),
             "Incomplete x86 guest trial")
    disk = _read(home / "report.raw", run.DISK_SIZE)
    pos = 1 << 20
    raw = disk[pos:pos + run.PAYLOAD_LIMIT].rstrip(b"\0")
    _require(len(disk) == run.DISK_SIZE and re.fullmatch(rb"\d{10}\n", disk[:11]) and not any(disk[11:pos])
             and 0 < len(raw) < run.PAYLOAD_LIMIT and not any(disk[pos + len(raw):]), "Unexpected result disk")
    pin = sha256(raw).hexdigest()
    events = [name + ": OK" for name in host.base._sums(listing)]
    events += ["v26.15.1", host.ARCH_CHECK, f"START {edition}", f"{pin}  {edition}.json", f"CLEAN {edition}",
               "FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"]
    _require(events == [line for line in lines if line in events or line.startswith(("START ", "CLEAN ",
             "[VM] trial result ")) or line.endswith((": OK", "  google.json", "  standard.json"))],
             "Check embedded input and output checksums")
    host.base._exact(host.first.fit._object(raw), expected(edition), edition)
    metadata = dict(ok=True, mode="update", edition=edition, release=current.VERSION, target=x86.TARGET,
                    synthetic=True, virtual_machine=True, tcg=True, native_hardware=False,
                    browser_tested=False, production_approved=False, external_google_account_tested=False,
                    interruption_recovery_tested=False, inputs_sha256=PINS[edition], guest_log_sha256=sha256(log).hexdigest(),
                    grader_sha256=x86.GRADER, receipts={edition + ".json": pin})
    return {edition + ".json": raw, "verified.json": (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode()}


def confirm(home, listing, edition):
    for name, raw in collect(home, listing, edition).items():
        _require(_read(home / name, run.PAYLOAD_LIMIT) == raw, "Stored evidence differs from guest")


def rehearse(home, media, edition, work, node):
    _require(sys.platform == "darwin" and os.uname().machine == "arm64"
             and not home.is_relative_to(work) and not work.is_relative_to(media), "Check isolated builder")
    run.x86_host.private(work)
    _require(sha256(_read(node, 96 << 20)).hexdigest() == run.x86_host.NODE["amd64"], "Wrong Linux x64 Node archive")
    home.mkdir(mode=0o700)
    fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as archive:
            listing = manifest(media, edition, archive)
        with (home / "staged.sha256").open("xb") as f:
            f.write(listing)
        original = host.shared._image_identity(fd, "input.tar")
        print(f"Booting Ubuntu amd64 {edition}, see {home}/guest.log", flush=True)
        run.boot_x86(work, home, node)
        for name, raw in collect(home, listing, edition).items():
            with (home / name).open("xb") as out:
                out.write(raw)
        # Re-read the installation media and guest driver after a long VM run.
        # Passing no archive keeps this a streaming check without a second TAR.
        _require(manifest(media, edition) == listing, "Original inputs changed. Preserving the trial.")
        _require(sha256(_read(node, 96 << 20)).hexdigest() == run.x86_host.NODE["amd64"],
                 "Node archive changed. Preserving the trial.")
        confirm(home, listing, edition)
        _require(os.path.samestat(os.fstat(fd), home.lstat())
                 and host.shared._image_identity(fd, "input.tar") == original,
                 "Trial folder or input archive changed; preserving it")
        os.unlink("input.tar", dir_fd=fd)
        print(json.dumps({"retired_input_bytes": original[2]}), flush=True)
    finally:
        os.close(fd)


def disposable(home, media, edition, work, node):
    """Use a new pair of builders and retire only those images after a new read."""
    _require(sys.platform == "darwin" and os.uname().machine == "arm64"
             and not os.path.lexists(work) and not os.path.lexists(home)
             and work.parent.resolve(strict=True) == work.parent and home.parent.resolve(strict=True) == home.parent
             and not any(p.is_relative_to(q) for p, q in ((home, media), (work, media),
                                                           (home, work), (work, home))),
             "Use two new, separate trial folders outside the media")
    _require(sha256(_read(node, 96 << 20)).hexdigest() == run.x86_host.NODE["amd64"], "Wrong Linux x64 Node archive")
    manifest(media, edition)
    run.x86_host.setup(work)
    identity = host.builder_identity(work)
    rehearse(home, media, edition, work, node)
    confirm(home, manifest(media, edition), edition)
    _require(host.builder_identity(work) == identity, "Builder changed. Keeping the trial images")
    run.x86_host.cleanup(work)
    _require(all(not os.path.lexists(work / arch) for arch in ("arm64", "amd64")),
             "Incomplete builder cleanup")
    print(json.dumps({"retired_local_images": 2, "verified_again": True}), flush=True)


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--edition", choices=run.EDITION, required=True)
    parser.add_argument("--output", type=_cli_path)
    parser.add_argument("--work", type=_cli_path)
    parser.add_argument("--fresh-builder", action="store_true", help="Prepare and retire a private builder pair")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--node", type=_cli_path)
    group.add_argument("--verify", action="store_true")
    group.add_argument("--check-inputs", action="store_true")
    args = parser.parse_args(argv)
    media, home, edition = args.media, args.output, args.edition
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Run with python3.12 -ISB as a regular user")
    if not (media.is_dir() and media.resolve(strict=True) == media and bool(args.node) == bool(args.work)):
        parser.error("Use physical media and supply --work only with --node")
    if args.fresh_builder and not args.node:
        parser.error("Use --fresh-builder only with --node and a new --work folder")
    if args.check_inputs:
        if home:
            parser.error("Use --check-inputs without --output")
        manifest(media, edition)
        print(json.dumps(dict(inputs_sha256=PINS[edition], guest_started=False, production_approved=False)))
        return
    if not (home and home.parent.resolve(strict=True) == home.parent and not home.is_relative_to(media)):
        parser.error("Use a separate private --output folder")
    if args.verify:
        confirm(home, manifest(media, edition), edition)
    elif args.fresh_builder:
        disposable(home, media, edition, args.work, args.node)
    else:
        rehearse(home, media, edition, args.work, args.node)
    print(f"Verified Ubuntu amd64 update and rollback for {edition}")


if __name__ == "__main__":
    os.umask(0o077)
    main()
