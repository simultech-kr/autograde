"""Provision blank Ubuntu images. No classroom files are read and no VM is booted."""
from argparse import ArgumentParser
from pathlib import Path
import os
import subprocess
import sys


VM = Path(__file__).resolve().parents[1]


def prepare_arm(work, node):
    # Work on a fresh copy. The original assembly script remains unchanged for legacy trials.
    subprocess.run([sys.executable, "-ISB", VM / "fast_update.py", "prepare", work], check=True)
    assembly = work / "classroom_vm/assemble"
    source = assembly.read_bytes()
    if source.count(b"truncate -s 10G root.img") != 1:
        raise ValueError("Review ARM64 disk size")
    assembly.write_bytes(source.replace(b"truncate -s 10G root.img", b"truncate -s 16G root.img"))
    # The existing builder checks the exact Node archive pin before provisioning.
    cmd = ["/bin/bash", work / "classroom_vm/prepare.sh", node, work]
    boot = Path(subprocess.check_output(cmd, text=True).strip())
    if boot.parent != work or not (boot / "boot").is_file():
        raise ValueError("Review private VM directory")
    with (work / "path").open("x", encoding="utf-8") as stream:
        print(boot, file=stream)
    print(boot)


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("cpu", choices=("arm64", "amd64"))
    parser.add_argument("work", type=Path)
    parser.add_argument("--node", type=Path, help="Node 26.15.1 Linux ARM64 .tar.gz for the ARM64 builder")
    args = parser.parse_args(argv)
    if not (__debug__ and sys.platform == "darwin" and sys.version_info[:2] == (3, 12)
            and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB on Apple Silicon as a regular user")
    work = args.work.absolute()
    if os.path.lexists(work) or work.parent.resolve(strict=True) != work.parent:
        parser.error("Use a new path inside a physical QA directory")
    if args.cpu == "amd64":
        if args.node:
            parser.error("Specify x64 Node at run time only")
        subprocess.run([sys.executable, "-ISB", VM / "x86_host.py", "prepare", "--work", work], check=True)
    else:
        if not args.node or args.node.is_symlink() or not args.node.is_file():
            parser.error("Provide an ARM64 Linux Node archive with --node")
        prepare_arm(work, args.node.absolute())


if __name__ == "__main__":
    os.umask(0o077)
    main()
