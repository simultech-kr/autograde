"""Guest-only .62 new classroom. The outer ZIP has been staged and hashed by the host."""
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import ide_vm_install
from check_mac_field_release import account
from scripts.portal_update import receipt_install as release


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def inputs(media, work, number, edition, target):
    assert target == "ubuntu-arm64" and number == 62
    server = media / edition / "server"
    return SimpleNamespace(kits=server, release=number, edition=edition, page=None,
                           tool=server / "Autograde-Setup.pyz", sha256=release.SETUP_PIN,
                           operations=server / "Autograde-Operate.pyz", operations_sha256=release.OPERATIONS_PIN)


def trial(args, work):
    if not (sys.platform == "linux" and os.uname().machine == "aarch64"
            and os.getuid() == 1000 and Path("/dev/vdb").is_block_device()
            and Path("/dev/vdc").is_block_device() and os.listdir("/sys/class/net") == ["lo"]):
        raise RuntimeError("Use the isolated Ubuntu ARM64 guest")
    assert args.mode == "install"
    package = args.media / f"Autograde-Classroom-{release.VERSION}-{args.edition}-ubuntu-arm64.zip"
    directory = args.media / args.edition
    codes = []
    for action in ("--verify-only", "--install-grader", "--check"):
        check = subprocess.run([sys.executable, "-ISB", "check.py", action, "--json"], cwd=directory,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=900, check=True)
        reply = json.loads(check.stdout)
        assert reply["ok"] is True and reply["production_approved"] is False
        assert reply["target"] == "ubuntu-arm64" and reply["release"] == release.VERSION
        assert reply["edition"] == args.edition and reply["runner_image"] == account.install.grader_for("ubuntu-arm64")
        codes.append(reply["code"])
    assert codes == ["verified", "installed" if args.edition == "standard" else "ready", "ready"]
    with patch.object(account, "inputs", inputs):
        row = ide_vm_install.run(args, work)
    assert row["release"] == release.VERSION
    row["classroom"] = dict(sha256=digest(package), grader_sha256=digest(
        directory / "grader/Autograde-Python-Grader-linux-arm64.pyz"), grader_checks=codes)
    return row


if __name__ == "__main__":
    with patch.multiple(account, trial=trial, current=release, __doc__=__doc__):
        raise SystemExit(account.main())
