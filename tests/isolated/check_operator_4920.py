"""Exercise the actual operator ZIP in fresh folders without network, Docker or service actions."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

SETUP = "209bea5282dab99d622ec36b3d057ddc108dfcf7780b99c81a05a30d5ed27e9d"
SERVER = "32b1256b8437acbdf025f48c4011188704e25a15daabc138679a70fa48f4a748"
KIT = "Autograde-Institution-Python"
HOSTS = {("Darwin", "arm64"): "macos-arm64", ("Linux", "x86_64"): "ubuntu-amd64"}


def command(folder, tool, *args, refuse=False):
    proc = subprocess.run([sys.executable, "-ISB", tool, *args], cwd=folder, capture_output=True,
                          timeout=90, text=True)
    if refuse:
        assert proc.returncode and "error:" in proc.stderr, proc.stderr
    else:
        assert proc.returncode == 0, proc.stderr or proc.stdout
    return proc.stdout


def check_folder(folder):
    for row in (folder / "SHA256SUMS").read_text().splitlines():
        expected, name = row.split("  ", 1)
        assert sha256((folder / name).read_bytes()).hexdigest() == expected


def confirm(raw, offline, edition, target, home):
    with ZipFile(BytesIO(raw)) as package:
        package.extractall(home)
    check_folder(home)
    internal = home / "Autograde-Python-Institution-R10.49.20.zip"
    assert sha256(internal.read_bytes()).hexdigest() == SERVER
    server = home / "server"
    selection = ("--edition", edition, "--target", target, "--offline")
    bundle = home / "offline" / edition / (target + ".zip")
    command(home, "setup.py", "--prepare", *selection, refuse=True)
    assert not server.exists()
    bundle.parent.mkdir(parents=True)
    shutil.copyfile(offline / edition / bundle.name, bundle)
    for action in ("--verify-only", "--prepare"):
        command(home, "setup.py", action, *selection)
    check_folder(server)
    guide = (server / "INSTALL.md").read_bytes()
    assert f"\nedition={edition}\n".encode() in guide and b"learner-save-r10.49.19-r10.49.20" in guide
    assert f"--target {target} --offline".encode() in guide and b"tar -xzf" not in guide
    command(home, "setup.py", "--prepare", *selection, refuse=True)
    assert (server / "INSTALL.md").read_bytes() == guide
    for os_id in HOSTS.values():
        original = offline / edition / (os_id + ".zip")
        proof = json.loads(command(server, "prepare_offline_classroom.py", "verify", "--release", edition,
                                   "--bundle", original))
        assert proof["target"] == os_id and proof["release"] == "R10.49.20-" + edition
        assert proof["dependency_baseline"] == "R10.49.18-" + edition
        with ZipFile(server / "inventory" / edition / original.name) as inv:
            assert inv.testzip() is None
            notices = [name for name in inv.namelist() if name.startswith("notices/")]
            assert len(notices) == 2 and all(sha256(inv.read(n)).hexdigest() == Path(n).stem for n in notices)
            supplement = json.loads(inv.read("report.json"))
            assert supplement["release"] == proof["release"] and supplement["target"] == os_id
            assert supplement["full_sbom"] is False and supplement["production_approved"] is False
    command(home, "Autograde-Ubuntu.pyz", "--verify-only", "--edition", edition)
    command(server / edition, "Web-Class.pyz", "--verify-only")
    receipt = json.loads(command(home, "Feedback-Check.pyz", "--edition", edition, "--root", server, "--verify-only"))
    assert receipt["passed"] is True and receipt["mode"] != "run"
    wrong = "google" if edition == "standard" else "standard"
    command(home, "setup.py", "--stage-install", "--edition", wrong, "--target", target, refuse=True)
    assert not (server / "installation").exists()
    command(home, "setup.py", "--stage-install", *selection)
    kit = server / "installation" / KIT
    manifest = json.loads((kit / "source/.autograde-source-manifest.json").read_bytes())
    assert all(sha256((kit / "source" / name).read_bytes()).hexdigest() == pin for name, pin in manifest.items())
    assert b"_LEARNER_SAVE" in (kit / "source/src/autograde/python_lab_browser.py").read_bytes()
    command(home, "setup.py", "--stage-install", *selection, refuse=True)
    assert (kit / "START-HERE.md").is_file()
    return dict(edition=edition, staged_host=target, manifest_files=len(manifest), offline_verified=list(HOSTS.values()),
                tool_checks=["ubuntu", "web", "feedback"], wrong_edition_denied=True, overwrite_denied=True)


def check(archive, offline):
    target = HOSTS[platform.system(), platform.machine()]
    raw = archive.read_bytes()
    assert sha256(raw).hexdigest() == SETUP
    results = []
    for edition in ("standard", "google"):
        with TemporaryDirectory(prefix="operator 4920 ") as tmp:
            results.append(confirm(raw, offline, edition, target, Path(tmp).resolve()))
    print(json.dumps(dict(setup_sha256=SETUP, internal_sha256=SERVER, results=results, passed=True,
                          production_approved=False, services_started=False), indent=2))


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12 with assertions enabled.")
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--offline", required=True, type=Path)
    args = parser.parse_args()
    check(args.archive.absolute(), args.offline.resolve(strict=True))
