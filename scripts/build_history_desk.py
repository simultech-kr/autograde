"""Assemble one offline operations-release desk for an institution, excluding order files."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_history_delivery as supplier, build_history_inspect as helpkit, build_history_site as site
from scripts.portal_desk.profile import bind, ERROR
from scripts.qa_files import _cli_path, _require

VERSION = supplier.kit.LABEL
PREVIOUS = supplier.kit.release.COMMITS[1][:12]
KITS = {
    "intake": (supplier.FOLDER, "fef27aacf03c92a1386bd97695bf2c7eb3d818c4f9445891ea28c54f2115f4e6",
               ("delivery.json", supplier.TOOL)),
    "site": (site.FOLDER, "9563687f35129048623a1f40fc3edb65648613bed4782329e60684440a697151",
             (site.COMMAND, "START.html")),
    "help": (helpkit.FOLDER, "1f453b3df0e41e119031275e12ac09f802f367535757f8bc0616d0ec742d1d6c",
             (helpkit.COMMAND, "START-HERE.md")),
}
MANIFESTS = helpkit.manifests()
_require(MANIFESTS[VERSION] == site.MANIFESTS and PREVIOUS == helpkit.PREVIOUS, ERROR)
desk = bind(before=PREVIOUS, after=VERSION, manifests=MANIFESTS, counts=supplier.intake.COUNTS,
            packages=KITS, site_page="2d430f52cb9f18fec8866dd7c36bc5a051f9d251637da6ad2f73a53b3ccc36d4")
FOLDER, files, verify = desk.FOLDER, desk.files, desk.verify


def build(media, folder, *, check=False):
    """Match the two server ZIPs, updater and all recipient tools before publishing."""
    # Do not call bundle(): it is allowed to create a missing archive.
    result = supplier.publish(media, media / supplier.FOLDER, verify=True)
    _require(result["ok"] and result["release"] == VERSION
             and result["manifest_sha256"] == supplier.CATALOG
             and result["sha256sums"] == supplier.SUMS and not result["orders_created"], ERROR)
    site.build(media / site.FOLDER, check=True)
    helpkit.build(media / helpkit.FOLDER, check=True)
    return dict(desk.build(media, folder, check=check), reviewed_installers=2,
                catalog_sha256=result["manifest_sha256"], orders_created=0)



if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        result = build(args.media, args.output, check=args.check)
    except (OSError, ValueError, RuntimeError, KeyError):
        cli.error(ERROR)
    print(json.dumps(result, sort_keys=True, indent=2))
