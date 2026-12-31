"""Reproduce a failed .54 rehearsal in an offline QA guest. Never issue a pass receipt."""
from argparse import ArgumentParser
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run


def main():
    if not (__debug__ and sys.platform == "darwin" and sys.flags.isolated and sys.flags.no_site
            and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.getuid() == os.geteuid() != 0):
        raise SystemExit("Use python3.12 -ISB as a regular user on Apple Silicon")
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    for key in ("media", "node", "work", "home"):
        parser.add_argument("--" + key, type=run._cli_path, required=True)
    args = parser.parse_args()
    source = run._read(HERE / "diagnostic.sh", 16384)
    expected = "93670ef3987547d06811a8198d1bc419c66abe64bf68a7f2c84488977a9e90a2"
    pins = run.input_pins(args.media, expected, "amd64", ("standard",), source)
    run.stage(args.home, args.media, pins, source)
    run.boot_x86(args.work, args.home, args.node)
    lines = run._read(args.home / "guest.log", 256 << 10).decode().splitlines()
    run._require("DIAGNOSTIC END" in lines and "[VM] trial result 0" in lines
                 and lines[-1].endswith("reboot: Power down"), "Incomplete diagnostic guest")
    print("Diagnostic run finished. Review the filtered DIAG events. Never counts as a release check.")


if __name__ == "__main__":
    os.umask(0o077)
    main()
