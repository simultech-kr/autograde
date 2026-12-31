"""Offline x86-64 Ubuntu 24.04 VM on an ARM64 local Docker engine for .54 trial QA."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from prepare_installed_ubuntu50 import BASE, Engine, LABEL, NODE, read, require
import check_fit_release as fit
import x86_inputs as inputs

PACKAGES = {
    "arm64": "qemu-system-x86 seabios e2fsprogs util-linux python3-minimal",
    "amd64": ("linux-image-virtual initramfs-tools cpio zstd docker.io iproute2 "
              "git python3.12-venv nginx openssl ca-certificates unzip libatomic1"),
}
APT = """set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
test "$(dpkg --print-architecture)" = "$1"
shift
apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=30 -o APT::Update::Error-Mode=any update -qq
apt-get install -qq --no-install-recommends -y "$@"
apt-get clean
rm -rf /var/lib/apt/lists/*
test "$(id -u ubuntu)" = 1000
if [ "$(dpkg --print-architecture)" = amd64 ]; then
    test -s /boot/vmlinuz-*-generic && test -s /boot/initrd.img-*-generic
    docker --version
    python3.12 --version
else
    qemu-system-x86_64 --version
    test -f /usr/share/seabios/bios-256k.bin
fi
"""


def provision(work, token, arch):
    engine = Engine(token, arch)
    with engine.container(BASE, "bash", "-c", APT, "prepare", arch, *PACKAGES[arch].split(), online=True) as item:
        with (work / f"{arch}.log").open("xb") as log:
            subprocess.run([*engine.command, "start", "-a", item], env=engine.env, timeout=900,
                           check=True, stdout=log, stderr=subprocess.STDOUT)
        image = engine.commit(item)
        (work / arch).write_text(image)
        print(f"{arch} provisioned", flush=True)


def setup(work):
    require(work.parent.resolve(strict=True) == work.parent, "Use a physical working directory.")
    work.mkdir(mode=0o700)
    token = secrets.token_hex(16)
    (work / "token").write_text(token)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(provision, work, token, arch) for arch in PACKAGES]
        for job in jobs:
            job.result()


def cleanup(work):
    token = stamp(work)
    for arch in PACKAGES:
        mark = work / arch
        if mark.exists():
            Engine(token, arch).clean([read(mark, 80).decode("ascii")])
            mark.unlink()


def private(work):
    require(work.is_absolute() and work.is_dir() and work.resolve(strict=True) == work and
            work.stat().st_uid == os.getuid() and work.stat().st_mode & 0o077 == 0,
            "Use a private absolute working directory.")


def stamp(work):
    private(work)
    return read(work / "token", 32).decode("ascii")


def image(work, engine):
    arch = engine.platform.split("/")[1]
    item = read(work / arch, 80).decode("ascii")
    engine.inspect("image", item)
    return item


def vm_cmd(engine, runner):
    return ["create", "--platform", "linux/arm64", "--pull=never", "--network=none",
            "--security-opt=no-new-privileges", "--label", f"{LABEL}={engine.token}",
            "--memory=6400m", "--pids-limit=256", "-i", runner, "bash", "/assemble"]


@contextmanager
def machine(host, runner):
    item = host.docker(*vm_cmd(host, runner))
    try:
        desc = host.inspect("container", item)
        config = desc["HostConfig"]
        require(desc["Image"] == runner and not desc["Mounts"] and not config["Privileged"]
                and not config["Devices"] and config["NetworkMode"] == "none",
                "Unexpected guest host configuration")
        yield item
    finally:
        host.inspect("container", item)
        host.docker("container", "rm", "-f", item)


def stream(guest, rootfs, host, item, log):
    # Export the root filesystem directly. No host disk, live daemon or socket in the VM.
    with subprocess.Popen([*guest.command, "export", rootfs], env=guest.env,
                          stdout=subprocess.PIPE) as source:
        try:
            running = subprocess.run([*host.command, "start", "-ai", item], env=host.env,
                                     stdin=source.stdout, stdout=log, stderr=subprocess.STDOUT, timeout=10800)
        finally:
            source.stdout.close()
        require(source.wait(timeout=60) == 0, "Export failed.")
        state = host.inspect("container", item)["State"]
        require(running.returncode == 0 and state["Status"] == "exited" and state["ExitCode"] == 0,
                "QEMU stopped unexpectedly. Inspect guest.log.")


def system(work, home, inputs):
    token = stamp(work)
    guest, host = Engine(token, "amd64"), Engine(token, "arm64")
    with guest.container(image(work, guest), "/bin/true") as source, machine(host, image(work, host)) as item:
        guest.docker("start", "-a", source)
        for p in inputs:
            host.docker("cp", str(p), f"{item}:/{p.name}")
        with (home / "guest.log").open("xb") as log:
            stream(guest, source, host, item, log)
        host.docker("cp", f"{item}:/home/ubuntu/machine/report.raw", str(home / "report.raw"))


def init_script():
    source = (HERE / "ag-init").read_bytes()
    require(source.count(b"modprobe rtc-pl031 || :") == 1, "Review the guest clock bootstrap")
    return source.replace(b"modprobe rtc-pl031 || :", b"test -s /sys/class/rtc/rtc0/since_epoch || :")


def stage(work, home, media, node, edition):
    import tarfile
    from fast_update import GUEST
    require(home.parent.resolve(strict=True) == home.parent and not home.is_relative_to(media),
            "Use a new, physical report folder outside source media.")
    home.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        data = Path(tmp)
        files = {"ag-init": init_script(),
                 "assemble": (HERE / "x86_assemble").read_bytes(),
                 "ag-trial": GUEST.encode()}
        files["node.tgz"] = read(node, 96 << 20)
        require(sha256(files["node.tgz"]).hexdigest() == NODE["amd64"], "Use Node 26.15.1 Linux x64.")
        for key, raw in files.items():
            (data / key).write_bytes(raw)
        receipt = inputs.build(media, data / "input.tar", edition)
        with tarfile.open(data / "input.tar") as t:
            (home / "staged.sha256").write_bytes(t.extractfile("SHA256SUMS").read())
        (home / "input.json").write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
        print("Prepared verified input disk", flush=True)
        system(work, home, [data / k for k in (*files, "input.tar")])


SMOKE = b"""#!/bin/bash
set -euo pipefail
test "$(id -u)" = 1000
test "$(uname -m)" = x86_64
test "$(ls /sys/class/net)" = lo
test -b /dev/vdb && test -b /dev/vdc
test -z "$(docker container ls -aq)"
test "$(node -p 'process.arch')" = x64
python3.12 --version
node --version
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
echo 'TCG x86_64 smoke passed'
"""


def smoke(work, home, node):
    require(home.parent.resolve(strict=True) == home.parent, "Use a physical report directory.")
    home.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        data = Path(tmp)
        runtimes = read(node, 96 << 20)
        require(sha256(runtimes).hexdigest() == NODE["amd64"], "Use Node 26.15.1 Linux x64.")
        files = {"ag-init": init_script(), "assemble": (HERE / "x86_assemble").read_bytes(),
                 "ag-trial": SMOKE, "node.tgz": runtimes, "input.tar": bytes(4096)}
        for key, raw in files.items():
            (data / key).write_bytes(raw)
        system(work, home, [data / k for k in files])
        log = (home / "guest.log").read_text(errors="replace")
        require(all(token in log for token in ("linux/amd64", "TCG x86_64 smoke passed",
                                               "[VM] trial result 0", "[VM] complete")), "Smoke check failed.")


def check_inputs(header, staged):
    release, target = fit.release, inputs.TARGET
    editions = header["default_editions"]
    require(editions in ([e] for e in inputs.EDITIONS) or editions == list(inputs.EDITIONS),
            "Unexpected trial editions")
    pins = fit.base._sums(staged)
    kits = fit._catalog()
    expected, locked = {}, {
        "Autograde-Setup.pyz": release.SETUP_PIN, "Autograde-Operate.pyz": release.OPERATIONS_PIN,
        "docs/testing/assets/compact54/SHA256SUMS": release.SUMS_PIN,
        "kits/SHA256SUMS": release.SUMS_PIN, "kits/START.html": kits["START.html"],
        "amd64.zip": inputs.FIELD_ARCHIVE, "deps.zip": inputs.FIELD_DEPS,
        "tests/isolated/check_menu_fit_assets.py": fit.VM_CHECKER_SHA,
    }
    for ed in inputs.EDITIONS:
        name = f"Autograde-Compact-{ed}-{target}.zip"
        locked[f"kits/{name}"] = kits[name]
        expected[ed] = dict(target=target, release=release.VERSION, kit_sha256=kits[name],
                            server_sha256=release.ARCHIVES[ed], operations_sha256=release.OPERATIONS_PIN,
                            tool_sha256=release.SETUP_PIN, wheel_sha256=release.WHEEL)
    files = {f"{folder}/{name}.py" for folder, names in inputs.QA.items() for name in names}
    require(pins.keys() == files | locked.keys() | {"setup.sha256", "operations.sha256", "fast_update_trial"}
            and all(pins[name] == value for name, value in locked.items()), "Trial payload differs")
    fit.base._exact(header, dict(release=release.VERSION, target=target, default_editions=editions,
                               expected=expected, files=len(pins) + 1, production_approved=False,
                               grader_sha256=inputs.GRADER, input_sha256=fit.base._digest,
                               staged_sha256=sha256(staged).hexdigest()), "trial media")
    return editions, pins


def receipts(home):
    """Refuse incomplete trials, mixed CPUs, stale releases and extra report fields."""
    private(home)
    header = fit._object(fit.base._read(home / "input.json"))
    staged = fit.base._read(home / "staged.sha256")
    editions, pins = check_inputs(header, staged)
    transcript = fit.base._read(home / "guest.log")
    fit._vm(staged, transcript)
    lines = transcript.decode("utf-8").splitlines()
    require(any(s.startswith("QEMU emulator version ") for s in lines)
            and any(re.fullmatch(r"Linux \S+-generic x86_64", s) for s in lines)
            and any(s.startswith("Docker version ") for s in lines)
            and [s for s in lines if s.endswith(": OK")] == [f"{name}: OK" for name in pins]
            and lines[-1].endswith("reboot: Power down"), "Incomplete x86-64 guest boot or shutdown")
    disk = read(home / "report.raw", 4 << 20)
    require(len(disk) == 4 << 20 and re.fullmatch(rb"\d{10}\n", disk[:11]), "Bad result disk")
    events = []
    results = {}
    last = 11
    for i, edition in enumerate(editions, start=1):
        offset = i << 20
        raw = disk[offset:offset + 64000].rstrip(b"\0")
        require(0 < len(raw) < 64000 and not any(disk[last:offset]), "Unexpected result layout")
        last = offset + len(raw)
        data = fit._object(raw)
        fit.linux_install(data, edition, inputs.TARGET, tcg=True)
        checksum = sha256(raw).hexdigest()
        events.extend([f"START {edition}", f"{checksum}  {edition}.json"])
        results[edition] = dict(sha256=checksum, trial=data)
    require(not any(disk[last:]), "Unexpected results on disk")
    events.extend(["FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"])
    require(events == [line for line in lines if line.startswith(("START ", "[VM] trial result "))
                       or line in events or line.endswith(".json")]
            and "\n[VM] trial result 0\n0\n[VM] complete\n" in "\n".join(lines),
            "Check guest results, hashes and cleanup")
    return dict(release=fit.release.VERSION, target=inputs.TARGET, emulated=True, native_hardware=False,
                synthetic=True, external_google_account_tested=False, production_approved=False,
                browser_tested=False, trials=results, input_sha256=header["input_sha256"],
                staged_sha256=header["staged_sha256"], guest_log_sha256=sha256(transcript).hexdigest())


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_subparsers(required=True, dest="mode")
    for action in ("prepare", "smoke", "run", "verify", "clean"):
        item = modes.add_parser(action, allow_abbrev=False)
        if action != "verify":
            item.add_argument("--work", type=fit._cli_path, required=True)
        if action in ("smoke", "run"):
            item.add_argument("--node", type=fit._cli_path, required=True)
        if action in ("smoke", "run", "verify"):
            item.add_argument("--output", type=fit._cli_path, required=True)
        if action == "run":
            item.add_argument("--media", type=fit._cli_path, required=True)
            item.add_argument("--edition", choices=inputs.EDITIONS)
    args = parser.parse_args(argv)
    if os.geteuid() == 0 or os.geteuid() != os.getuid() or not (
            sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        parser.error("Run as a regular user with python3.12 -ISB.")
    try:
        if args.mode == "prepare":
            setup(args.work)
        elif args.mode == "clean":
            cleanup(args.work)
        elif args.mode == "smoke":
            smoke(args.work, args.output, args.node)
        else:
            if args.mode == "run":
                stage(args.work, args.output, args.media, args.node, args.edition)
            print(json.dumps(receipts(args.output), sort_keys=True, indent=2))
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
        parser.error(f"{args.mode} failed ({type(exc).__name__}). Review private QA logs.")
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())

