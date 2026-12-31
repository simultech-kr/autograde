"""Rehearse .55–.59 or .61 on isolated Ubuntu 24.04 x86-64 under TCG, or verify archived VM evidence.

Using identical Server and Portal-Update ZIPs, run each mode on a fresh guest.
For example, with the amd64 builder from practice/prepare.py:
python3.12 -ISB tests/isolated/classroom_vm/account_x86.py install WORK NEW_HOME --media ../output --node X64_TGZ
python3.12 -ISB tests/isolated/classroom_vm/account_x86.py install WORK HOME --media ../output --verify
Replace install with update for the .54 -> .55 -> .54 pair. Both modes require
the .46 Ubuntu field ZIP, which supplies the amd64 grader and QA dependencies.
Add --release 56 to BOTH commands for .56 or the .55 -> .56 -> .55 pair.
Add --release 57 for the .57 faculty seat installation or the .56 -> .57 -> .56 pair.
Add --release 58 for the new operations board installation or the .57 -> .58 -> .57 pair.
Add --release 59 for student score refresh and the .58 -> .59 -> .58 pair.
Use final --release 61 for recovery on a new installation with no access to the original data.
Without a guest, use: account_x86.py install --release 59 --media ../output --check-inputs
"""
from argparse import ArgumentParser
from functools import partial
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
saved = sys.path[:]
sys.path[:0] = [str(HERE), str(ROOT)]
try:
    import accounts
    import accounts_verify as arm
    import first_class_verify as first
    import first_class as shared
    import x86_inputs as x86
    from tests.isolated.amd64_final_guest import adapt
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = saved

run = accounts.run
base = arm.base
prior, current = accounts.prior, accounts.current
# The staged checksums include the exact QA fixtures and mode-specific guest command.
INPUTS = {
    "install": "ea6990e8443748e68d34978fc03f9c498535475c6f7b67fb494803225bb06c6b",
    "update": "4c044fae448d5b8f2b73e30919060325de041949919ba770d8bdb9d8b2e05714",
}
FIRST_INPUTS = {
    "install": "7e811dfad4a4f9c20c972e85dc2805930db1e20bb1fec633c42b4e84d5524255",
    "update": "db9f93af8c3b02b98d5394c47526a588024c9fc4c6fe52f883b93ed9cf1cf13d",
}
SEAT_INPUTS = {
    "install": "1bf88cda701e12df4c053f1105d7f2405c876d8a7d3835e3949fa3a273d48da4",
    "update": "fc0cb3300d52fd9349e7c436ada7656056db95757a0d8d5568afea85603ebde1",
}
ARCH_CHECK = "QEMU TCG · Ubuntu amd64 · local engine"
BOARD_INPUTS = {
    "install": "10be84935e696a8b92b179a9ba6b44d81330f7a478c4f51b2787ed75cb11a100",
    "update": "faa052d078e6dd379afc063895eb74e566171e106ed525fa9d5a9f6729ba66eb",
}
REFRESH_INPUTS = {
    "install": "1264ec51936ccac5005ca3e55a43f3d259d3d06acce932379db90ed21cf444c2",
    "update": "a8037daf09353d4c9916f9b2992ac216200c04e221f954c84b008192eab205b1",
}


FINAL_INPUTS = {"final": "2750b41f2fd9f9702def201b650c7980e1529d6cc401828680b79dfb5d217370"}
RELEASES = {**accounts.EXERCISES, 61: accounts.ARM_EXERCISES[61]}


def suite(release):
    _require(type(release) is int and release in RELEASES, "Unexpected release")
    if release >= 57:
        previous, new = first.pair(release)
        spec = SimpleNamespace(prior=previous, current=new, fit=first.fit,
                               expected=partial(first.expected, release=release),
                               collect=partial(first.collect, release=release))
        return spec, {57: SEAT_INPUTS, 58: BOARD_INPUTS, 59: REFRESH_INPUTS, 61: FINAL_INPUTS}[release]
    return (first, FIRST_INPUTS) if release == 56 else (arm, INPUTS)


def guest(mode, release=55):
    spec, pins = suite(release)
    _require(mode in pins, "Unsupported account trial")
    if mode == "final":
        mode = "install"
    source = _read(HERE / "accounts_trial", 16384).decode()
    # Only the synthetic trial process gets the longer emulator waits. The
    # server, its launch environment and all grading policies stay unchanged.
    for old, new in (
        ("== aarch64", "== x86_64"),
        ("arm64.zip", "amd64.zip"),
        ("docker --version", """docker --version
[[ "$(dpkg --print-architecture)" == amd64 && "$(node -p process.arch)" == x64 ]]
[[ "$(docker version --format '{{.Server.Os}}/{{.Server.Arch}}')" == linux/amd64 ]]
echo '""" + ARCH_CHECK + "'"),
        ('checks/bin/python -IB "$exercise" @MODE@',
         'AG_QA_X86_TCG=1 checks/bin/python -IB "$exercise" ' + mode),
    ):
        _require(source.count(old) == (3 if old == "arm64.zip" else 1), "Review the .55 guest fixture")
        source = source.replace(old, new)
    if release >= 56:
        _require(source.count("check_account_release.py") == source.count("R10.49.55") == 1,
                 "Review the guest entrypoint")
        source = source.replace("R10.49.55", spec.current.VERSION).replace(
            "check_account_release.py", RELEASES[release] + ".py")
    return source.encode()


def inventory(media, mode, release=55):
    spec, pins = suite(release)
    _require(mode in pins and spec.current.VERSION == f"R10.49.{release}" and
             spec.prior.VERSION == f"R10.49.{release-1}",
             "Unexpected release pair")
    field = {}
    x86.field_inputs(media, field.__setitem__)
    yield from field.items()
    field.clear()
    for version in ((spec.prior, spec.current) if mode == "update" else (spec.current,)):
        index = f"docs/testing/assets/compact{version.VERSION[-2:]}/SHA256SUMS"
        yield index, accounts.checked(ROOT / index, version.SUMS_PIN, 4096)
        folder = f"Autograde-Server-{version.VERSION}"
        for ed in run.EDITION:
            name = f"{folder}-{ed}-{x86.TARGET}.zip"
            yield f"media/{folder}/{name}", accounts.checked(media / folder / name, version.DELIVERIES[name], 160 << 20)
    if mode == "update":
        path = f"Autograde-Portal-Update-{spec.current.VERSION}/{spec.current.UPDATE}"
        yield f"media/{path}", accounts.checked(media / path, spec.current.DELIVERIES[spec.current.UPDATE], 24 << 20)
    if mode == "final":
        def original():
            yield from accounts.qa_sources(release, arm64=True, mode="install")
            yield "fast_update_trial", guest(mode, release)

        for name, blob in shared.recovery_files(media, original()):
            yield name, adapt(name, blob)
    else:
        yield from accounts.qa_sources(release)
        yield "fast_update_trial", guest(mode, release)


def manifest(media, mode, tar=None, *, release=55):
    def write(path, blob):
        if tar is not None:
            entry = tarfile.TarInfo(path)
            entry.mode = 0o600
            entry.size = len(blob)
            tar.addfile(entry, BytesIO(blob))

    _, reviewed = suite(release)
    pins = {}
    for path, blob in inventory(media, mode, release):
        _require(path not in pins and path != "SHA256SUMS" and not Path(path).is_absolute()
                 and ".." not in Path(path).parts, "Unexpected input name")
        pins[path] = sha256(blob).hexdigest()
        write(path, blob)
    listing = run.sums(pins)
    _require(sha256(listing).hexdigest() == reviewed[mode], "Use the reviewed x86 QA inputs")
    write("SHA256SUMS", listing)
    return listing


def expected(edition, mode, release=55):
    spec, pins = suite(release)
    _require(mode in pins and edition in run.EDITION, "Unexpected account trial")
    # Preserve every installation, cookie, MFA, authorization and upgrade check.
    result = spec.expected(edition, mode)
    result.update(target=x86.TARGET, tcg=True,
                  grader=f"docker.io/library/autograde-kit-python-312-{x86.GRADER[:16]}@sha256:{x86.GRADER}")
    name = f"Autograde-Compact-{edition}-{x86.TARGET}.zip"
    new = base._compact(spec.current)[name]
    if mode in ("install", "final"):
        result["kit_sha256"] = new
    else:
        old = base._compact(spec.prior)[name]
        result["offline_sha256"] = old
        result["operator_status"]["upgraded"].update(kit_sha256=new, rejected_kit_sha256=old)
        result["operator_status"]["rolled_back"]["kit_sha256"] = old
    return result


def collect(home, mode, listing, *, release=55):
    spec, pins = suite(release)
    run.x86_host.private(home)
    _require(mode in pins and sha256(listing).hexdigest() == pins[mode]
             and _read(home / "staged.sha256", 16384) == listing, "VM inputs changed")
    log = _read(home / "guest.log", 256 << 10)
    lines = log.decode().splitlines()
    _require(any(line.startswith('PRETTY_NAME="Ubuntu 24.04') for line in lines)
             and any(re.fullmatch(r"Linux \S+-generic x86_64", line) for line in lines)
             and any(line.startswith("QEMU emulator version ") for line in lines)
             and any(line.startswith("Python 3.12.") for line in lines)
             and any(line.startswith("Docker version ") for line in lines)
             and lines[-1].endswith("reboot: Power down")
             and "FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines),
             "Check TCG guest, service cleanup and VM shutdown")
    disk = _read(home / "report.raw", run.DISK_SIZE)
    # x86_assemble uses 'date +%s' with LF. The ARM guest has no LF here.
    _require(len(disk) == run.DISK_SIZE and re.fullmatch(rb"\d{10}\n", disk[:11]), "Result disk")
    events = [path + ": OK" for path in base._sums(listing)]
    events.extend(["v26.15.1", ARCH_CHECK])
    result = {}
    end = 11
    for offset, ed in enumerate(run.EDITION, 1):
        pos = offset << 20
        raw = disk[pos:pos + run.PAYLOAD_LIMIT].rstrip(b"\0")
        _require(not any(disk[end:pos]) and 0 < len(raw) < run.PAYLOAD_LIMIT, "Receipt slot")
        end = pos + len(raw)
        name = ed + ".json"
        events.extend(["START " + ed, sha256(raw).hexdigest() + "  " + name, "CLEAN " + ed])
        base._exact(spec.fit._object(raw), expected(ed, mode, release), name)
        result[name] = raw
    events.extend(["FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"])
    _require(not any(disk[end:]) and events == [
        s for s in lines if s in events or s.startswith(("START ", "CLEAN ", "[VM] trial result "))
        or s.endswith((": OK", "  standard.json", "  google.json"))
    ], "Guest checksum, edition order or stop")
    summary = dict(ok=True, mode=mode, release=spec.current.VERSION, target=x86.TARGET, synthetic=True,
                   virtual_machine=True, tcg=True, native_hardware=False, browser_tested=False,
                   production_approved=False, external_google_account_tested=False,
                   interruption_recovery_tested=mode == "update", inputs_sha256=pins[mode],
                   guest_log_sha256=sha256(log).hexdigest(), grader_sha256=x86.GRADER,
                   receipts={key: sha256(value).hexdigest() for key, value in result.items()})
    result["verified.json"] = (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode()
    return result


def builder_identity(work):
    """Remember the physical builder, its ownership token and both immutable image references."""
    run.x86_host.private(work)
    meta = work.lstat()
    files = {}
    for key in ("token", "arm64", "amd64"):
        path = work / key
        info = path.lstat()
        raw = _read(path, 80)
        pattern = rb"[a-f0-9]{32}" if key == "token" else rb"sha256:[a-f0-9]{64}"
        _require(info.st_uid == meta.st_uid and info.st_dev == meta.st_dev
                 and os.path.samestat(info, path.lstat()) and re.fullmatch(pattern, raw),
                 "Review the temporary builder references")
        files[key] = (info.st_ino, info.st_mtime_ns, info.st_ctime_ns, raw)
    _require(files["arm64"][-1] != files["amd64"][-1], "Expected two different QA images")
    return (meta.st_dev, meta.st_ino, meta.st_uid, files)


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("mode", choices=(*INPUTS, *FINAL_INPUTS))
    parser.add_argument("--release", type=int, choices=tuple(RELEASES), default=55)
    parser.add_argument("work", type=_cli_path, nargs="?")
    parser.add_argument("home", type=_cli_path, nargs="?")
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--fresh-builder", action="store_true",
                        help="Prepare a new private .61 builder and retire its two images only after rechecking")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--node", type=_cli_path, help="Node 26.15.1 Linux x64 tar.gz for TCG")
    group.add_argument("--verify", action="store_true", help="Recheck archived receipts without Docker")
    group.add_argument("--check-inputs", action="store_true", help="Check exact inputs without VM or trial results")
    args = parser.parse_args(argv)
    if args.mode not in suite(args.release)[1]:
        parser.error("Use final with --release 61 or install/update with --release 55 through 59.")
    if args.fresh_builder and not (args.node and args.mode == "final" and args.release == 61):
        parser.error("--fresh-builder is only available with --node in the .61 final trial")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user")
    home, media = args.home, args.media
    if not (media.is_dir() and media.resolve(strict=True) == media):
        parser.error("Use a physical media directory")
    if args.check_inputs:
        if home or args.work:
            parser.error("No work or result directories for --check-inputs")
        listing = manifest(media, args.mode, release=args.release)
        print(json.dumps(dict(stage="inputs", release=suite(args.release)[0].current.VERSION,
                              target=x86.TARGET, mode=args.mode, count=len(base._sums(listing)),
                              inputs_sha256=sha256(listing).hexdigest(), guest_started=False,
                              production_approved=False), sort_keys=True))
        return
    if not (args.work and home and home.parent.resolve(strict=True) == home.parent
            and not home.is_relative_to(media) and not home.is_relative_to(args.work)):
        parser.error("Keep private reports outside the media and builder")
    if args.verify:
        run.x86_host.private(home)
        listing = manifest(media, args.mode, release=args.release)
    else:
        if sys.platform != "darwin":
            parser.error("Use the dedicated Apple Silicon TCG host")
        if args.fresh_builder:
            _require(args.work.parent.resolve(strict=True) == args.work.parent and not args.work.is_relative_to(media)
                     and not os.path.lexists(args.work) and not os.path.lexists(home)
                     and not args.work.is_relative_to(home), "Use new, separate builder and report paths")
            _require(sha256(_read(args.node, 96 << 20)).hexdigest() == run.x86_host.NODE["amd64"],
                     "Use the x64 Linux Node 26.15.1 archive")
            manifest(media, args.mode, release=args.release)
            run.x86_host.setup(args.work)
            owned = builder_identity(args.work)
        run.x86_host.private(args.work)
        home.mkdir(mode=0o700)
        with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as tar:
            listing = manifest(media, args.mode, tar, release=args.release)
        with (home / "staged.sha256").open("xb") as out:
            out.write(listing)
        original = home.lstat()
        archive = (home / "input.tar").lstat()
        print(f"Booting emulated x86 {args.mode} pair, see {home}/guest.log", flush=True)
        run.boot_x86(args.work, home, args.node)
    result = collect(home, args.mode, listing, release=args.release)
    for name, raw in result.items():
        if args.verify:
            _require(_read(home / name, run.PAYLOAD_LIMIT) == raw, name + " differs from VM")
        else:
            with (home / name).open("xb") as stream:
                stream.write(raw)
    if not args.verify:
        # The run can last hours. Preserve the inputs if the path changed or
        # any receipt fails to match the disk on an independent second read.
        second = collect(home, args.mode, listing, release=args.release)
        for name, raw in second.items():
            _require(_read(home / name, run.PAYLOAD_LIMIT) == raw == result[name], "Recheck guest receipt")
        if args.fresh_builder:
            _require(builder_identity(args.work) == owned, "Builder changed. Preserving the trial.")
        fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            _require(os.path.samestat(os.fstat(fd), original) and
                     shared._image_identity(fd, "input.tar") == (
                         archive.st_dev, archive.st_ino, archive.st_size, archive.st_mtime_ns),
                     "Guest inputs changed. Preserving the trial.")
            os.unlink("input.tar", dir_fd=fd)
        finally:
            os.close(fd)
        if args.fresh_builder:
            _require(builder_identity(args.work) == owned, "Builder changed. Preserving the images.")
            run.x86_host.cleanup(args.work)
            _require(all(not os.path.lexists(args.work / cpu) for cpu in ("arm64", "amd64")),
                     "Review incomplete builder cleanup")
    print(f"Verified both emulated x86-64 {args.mode} trials in {home}")


if __name__ == "__main__":
    os.umask(0o077)
    main()
