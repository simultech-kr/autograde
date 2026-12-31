"""Build the separate reproducible, standard-library .62 synthetic diagnostics tool."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))

from scripts.build_compact_portal import archive
from scripts.institution_receiving import receive
from scripts.qa_files import _read, _cli_path
from scripts.receipt_source.institution import STATION_TOOLS
from scripts.station62 import HINTS

NAME = "Autograde-Diagnose-R10.49.62.pyz"


def bundle():
    probe = _read(HERE / "web_trial_probe.py", 16 << 10).decode()
    main = (f"from scripts.station_diagnose import main\n"
            f"raise SystemExit(main({dict(sorted(STATION_TOOLS.items()))!r}, "
            f"{dict(sorted(HINTS.items()))!r}, {probe!r}))\n")
    files = {"scripts/__init__.py": b"", "scripts/delivery_signature/__init__.py": b"",
             "__main__.py": main.encode()}
    for stem in ("delivery_signature/verify", "qa_files", "station_one_entry", "station_diagnose", "web_trial_report"):
        files[f"scripts/{stem}.py"] = _read(HERE / f"{stem}.py", 64 << 10)
    return archive(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=_cli_path, required=True, help="Existing directory")
    parser.add_argument("--check", action="store_true", help="Compare only, never write")
    args = parser.parse_args()
    dest, data = args.output / NAME, bundle()
    if not args.check:
        receive._write(dest, data)
    if _read(dest, 1 << 20) != data:
        raise SystemExit("diagnostic archive does not match the source")
    print(json.dumps(dict(file=NAME, sha256=sha256(data).hexdigest(), size=len(data), production_approved=False)))


if __name__ == "__main__":
    main()
