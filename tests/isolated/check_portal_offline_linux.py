"""Offline kit smoke tests on two retained Ubuntu 24.04 userlands, without any host mounts.

Run python3.12 -ISB tests/isolated/check_portal_offline_linux.py --media ../output
Only the PYZ is streamed over stdin. Neither a valid prepared tree nor a profile
is sent, so no application build, installation or service is requested.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_portal_health_linux import IMAGES, docker
from scripts import build_portal_offline
from scripts.portal_update import operations_history_release as release
from scripts.qa_files import _cli_path, _read

PROBE = r"""
import hashlib, os, pathlib, subprocess, sys

arch, edition, pin = sys.argv[1:]
assert sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() == 10001
assert not pathlib.Path("/proc/net/route").read_text().splitlines()[1:]
release = pathlib.Path("/etc/os-release").read_text().splitlines()
assert "ID=ubuntu" in release and 'VERSION_ID="24.04"' in release
cpu = os.uname().machine
assert cpu == {"amd64": "x86_64", "arm64": "aarch64"}[arch]
os.umask(0o077)
app = pathlib.Path("/tmp/Portal Offline.pyz")
digest = hashlib.sha256()
with app.open("xb") as stream:
    while block := sys.stdin.buffer.read(1 << 20):
        digest.update(block)
        stream.write(block)
assert digest.hexdigest() == pin
print(cpu, ".".join(map(str, sys.version_info[:3])), pin)


def run(*args):
    return subprocess.run([sys.executable, "-ISB", *args], stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=24)


missing = []
for module in ("json", "zipfile"):
    proc = run("-c", "import " + module)
    if proc.returncode:
        assert proc.returncode == 1 and b"ModuleNotFoundError" in proc.stderr
        missing.append(module)
help_text = run(app, "--help")
verify = run(app, "verify")
if arch == "arm64":
    assert missing == ["json", "zipfile"]
    warning = "설치 서버의 Python 3.12 전체 패키지와 표준 라이브러리를 확인하세요.\n"
    for proc in (help_text, verify):
        assert proc.returncode == 2 and not proc.stdout and proc.stderr.decode() == warning
    print("minimal", *missing)
else:
    import json
    assert not missing and help_text.returncode == 0 and not help_text.stderr
    assert all(name in help_text.stdout for name in (b"verify", b"build-check", b"--prepared"))
    # Reaching "prepared" confirms the host matches before encountering the
    # deliberately absent inputs. No dependency installer or compiler may run.
    assert not pathlib.Path("/tmp/absent").exists()
    absent = run(app, "build-check", "--prepared", "/tmp/absent")
    for proc, stage, expected in ((verify, "verify", 0), (absent, "build-check", 1)):
        assert proc.returncode == expected and not proc.stderr and len(proc.stdout.splitlines()) == 1
        result = json.loads(proc.stdout)
        assert result["ok"] is (expected == 0) and (result["action"], result["edition"]) == (stage, edition)
        assert result["target"] == "ubuntu-" + arch and result["release"] == "3405e7cc80d5"
        assert result["python"] == {"standard": 12, "google": 20}[edition] and result["npm"] == 68
        assert result["temporary_removed"] is True and result["service_started"] is False
        assert result["production_approved"] is result["redistribution_approved"] is False
        assert result["status"] == "verified" if expected == 0 else result["code"] == "prepared"
    print("verified prepared")
assert set(app.parent.iterdir()) == {app}
"""


def probe(media, arch, image, edition):
    name = "ag-offline-" + uuid4().hex
    target = "ubuntu-" + arch
    with TemporaryDirectory(prefix="ag-offline-kit-") as tmp:
        path = Path(tmp).resolve(strict=True) / "offline.pyz"
        kit = build_portal_offline.build(media, edition, target, path)
        assert kit["release"] == "3405e7cc80d5" and kit["installer_sha256"] == release.INSTALLERS[edition, 2]
        assert (kit["target"], kit["edition"]) == (target, edition)
        data = _read(path, 140 << 20)
        assert kit["sha256"] == sha256(data).hexdigest() and len(data) == kit["bytes"]
        # One tmpfs contains the kit and, only in the AMD64 negative test,
        # the verified dependency cache created before the prepared-tree check.
        result = docker("run", "--name", name, "--rm", "--pull=never", "--platform=linux/" + arch,
                        "--network=none", "--user=10001:10001", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                        "--read-only", "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=320m,mode=1777", "--workdir=/tmp",
                        "--pids-limit=32", "--memory=640m", "--entrypoint=/usr/bin/python3.12", "-i", image,
                        "-ISB", "-c", PROBE, arch, edition, kit["sha256"], data=data)
        assert not docker("ps", "-aq", "--filter", "name=^/" + name + "$").strip()
        header, outcome = result.decode("ascii").splitlines()
        cpu, python, pin = header.split()
        assert pin == kit["sha256"]
        assert outcome == {"arm64": "minimal json zipfile", "amd64": "verified prepared"}[arch]
    assert not os.path.lexists(tmp)
    return dict(kit_sha256=pin, kit_bytes=len(data), installer_sha256=kit["installer_sha256"],
                cpu=cpu, python=python, verified=arch == "amd64", prerequisite_warning=arch == "arm64",
                missing_stdlib=outcome.split()[1:] if arch == "arm64" else [],
                missing_prepared_rejected=arch == "amd64", container_removed=True, temporary_removed=True)


def check(media):
    assert not os.getenv("DOCKER_HOST")
    context = docker("context", "show").decode("ascii").strip()
    assert docker("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}").startswith(b"unix:///")
    records = {}
    for arch, image in IMAGES.items():
        meta, = json.loads(docker("image", "inspect", image))
        assert (meta["Id"], meta["Os"], meta["Architecture"]) == (image, "linux", arch)
        assert meta["Config"]["Labels"]["org.opencontainers.image.version"] == "24.04"
        assert not meta["Config"].get("Volumes")
        editions = {edition: probe(media, arch, image, edition) for edition in ("standard", "google")}
        records[arch] = dict(os="24.04", image=image, editions=editions)
    assert set(records) == {"amd64", "arm64"}
    return dict(expectations_met=True, release="3405e7cc80d5", targets=records, host_cpu=platform.machine(),
                full_cli_both_architectures=False, network=False, host_mounts=False, nonroot=True,
                physical_server=False, application_builds=0, live_installations=0, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    args = cli.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.flags.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as a regular user on the prepared host.")
    os.umask(0o077)
    print(json.dumps(check(args.media), sort_keys=True, separators=(",", ":")))
