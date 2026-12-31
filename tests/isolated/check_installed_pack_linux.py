"""Exercise the packaged command in two existing Ubuntu 24.04 userlands.

The only payload sent to either nonroot container is the verified PYZ over
stdin. No application installation, external network or host volume is used.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_portal_health_linux import IMAGES, docker
from scripts import build_installed_pack as kit
from scripts.installed_pack import sources
from scripts.qa_files import _cli_path, _read

PROBE = r"""
import hashlib, os, pathlib, subprocess, sys

assert sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() == 10001
assert not pathlib.Path("/proc/net/route").read_text().splitlines()[1:]
release = pathlib.Path("/etc/os-release").read_text().splitlines()
assert "ID=ubuntu" in release and 'VERSION_ID="24.04"' in release
cpu = os.uname().machine
assert cpu == {"amd64": "x86_64", "arm64": "aarch64"}[sys.argv[1]]
os.umask(0o077)
app = pathlib.Path("/tmp/Installed-Pack.pyz")
app.write_bytes(sys.stdin.buffer.read())
print(cpu, ".".join(map(str, sys.version_info[:3])), hashlib.sha256(app.read_bytes()).hexdigest())


def run(*args):
    return subprocess.run([sys.executable, "-ISB", *args], stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=15)


missing = []
for module in ("json", "zipfile", "tarfile", "html.parser", "http.client"):
    result = run("-c", "import " + module)
    if result.returncode:
        assert result.returncode == 1 and b"ModuleNotFoundError" in result.stderr
        missing.append(module)
help_text = run(app, "--help")
if missing:
    assert missing == ["json", "zipfile", "tarfile", "html.parser", "http.client"]
    warning = "설치 서버의 Python 3.12 전체 패키지와 표준 라이브러리를 확인하세요.\n"
    for result in (help_text, run(app, "--root", "/tmp/absent"), run(app, "--root", "/tmp/absent", "--cyclonedx")):
        assert result.returncode == 2 and not result.stdout and result.stderr.decode() == warning
    print("minimal", *missing)
    sys.exit(0)

import json
sys.path.insert(0, str(app))
import selections, current_site
from scripts.installed_pack import cli

assert help_text.returncode == 0 and not help_text.stderr
assert all(arg in help_text.stdout for arg in (b"--root", b"--cyclonedx"))
assert current_site.RELEASE == "3405e7cc80d5"
assert str(app) + "/" in cli.__file__ and str(app) + "/" in selections.__file__
target = cli.target("ubuntu")
assert target == "ubuntu-" + sys.argv[1]
try:
    cli.target("macos")
except cli.Stopped as problem:
    assert str(problem) == "target"
else:
    raise AssertionError("wrong platform accepted")

profiles = {}
for edition, count in (("standard", 12), ("google", 20)):
    profile = selections.PROFILES[edition + "-" + target]
    assert (profile["target"], profile["edition"]) == (target, edition)
    assert len(profile["python"]) == count and len(profile["npm"]) == 68
    assert ("google-auth" in profile["python"]) is (edition == "google")
    machine = {"x86_64": "x64", "aarch64": "arm64"}[cpu]
    assert "node_modules/@next/swc-linux-" + machine + "-gnu" in profile["npm"]
    assert "node_modules/@img/sharp-libvips-linux-" + machine in profile["npm"]
    profiles[edition] = profile["reference"]

root = pathlib.Path("/tmp/synthetic")
(root / "run").mkdir(parents=True)
(root / "source").mkdir()
manifest = root / "source/.autograde-source-manifest.json"
for path in (root / "installation.json", root / "deployment.json", manifest):
    path.write_bytes(b"{}")
alias = root.with_name("alias")
alias.symlink_to(root, target_is_directory=True)
rejected = []


def expect(name, path, phase):
    for options in ((), ("--cyclonedx",)):
        proc = run(app, "--root", path, *options)
        assert proc.returncode == 2 and not proc.stdout
        assert proc.stderr.decode() == cli.MESSAGES[phase] + "\n"
    rejected.append(name)


expect("missing_root", "/tmp/absent", "path")
expect("linked_root", alias, "path")
expect("unsupported_manifest", root, "release")
(root / "run/upgrade.json").touch()
expect("upgrade_in_progress", root, "state")
(root / "run/upgrade.json").unlink()
manifest.unlink()
manifest.symlink_to(root / "installation.json")
expect("linked_manifest", root, "path")
assert manifest.is_symlink()
print(json.dumps(dict(target=target, profiles=profiles, refused=rejected), sort_keys=True))
"""


def check(media, folder):
    source = folder / kit.COMMAND
    body = _read(source, 512 << 10)
    assert body == kit.application(media)
    pin = sha256(body).hexdigest()
    assert not os.getenv("DOCKER_HOST")
    context = docker("context", "show").decode("ascii").strip()
    assert docker("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}").startswith(b"unix:///")
    targets = {}
    profiles = sources.inventory(media)["profiles"]
    for arch, image in IMAGES.items():
        meta, = json.loads(docker("image", "inspect", image))
        assert (meta["Id"], meta["Os"], meta["Architecture"]) == (image, "linux", arch)
        assert meta["Config"]["Labels"]["org.opencontainers.image.version"] == "24.04"
        assert not meta["Config"].get("Volumes")
        name = "ag-installed-pack-" + uuid4().hex
        output = docker("run", "--name", name, "--rm", "--pull=never", "--platform=linux/" + arch,
                        "--network=none", "--user=10001:10001", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                        "--read-only", "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=4m,mode=1777", "--workdir=/tmp",
                        "--pids-limit=32", "--memory=256m", "--entrypoint=/usr/bin/python3.12", "-i", image,
                        "-ISB", "-c", PROBE, arch, data=body)
        assert not docker("ps", "-aq", "--filter", "name=^/" + name + "$").strip()
        header, status = output.decode("ascii").splitlines()
        cpu, python, observed = header.split()
        assert observed == pin
        full = arch == "amd64"
        if full:
            info = json.loads(status)
            assert info["target"] == "ubuntu-amd64" and len(info["refused"]) == 5
            assert info["profiles"] == {k: profiles[k + "-ubuntu-amd64"]["bom_sha256"] for k in ("standard", "google")}
            missing = []
        else:
            mode, *missing = status.split()
            assert mode == "minimal" and missing
            info = dict(target=None, profiles={}, refused=[])
        targets[arch] = dict(image=image, removed=True, os="24.04", cpu=cpu, python=python, nonroot=True,
                             cli_help=full, missing_stdlib=missing, prerequisite_warning=not full,
                             cyclonedx_refusal=True, **info)
    assert _read(source, 512 << 10) == body == kit.application(media)
    return dict(expectations_met=True, full_cli_both_architectures=False, cli_sha256=pin, targets=targets,
                host_cpu=platform.machine(), network=False, host_mounts=False, live_installation=False,
                physical_server=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("media", "folder"):
        parser.add_argument("--" + option, type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user.")
    print(json.dumps(check(args.media, args.folder), sort_keys=True, indent=2))
