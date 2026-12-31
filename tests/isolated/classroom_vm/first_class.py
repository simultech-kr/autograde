"""Boot or recheck isolated Ubuntu ARM64 guests. Use --release 62 for the web submission trial.

The .58 capacity and capacity40 modes use the old timer. The .59 to .61 capacity40
trial measures both the new timer and the publication-to-HTTPS response delay.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import os
from pathlib import Path
import shutil
import stat
import sys
import tarfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]

import fast_update as vm
from practice import run
from first_class_verify import CLASS_SIZES, input_pin, pair, verify
from accounts import ARM_EXERCISES, checked, qa_sources
from scripts.delivery_signature.verify import _regular
from scripts.qa_files import _cli_path, _read, _require
from tests.isolated.final_vm_install import derive


def capacity_driver(release):
    """Bind the unchanged .59 polling probe to one issued server version."""
    driver = checked(HERE / "refresh_capacity.py",
                     "846036525466f806f7a2415946a73359ccadeaa463c9da9cecf57ff65a1ff0b6", 64 << 10)
    if release == 59:
        return driver
    _require(release in (60, 61), "Unknown portal polling trial")
    if release == 61:
        return (driver.replace(b"both .59 waves", b"both .61 waves")
                .replace(b"import refresh_release as spec", b"import ide_release as spec")
                .replace(b"choices=(59,)", b"choices=(61,)"))
    # Keep the exact historical guest source in .59. Only the version-specific
    # module and argument may change, never the polling or scoring rules.
    return (driver.replace(b"both .59 waves", b"both .60 waves")
            .replace(b"import refresh_release as spec", b"import field_release as spec")
            .replace(b"choices=(59,)", b"choices=(60,)"))


def latency_probe(path, release):
    raw = _read(ROOT / path, 64 << 10)
    if release >= 61:
        return raw
    # Remove the worker-comparison CLI added after .60 from archived
    # inventories. Both script revisions have an independent full-file pin.
    if sha256(raw).hexdigest() == "ea99c289e9e70410aa3b868ddc368ac090ab99ef4c6d966afe5d43cbe2acfaf5":
        s = [b""] + raw.splitlines(keepends=True)  # one-based ranges
        raw = b"".join(s[1:21] + s[24:26] + s[27:41] + s[42:52] + s[53:209] +
                       [b"        assert web.readiness_check.workers[0].worker_count == options.workers\n"] +
                       s[213:236] + s[237:242] + s[300:306] + s[307:309] + s[311:323] + s[246:254] + s[328:])
        raw = raw.replace(b"WORKER_COUNTS", b"(1, 2, 4)")
    _require(sha256(raw).hexdigest() == "08ccef47560a69995f0c6237adf029937bc0740494fae9a199e1c2afedc6e3b3",
             "Review archived portal latency probe")
    return raw


def final_inventory(media, release):
    """Stage the .61 installation plus the distributed recovery program and detached trial."""
    _require(release == 61, "Use --release 61 for final backup recovery")

    def reviewed_install():
        original = sha256()
        for name, blob in inventory(media, "install", release):
            original.update(f"{sha256(blob).hexdigest()}  {name}\n".encode("ascii"))
            yield name, blob
        _require(original.hexdigest() == input_pin(release, "install"), "Review original .61 inputs")

    yield from recovery_files(media, reviewed_install())


def recovery_files(media, entries):
    """Apply the same final-backup probe and exact distributed operator for both CPUs."""
    for name, blob in entries:
        if name == "tests/isolated/ide_vm_install.py":
            blob, guest = derive(blob, _read(HERE.parent / "check_mac_final_backup.py", 64 << 10))
            yield "tests/isolated/final_guest.py", guest
        if name == "fast_update_trial":
            anchor = b"-name 'ag-setup-*'"
            _require(blob.count(anchor) == 1, "Review guest cleanup check")
            blob = blob.replace(anchor, anchor + b" -o -name 'ag-final-*'")
        yield name, blob
    package = "Autograde-Continuity-R10.49.61"
    archive = checked(media / package / (package + ".zip"),
                      "a91350c6ccd6fc5ca72de8d48f5e936a31bb589f4e0065607acd62e9eea06363", 1 << 20)
    with ZipFile(BytesIO(archive)) as bundle:
        yield "media/Autograde-Continuity.pyz", bundle.read("Autograde-Continuity.pyz")


def inventory(media, mode, release=56):
    if release == 63:
        from lookup_verify import inventory63
        yield from inventory63(media, mode, inventory)
        return
    if release == 62:
        from receipt_verify import inventory62
        yield from inventory62(media, mode, inventory)
        return
    if mode == "final":
        yield from final_inventory(media, release)
        return
    prior, current = pair(release)
    capacity = mode in CLASS_SIZES
    if capacity:
        input_pin(release, mode)
    _require(mode in ("install", "update") or capacity, "Unexpected trial")
    with _regular(media / vm.ROOM / (vm.ROOM + ".zip")) as (source, size):
        _require(0 < size < 700 << 20 and file_digest(source, "sha256").hexdigest() == vm.FIELD_SHA,
                 "Use the reviewed .46 field archive")
        with ZipFile(source) as bundle:
            yield "arm64.zip", bundle.read(f"{vm.ROOM}/arm64/{vm.ROOM}-arm64.zip")
            yield "deps.zip", bundle.read(f"{vm.ROOM}/offline/google/ubuntu-arm64.zip")
    for spec in ((prior, current) if mode == "update" else (current,)):
        index = f"docs/testing/assets/compact{spec.VERSION[-2:]}/SHA256SUMS"
        yield index, checked(ROOT / index, spec.SUMS_PIN, 4096)
        folder = f"Autograde-Server-{spec.VERSION}"
        for edition in run.EDITION:
            name = f"{folder}-{edition}-ubuntu-arm64.zip"
            yield f"media/{folder}/{name}", checked(media / folder / name, spec.DELIVERIES[name], 160 << 20)
    if mode == "update":
        path = f"Autograde-Portal-Update-{current.VERSION}/{current.UPDATE}"
        yield f"media/{path}", checked(media / path, current.DELIVERIES[current.UPDATE], 24 << 20)
    yield from qa_sources(release, arm64=True, mode=mode)
    exercise = (ARM_EXERCISES[release] + ".py").encode("ascii")
    if capacity:
        driver = "tests/isolated/check_capacity_release.py"
        blob = _read(ROOT / driver, 64 << 10)
        if release >= 59:
            # The shared harness imports the student client immediately as a
            # library. Defer that single import until the sealed wheel is pinned.
            eager = b'if __name__ != "__main__":\n    set_up_modules()\n'
            _require(blob.count(eager) == 1, "Review the classroom import order")
            blob = blob.replace(eager, b"")
            yield "tests/isolated/refresh_capacity.py", capacity_driver(release)
            probe = "tests/isolated/check_portal_latency.py"
            yield probe, latency_probe(probe, release)
        yield driver, blob
        timer = "tests/isolated/portal_active_results.py"
        yield timer, _read(ROOT / timer, 64 << 10)
        exercise = b"refresh_capacity.py" if release >= 59 else b"check_capacity_release.py"
    script = checked(HERE / "accounts_trial", "5472db1d30c433621bdaa6ac656678d6d201475a0f000590d355d2bf1b3c9e1c", 16384)
    script = (script.replace(b"R10.49.55", current.VERSION.encode("ascii"))
              .replace(b"check_account_release.py", exercise))
    _require(script.count(b"@MODE@") == 1, "Check trial mode")
    if mode == "capacity40":
        # Preserve every sample in the 64 KB slot, including long queues.
        guard = b'    test "$(stat -c %s "$edition.json")" -lt 64000'
        _require(script.count(guard) == 1, "Review receipt limits")
        script = script.replace(guard, b'    python3.12 -ISB -m json.tool --compact "$edition.json" "$edition.tmp"\n'
                               b'    mv "$edition.tmp" "$edition.json"\n' + guard)
    options = (f"--release {release} --students {CLASS_SIZES[mode]}" if capacity else mode).encode("ascii")
    yield "fast_update_trial", script.replace(b"@MODE@", options)


def manifest(media, mode, tar=None, *, release=56):
    def add(name, blob):
        info = tarfile.TarInfo(name)
        info.size = len(blob)
        info.mode = 0o600
        tar.addfile(info, BytesIO(blob))

    listing = {}
    for path, blob in inventory(media, mode, release):
        _require(path not in listing, "Duplicate VM input")
        listing[path] = sha256(blob).hexdigest()
        if tar is not None:
            add(path, blob)
    data = "".join(f"{pin}  {path}\n" for path, pin in listing.items()).encode("ascii")
    _require(sha256(data).hexdigest() == input_pin(release, mode), f"Use the reviewed .{release} offline QA files")
    if tar is not None:
        add("SHA256SUMS", data)
    return data


def _image_identity(directory, name):
    st = os.stat(name, dir_fd=directory, follow_symlinks=False)
    _require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
             and st.st_dev == os.fstat(directory).st_dev, "Unexpected VM file or link")
    # The guest writes to a fixed-size clone. All other inputs must stay read-only.
    return st.st_dev, st.st_ino, st.st_size, None if name == "root.img" else st.st_mtime_ns


def report_cleanup(label, logical_bytes, free_before, free_after):
    # Other jobs and copy-on-write volumes can make this delta negative.
    print(f"{label} 정리 완료 · 파일 크기 {logical_bytes:,}바이트 · "
          f"디스크 여유 변화 {free_after - free_before:+,}바이트", flush=True)


def _release_clone(home, directory, staged):
    """Only the foreground process that staged the boot files may remove them."""
    names = (*run.ASSETS, "input.tar")
    run.x86_host.private(home)
    _require(os.path.samestat(os.fstat(directory), home.lstat())
             and staged == {name: _image_identity(directory, name) for name in names},
             "Staged VM files changed. Preserving the trial.")
    free_before = shutil.disk_usage(home).free
    for name in names:
        _require(_image_identity(directory, name) == staged[name], "Staged VM file changed")
        os.unlink(name, dir_fd=directory)
    report_cleanup("시험 복제본과 입력 TAR", sum(staged[name][2] for name in names),
                   free_before, shutil.disk_usage(home).free)


def _finish_trial(home, directory, staged, listing, media, mode, release):
    verify(home, mode, listing, False, release=release)
    # A long-running guest can outlive its input set. Re-hash the originals
    # without staging another TAR before retiring the only trial copy.
    _require(manifest(media, mode, release=release) == listing,
             "Original inputs changed. Preserving the trial.")
    verify(home, mode, listing, True, release=release)
    _release_clone(home, directory, staged)


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("mode", choices=("install", "update", "final", *CLASS_SIZES),
                        help="capacity runs 20 students twice. capacity40 runs 40 students twice.")
    parser.add_argument("work", type=_cli_path)
    parser.add_argument("home", type=_cli_path)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--release", choices=(*(n for n in ARM_EXERCISES if n >= 56), 62, 63), type=int, default=56)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--verify", action="store_true", help="Check existing reports against the original guest output")
    action.add_argument("--recover-reports", action="store_true",
                        help="Validate a finished guest and issue missing reports without booting it again")
    args = parser.parse_args()
    try:
        input_pin(args.release, args.mode)
    except ValueError:
        parser.error("Use .61 for final, .58 for capacity, .58 to .62 for capacity40 and update for .63.")
    home, media = args.home, args.media
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user")
    if not (media.is_dir() and media.resolve(strict=True) == media and home.parent.resolve(strict=True) == home.parent
            and not home.is_relative_to(media) and not home.is_relative_to(args.work)):
        parser.error("Keep private reports outside the media and base image")
    if args.verify or args.recover_reports:
        run.x86_host.private(home)
        listing = manifest(media, args.mode, release=args.release)
        verify(home, args.mode, listing, args.verify, release=args.release, recover=args.recover_reports)
    else:
        if sys.platform != "darwin":
            parser.error("Boot on Apple Silicon")
        run.x86_host.private(args.work)
        home.mkdir(mode=0o700)
        with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as tar:
            listing = manifest(media, args.mode, tar, release=args.release)
        with (home / "staged.sha256").open("xb") as out:
            out.write(listing)
        print(f"Booting {args.mode} pair, see {home}/guest.log", flush=True)
        directory = os.open(home, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            staged = {"input.tar": _image_identity(directory, "input.tar")}

            def remember():
                for name in run.ASSETS:
                    staged[name] = _image_identity(directory, name)

            run.boot_arm(args.work, home, on_staged=remember)
            _finish_trial(home, directory, staged, listing, media, args.mode, args.release)
        finally:
            os.close(directory)


if __name__ == "__main__":
    os.umask(0o077)
    main()
