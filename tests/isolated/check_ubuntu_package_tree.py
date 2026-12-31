"""Observe real AMD64 package trees under Ubuntu 24.04, using synthetic installation state.

Run with Python 3.12 -ISB --media MEDIA --node NODE_26_15_1_LINUX_X64_TAR_GZ.
Only the empty OS fixture uses the network. Each offline build runs once in
a separate unprivileged container, without mounting or committing its files.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import signal
import sys
import tarfile
from tempfile import TemporaryDirectory, TemporaryFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from prepare_installed_ubuntu50 import APT, BASE, Engine, NODE
from scripts import build_installed_pack as pack, build_offline_order as order
from scripts.delivery_signature.verify import _regular, _require, _unique
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read

ARCH = "amd64"
TARGET = "ubuntu-" + ARCH
CLI = "18c6cb2684bdcb311b3834559c2c38cc5f3cea5c7314b524012b3486de14af74"
OBSERVER = HERE / "classroom_vm/observe_packages.py"
SETUP = r"""
umask 077
test "$(id -u)" = 1000
test "$(wc -l < /proc/net/route)" = 1
test "$(dpkg --print-architecture)" = amd64
grep -qx 'VERSION_ID="24.04"' /etc/os-release
mkdir inputs
cd inputs
tar --no-same-owner --no-same-permissions -xf -
sha256sum --quiet -c INPUTS
tar --no-same-owner -xzf node.tgz
export PATH="$PWD/node-v26.15.1-linux-x64/bin:$PATH"
test "$(node --version)" = v26.15.1
exec /usr/bin/python3.12 -ISB trial.py "$1"
"""
TRIAL = r"""
import json, os, runpy, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

base = Path.cwd()
edition = sys.argv[1]
assert os.getuid() == os.geteuid() == 1000 and sys.version_info[:2] == (3, 12)
assert os.uname().machine == "x86_64" and not Path("/var/run/docker.sock").exists()
sys.path.insert(0, str(base))
from observe_packages import observe

args = SimpleNamespace(action="build-check", kit=base / "Portal-Offline.pyz", prepared=base / "prepared")
meta = {}
with TemporaryDirectory(prefix="ag-package-") as tmp:
    scratch = Path(tmp).resolve(strict=True)
    # Use the original kit's build-check implementation, observing its live
    # tree before the public command would discard the temporary directory.
    result = runpy.run_path(str(args.kit))["operate"](args, scratch, meta)
    assert result["status"] == "built" and (meta["edition"], meta["target"]) == (edition, "ubuntu-amd64")
    root = scratch / "trial"
    profile = json.loads((root / "deployment.json").read_bytes())
    manifest = json.loads((root / "source/.autograde-source-manifest.json").read_bytes())
    assert profile["install_dir"] == str(root) and not (root / "installation.json").exists()
    deploy = sys.modules["deploy"]  # The verified copy loaded by the build-check trial.
    assert Path(deploy.__file__).is_relative_to(scratch / "source/scripts/deploy")
    deploy.write_json(root / "installation.json", dict(status="installed", source_manifest=manifest,
                      release_id=deploy.release_id(profile, manifest), web_runtime_sha256=result["web_sha256"]))
    observation = observe(root, base / "Installed-Pack.pyz", edition, "ubuntu-amd64")
assert not scratch.exists()
raw = json.dumps(observation, sort_keys=True)
assert all(str(p) not in raw for p in (base, scratch))
print(raw)
"""


def amd64_observer():
    # Keep the ARM guest input frozen. The x86 interpreter on Apple Silicon
    # creates an empty translation cache even when the only statement is pass.
    original = _read(OBSERVER, 128 << 10)
    anchor = b"        assert not os.listdir(scratch)"
    comparison = b"""        def contents(folder):
            entries = []
            for path in Path(folder).rglob("*"):
                assert not path.is_symlink() and path.is_dir() and path.stat().st_uid == os.getuid()
                entries.append(path.relative_to(folder).as_posix())
            return sorted(entries)
        with tempfile.TemporaryDirectory() as control:
            baseline = subprocess.run(["/usr/bin/python3.12", "-ISB", "-c", "pass"], cwd=control,
                                      env=dict(HOME=control, TMPDIR=control, PATH="/usr/bin:/bin", LANG="C.UTF-8"),
                                      stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=20)
            assert not baseline.stdout and not baseline.stderr
            expected = contents(control)
            assert expected in ([], [".cache", ".cache/rosetta"])
            assert contents(scratch) == expected"""
    _require(original.count(anchor) == 1, "Different probe.")
    observer = original.replace(anchor, comparison)
    compile(observer, "observe_packages.py", "exec")
    return observer


def _stream(stream, media, node, edition, profile, cli, observer):
    """Stream only authenticated installer members, a pinned runtime and the QA tools."""
    source = media / order.intake.PORTAL / order.intake.server(edition)
    raw = _read(source, 16 << 20)
    _require(sha256(raw).hexdigest() == profile["installer_sha256"] == order.original.INSTALLERS[edition, 2],
             "Unexpected portal installer.")
    files = verified_server(BytesIO(raw), edition, order.original.intake.SERVER_PINS[edition])
    _require(sha256(files["SHA256SUMS"]).hexdigest() == profile["sums_sha256"], "Unexpected source inventory.")
    with TemporaryDirectory(prefix="ag-ubuntu-kit-") as tmp, tarfile.open(fileobj=stream, mode="w") as archive:
        kit = Path(tmp).resolve(strict=True) / "Portal-Offline.pyz"
        result = order.build_portal_offline.build(media, edition, TARGET, kit)
        _require(result.items() <= profile.items(), "Different offline package profile.")
        pins = []

        def add(name, source, size, digest):
            item = tarfile.TarInfo(name)
            item.size, item.mode = size, 0o600
            archive.addfile(item, source)
            pins.append(f"{digest}  {name}\n")

        for path, name, pin, limit in ((node, "node.tgz", NODE[ARCH], 80 << 20),
                                       (kit, kit.name, profile["sha256"], 128 << 20)):
            with _regular(path) as (source, size):
                _require(0 < size <= limit and file_digest(source, "sha256").hexdigest() == pin,
                         "Unexpected Node or offline kit.")
                source.seek(0)
                add(name, source, size, pin)
        for name, body in {pack.COMMAND: cli, "observe_packages.py": observer, "trial.py": TRIAL.encode(),
                           **{"prepared/" + name: body for name, body in files.items()}}.items():
            add(name, BytesIO(body), len(body), sha256(body).hexdigest())
        sums = "".join(pins).encode()
        item = tarfile.TarInfo("INPUTS")
        item.size, item.mode = len(sums), 0o600
        archive.addfile(item, BytesIO(sums))
    stream.seek(0)


def check(media, node):
    profiles = order.profiles()
    cli = _read(media / pack.FOLDER / pack.COMMAND, 512 << 10)
    observer = amd64_observer()
    _require(sha256(cli).hexdigest() == CLI, "Unexpected Installed-Pack command.")
    engine = Engine(secrets.token_hex(16), ARCH)
    _require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                           "{{.Os}}/{{.Architecture}}", BASE) == engine.platform, "Missing pinned Ubuntu base.")
    images, observations = [], {}
    try:
        packages = APT.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
        with engine.container(BASE, "bash", "-ec", packages, online=True) as apt:
            engine.docker("start", "-a", apt)
            images.append(engine.commit(apt))
        for edition in ("standard", "google"):
            with TemporaryFile() as stream:
                _stream(stream, media, node, edition, profiles[edition + "-" + TARGET], cli, observer)
                with engine.container(images[0], "bash", "-ec", SETUP, "trial", edition) as guest:
                    raw = engine.docker("start", "-ai", guest, stdin=stream)
                    report = json.loads(raw, object_pairs_hook=_unique)
                    _require(isinstance(report, dict) and re.fullmatch("[0-9a-f]{64}", report["cdx_sha256"])
                             and report["pip"], "Incomplete package observation.")
                    observations[edition] = report
    finally:
        engine.clean(images)
    return dict(passed=True, release=order.intake.RELEASE, target=TARGET, arch=ARCH, ubuntu="24.04",
                node_sha256=NODE[ARCH], cli_sha256=CLI, observer_sha256=sha256(observer).hexdigest(),
                observations=observations, real_packages=True, simulated_installation_state=True,
                web_builds=2, scratch_matches_empty_python=True, os_setup_network=True, build_network=False, host_mounts=False, nonroot=True,
                live_installations=0, service_started=False, physical_server=False, production_approved=False,
                containers_removed=True, temporary_image_removed=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("media", "node"):
        parser.add_argument("--" + flag, type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -ISB as a regular user.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(args.media, args.node), sort_keys=True, indent=2))
